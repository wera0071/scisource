"""Run from the repository root with PYTHONPATH=backend and a migrated demo DB."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path
from statistics import mean

from app.answers import ask_question
from app.benchmark import compare, corpus, load_items
from app.db import SessionLocal
from app.llm import get_llm
from app.providers import embedding_profile
from app.search import SearchRequest


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def score_answers(rows):
    answered = [r for r in rows if r["status"] == "answered"]
    citations = [c for row in answered for c in row["citations"]]
    negative = [row for row in rows if not row["expected"]]
    delays = [r["generation_ms"] for r in rows if r["generation_ms"] is not None]
    return {
        "requests": len(rows),
        "status_counts": dict(Counter(r["status"] for r in rows)),
        "negative_requests": len(negative),
        "negative_refused": sum(r["status"] == "insufficient" for r in negative),
        "negative_answered": sum(r["status"] == "answered" for r in negative),
        "citation_count": len(citations),
        "citations_in_retrieved_context": sum(c["matches_hit"] for c in citations),
        "citations_to_gold_pages": sum(
            any(c["file"] == p["file"] and c["page"] in [p["page"], *p.get("alternative_pages", [])]
                for p in row["expected"])
            for row in answered for c in row["citations"]),
        "verbatim_answers": sum(row["answer"] == "\n".join(
            c["quote"] + " " + c["label"] for c in row["citations"]) for row in answered),
        "mean_generation_ms": mean(delays) if delays else None,
        "requests_with_reported_cost": sum(row["cost"] is not None for row in rows),
    }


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
            model = get_llm().model
            save(args.out / "generation-config.json", {
                "model": Path(model).name if Path(model).is_absolute() else model,
                "style": os.getenv("LLM_ANSWER_STYLE", "extractive"),
                "temperature": float(os.getenv("LLM_TEMPERATURE", "0")),
                "max_tokens": int(os.getenv("LLM_MAX_TOKENS", "1200")),
                "timeout_seconds": float(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
                "retrieval_mode": "hybrid", "limit": 3,
                "dataset_sha256": version,
            })
            counts = Counter()
            results = []
            for item in items:
                file = item.expected[0].file if item.expected else ""
                counts[file] += 1
                if item.expected and counts[file] > 3 and len(item.expected) == 1 and item.type != "multi":
                    continue
                reply = ask_question(db, SearchRequest(question=item.question, mode="hybrid", limit=3), get_llm())
                data = reply.model_dump(exclude={"results", "model"})
                for citation in data["citations"]:
                    citation["file"] = names[citation["document_id"]]
                    citation["matches_hit"] = any(
                        hit.chunk_id == citation["chunk_id"] and hit.document_id == citation["document_id"]
                        and hit.page == citation["page"] and citation["quote"] in hit.text
                        for hit in reply.results)
                data["question"] = item.question
                data["expected"] = [p.model_dump() for p in item.expected]
                results.append(data)
                save(args.out / "answers.json", results)
                print(len(results), reply.status, flush=True)
            save(args.out / "answer-metrics.json", score_answers(results))


if __name__ == "__main__":
    main()
