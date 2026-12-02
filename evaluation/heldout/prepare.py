"""Index the frozen PDFs into a dedicated, already migrated, empty research DB."""
import json
import os

from sqlalchemy import select

from app.db import Chunk, Document, SessionLocal
from app.demo import load_demo
from app.documents import process
from report_search import BASE

os.environ["DEMO_DIR"] = str(BASE / "papers")
with SessionLocal() as db:
    if db.scalar(select(Document.id).limit(1)) is not None:
        raise SystemExit("Use an empty dedicated database")
    for doc in load_demo(db)["documents"]:
        process(doc.id)
    db.expire_all()
    manifest = json.loads((BASE / "manifest.json").read_text())
    for doc in db.scalars(select(Document)):
        expected = manifest[doc.original_name.removesuffix(".pdf")]
        assert doc.status == "ready" and doc.sha256 == expected["sha256"]
        assert doc.page_count == expected["pages"]
        assert db.scalar(select(Chunk.id).where(Chunk.document_id == doc.id).limit(1))
        print(doc.original_name, doc.page_count)
