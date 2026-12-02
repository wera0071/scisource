import os
from datetime import datetime
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import JSON, DateTime, String, select, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.benchmark import compare, corpus, datasets, load_items
from app.db import Base, SessionLocal, get_db, uid, utcnow
from app.errors import ApiError
from app.providers import embedding_profile

router = APIRouter(prefix="/evaluation", tags=["evaluation"])
Database = Annotated[Session, Depends(get_db)]
start_lock = Lock()
worker_initialized = False


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    status: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    config: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None]


class DatasetInfo(BaseModel):
    id: str
    version: str
    questions: int


class RunInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    status: str
    created_at: datetime
    config: dict
    result: dict | None
    error: str | None


class RunRequest(BaseModel):
    dataset: str = "joss"


def recover_interrupted(db):
    global worker_initialized
    if not worker_initialized:
        db.execute(update(EvaluationRun).where(EvaluationRun.status == "running")
                   .values(status="failed", error="Оценка прервана перезапуском сервера."))
        db.commit()
        worker_initialized = True


def execute(identifier, items, names):
    with SessionLocal() as db:
        run = db.get(EvaluationRun, identifier)
        try:
            result = compare(db, items, names)
            if corpus(db, items) != names:
                raise ValueError("Collection changed during evaluation")
            run.result = result
            run.status = "completed"
        except Exception:
            db.rollback()
            run.status = "failed"
            run.error = "Оценка прервана. Проверьте конфигурацию и доступность коллекции."
        db.commit()


@router.get("/datasets", response_model=list[DatasetInfo])
def list_datasets():
    result = []
    for name in sorted(datasets()):
        items, version = load_items(name)
        result.append(DatasetInfo(id=name, version=version, questions=len(items)))
    return result


@router.post("/runs", response_model=RunInfo, status_code=202)
def start(body: RunRequest, background: BackgroundTasks, db: Database):
    items, version = load_items(body.dataset)
    names = corpus(db, items)
    with start_lock:
        recover_interrupted(db)
        if db.scalar(select(EvaluationRun.id).where(EvaluationRun.status == "running").limit(1)):
            raise ApiError(409, "evaluation_busy", "Уже выполняется оценка.")
        run = EvaluationRun(status="running", config={
            "dataset": body.dataset, "version": version, "database": db.get_bind().dialect.name,
            "embedding": embedding_profile(), "reranker": os.getenv("RERANKER", "coverage"),
            "documents": names, "questions": len(items)})
        db.add(run)
        db.commit()
        background.add_task(execute, run.id, items, names)
        return RunInfo.model_validate(run)


@router.get("/runs/{run_id}", response_model=RunInfo)
def run_info(run_id: str, db: Database):
    with start_lock:
        recover_interrupted(db)
    run = db.get(EvaluationRun, run_id)
    if not run:
        raise ApiError(404, "unknown_run", "Запуск не найден.")
    return run
