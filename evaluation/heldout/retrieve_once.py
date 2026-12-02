"""One configuration per new interpreter. Existing files are never overwritten."""
import argparse
import json
import os
import resource
import sys
import time
from pathlib import Path

from sqlalchemy import select

from app.benchmark import metrics
from app.db import Document, SessionLocal
from app.search import SearchRequest, retrieve

BASE = Path(__file__).resolve().parent
items = json.loads((BASE / "items.json").read_text())


def peak_mib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["lexical", "dense", "hybrid", "hybrid_rerank", "cross_encoder"])
    mode = parser.parse_args().mode
    os.environ["RERANKER"] = "cross_encoder" if mode == "cross_encoder" else "coverage"
    actual = "hybrid_rerank" if mode == "cross_encoder" else mode
    with SessionLocal() as db, (BASE / "results" / (mode + ".jsonl")).open("x") as out:
        names = {d.id: Path(d.original_name).stem for d in db.scalars(select(Document))}
        assert set(names.values()) == {i["document"] for i in items}
        for index, item in enumerate([items[0], *items]):
            start, cpu = time.perf_counter(), time.process_time()
            hits = retrieve(db, SearchRequest(question=item["question"], mode=actual, limit=10)).results
            ms = (time.perf_counter() - start) * 1000
            ranked = [(names[h.document_id], h.page) for h in hits]
            gold = {(item["document"], p["page"]) for p in item["evidence"]}
            row = dict(id=item["id"], cold=index == 0, ranked=ranked,
                       scores=metrics(gold, ranked) if gold else None, ms=ms,
                       cpu_s=time.process_time() - cpu, peak_mib=peak_mib())
            print(json.dumps(row), file=out, flush=True)


if __name__ == "__main__":
    main()
