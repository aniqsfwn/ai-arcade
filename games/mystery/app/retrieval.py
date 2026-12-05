"""Retrieval over the case documents the player is allowed to read.

Keyword ranking (BM25) always runs; with the OpenAI provider, embeddings are blended in. Only documents that are
public or unlocked by a found clue are searched, so retrieval can never surface an undiscovered clue.
Documents are untrusted data: their text is returned to the page as quotes and is never treated as instructions.
"""

from __future__ import annotations

import math
import re
from collections import Counter

TOKEN = re.compile(r"[a-z0-9]+")
STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "at", "is", "was", "for", "by", "with", "his", "her",
        "it", "this", "that", "be", "who", "what", "when", "where", "did", "do", "i", "you"}


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def chunks_of(documents: list[dict]) -> list[dict]:
    return [{"doc": doc["id"], "title": doc["title"], "text": para, "clue": doc.get("clue"), "key": f"{doc['id']}#{i}"}
            for doc in documents for i, para in enumerate(doc["paragraphs"])]


def bm25(query: str, chunks: list[dict], k1: float = 1.5, b: float = 0.75) -> list[float]:
    docs = [tokens(c["title"] + " " + c["text"]) for c in chunks]
    if not docs:
        return []
    avg = sum(len(d) for d in docs) / len(docs)
    df = Counter(term for d in docs for term in set(d))
    scores = []
    for d in docs:
        counts = Counter(d)
        score = 0.0
        for term in set(tokens(query)):
            if term not in counts:
                continue
            idf = math.log(1 + (len(docs) - df[term] + 0.5) / (df[term] + 0.5))
            tf = counts[term]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(d) / avg))
        scores.append(score)
    return scores


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def rank(query: str, chunks: list[dict], query_vector: list[float] | None = None,
         vectors: dict[str, list[float]] | None = None, top_k: int = 3) -> list[dict]:
    keyword = bm25(query, chunks)
    top = max(keyword, default=0) or 1.0
    scored = []
    for chunk, kw in zip(chunks, keyword):
        score = kw / top
        if query_vector is not None and vectors and chunk["key"] in vectors:
            score = 0.5 * score + 0.5 * max(0.0, cosine(query_vector, vectors[chunk["key"]]))
        scored.append((score, chunk))
    scored.sort(key=lambda pair: -pair[0])
    return [dict(chunk, score=round(score, 3)) for score, chunk in scored[:top_k] if score > 0.05]


class Embedder:
    """OpenAI embeddings with a per-game cache, so each passage is embedded once.

    Uses the OpenAI SDK directly so the token count comes from the API's own usage field.
    """

    def __init__(self, settings) -> None:  # noqa: ANN001
        from openai import AsyncOpenAI

        self.model = settings.openai_embedding_model
        self._client = AsyncOpenAI(api_key=settings.openai_api_key, timeout=settings.llm_timeout_s, max_retries=1)
        self.cache: dict[str, dict[str, list[float]]] = {}

    async def _embed(self, texts: list[str]) -> tuple[list[list[float]], int]:
        reply = await self._client.embeddings.create(model=self.model, input=texts)
        return [item.embedding for item in reply.data], reply.usage.total_tokens

    async def vectors(self, game_id: str, chunks: list[dict]) -> tuple[dict[str, list[float]], int]:
        known = self.cache.setdefault(game_id, {})
        missing = [c for c in chunks if c["key"] not in known]
        used = 0
        if missing:
            embedded, used = await self._embed([c["title"] + ". " + c["text"] for c in missing])
            known.update({c["key"]: v for c, v in zip(missing, embedded)})
        return known, used

    async def query(self, text: str) -> tuple[list[float], int]:
        vectors, used = await self._embed([text])
        return vectors[0], used
