"""Full API lifecycle against an empty migrated database and a test-only LLM."""
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app import db, documents
from app.llm import Reply, get_llm
from app.main import app


@contextmanager
def empty_database(tmp_path):
    admin_url = os.getenv("E2E_POSTGRES_ADMIN_URL")
    if not admin_url:
        engine = create_engine(f"sqlite:///{tmp_path}/e2e.db")
        event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        try:
            yield engine
        finally:
            engine.dispose()
        return

    # PostgreSQL integration runs against a new, test-owned database.
    name = "scisource_e2e_" + uuid4().hex
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    engine = create_engine(make_url(admin_url).set(database=name))
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql(f"CREATE DATABASE {name}")
        try:
            yield engine
        finally:
            engine.dispose()
            with admin.connect() as conn:
                conn.exec_driver_sql(f"DROP DATABASE {name}")
    finally:
        admin.dispose()


class FakeReader:
    model = "test-only"

    def complete(self, question, hits):
        quote = "matplotlib"
        if question == "Which library does corner use to visualize multidimensional samples?":
            for source, hit in enumerate(hits, 1):
                if quote in hit.text:
                    return Reply(json.dumps({"status": "answered", "claims": [{
                        "text": "Corner uses matplotlib.", "evidence": [{"source": source, "quote": quote}]
                    }]}))
        return Reply(json.dumps({"status": "insufficient", "claims": []}))


def test_demo_pdf_full_lifecycle(tmp_path, monkeypatch):
    backend = Path(__file__).resolve().parents[1]
    pdf_path = backend.parent / "demo_data/documents/corner.pdf"
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("RERANKER", "coverage")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "pdfs"))
    with empty_database(tmp_path) as engine:
        sessions = sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(db, "engine", engine)
        monkeypatch.setattr(db, "SessionLocal", sessions)
        monkeypatch.setattr(documents, "SessionLocal", sessions)
        command.upgrade(Config(str(backend / "alembic.ini")), "head")
        app.dependency_overrides[get_llm] = FakeReader
        try:
            with TestClient(app) as client:
                assert client.get("/api/ready").status_code == 200
                assert client.get("/api/documents").json() == []
                with pdf_path.open("rb") as stream:
                    response = client.post("/api/documents", files={"file": (pdf_path.name, stream, "application/pdf")})
                assert response.status_code == 202
                identifier = response.json()["id"]
                document = f"/api/documents/{identifier}"
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    info = client.get(document).json()
                    if info["status"] in {"ready", "failed"}:
                        break
                    time.sleep(0.03)
                assert info["status"] == "ready", info

                query = {"question": "Which library does corner use to visualize multidimensional samples?",
                         "mode": "hybrid_rerank"}
                answer = client.post("/api/ask", json=query).json()
                assert answer["status"] == "answered" and answer["grounded"]
                citation, = answer["citations"]
                assert citation["label"] in answer["answer"]
                assert citation["document_id"] == identifier
                assert any(hit["chunk_id"] == citation["chunk_id"] and citation["quote"] in hit["text"]
                           for hit in answer["results"])
                page = citation["page"]
                response = client.get(f"{document}/file#page={page}")
                assert response.status_code == 200 and page == 1
                with pymupdf.open(stream=response.content, filetype="pdf") as source:
                    assert citation["quote"] in source[page - 1].get_text()

                unknown = client.post("/api/ask", json={**query, "question": "How deep is Lake Baikal?"}).json()
                assert unknown["status"] == "insufficient"
                assert not unknown["grounded"] and not unknown["citations"]
                assert unknown["results"]
                assert client.delete(document).status_code == 204
                assert client.get(document + "/file").status_code == 404
                assert client.post("/api/search", json=query).json()["results"] == []
        finally:
            del app.dependency_overrides[get_llm]
