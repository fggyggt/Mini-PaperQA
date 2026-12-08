# Mini-PaperQA

![30 秒演示：Agent 发现位置编码的设计理由缺少证据，自动换词补搜，点击回答中的引用后定位到论文第 6 页。](docs/media/positional-encoding.gif)

**30 秒看一次自动补搜。** 为演示证据不足时的行为，首轮只提供解释位置编码做法的片段。随后由 Agent 自行生成两次英文查询，在整篇论文中找到设计理由。画面回放本次运行的真实轨迹，已剪去模型等待时间。[观看或下载 MP4](docs/media/positional-encoding.mp4) · [论文第 6 页](https://arxiv.org/pdf/1706.03762#page=6)

Mini-PaperQA 是一个受 FutureHouse 的 PaperQA2 启发的非官方学习项目，代码和测试在 Codex 协助下分阶段完成。打开一份 PDF、Markdown 或 TXT，用中文或英文提问，应用会检索片段、评估证据，并在发现证据缺口时换词补搜。点击回答里的页码引用，可以回到支撑结论的原文。

文献搜索、针对问题给片段打分并提取上下文摘要（RCS）、使用证据生成带引用回答，这条工作流程参考了 PaperQA2。方法出处见 [FutureHouse 项目说明](https://github.com/Future-House/paper-qa#paperqa2-algorithm) 和 [Skarlinski 等人的 PaperQA2 论文（2024）](https://arxiv.org/abs/2409.13740)。

本仓库把这些思路简化为一个使用 Tkinter 和 Gemini 的 Windows 桌面应用。可以点选引用核对 PDF 原句，按需翻译单个片段，也可以在「Agent 轨迹」里看到复合问题的哪些要点已获支持、哪些要点触发了补搜。

## 在 Windows 上运行

已在 Windows、PowerShell 和 Python 3.13 上验证。安装 Python 时需要包含 Tkinter 和 Python 启动器。下载或克隆仓库，在项目根目录运行：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py reader.pyw
```

如果 PowerShell 的执行策略限制激活脚本，可以直接运行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`。安装好依赖后，双击 **打开文档浏览器.cmd** 即可启动。

在界面里点击 **配置密钥**，粘贴自己的 Gemini API Key。密钥保存在项目根目录的 `.env`，该文件已加入 Git 忽略规则。[在 Google AI Studio 创建密钥](https://aistudio.google.com/apikey)

## 第一次提问

1. 打开随仓库提供的 `papers/demo.pdf`，输入 **实验的切片大小和重叠长度分别是多少？**
2. 选择 **混合检索**，点击 **检索并总结**。根据示例第 2 页，预期答案是每片最多 **800 个字符**，相邻片段重叠 **100 个字符**。点击回答里的 `[demo.pdf p.2]` 核对原文。
3. 打开 **证据审阅** 查看分数和原文短引，或打开 **Agent 轨迹** 查看检索轮次、证据缺口及停止原因。也可选中一条检索结果，点击 **翻译此片段**。
4. 要体验真实论文，可以自行下载 [Attention Is All You Need](https://arxiv.org/abs/1706.03762)，用 **打开文档…** 选择 PDF，提问“论文的位置编码怎么做？作者为什么选择这种设计？” 在该论文第 6 页可以核对正弦、余弦及设计理由。不同运行的分数和补搜轮数可能不同。

## 一次问答如何运行

- **解析与检索**：逐页切片并保留出处。BM25 计算关键词匹配，Gemini 文本向量用于余弦检索，两种结果按名次合并。
- **证据审阅**：针对问题给候选片段打 0–10 分，提取事实摘要和原文短引。程序核对短引，只保留达到 7 分且能定位的证据。支持度分数由模型给出，读者可点击引用复核。
- **Agent 循环**：检查各个问题要点是否已有依据，必要时围绕缺口补搜。默认最多 3 轮检索、13 个工具或决策步骤。证据不足时，回答会列出缺口。

代码入口为 [reader.pyw](reader.pyw)。依次阅读 [ingestion.py](ingestion.py)、[search.py](search.py)、[evidence.py](evidence.py)、[agent.py](agent.py) 和 [answer.py](answer.py)，可以跟踪一个片段怎样成为最终回答里的引用。

## 文档与 API 数据

文档浏览和原文查找可离线使用。混合检索会把问题和当前文档的切片发送给 Gemini 计算向量；评分、覆盖检查、总结及片段翻译也会调用 Gemini，消耗所用账号的配额。即便选择“仅关键词”，后续 AI 评分与总结仍需要密钥。请使用适合发送给该服务的文档。

`.paperqa-cache/` 存放本地向量及片段译文。Git 默认忽略此目录、密钥、本地虚拟环境，以及放入 `papers/` 的个人文献。仓库只随附自行编写的 `demo.pdf` 和 `notes.md`。

## 离线验证

在已激活的项目虚拟环境中运行：

```powershell
py ingest.py
py -m unittest -bq test_agent test_evidence
```

原始示例应产生 4 个片段。7 个离线测试覆盖引文核对、重复证据、无效模型输出、工具重试与停止预算，预期结果为 `Ran 7 tests` 和 `OK`。
