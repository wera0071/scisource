"""Isolated search corpus, optionally migrated against a real PostgreSQL server."""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app import db
from app.db import Chunk, Document
from app.providers import embed, embedding_profile


@pytest.fixture(scope="session")
def pg_database():
    url = os.getenv("TEST_SEARCH_POSTGRES_URL")
    if not url:
        yield None
        return
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    name = "scisource_test_" + uuid4().hex
    with admin.connect() as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name}")
    try:
        temporary_url = admin.url.set(database=name)
        engine = create_engine(temporary_url)
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE EXTENSION vector")
        engine.dispose()
        yield temporary_url
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE {name}")
        admin.dispose()


@pytest.fixture
def corpus(tmp_path, monkeypatch, pg_database):
    from app.main import app

    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("RERANKER", "coverage")
    pg = pg_database
    if pg:
        admin = create_engine(pg)
        schema = "test_" + uuid4().hex
        with admin.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        engine = create_engine(pg, connect_args={"options": f"-csearch_path={schema},public"})
    else:
        engine = create_engine(f"sqlite:///{tmp_path}/corpus.db")
        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    def get_test_db():
        with Session(engine) as session:
            yield session

    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    monkeypatch.setattr(db, "engine", engine)
    ids = []
    app.dependency_overrides[db.get_db] = get_test_db
    try:
        command.upgrade(config, "head")
        with Session(engine) as session:
            for language, text, status in (
                ("en", "Quasars emit radiation from accreting black holes.", "ready"),
                ("ru", "Астрономы наблюдали пульсары в радиодиапазоне.", "ready"),
                ("en", "Unprocessed quasars should stay hidden.", "processing"),
            ):
                doc = Document(title=language, original_name=language + ".pdf", language=language,
                               size_bytes=123, sha256=uuid4().hex, status=status,
                               embedding_profile=embedding_profile(), page_count=2)
                session.add(doc)
                session.flush()
                session.add(Chunk(document_id=doc.id, text=text, page=2, position=0,
                                  embedding=embed([text])[0]))
                ids.append(doc.id)
            session.commit()
        yield TestClient(app), engine, ids
    finally:
        app.dependency_overrides.pop(db.get_db, None)
        engine.dispose()
        if pg:
            with admin.begin() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
            admin.dispose()
