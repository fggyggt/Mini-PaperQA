from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from ingestion import chunk_page, read_pages
from config import api_key, save_api_key
from agent import run_agent
from translation import cached_translation, translate_chunk

PAPERS = Path(__file__).resolve().parent / "papers"


class Reader:
    def __init__(self, root):
        self.root = root
        root.title("Mini-PaperQA · 文档浏览器")
        root.geometry("900x650")
        root.minsize(650, 420)
        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)

        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        ttk.Button(bar, text="打开文档…", command=self.choose).pack(side="left")
        self.summary = ttk.Label(bar, padding=(12, 0))
        self.summary.pack(side="left")

        controls = ttk.Frame(frame, padding=(0, 12))
        controls.pack(fill="x")
        ttk.Label(controls, text="页码").pack(side="left")
        self.page = ttk.Combobox(controls, width=5, state="readonly")
        self.page.pack(side="left", padx=6)
        self.page.bind("<<ComboboxSelected>>", lambda _: self.show())
        ttk.Label(controls, text="查找原文").pack(side="left", padx=(16, 4))
        self.query = ttk.Entry(controls, width=26)
        self.query.pack(side="left")
        self.query.bind("<Return>", lambda _: self.find())
        ttk.Button(controls, text="查找", command=self.find).pack(side="left", padx=4)

        ask = ttk.LabelFrame(frame, text="向当前文档提问", padding=8)
        ask.pack(fill="x", pady=(0, 8))
        self.question_text = tk.StringVar()
        self.question = ttk.Entry(ask, textvariable=self.question_text)
        self.question.pack(side="left", fill="x", expand=True)
        self.question.bind("<Return>", lambda _: self.search())
        self.mode = ttk.Combobox(ask, values=("混合检索", "仅关键词"), width=10, state="readonly")
        self.mode.current(0)
        self.mode.pack(side="left", padx=5)
        self.submit = ttk.Button(ask, text="检索并总结", command=self.search)
        self.submit.pack(side="left")
        ttk.Button(ask, text="配置密钥", command=self.configure_key).pack(side="left", padx=4)

        self.tabs = ttk.Notebook(frame)
        self.tabs.pack(fill="both", expand=True)
        self.original = self.add_tab("本页原文")
        self.parts = self.add_tab("本页片段")
        results = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(results, text="检索结果")
        summary_box = ttk.LabelFrame(results, text="AI 总结")
        summary_box.pack(fill="x", pady=(0, 6))
        self.answer = ScrolledText(summary_box, wrap="word", height=5, state="disabled", font=("Segoe UI", 11))
        self.answer.pack(fill="x")
        self.results = ttk.Treeview(results, columns=("score", "source", "preview"), show="headings")
        self.results.heading("score", text="证据支持度 / 10")
        self.results.column("score", width=130, stretch=False)
        self.results.heading("source", text="来源")
        self.results.heading("preview", text="片段预览（点击查看原文）")
        self.results.column("source", width=180, stretch=False)
        self.results.column("preview", width=360)
        self.results.pack(fill="both", expand=True)
        self.results.bind("<<TreeviewSelect>>", self.open_hit)
        evidence_tab = ttk.Frame(self.tabs, padding=6)
        self.tabs.add(evidence_tab, text="证据审阅")
        self.evidence_note = ttk.Label(evidence_tab, text="检索后将自动审阅候选片段。")
        self.evidence_note.pack(anchor="w")
        self.reviews = []
        self.review_list = ttk.Treeview(evidence_tab, columns=("score", "status", "source"),
                                        show="headings", height=5)
        for key, label in (("score", "相关性 / 10"), ("status", "筛选结果"), ("source", "来源")):
            self.review_list.heading(key, text=label)
        self.review_list.pack(fill="x")
        self.review_list.bind("<<TreeviewSelect>>", self.show_review)
        ttk.Button(evidence_tab, text="定位原文", command=self.locate_review).pack(anchor="e")
        compare = ttk.Panedwindow(evidence_tab, orient="horizontal")
        compare.pack(fill="both", expand=True)
        views = []
        for title in ("原始候选片段", "事实摘要与原文短引"):
            box = ttk.LabelFrame(compare, text=title)
            compare.add(box, weight=1)
            view = ScrolledText(box, wrap="word", width=24, height=4, state="disabled")
            view.pack(fill="both", expand=True)
            views.append(view)
        self.raw_view, self.fact_view = views
        self.trace_view = self.add_tab("Agent 轨迹")
        # 选中结果后才显示片段翻译面板。
        self.excerpt_panel = ttk.Frame(frame, padding=(0, 6))
        toolbar = ttk.Frame(frame, padding=(0, 4))
        toolbar.pack(fill="x", before=self.tabs)
        self.excerpt_label = ttk.Label(toolbar, text="总结与翻译语言")
        self.excerpt_label.pack(side="left")
        self.language = tk.StringVar(value="中文")
        languages = ttk.Combobox(toolbar, textvariable=self.language, values=("中文", "English"),
                                 width=8, state="readonly")
        languages.pack(side="left", padx=6)
        languages.bind("<<ComboboxSelected>>", lambda _: self.refresh_excerpt())
        self.translate = ttk.Button(toolbar, text="翻译此片段", command=self.translate_selected)
        self.translate.pack(side="left")
        self.translate.state(["disabled"])
        self.translation_hint = ttk.Label(toolbar, text="先在「检索结果」中点选一条片段", padding=(8, 0))
        self.translation_hint.pack(side="left")
        self.version = ScrolledText(self.excerpt_panel, height=5, wrap="word", state="disabled",
                                    font=("Segoe UI", 11), padx=8, pady=4)
        self.version.pack(fill="x")
        self.active_chunk = None
        self.pending_translations = set()
        self.hits = []
        self.job = None
        self.original.tag_configure("match", background="#ffe28a")
        self.status = ttk.Label(frame, padding=(0, 8))
        self.status.pack(anchor="w")
        self.pages = []
        self.question_text.trace_add("write", self.question_changed)
        sample = PAPERS / "transformer.pdf"
        if not sample.exists():
            sample = PAPERS / "demo.pdf"
        if sample.exists():
            self.load(sample)

    def add_tab(self, title):
        tab = ttk.Frame(self.tabs)
        self.tabs.add(tab, text=title)
        area = ScrolledText(tab, wrap="word", font=("Segoe UI", 12),
                            padx=12, pady=10, state="disabled")
        area.pack(fill="both", expand=True)
        return area

    def choose(self):
        name = filedialog.askopenfilename(initialdir=PAPERS, filetypes=[
            ("支持的文档", "*.pdf *.md *.txt")])
        if name:
            self.load(Path(name))

    def load(self, path):
        try:
            pages = list(read_pages(path))
            if not pages:
                raise ValueError("文档没有可浏览的页面")
        except Exception as exc:
            messagebox.showerror("无法读取文档", str(exc), parent=self.root)
            return
        self.pages = pages
        self.cancel_search()
        self.submit.state(["!disabled"])
        self.clear_hits()
        self.page.configure(values=[p.page for p in pages])
        self.page.current(0)
        total = sum(1 for p in pages for _ in chunk_page(p))
        self.summary.configure(text=f"{path.name}    {len(pages)} 页 · {total} 个片段")
        self.show()

    def reset_excerpt(self):
        self.active_chunk = None
        self.excerpt_panel.pack_forget()
        self.excerpt_label.configure(text="总结与翻译语言")
        self.translate.state(["disabled"])
        self.translation_hint.configure(text="先在「检索结果」中点选一条片段")

    def refresh_excerpt(self):
        chunk = self.active_chunk
        if chunk is None:
            return
        language = self.language.get()
        self.excerpt_label.configure(text=f"[{chunk.doc_name} p.{chunk.page}]  总结与翻译语言")
        pending = (chunk, language) in self.pending_translations
        try:
            saved = cached_translation(chunk, language)
        except OSError:
            saved = None
        self.translate.state(["disabled" if pending or saved else "!disabled"])
        self.translation_hint.configure(text="已载入译文" if saved else "")
        self.display(self.version, saved or ("正在翻译…" if pending else "点击「翻译此片段」查看译文。"))

    def translate_selected(self):
        chunk, language = self.active_chunk, self.language.get()
        key = (chunk, language)
        if chunk is None or key in self.pending_translations:
            return
        self.pending_translations.add(key)
        self.refresh_excerpt()
        events = Queue()

        def run():
            try:
                events.put((True, translate_chunk(chunk, language)))
            except Exception as exc:
                code = getattr(exc, "code", "")
                events.put((False, f"翻译失败（{type(exc).__name__} {code}）。请检查密钥或网络后重试。"))

        def poll():
            try:
                ok, text = events.get_nowait()
            except Empty:
                self.root.after(100, poll)
                return
            self.pending_translations.discard(key)
            # 用户可能已切换片段、文档或语言。结果只更新对应的面板。
            if (self.active_chunk, self.language.get()) == key:
                self.translate.state(["disabled" if ok else "!disabled"])
                self.display(self.version, text)

        Thread(target=run, daemon=True).start()
        self.root.after(100, poll)

    def configure_key(self):
        try:
            api_key()
            prompt = "已配置密钥。如需更换，请粘贴新密钥；点取消可继续使用现有密钥。"
        except ValueError:
            prompt = "请粘贴 Gemini API 密钥，点击确定保存到项目 .env。"
        except OSError:
            messagebox.showerror("无法读取配置", "请检查项目 .env 的读取权限。", parent=self.root)
            return
        value = simpledialog.askstring("配置 Gemini 密钥", prompt, show="*", parent=self.root)
        if value is None:
            return
        try:
            save_api_key(value)
        except (OSError, ValueError):
            messagebox.showerror("密钥未保存或未确认", "请检查输入是否为单行密钥，以及 .env 的写入权限。", parent=self.root)
            return
        self.status.configure(text="密钥已保存并读回，可以使用混合检索。")

    def clear_hits(self):
        self.hits = []
        self.session = None
        self.display(self.trace_view, "")
        self.clear_reviews()
        self.reset_excerpt()
        self.results.delete(*self.results.get_children())

    def question_changed(self, *_):
        # 修改问题后，旧任务即使完成也不再写回窗口。
        self.cancel_search()
        self.submit.state(["!disabled"])
        self.clear_hits()

    def cancel_search(self):
        if self.job is not None:
            self.job.set()
            self.job = None

    def clear_reviews(self):
        self.evidence_job = None
        self.reviews = []
        self.review_list.delete(*self.review_list.get_children())
        self.display(self.raw_view, "")
        self.display(self.fact_view, "")
        self.evidence_note.configure(text="检索后将自动审阅候选片段。")
        self.display(self.answer, "")

    def show_scores(self, rows):
        self.reviews = rows
        self.review_list.delete(*self.review_list.get_children())
        scores = {row.chunk: row.score for row in rows}
        for i, hit in enumerate(self.hits):
            score = scores.get(hit.chunk)
            self.results.set(str(i), "score", str(score) if score is not None else "未评分")
        for i, row in enumerate(rows):
            source = f"[{row.chunk.doc_name} p.{row.chunk.page}]"
            score = row.score if row.score is not None else "—"
            self.review_list.insert("", "end", iid=str(i), values=(score, row.status, source))
        if rows:
            self.review_list.selection_set("0")
        kept = sum(row.evidence is not None for row in rows)
        failed = sum(row.score is None for row in rows)
        self.evidence_note.configure(text=f"已保留 {kept}/{len(rows)} 条证据，评分失败 {failed} 条")

    def show_answer(self, claims):
        self.display(self.answer, "")
        self.answer.configure(state="normal")
        for i, claim in enumerate(claims):
            self.answer.insert("end", claim.text + " ")
            for j, ev in enumerate(claim.sources):
                tag = f"source-{i}-{j}"
                self.answer.insert("end", f"[{ev.chunk.doc_name} p.{ev.chunk.page}]", tag)
                self.answer.tag_configure(tag, foreground="#145e9b", underline=True)
                self.answer.tag_bind(tag, "<Button-1>", lambda _, e=ev: self.open_chunk(e.chunk, e.quote))
            self.answer.insert("end", "\n\n")
        self.answer.configure(state="disabled")

    def show_review(self, event=None):
        selected = self.review_list.selection()
        if selected:
            row = self.reviews[int(selected[0])]
            self.display(self.raw_view, row.chunk.text)
            ev = row.evidence
            self.display(self.fact_view, f"{ev.summary}\n\n原文短引\n{ev.quote}" if ev else row.status)

    def locate_review(self):
        selected = self.review_list.selection()
        if selected:
            row = self.reviews[int(selected[0])]
            self.open_chunk(row.chunk, row.evidence.quote if row.evidence else None)

    def search(self):
        question = self.question.get().strip()
        if self.job is not None:
            return
        if not question or not self.pages:
            self.status.configure(text="请打开文档并输入问题")
            return
        self.clear_hits()
        self.tabs.select(2)
        semantic = self.mode.current() == 0
        chunks = [c for p in self.pages for c in chunk_page(p)]
        events, stop = Queue(), Event()
        self.job = stop
        language = self.language.get()
        self.submit.state(["disabled"])
        self.display(self.answer, "正在检索当前文档…")

        def run():
            try:
                session = run_agent(question, chunks, semantic=semantic, language=language,
                                    emit=lambda kind, value: events.put((kind, value)),
                                    cancelled=stop.is_set)
                events.put(("session", session))
            except Exception as exc:
                events.put(("message", f"任务异常（{type(exc).__name__}），请重试。"))
            finally:
                events.put(("done", None))

        def poll():
            if stop is not self.job:
                return
            while True:
                try:
                    kind, value = events.get_nowait()
                except Empty:
                    self.root.after(60, poll)
                    return
                if kind == "done":
                    self.job = None
                    self.submit.state(["!disabled"])
                    return
                if kind == "hits":
                    self.hits = value
                    self.render_hits()
                elif kind == "scores":
                    self.show_scores(value)
                elif kind == "trace":
                    self.trace_view.configure(state="normal")
                    self.trace_view.insert("end", value + "\n")
                    self.trace_view.see("end")
                    self.trace_view.configure(state="disabled")
                    self.status.configure(text=value)
                    self.display(self.answer, value)
                elif kind == "session":
                    self.session = value
                    self.finish_answer(value, language)
                else:
                    self.status.configure(text=value)
                    self.display(self.answer, value)
                    if kind == "message" and self.hits and not self.reviews:
                        for i in range(len(self.hits)):
                            self.results.set(str(i), "score", "未评分")

        Thread(target=run, daemon=True).start()
        self.root.after(60, poll)

    def finish_answer(self, session, language):
        self.show_answer(session.claims)
        zh = language == "中文"
        lines = []
        if not session.claims:
            if session.errors:
                lines.append("处理未完整完成，暂无经核对的回答。" if zh else "Processing was incomplete; no verified answer is available.")
            else:
                lines.append("当前证据不足，无法可靠回答。" if zh else "There is insufficient evidence to answer reliably.")
        for row in session.coverage:
            if row.status != "covered":
                lines.append(("尚缺证据：" if zh else "Evidence still needed: ") + row.gap)
        if session.errors:
            lines.append("有工具调用失败，详见 Agent 轨迹。" if zh else "Some tool calls failed. See the agent trace.")
        refs = dict.fromkeys(f"[{e.chunk.doc_name} p.{e.chunk.page}]" for claim in session.claims for e in claim.sources)
        if refs:
            lines.append(("参考来源：" if zh else "Sources: ") + " ".join(refs))
        self.answer.configure(state="normal")
        self.answer.insert("end", "\n".join(lines))
        self.answer.configure(state="disabled")
        self.status.configure(text=f"{len(session.queries)} 轮 · {session.steps} 步 · {session.reason}")

    def render_hits(self):
        for i, hit in enumerate(self.hits):
            c = hit.chunk
            values = ("评分中", f"[{c.doc_name} p.{c.page}]", " ".join(c.text.split())[:160])
            if self.results.exists(str(i)):
                self.results.item(str(i), values=values)
            else:
                self.results.insert("", "end", iid=str(i), values=values)

    def open_hit(self, event=None):
        selected = self.results.selection()
        if not selected:
            return
        c = self.hits[int(selected[0])].chunk
        self.open_chunk(c)
        self.results.selection_remove(selected[0])

    def open_chunk(self, c, quote=None):
        self.page.current(c.page - 1)
        self.show()
        self.tabs.select(0)
        # ID 的末段是 strip 后的页内区间，还原到原始页面的字符位置。
        raw = self.pages[c.page - 1].text
        offset = int(c.chunk_id.rsplit(":", 1)[1].split("-")[0])
        start = offset + len(raw) - len(raw.lstrip())
        if quote:
            start += c.text.index(quote)
        pos = f"1.0+{start}c"
        self.original.tag_add("match", pos, f"{pos}+{len(quote or c.text)}c")
        self.original.see(pos)
        self.active_chunk = c
        # 先给底部译文分配高度，正文标签页使用剩余空间。
        self.excerpt_panel.pack(side="bottom", fill="x", before=self.tabs)
        self.refresh_excerpt()
        self.status.configure(text=c.chunk_id)

    @staticmethod
    def display(area, text):
        area.configure(state="normal")
        area.delete("1.0", "end")
        area.insert("1.0", text)
        area.configure(state="disabled")

    def show(self):
        p = self.pages[self.page.current()]
        self.display(self.original, p.text or "本页无可提取的文字")
        self.reset_excerpt()
        blocks = [f"{c.chunk_id}\n{c.text}" for c in chunk_page(p)]
        self.display(self.parts, "\n\n".join(blocks) or "本页没有片段")
        self.status.configure(text=f"[{p.doc_name} p.{p.page}]    本页 {len(blocks)} 个片段")

    def find(self):
        term = self.query.get().strip()
        if not term or not self.pages:
            self.status.configure(text="请先打开文档并输入原文关键词")
            return
        # 从当前页开始全文查找，找到后跳页并高亮第一次出现的位置。
        start = self.page.current()
        for offset in range(len(self.pages)):
            index = (start + offset) % len(self.pages)
            if term.lower() in self.pages[index].text.lower():
                self.page.current(index)
                self.show()
                self.tabs.select(0)
                pos = self.original.search(term, "1.0", stopindex="end", nocase=True)
                if pos:
                    self.original.tag_add("match", pos, f"{pos}+{len(term)}c")
                    self.original.see(pos)
                return
        self.status.configure(text=f"全文未找到「{term}」")


if __name__ == "__main__":
    root = tk.Tk()
    Reader(root)
    root.mainloop()
