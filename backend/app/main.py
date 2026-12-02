from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Document, get_db
from app.errors import install_handlers


class Health(BaseModel):
    status: str


app = FastAPI(title="SciSource", version="1.0")
install_handlers(app)


@app.get("/api/health")
def health() -> Health:
    return Health(status="ok")


@app.get("/api/ready")
def ready(db: Annotated[Session, Depends(get_db)]) -> Health:
    db.execute(select(Document.id).limit(1))
    return Health(status="ready")
