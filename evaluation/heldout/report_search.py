"""Summarize a completed retrieval run without querying either model or DB."""
import json
import math
from pathlib import Path
from statistics import mean

BASE = Path(__file__).resolve().parent
MODES = ("lexical", "dense", "hybrid", "hybrid_rerank", "cross_encoder")


def rows(name):
    return [json.loads(line) for line in (BASE / "results" / (name + ".jsonl")).read_text().splitlines()]


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def main():
    items = json.loads((BASE / "items.json").read_text())
    for group in ["Все", *dict.fromkeys(i["document"] for i in items)]:
        print(f"\n### {group}\n")
        print("|Режим|R@5|R@10|nDCG@10|Среднее / p95, мс|Первый / его повтор, мс|CPU, с|Пик RSS, MiB|")
        print("|---|---:|---:|---:|---:|---:|---:|---:|")
        for mode in MODES:
            cold, *warm = rows(mode)
            assert cold["cold"] and [r["id"] for r in warm] == [i["id"] for i in items]
            subset = [r for i, r in zip(items, warm) if group in ("Все", i["document"])]
            quality = [r["scores"] for r in subset if r["scores"]]
            scores = [mean(q[k] for q in quality) for k in ("recall@5", "recall@10", "ndcg@10")]
            first = f'{cold["ms"]:.1f} / {warm[0]["ms"]:.1f}' if group == "Все" else "—"
            ms = [r["ms"] for r in subset]
            cpu = sum(r["cpu_s"] for r in subset)
            rss = max(r["peak_mib"] for r in warm)
            print(f"|{mode}|{scores[0]:.3f}|{scores[1]:.3f}|{scores[2]:.3f}|"
                  f"{mean(ms):.1f} / {p95(ms):.1f}|{first}|{cpu:.2f}|{rss:.1f}|")


if __name__ == "__main__":
    main()
