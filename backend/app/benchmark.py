"""Page-level retrieval quality for versioned, file-backed evaluation datasets."""
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import mean

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db import Document
from app.demo import demo_dir
from app.errors import ApiError
from app.search import SearchRequest, retrieve

MODES = ("lexical", "dense", "hybrid", "hybrid_rerank")


class Page(BaseModel):
    file: str
    page: int = Field(ge=1)
    alternative_pages: list[int] = Field(default_factory=list)


class Item(BaseModel):
    question: str
    type: str
    expected: list[Page]
    rationale: str


def datasets():
    directory = Path(os.getenv("DATASET_DIR", Path(__file__).resolve().parents[2] / "evaluation/datasets"))
    return {path.stem: path for path in directory.glob("*.json")}


def load_items(dataset):
    path = datasets().get(dataset)
    if path is None:
        raise ApiError(404, "unknown_dataset", "Набор оценки не найден.")
    content = path.read_bytes()
    return [Item.model_validate(item) for item in json.loads(content)], hashlib.sha256(content).hexdigest()


def corpus(db, items):
    wanted = {p.file for item in items for p in item.expected}
    by_digest = {hashlib.sha256((demo_dir() / name).read_bytes()).hexdigest(): name for name in wanted}
    documents = db.scalars(select(Document)).all()
    if {d.sha256 for d in documents} != set(by_digest) or any(d.status != "ready" for d in documents):
        raise ApiError(409, "evaluation_collection", "Для оценки нужна отдельная библиотека только с готовыми демонстрационными PDF.")
    return {d.id: by_digest[d.sha256] for d in documents}


def metrics(expected, ranked):
    # Repeated chunks from one page consume a result slot and earn no further gain.
    seen = set()
    gains = []
    for page in ranked:
        gains.append(int(page in expected and page not in seen))
        seen.add(page)
    ideal = sum(1 / math.log2(rank + 2) for rank in range(min(10, len(expected))))
    dcg = sum(g / math.log2(rank + 2) for rank, g in enumerate(gains[:10]))
    return {"recall@5": sum(gains[:5]) / len(expected), "recall@10": sum(gains[:10]) / len(expected),
            "ndcg@10": dcg / ideal}


def compare(db, items, names):
    summaries = {}
    observations = []
    for mode in MODES:
        rows = []
        delays = []
        for item in items:
            response = retrieve(db, SearchRequest(question=item.question, mode=mode, limit=10))
            ranked = [(names.get(hit.document_id), hit.page) for hit in response.results]
            expected = {(page.file, page.page) for page in item.expected}
            alternatives = {(p.file, alt): (p.file, p.page) for p in item.expected for alt in p.alternative_pages}
            normalized = [alternatives.get(page, page) for page in ranked]
            quality = metrics(expected, normalized) if expected else None
            if quality:
                rows.append(quality)
            delays.append(response.latency_ms)
            observations.append(dict(question=item.question, mode=mode, ranked=ranked,
                                     quality=quality, latency_ms=response.latency_ms))
        summaries[mode] = {key: mean(row[key] for row in rows) for key in rows[0]}
        summaries[mode].update(mean_ms=mean(delays), p95_ms=sorted(delays)[math.ceil(.95 * len(delays)) - 1])
    return {"summary": summaries, "observations": observations}
