import pytest
from sqlalchemy.orm import Session

from app.db import Document
from app.ranking import bm25, rrf
from app.search import SearchRequest, retrieve


def test_reciprocal_rank_fusion():
    scores = rrf(["lex", "both", "lex"], ["both", "dense"])
    assert scores == pytest.approx({"lex": 1 / 61, "both": 1 / 62 + 1 / 61, "dense": 1 / 62})
    assert bm25("the is", [("id", "the is")]) == {}


@pytest.mark.parametrize("mode", ["lexical", "dense", "hybrid", "hybrid_rerank"])
def test_rank_filter_and_pagination(corpus, mode):
    client, _, ids = corpus
    for question, lang, expected in (("quasars", "en", ids[0]), ("пульсары", "ru", ids[1])):
        params = dict(question=question, mode=mode, document_id=expected, language=lang)
        data = client.post("/api/search", json=params).json()
        assert data["latency_ms"] > 0
        assert [(hit["document_id"], hit["page"]) for hit in data["results"]] == [(expected, 2)]
        assert all(hit["mode"] == mode for hit in data["results"])
        assert client.post("/api/search", json={**params, "offset": 1}).json()["results"] == []
    data = client.post("/api/search", json={"question": "quasars", "mode": mode}).json()
    assert data["results"][0]["document_id"] == ids[0]
    assert ids[2] not in {hit["document_id"] for hit in data["results"]}


def test_validation_and_readiness(corpus):
    client, engine, ids = corpus
    for query in ("   ", "", "x" * 2001):
        err = client.post("/api/search", json={"question": query})
        assert err.status_code == 422 and err.json()["error"]["code"] == "invalid_request"
    assert client.post("/api/search", json={"question": "q", "document_id": "missing"}).status_code == 404
    with Session(engine) as session:
        session.get(Document, ids[0]).embedding_profile = "different"
        session.commit()
        assert retrieve(session, SearchRequest(question="quasars", mode="lexical")).results
    assert client.post("/api/search", json={"question": "quasars"}).status_code == 409
