import os
from pathlib import Path

from fastapi import APIRouter, UploadFile
from pydantic import BaseModel
from starlette.datastructures import Headers

from app.documents import Database, DocumentInfo, ingest
from app.errors import ApiError

router = APIRouter(tags=["demo"])


def demo_dir() -> Path:
    return Path(os.getenv("DEMO_DIR", Path(__file__).resolve().parents[2] / "demo_data/documents"))


class DemoCollection(BaseModel):
    documents: list[DocumentInfo]


@router.post("/demo", response_model=DemoCollection, status_code=202)
def load_demo(db: Database):
    files = sorted(demo_dir().glob("*.pdf"))
    if not files:
        raise ApiError(503, "demo_unavailable", "Файлы демонстрационной коллекции недоступны.")
    documents = []
    for path in files:
        with path.open("rb") as stream:
            upload = UploadFile(stream, filename=path.name, headers=Headers({"content-type": "application/pdf"}))
            documents.append(ingest(upload, db))
    return {"documents": documents}
