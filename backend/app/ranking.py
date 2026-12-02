"""Ranking primitives shared by the PostgreSQL and single-user SQLite paths."""
import math
import os
from collections import Counter
from functools import lru_cache
from typing import Protocol

from .providers import model_cache, words

STOP = frozenset(
    "a an as at and are by be does do did for from how in into is it of on or that the "
    "their this to using was were what when where which who with why can have its than "
    "и в во на для о от до по с со к из за у это как какой какая какие что чем ли или "
    "был была были при они из-за через чем почему статье статьи авторы".split()
)


def terms(text: str) -> list[str]:
    return [word for word in words(text) if word not in STOP]


def rrf(*rankings: list[str], k: int = 60) -> dict[str, float]:
    scores: Counter = Counter()
    for ranking in rankings:
        for rank, key in enumerate(dict.fromkeys(ranking), 1):
            scores[key] += 1.0 / (k + rank)
    return dict(scores)


def bm25(query: str, candidates: list[tuple[str, str]]) -> dict[str, float]:
    query_terms = set(terms(query))
    counts = [(key, Counter(terms(text))) for key, text in candidates]
    df: Counter = Counter()
    for _, count in counts:
        df.update(query_terms.intersection(count))
    length = max(sum(count.total() for _, count in counts) / max(len(counts), 1), 1)
    scores = {}
    for key, count in counts:
        score = 0.0
        for word in query_terms.intersection(count):
            freq = count[word]
            idf = math.log1p((len(counts) - df[word] + .5) / (df[word] + .5))
            score += idf * freq * 2.2 / (freq + 1.2 * (.25 + .75 * count.total() / length))
        if score:
            scores[key] = score
    return scores


class Reranker(Protocol):
    def scores(self, question: str, passages: list[str]) -> list[float]: ...


class CoverageReranker:
    """Rescore fused candidates by distinct query terms in a short context window."""

    def scores(self, question: str, passages: list[str]) -> list[float]:
        query = set(terms(question))
        result = []
        for passage in passages:
            tokens = terms(passage)
            windows = (tokens[i:i + 32] for i in range(0, len(tokens), 16))
            overlap = max((len(query.intersection(window)) for window in windows), default=0)
            result.append(overlap / max(len(query), 1))
        return result


class CrossEncoder:
    def __init__(self, model: str):
        cache = model_cache()
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.encoder = TextCrossEncoder(model_name=model, cache_dir=cache, threads=2)

    def scores(self, question: str, passages: list[str]) -> list[float]:
        return [float(score) for score in self.encoder.rerank(question, passages)]


@lru_cache(maxsize=2)
def reranker(name: str, model: str) -> Reranker:
    if name == "coverage":
        return CoverageReranker()
    if name == "cross_encoder":
        return CrossEncoder(model)
    raise ValueError("Unknown RERANKER")


def configured_reranker() -> Reranker:
    return reranker(os.getenv("RERANKER", "coverage"),
                    os.getenv("RERANKER_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2"))
