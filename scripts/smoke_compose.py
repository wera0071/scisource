"""Probe the frontend proxy and a freshly started Compose collection over HTTP."""
import json
import os
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

base = os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8080").rstrip("/")


def request(path, data=None):
    raw = json.dumps(data).encode() if data is not None else None
    headers = {"Content-Type": "application/json"} if raw is not None else {}
    with urlopen(Request(base + path, data=raw, headers=headers), timeout=10) as response:
        return response.read()


def api(path, data=None):
    return json.loads(request("/api" + path, data))


def smoke():
    deadline = time.monotonic() + 120
    while True:
        try:
            if api("/ready")["status"] == "ready":
                break
        except (URLError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
        if time.monotonic() >= deadline:
            raise TimeoutError("API did not become ready through the frontend proxy")
        time.sleep(0.5)
    assert b'<div id="root">' in request("/")
    assert not api("/documents"), "Smoke test requires an empty library"
    uploaded = api("/demo", {})["documents"]
    assert len(uploaded) >= 3, uploaded
    deadline = time.monotonic() + 120
    while True:
        documents = api("/documents")
        assert not any(doc["status"] == "failed" for doc in documents), documents
        if len(documents) == len(uploaded) and all(doc["status"] == "ready" for doc in documents):
            break
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Demo indexing timed out: {documents}")
        time.sleep(0.5)
    corner = next(doc for doc in documents if doc["original_name"] == "corner.pdf")
    for mode in ("lexical", "dense", "hybrid", "hybrid_rerank"):
        hits = api("/search", {"question": "matplotlib", "mode": mode, "document_id": corner["id"]})["results"]
        assert any(hit["document_id"] == corner["id"] and hit["page"] == 1 for hit in hits), hits
    print(f"Frontend and backend ready, {len(documents)} demo PDFs indexed, four searches returned page 1.")


if __name__ == "__main__":
    smoke()
