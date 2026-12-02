"""Fetch the publisher originals when requested, then check frozen pages and evidence."""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

import pymupdf

BASE = Path(__file__).resolve().parent
papers = json.loads((BASE / "manifest.json").read_text())
items = json.loads((BASE / "items.json").read_text())
assert len(papers) <= 8 and sum(p["bytes"] for p in papers.values()) <= 150_000_000
texts = {}
for doc, meta in papers.items():
    path = BASE / "papers" / (doc + ".pdf")
    if "--fetch" in sys.argv and not path.exists():
        path.parent.mkdir(exist_ok=True)
        with urllib.request.urlopen(meta["url"], timeout=60) as response:
            content = response.read(meta["bytes"] + 1)
        assert hashlib.sha256(content).hexdigest() == meta["sha256"]
        path.write_bytes(content)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]
    with pymupdf.open(path) as pdf:
        texts[doc] = [" ".join(page.get_text().split()) for page in pdf]
        assert len(pdf) == meta["pages"]
assert 60 <= len(items) <= 80 and len({i["question"] for i in items}) == len(items)
assert sum(not i["evidence"] for i in items) >= 15
for item in items:
    for source in item["evidence"]:
        assert source["quote"] in texts[item["document"]][source["page"] - 1], item["id"]
    for marker in item["absence_probe"] or []:
        assert all(marker.casefold() not in page.casefold() for pages in texts.values() for page in pages)
print(len(items), "questions verified against", sum(map(len, texts.values())), "pages")
