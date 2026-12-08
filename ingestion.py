from dataclasses import dataclass
from pathlib import Path
from collections.abc import Iterator

from pypdf import PdfReader


@dataclass(frozen=True)
class Page:
    doc_name: str
    page: int
    text: str


@dataclass(frozen=True)
class Chunk:
    doc_name: str
    page: int
    chunk_id: str
    text: str


def read_pages(path: Path) -> Iterator[Page]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with path.open("rb") as stream:
            for number, page in enumerate(PdfReader(stream).pages, start=1):
                yield Page(path.name, number, page.extract_text() or "")
    elif suffix in {".md", ".txt"}:
        # 普通文本只有显式换页符才开启下一逻辑页。
        for number, text in enumerate(path.read_text(encoding="utf-8-sig").split("\f"), start=1):
            yield Page(path.name, number, text)
    else:
        raise ValueError(f"不支持的文件类型 {suffix}")


def chunk_page(page: Page, size: int = 800, overlap: int = 100) -> Iterator[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("需要满足 0 <= overlap < size")
    text = page.text.strip()
    for start in range(0, len(text), size - overlap):
        end = min(start + size, len(text))
        # 文件名、页码和页内字符区间共同定位片段。
        chunk_id = f"{page.doc_name}:p{page.page}:{start}-{end}"
        yield Chunk(page.doc_name, page.page, chunk_id, text[start:end])
        if end == len(text):
            break
