"""Verify the frozen release without running inference."""
import json
import re
from pathlib import Path

from report_search import BASE, MODES, rows

items = json.loads((BASE / "items.json").read_text())
ids = [item["id"] for item in items]
for mode in MODES:
    cold, *warm = rows(mode)
    assert cold["cold"] and cold["id"] == ids[0]
    assert [r["id"] for r in warm] == ids
runs = [rows("qwen-" + size) for size in ("1.5B", "7B")]
for left, right in zip(*runs, strict=True):
    assert left["hits"] == right["hits"]
for size, run in zip(("1.5B", "7B"), runs, strict=True):
    grades = json.loads((BASE / "results" / f"grades-{size}.json").read_text())
    assert [r["id"] for r in run] == [g["id"] for g in grades] == ids
    assert all(r["model"] == size and r["latency_ms"] > 0 for r in run)
    assert all(r["status"] == "answered" or not r["citations"] for r in run)
for document in BASE.glob("*.md"):
    for link in re.findall(r"\]\(([^ )]+)\)", document.read_text()):
        if "://" not in link:
            assert (document.parent / Path(link)).exists(), (document, link)
print("Verified 5 retrieval runs, 120 model outcomes, paired contexts and report links.")
