import hashlib
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from itertools import batched
from pathlib import Path
from threading import Event, Thread
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.datastructures import Headers
from starlette.formparsers import MultiPartException
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db import Chunk, Document, SessionLocal, get_db, uid, utcnow
from app.errors import ApiError, error_response
from app.parsing import DocumentProblem, PyMuPDFParser, page_chunks

router = APIRouter(prefix="/documents", tags=["documents"])
Database = Annotated[Session, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]
logger = logging.getLogger(__name__)
wake_worker = Event()


class DocumentInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    original_name: str
    sha256: str
    size_bytes: int
    language: str | None
    page_count: int
    status: str
    error: str | None
    created_at: datetime
    processed_at: datetime | None


class ChunkInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    page: int
    position: int
    text: str


def pdf_path(identifier: str) -> Path:
    return Path(os.getenv("STORAGE_DIR", "data")) / f"{identifier}.pdf"


def upload_limit() -> int:
    return int(os.getenv("MAX_UPLOAD_MB", "50")) * 1024 * 1024


class UploadBodyLimit:
    """Bound multipart spooling, including requests sent without Content-Length."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") != "/api/documents":
            return await self.app(scope, receive, send)
        # Allow a small form envelope above the independently enforced file limit.
        bound = upload_limit() + 64 * 1024
        headers = Headers(scope=scope)
        length = headers.get("content-length", "")
        if length.isdigit() and int(length) > bound:
            response = error_response(413, "file_too_large", "Файл превышает допустимый размер.")
            return await response(scope, receive, send)
        count = 0

        async def limited_receive():
            nonlocal count
            message = await receive()
            count += len(message.get("body", b""))
            if count > bound:
                # The multipart parser closes its open temporary files on this exception.
                raise MultiPartException("upload_limit_exceeded")
            return message

        await self.app(scope, limited_receive, send)


def ingest(file: UploadFile, db: Session) -> Document:
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    if not name or len(name) > 255 or any(ord(char) < 32 for char in name):
        raise ApiError(400, "invalid_name", "Некорректное имя файла.")
    allowed = {item.strip().lower() for item in os.getenv("ALLOWED_MIME_TYPES", "application/pdf").split(",")}
    if not name.lower().endswith(".pdf") or (file.content_type or "").lower() not in allowed:
        raise ApiError(415, "invalid_type", "Выберите файл PDF.")
    signature = file.file.read(5)
    if signature != b"%PDF-":
        raise ApiError(415, "invalid_signature", "Сигнатура файла не соответствует PDF.")

    identifier = uid()
    path = pdf_path(identifier)
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    maximum = upload_limit()
    try:
        with path.open("xb") as target:
            block = signature
            while block:
                size += len(block)
                if size > maximum:
                    raise ApiError(413, "file_too_large", "Файл превышает допустимый размер.")
                digest.update(block)
                target.write(block)
                block = file.file.read(1024 * 256)
        document = Document(id=identifier, title=Path(name).stem, original_name=name,
                            sha256=digest.hexdigest(), size_bytes=size)
        db.add(document)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            duplicate = db.scalar(select(Document).where(Document.sha256 == digest.hexdigest()))
            if duplicate is None:
                raise
            path.unlink(missing_ok=True)
            return duplicate
    except Exception:
        path.unlink(missing_ok=True)
        raise
    wake_worker.set()
    return document


def process(identifier: str):
    from app.providers import embed, embedding_profile

    try:
        with SessionLocal() as db:
            acquired = db.execute(update(Document).where(Document.id == identifier,
                                  Document.status == "uploaded").values(status="processing"))
            db.commit()
            document = db.get(Document, identifier)
            if not acquired.rowcount or document is None:
                return
            fallback = document.title
        parsed = PyMuPDFParser().parse(pdf_path(identifier), fallback)
        chunks = page_chunks(parsed.pages, int(os.getenv("CHUNK_SIZE", "1100")),
                             int(os.getenv("CHUNK_OVERLAP", "160")))
        rows = []
        for batch in batched(chunks, 32):
            vectors = embed([text for _, text in batch])
            for (page, text), vector in zip(batch, vectors, strict=True):
                rows.append(dict(id=uid(), document_id=identifier, position=len(rows),
                                 page=page, text=text, embedding=vector))
        with SessionLocal.begin() as db:
            updated = db.execute(update(Document).where(Document.id == identifier,
                                 Document.status == "processing").values(
                                     status="ready", language=parsed.language, page_count=len(parsed.pages),
                                     title=parsed.title, processed_at=utcnow(),
                                     embedding_profile=embedding_profile()))
            if updated.rowcount:
                db.execute(Chunk.__table__.insert(), rows)
    except Exception as exc:
        if isinstance(exc, DocumentProblem):
            message = str(exc)
        else:
            logger.exception("Document indexing failed for %s", identifier)
            message = "Ошибка индексации PDF. Проверьте конфигурацию модели и журнал сервера."
        with SessionLocal.begin() as db:
            db.execute(update(Document).where(Document.id == identifier).values(
                status="failed", error=message, processed_at=utcnow()))


def worker_loop(stopping: Event):
    # One worker per deployment. On restart, requeue interrupted documents before polling.
    recover = True
    while not stopping.is_set():
        wake_worker.clear()
        try:
            with SessionLocal.begin() as db:
                if recover:
                    db.execute(update(Document).where(Document.status == "processing").values(status="uploaded"))
                identifier = db.scalar(select(Document.id).where(Document.status == "uploaded")
                                       .order_by(Document.created_at, Document.id).limit(1))
            recover = False
            if identifier:
                process(identifier)
                continue
        except SQLAlchemyError:
            logger.exception("Document worker could not access the database")
            recover = True
        wake_worker.wait(timeout=1)


@contextmanager
def worker() -> Iterator[None]:
    stopping = Event()
    thread = Thread(target=worker_loop, args=(stopping,), name="document-worker", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopping.set()
        wake_worker.set()
        thread.join()


def require_document(identifier: str, db: Session) -> Document:
    document = db.get(Document, identifier)
    if document is None:
        raise ApiError(404, "document_not_found", "Документ не найден.")
    return document


@router.post("", response_model=DocumentInfo, status_code=202)
def upload(file: Annotated[UploadFile, File()], db: Database):
    return ingest(file, db)


@router.get("", response_model=list[DocumentInfo])
def list_documents(db: Database, limit: Limit = 50, offset: Offset = 0):
    return db.scalars(select(Document).order_by(Document.created_at.desc(), Document.id)
                      .limit(limit).offset(offset)).all()


@router.get("/{document_id}", response_model=DocumentInfo)
def detail(document_id: str, db: Database):
    return require_document(document_id, db)


@router.get("/{document_id}/chunks", response_model=list[ChunkInfo])
def chunks(document_id: str, db: Database, limit: Limit = 50, offset: Offset = 0):
    require_document(document_id, db)
    return db.scalars(select(Chunk).where(Chunk.document_id == document_id)
                      .order_by(Chunk.position).limit(limit).offset(offset)).all()


@router.get("/{document_id}/file", response_class=FileResponse)
def file_content(document_id: str, db: Database):
    document = require_document(document_id, db)
    path = pdf_path(document.id)
    if not path.is_file():
        raise ApiError(404, "file_not_found", "Файл PDF недоступен.")
    return FileResponse(path, media_type="application/pdf", filename=document.original_name,
                        content_disposition_type="inline")


@router.delete("/{document_id}", status_code=204)
def remove(document_id: str, db: Database):
    document = require_document(document_id, db)
    db.execute(delete(Document).where(Document.id == document.id))
    db.commit()
    pdf_path(document.id).unlink(missing_ok=True)
