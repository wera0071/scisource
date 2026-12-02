import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app import db, documents
from app.main import app
from app.parsing import clean_pages, page_chunks


def pdf_bytes(*pages):
    with pymupdf.open() as pdf:
        for text in pages:
            page = pdf.new_page()
            if text:
                page.insert_htmlbox(page.rect, text)
        return pdf.tobytes()


@pytest.fixture
def library(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/library.db")
    event.listen(engine, "connect", db.sqlite_setup if hasattr(db, "sqlite_setup")
                 else lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    monkeypatch.setattr(db, "engine", engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionLocal", sessions)
    monkeypatch.setattr(documents, "SessionLocal", sessions)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "pdfs"))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "0001_documents")
    with TestClient(app) as client:
        yield client, sessions
    engine.dispose()


def upload(client, data, name="test.pdf", mime="application/pdf"):
    return client.post("/api/documents", files={"file": (name, data, mime)})


def await_document(client, identifier, expected="ready"):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        info = client.get("/api/documents/" + identifier).json()
        if info["status"] in {"ready", "failed"}:
            assert info["status"] == expected, info
            return info
        time.sleep(0.03)
    pytest.fail("Document processing timed out")


def test_margin_cleaning_and_overlap():
    pages = clean_pages(["Title\nFirst result.\nFooter", "Title\nSecond result.\nFooter", "Title\nThird result.\nFooter"])
    assert pages == ["First result.", "Second result.", "Third result."]
    assert list(page_chunks(["abcdef", "xyz"], 4, 2)) == [(1, "abcd"), (1, "cdef"), (2, "xyz")]
    with pytest.raises(ValueError):
        list(page_chunks(pages, 5, 5))


@pytest.mark.parametrize(("text", "language"), [("The observation of stellar spectra", "en"),
                                              ("Наблюдения спектра звезды", "ru")])
def test_document_lifecycle(library, text, language):
    client, sessions = library
    data = pdf_bytes(text, text + " 42")
    response = upload(client, data, "../escaped.pdf")
    assert response.status_code == 202
    identifier = response.json()["id"]
    info = await_document(client, identifier)
    assert info["language"] == language
    assert (info["original_name"], info["page_count"]) == ("escaped.pdf", 2)
    assert info["sha256"] == hashlib.sha256(data).hexdigest()
    assert info["size_bytes"] == len(data)
    path = "/api/documents/" + identifier
    chunk, = client.get(path + "/chunks?offset=1&limit=1").json()
    assert (chunk["page"], chunk["text"]) == (2, text + " 42")
    assert client.get(path + "/file").content == data
    assert client.get("/api/documents").json()[0]["id"] == identifier
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    assert not documents.pdf_path(identifier).exists()
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(db.Chunk)) == 0


def test_simultaneous_duplicate(library):
    client, sessions = library
    data = pdf_bytes("The brightness of a star")
    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(lambda _: upload(client, data), range(4)))
    ids = {r.json()["id"] for r in responses}
    assert len(ids) == 1
    identifier = ids.pop()
    await_document(client, identifier)
    assert len(list(documents.pdf_path(identifier).parent.glob("*.pdf"))) == 1


@pytest.mark.parametrize(("damaged", "message"), [(True, "целостность"), (False, "OCR")])
def test_failed_processing(library, damaged, message):
    client, _ = library
    response = upload(client, b"%PDF-1.6 broken" if damaged else pdf_bytes(""))
    assert message in await_document(client, response.json()["id"], "failed")["error"]


def test_upload_validation(library, monkeypatch):
    client, _ = library
    assert upload(client, b"wrong").json()["error"]["code"] == "invalid_signature"
    assert upload(client, b"%PDF-", mime="image/png").status_code == 415
    assert upload(client, b"%PDF-", name="book.png").status_code == 415
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    assert upload(client, b"%PDF-test").status_code == 413
    assert client.get("/api/documents").json() == []
    assert client.get("/api/documents/missing/chunks").json()["error"]["code"] == "document_not_found"
