from pathlib import Path

from app.parsing import PyMuPDFParser


def test_journal_sidebar_does_not_interrupt_body():
    article = Path(__file__).resolve().parents[2] / "demo_data" / "documents" / "emcee.pdf"
    first_page = PyMuPDFParser().parse(article, article.stem).pages[0]
    assert "License (CC-BY)." in first_page
    assert "a class of affine-invariant ensemble samplers for Markov chain Monte Carlo" in first_page
    assert "probabilistic modeling problems in astrophysics" in first_page
