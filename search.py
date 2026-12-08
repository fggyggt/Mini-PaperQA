import hashlib
import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from config import ROOT
from gemini_client import EMBED_DIM, EMBED_MODEL, create_client, embed
from ingestion import Chunk


@dataclass(frozen=True)
class SearchHit:
    chunk: Chunk
    bm25: float
    cosine: float | None


def tokens(text):
    # 英文保留单词；连续中文取单字和相邻双字，避免依赖分词框架。
    words = []
    for part in re.findall(r"[\u3400-\u9fff]+|[^\W_]+", text.casefold()):
        if "\u3400" <= part[0] <= "\u9fff":
            words.extend(part)
            words.extend(part[i:i + 2] for i in range(len(part) - 1))
        else:
            words.append(part)
    return words


def bm25_scores(query, chunks):
    counts = [Counter(tokens(c.text)) for c in chunks]
    lengths = [c.total() for c in counts]
    average = sum(lengths) / len(counts) or 1
    scores = [0.0] * len(counts)
    for term in set(tokens(query)):
        df = sum(term in c for c in counts)
        idf = math.log1p((len(counts) - df + 0.5) / (df + 0.5))
        for i, count in enumerate(counts):
            tf = count[term]
            scores[i] += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths[i] / average))
    return scores


def unit(vector):
    if not isinstance(vector, list) or len(vector) != EMBED_DIM:
        raise ValueError("向量维度异常")
    length = math.hypot(*vector)
    if not math.isfinite(length) or length == 0:
        raise ValueError("向量数值异常")
    return [v / length for v in vector]


def document_vectors(client, chunks, directory, progress):
    directory.mkdir(parents=True, exist_ok=True)
    texts = list(dict.fromkeys(c.text for c in chunks))
    vectors = {}
    paths = {}
    for text in texts:
        # 任何会改变向量含义的输入都参与缓存键。
        signature = f"{EMBED_MODEL}:{EMBED_DIM}:RETRIEVAL_DOCUMENT\0{text}"
        path = directory / (hashlib.sha256(signature.encode()).hexdigest() + ".json")
        paths[text] = path
        try:
            vectors[text] = unit(json.loads(path.read_text("utf-8")))
        except (FileNotFoundError, TypeError, ValueError):
            pass
    missing = [t for t in texts if t not in vectors]
    cached = len(vectors)
    progress(f"已复用 {cached}/{len(texts)} 个文本向量")
    for start in range(0, len(missing), 16):
        batch = missing[start:start + 16]
        values = embed(client, batch, "RETRIEVAL_DOCUMENT")
        if len(values) != len(batch):
            raise ValueError("返回向量数量与片段数不同")
        for text, value in zip(batch, values):
            vectors[text] = unit(value)
            # 先完整写入临时文件，再替换目标；中断后可复用已完成的片段。
            with NamedTemporaryFile("w", dir=directory, delete=False) as tmp:
                json.dump(value, tmp)
            os.replace(tmp.name, paths[text])
        progress(f"已准备 {len(vectors)}/{len(texts)} 个文本向量（缓存命中 {cached}）")
    return [vectors[c.text] for c in chunks]


def paper_search(query, chunks, *, semantic=True, limit=5, progress=lambda msg: None,
                 directory=ROOT / ".paperqa-cache") -> list[SearchHit]:
    if not chunks or not query.strip() or limit <= 0:
        return []
    lexical = bm25_scores(query, chunks)
    word_order = sorted((i for i, s in enumerate(lexical) if s > 0),
                        key=lexical.__getitem__, reverse=True)
    cosine = [None] * len(chunks)
    orders = [word_order]
    if semantic:
        with create_client() as client:
            vectors = document_vectors(client, chunks, Path(directory), progress)
            progress("正在检索问题向量…")
            q, = embed(client, [query], "RETRIEVAL_QUERY")
            q = unit(q)
            cosine = [sum(a * b for a, b in zip(q, v)) for v in vectors]
        orders.append(sorted(range(len(chunks)), key=cosine.__getitem__, reverse=True))

    # 两种分数尺度不同，按名次做倒数排名融合 (RRF)。
    fused = Counter()
    for order in orders:
        for rank, i in enumerate(order, 1):
            fused[i] += 1 / (60 + rank)
    return [SearchHit(chunks[i], lexical[i], cosine[i]) for i, _ in fused.most_common(limit)]
