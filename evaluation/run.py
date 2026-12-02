"""Run from the repository root with PYTHONPATH=backend and a migrated demo DB."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

from app.answers import ask_question
from app.benchmark import compare, corpus, load_items
from app.db import SessionLocal
from app.llm import get_llm
from app.providers import embedding_profile
from app.search import SearchRequest


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--answers", action="store_true", help="Also call the configured live LLM.")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    items, version = load_items("joss")
    with SessionLocal() as db:
        names = corpus(db, items)
        report = compare(db, items, names)
        report["config"] = dict(dataset_sha256=version, database=db.get_bind().dialect.name,
                                embedding=embedding_profile(), reranker=os.getenv("RERANKER", "coverage"),
                                chunk_size=int(os.getenv("CHUNK_SIZE", "1100")),
                                overlap=int(os.getenv("CHUNK_OVERLAP", "160")), questions=len(items))
        save(args.out / "retrieval.json", report)
        if args.answers:
            # First three items per paper, every multi-page and every negative item.
            counts = Counter()
            results = []
            for item in items:
                file = item.expected[0].file if item.expected else ""
                counts[file] += 1
                if item.expected and counts[file] > 3 and len(item.expected) == 1:
                    continue
                reply = ask_question(db, SearchRequest(question=item.question, mode="hybrid", limit=3), get_llm())
                data = reply.model_dump(exclude={"results", "model"})
                for citation in data["citations"]:
                    citation["file"] = names[citation["document_id"]]
                data["question"] = item.question
                data["expected"] = [p.model_dump() for p in item.expected]
                results.append(data)
                save(args.out / "answers.json", results)
                print(len(results), reply.status, flush=True)


if __name__ == "__main__":
    main()
