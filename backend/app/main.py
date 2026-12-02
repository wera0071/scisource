from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.answers import router as answer_router
from app.db import Document, get_db
from app.demo import router as demo_router
from app.documents import UploadBodyLimit, router as document_router, worker
from app.evaluation import router as evaluation_router
from app.errors import install_handlers
from app.search import router as search_router


class Health(BaseModel):
    status: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    with worker():
        yield


app = FastAPI(title="SciSource", version="1.0", lifespan=lifespan)
app.include_router(evaluation_router, prefix="/api")
app.include_router(demo_router, prefix="/api")
app.include_router(document_router, prefix="/api")
app.include_router(search_router, prefix="/api")
app.include_router(answer_router, prefix="/api")
app.add_middleware(UploadBodyLimit)
install_handlers(app)


@app.get("/api/health")
def health() -> Health:
    return Health(status="ok")


@app.get("/api/ready")
def ready(db: Annotated[Session, Depends(get_db)]) -> Health:
    db.execute(select(Document.id).limit(1))
    return Health(status="ready")
