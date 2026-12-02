from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import db
from app.main import app


def test_migration_health_ready(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(db, "engine", engine)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(config, "0001_documents")

    def session():
        with Session(engine) as connection:
            yield connection

    app.dependency_overrides[db.get_db] = session
    try:
        client = TestClient(app)
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/ready").json() == {"status": "ready"}
        assert {"documents", "chunks"} <= set(inspect(engine).get_table_names())
    finally:
        app.dependency_overrides.pop(db.get_db)
        engine.dispose()


def test_ready_db_outage():
    def unavailable():
        raise OperationalError("private query", {}, Exception("private host"))

    app.dependency_overrides[db.get_db] = unavailable
    try:
        response = TestClient(app).get("/api/ready")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
        assert "private" not in response.text
    finally:
        app.dependency_overrides.pop(db.get_db)
