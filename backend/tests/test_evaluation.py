import math

import pymupdf

from app.benchmark import load_items, metrics
from app.demo import demo_dir


def test_repeated_chunks_only_earn_one_gain_per_page():
    first = ("a", 1)
    second = ("a", 2)
    ranking = [first, first, ("b", 1), second]
    scores = metrics({first, second}, ranking)
    assert scores["recall@5"] == scores["recall@10"] == 1
    assert scores["ndcg@10"] == (1 + 1 / math.log2(5)) / (1 + 1 / math.log2(3))


def test_dataset_covers_existing_pages_and_diverse_questions():
    items, version = load_items("joss")
    assert len(items) >= 50 and len(version) == 64
    assert len({item.question for item in items}) == len(items)
    assert any(not item.expected for item in items)
    assert any(len(item.expected) > 1 for item in items)
    for item in items:
        assert item.rationale.strip()
        for source in item.expected:
            with pymupdf.open(demo_dir() / source.file) as doc:
                assert all(1 <= page <= len(doc) for page in [source.page, *source.alternative_pages])
