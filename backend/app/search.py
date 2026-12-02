import re
from time import perf_counter
from typing import Literal, Protocol

import numpy as np
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, literal_column, select
from sqlalchemy.orm import Session

from .db import Chunk, Document, get_db
from .errors import ApiError
from .providers import embed, embedding_profile
from .ranking import bm25, configured_reranker, rrf, terms
from .search_history import SearchQuery

Mode = Literal["lexical", "dense", "hybrid", "hybrid_rerank"]
router = APIRouter()


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    mode: Mode = "hybrid"
    document_id: str | None = Field(default=None, min_length=1, max_length=64)
    language: Literal["ru", "en"] | None = None
    limit: int = Field(default=5, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=950)


class Hit(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    text: str
    page: int
    mode: Mode
    score: float
    lexical_score: float | None = None
    dense_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None


class SearchResponse(BaseModel):
    results: list[Hit]
    latency_ms: float


class Retriever(Protocol):
    def __call__(self, db: Session, request: SearchRequest) -> SearchResponse: ...


def filters(request):
    conditions = [Document.status == "ready"]
    if request.document_id:
        conditions.append(Document.id == request.document_id)
    if request.language:
        conditions.append(Document.language == request.language)
    return conditions


def ranked(scores, limit):
    return sorted(scores, key=lambda key: (-scores[key], key))[:limit]


def lexical(db, question, conditions, pool):
    base = select(Chunk.id).join(Document).where(*conditions)
    if db.get_bind().dialect.name == "postgresql":
        # Identical literal regconfigs are used in the migration's GIN expression indexes.
        lang = "russian" if re.search(r"[а-яё]", question, re.I) else "english"
        config = literal_column(f"'{lang}'::regconfig")
        tokens = terms(question)
        if not tokens:
            return {}
        query = func.to_tsquery(config, " | ".join(tokens))
        vector = func.to_tsvector(config, Chunk.text)
        score = func.ts_rank_cd(vector, query)
        stmt = (base.add_columns(score).where(vector.op("@@")(query))
                .order_by(score.desc(), Chunk.id).limit(pool))
        return dict(db.execute(stmt).all())
    scores = bm25(question, db.execute(base.add_columns(Chunk.text)).all())
    return {key: scores[key] for key in ranked(scores, pool)}


def dense(db, question, conditions, pool):
    conditions = [*conditions, Chunk.embedding.is_not(None)]
    base = select(Chunk.id).join(Document).where(*conditions)
    profile = embedding_profile()
    if db.scalar(base.where(Document.embedding_profile.is_distinct_from(profile)).limit(1)):
        raise ApiError(409, "embedding_profile_changed",
                       "Настройки векторов изменились. Восстановите модель или переиндексируйте коллекцию.")
    if not db.scalar(base.limit(1)):
        return {}
    try:
        vector = embed([question])[0]
    except Exception as exc:
        raise ApiError(503, "encoder_unavailable", "Модель векторного поиска недоступна.") from exc
    if db.get_bind().dialect.name == "postgresql":
        distance = Chunk.embedding.cosine_distance(vector)
        stmt = base.add_columns(distance).order_by(distance).limit(pool)
        return {key: 1 - float(value) for key, value in db.execute(stmt)}
    query = np.asarray(vector, dtype=float)
    query /= np.linalg.norm(query) or 1
    scores = {}
    for key, row in db.execute(base.add_columns(Chunk.embedding)):
        array = np.asarray(row, dtype=float)
        scores[key] = float(query @ array / (np.linalg.norm(array) or 1))
    return {key: scores[key] for key in ranked(scores, pool)}


def retrieve(db: Session, request: SearchRequest) -> SearchResponse:
    start = perf_counter()
    conditions = filters(request)
    if request.document_id and db.get(Document, request.document_id) is None:
        raise ApiError(404, "document_not_found", "Документ не найден.")
    # Keep one stable candidate set over the full supported pagination range.
    pool = 1000
    lex = {} if request.mode == "dense" else lexical(db, request.question, conditions, pool)
    vec = {} if request.mode == "lexical" else dense(db, request.question, conditions, pool)
    fused = rrf(ranked(lex, pool), ranked(vec, pool)) if request.mode.startswith("hybrid") else {}
    scores = {"lexical": lex, "dense": vec}.get(request.mode, fused)
    order = ranked(scores, pool)
    reranked = {}
    # Re-rank the top 50 only. Preserve the fused order of the tail for pagination.
    head = order[:50] if request.mode == "hybrid_rerank" else []
    needed = set(head + order[request.offset:request.offset + request.limit])
    rows = {}
    if needed:
        stmt = (select(Chunk.id, Chunk.document_id, Document.title, Chunk.text, Chunk.page)
                .join(Document).where(Chunk.id.in_(needed), *conditions))
        rows = {r.id: r for r in db.execute(stmt)}
    if head:
        head = [key for key in head if key in rows]
        try:
            values = configured_reranker().scores(request.question, [rows[key].text for key in head])
        except Exception as exc:
            raise ApiError(503, "reranker_unavailable", "Модель реранжирования недоступна.") from exc
        reranked = dict(zip(head, values, strict=True))
        order = sorted(head, key=lambda k: (-reranked[k], -scores[k], k)) + order[50:]
    results = []
    for key in order[request.offset:request.offset + request.limit]:
        if key in rows:
            row = rows[key]
            results.append(Hit(chunk_id=key, document_id=row.document_id, document_title=row.title,
                               text=row.text, page=row.page, mode=request.mode,
                               score=reranked.get(key, scores[key]), lexical_score=lex.get(key),
                               dense_score=vec.get(key), rrf_score=fused.get(key), rerank_score=reranked.get(key)))
    latency = (perf_counter() - start) * 1000
    db.execute(insert(SearchQuery).values(question=request.question, document_id=request.document_id,
                                          language=request.language, mode=request.mode, latency_ms=latency))
    db.commit()
    return SearchResponse(results=results, latency_ms=latency)


@router.post("/search", response_model=SearchResponse)
def search(request: SearchRequest, db: Session = Depends(get_db)):
    return retrieve(db, request)
