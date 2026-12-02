import re
from time import perf_counter
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .answer_history import Answer, AnswerCitation
from .db import Chunk, get_db
from .errors import ApiError
from .llm import Completion, LLMProvider, ProviderError, get_llm
from .search import Hit, Mode, SearchRequest, SearchResponse, retrieve

router = APIRouter()
INSUFFICIENT = "В найденных фрагментах недостаточно сведений для ответа."
UNVERIFIED = "Не удалось подтвердить ответ цитатами из найденных фрагментов."
UNAVAILABLE = "Сервис генерации недоступен. Найденные фрагменты доступны ниже."


class Citation(BaseModel):
    label: str
    document_id: str
    document_title: str
    page: int
    chunk_id: str
    quote: str


class AskResponse(SearchResponse):
    answer: str
    grounded: bool
    status: Literal["answered", "insufficient", "unavailable"]
    reason: Literal["empty_context", "model_refusal", "invalid_evidence", "provider_error"] | None
    citations: list[Citation]
    retrieval_mode: Mode
    model: str
    generation_ms: float | None
    cost: float | None


def validate_answer(content: str, hits: list[Hit]) -> tuple[str, list[Citation]]:
    completion = Completion.model_validate_json(content)
    if completion.status == "insufficient" and not completion.claims:
        return INSUFFICIENT, []
    if completion.status != "answered" or not completion.claims:
        raise ValueError("Inconsistent status")
    citations = {}
    lines = []
    for claim in completion.claims:
        if re.search(r"\[\d+\]", claim.text):
            raise ValueError("Unverified citation marker")
        labels = []
        for evidence in claim.evidence:
            if evidence.source > len(hits):
                raise ValueError("Unknown source")
            hit = hits[evidence.source - 1]
            if evidence.quote not in hit.text or not any(c.isalnum() for c in evidence.quote):
                raise ValueError("Quote does not occur in source")
            key = (hit.chunk_id, evidence.quote)
            if key not in citations:
                citations[key] = Citation(label=f"[{len(citations) + 1}]", document_id=hit.document_id,
                                          document_title=hit.document_title, page=hit.page,
                                          chunk_id=hit.chunk_id, quote=evidence.quote)
            labels.append(citations[key].label)
        lines.append(claim.text + " " + " ".join(dict.fromkeys(labels)))
    return "\n".join(lines), list(citations.values())


def ask_question(db: Session, request: SearchRequest, provider: LLMProvider) -> AskResponse:
    start = perf_counter()
    search = retrieve(db, request)
    status, answer, citations = "insufficient", INSUFFICIENT, []
    reason = "empty_context"
    generation_ms = cost = None
    context = search.results[:8]
    if context:
        call = perf_counter()
        try:
            reply = provider.complete(request.question, context)
            cost = reply.cost
            answer, citations = validate_answer(reply.content, context)
            if citations:
                status, reason = "answered", None
            else:
                reason = "model_refusal"
        except ProviderError:
            status, answer, reason = "unavailable", UNAVAILABLE, "provider_error"
        except (ValueError, ValidationError):
            status, answer, reason = "unavailable", UNVERIFIED, "invalid_evidence"
        generation_ms = (perf_counter() - call) * 1000
    if citations:
        ids = {c.chunk_id for c in citations}
        current = set(db.scalars(select(Chunk.id).where(Chunk.id.in_(ids))))
        if current != ids:
            raise ApiError(409, "source_changed", "Коллекция изменилась. Повторите вопрос.")
    latency = (perf_counter() - start) * 1000
    row = Answer(question=request.question, document_filter=request.document_id, answer=answer,
                 status=status, reason=reason, model=provider.model, latency_ms=latency, cost=cost)
    db.add(row)
    try:
        db.flush()
        db.add_all(AnswerCitation(answer_id=row.id, **c.model_dump(exclude={"document_title"}))
                   for c in citations)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "source_changed", "Коллекция изменилась. Повторите вопрос.") from exc
    return AskResponse(answer=answer, status=status, reason=reason, grounded=bool(citations), citations=citations,
                       results=search.results, retrieval_mode=request.mode, model=provider.model,
                       generation_ms=generation_ms, cost=cost, latency_ms=latency)


@router.post("/ask", response_model=AskResponse)
def ask(request: SearchRequest, db: Session = Depends(get_db), provider: LLMProvider = Depends(get_llm)):
    return ask_question(db, request, provider)
