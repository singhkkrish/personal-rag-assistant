"""Hybrid retrieval: vector similarity + BM25 keyword search, merged with Reciprocal Rank Fusion."""
import math
import re
import threading
from collections import Counter

import numpy as np
from sqlalchemy import select

from . import config, db, llm

STOPWORDS = set("a an and are as at be by for from how in is it of on or that the this to was what when "
                "where which who why with does do did can me my about".split())

_lock = threading.Lock()
_cache: dict | None = None


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", text.lower()) if w not in STOPWORDS]


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def _index() -> dict:
    """In-memory copy of all chunks, rebuilt only after documents change."""
    global _cache
    with _lock:
        if _cache is None:
            query = (select(db.chunks, db.documents.c.name)
                     .join(db.documents, db.documents.c.id == db.chunks.c.document_id)
                     .where(db.documents.c.status == "ready")
                     .order_by(db.documents.c.created_at, db.chunks.c.position))
            with db.engine.connect() as con:
                rows = [dict(r._mapping) for r in con.execute(query)]
            matrix = None
            if rows:
                matrix = np.vstack([np.frombuffer(r.pop("embedding"), dtype=np.float32) for r in rows])
                matrix = matrix / np.clip(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9, None)
            _cache = {"rows": rows, "matrix": matrix,
                      "terms": [Counter(tokenize(r["content"])) for r in rows]}
        return _cache


def bm25(query: str, docs: list[Counter], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n = len(docs)
    if not n:
        return []
    lengths = [sum(d.values()) for d in docs]
    average = (sum(lengths) / n) or 1
    scores = [0.0] * n
    for term in set(tokenize(query)):
        df = sum(1 for d in docs if term in d)
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for i, d in enumerate(docs):
            tf = d.get(term, 0)
            if tf:
                scores[i] += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * lengths[i] / average))
    return scores


def rrf(rankings: list[list[int]], k: int = 60) -> list[int]:
    """Reciprocal Rank Fusion: items ranked high in several lists come first."""
    scores: Counter = Counter()
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            scores[item] += 1 / (k + rank + 1)
    return [item for item, _ in scores.most_common()]


def search(question: str, document_ids: list[str] | None = None,
           previous_question: str | None = None, top_k: int | None = None) -> list[dict]:
    index = _index()
    rows = index["rows"]
    allowed = [i for i, r in enumerate(rows) if not document_ids or r["document_id"] in document_ids]
    if not allowed:
        return []

    # A follow-up like "explain it more" also searches with the previous question as context.
    queries = [question] + ([f"{previous_question} {question}"] if previous_question else [])
    rankings = []
    for query, vector in zip(queries, llm.embed_queries(queries)):
        v = np.asarray(vector, dtype=np.float32)
        v = v / max(float(np.linalg.norm(v)), 1e-9)
        similarity = index["matrix"][allowed] @ v
        rankings.append([allowed[i] for i in np.argsort(-similarity)[:30]])
        keyword = bm25(query, [index["terms"][i] for i in allowed])
        order = sorted(range(len(allowed)), key=lambda i: -keyword[i])
        rankings.append([allowed[i] for i in order[:30] if keyword[i] > 0])

    return [rows[i] for i in rrf(rankings)[:top_k or config.TOP_K]]
