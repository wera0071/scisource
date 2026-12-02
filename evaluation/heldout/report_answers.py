"""Combine frozen expectations, raw replies and the agent's semantic judgments."""
import json
from collections import Counter
from statistics import mean

from report_search import BASE, p95, rows

LABELS = ["full", "partial", "wrong", "correct_refusal", "wrong_refusal", "citation_error", "technical_error"]


def failed_category(row):
    if row["reason"] != "invalid_evidence":
        return "technical_error"
    # Malformed output / wrong schema is a protocol failure. A structurally
    # valid choice outside the supplied passages is a failed evidence check.
    from types import SimpleNamespace
    from app.llm import Selection, Review, excerpt_catalog

    raw = row["raw_replies"]
    try:
        selection = Selection.model_validate_json(raw[0])
        catalog = excerpt_catalog([SimpleNamespace(text=h["text"]) for h in row["hits"]])
        if any(index > len(catalog) for index in selection.ids):
            return "citation_error"
        if len(raw) > 1:
            Review.model_validate_json(raw[1])
            return "citation_error"
    except (ValueError, IndexError):
        pass
    return "technical_error"


def main():
    items = json.loads((BASE / "items.json").read_text())
    review = json.loads((BASE / "semantic-review.json").read_text())
    for model in ["1.5B", "7B"]:
        raw = rows("qwen-" + model)
        graded = []
        assert set(review[model]) == {str(r["id"]) for r in raw if r["status"] == "answered"}
        assert [r["id"] for r in raw] == [i["id"] for i in items]
        for item, r in zip(items, raw):
            if r["status"] == "answered":
                label = review[model][str(r["id"])]
                assert label in LABELS[:3]
            elif r["status"] == "insufficient":
                label = "wrong_refusal" if item["expected"] else "correct_refusal"
            else:
                label = failed_category(r)
            graded.append(dict(id=r["id"], document=item["document"], label=label))
        (BASE / "results" / f"grades-{model}.json").write_text(json.dumps(graded, indent=2) + "\n")
        print(f"\n### Qwen2.5 {model}\n")
        print("|Группа|Полные|Частичные|Ошибочные|Верные отказы|Ложные отказы|Ошибки доказательства|Технические|Средняя / p95, с|")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for group in ["Все", *dict.fromkeys(r["document"] for r in graded)]:
            indices = [i for i, g in enumerate(graded) if group in ("Все", g["document"])]
            counts = Counter(graded[i]["label"] for i in indices)
            times = [raw[i]["latency_ms"]/1000 for i in indices]
            print("|" + "|".join([group, *(str(counts[k]) for k in LABELS),
                                  f"{mean(times):.2f} / {p95(times):.2f}"]) + "|")
        warm = [r["latency_ms"]/1000 for r in raw[1:]]
        citations = [c for r in raw for c in r["citations"]]
        gold = sum(c["document"] == i["document"] and c["page"] in {p["page"] for p in i["evidence"]}
                   for i, r in zip(items,raw) for c in r["citations"])
        print(f'\nФайлы модели {raw[0]["model_bytes"]:,} байт. Пик RSS сервера при опросе с интервалом 100 мс '
              f'{max(r["peak_server_rss_bytes"] for r in raw)/2**20:.1f} MiB. '
              f'До готовности HTTP {raw[0]["startup_s"]:.2f} с, первый запрос {raw[0]["latency_ms"]/1000:.2f} с, '
              f'остальные 59 в среднем {mean(warm):.2f} с (p95 {p95(warm):.2f} с). '
              f'Цитат с корректным ID, страницей и точным текстом в выданном контексте '
              f'{sum(c["matches"] for c in citations)} из {len(citations)}, на эталонной странице {gold}.')


if __name__ == "__main__":
    main()
