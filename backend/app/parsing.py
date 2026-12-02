import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import Protocol

import pymupdf


class DocumentProblem(Exception):
    """User-readable reason a PDF could not be indexed."""


@dataclass
class ParsedDocument:
    title: str
    pages: list[str]
    language: str | None


class DocumentParser(Protocol):
    def parse(self, path: Path, fallback_title: str) -> ParsedDocument: ...


def clean_pages(raw_pages: list[str]) -> list[str]:
    pages = [[line.strip() for line in raw.replace("\x00", "").replace("\u00ad", "").splitlines()
              if line.strip()] for raw in raw_pages]
    # Remove recurring margin lines only where body text is present.
    headers = Counter(lines[0] for lines in pages if len(lines) >= 3)
    footers = Counter(lines[-1] for lines in pages if len(lines) >= 3)
    threshold = max(3, ceil(0.7 * len(pages)))
    cleaned = []
    for lines in pages:
        if len(lines) >= 3:
            start = int(headers[lines[0]] >= threshold)
            footer = footers[lines[-1]] >= threshold or bool(re.fullmatch(r"\d{1,5}", lines[-1]))
            lines = lines[start:len(lines) - int(footer)]
        cleaned.append(re.sub(r"\s+", " ", " ".join(lines)).strip())
    return cleaned


def language_of(pages: list[str]) -> str | None:
    text = " ".join(page[:500] for page in pages[:8])
    letters = sum(c.isalpha() for c in text)
    if letters < 10:
        return None
    if len(re.findall(r"[А-Яа-яЁё]", text)) / letters >= 0.6:
        return "ru"
    if len(re.findall(r"[a-zA-Z]", text)) / letters >= 0.8:
        # The service supports Russian and English text. Require English markers
        # before labeling a Latin-script document.
        if re.search(r"\b(the|and|with|for|this|from|is|of|are|in)\b", text, re.I):
            return "en"
    return None


class PyMuPDFParser:
    def parse(self, path: Path, fallback_title: str) -> ParsedDocument:
        try:
            with pymupdf.open(path) as pdf:
                if not pdf.is_pdf or pdf.needs_pass:
                    raise DocumentProblem("PDF защищён паролем или недоступен для чтения.")
                # Preserve the PDF text stream. Coordinate sorting can interleave
                # a journal sidebar with adjacent lines in the article body.
                pages = clean_pages([page.get_text() for page in pdf])
                title = (pdf.metadata or {}).get("title", "").strip() or fallback_title
        except (RuntimeError, ValueError, OSError) as exc:
            raise DocumentProblem("Не удалось прочитать PDF. Проверьте целостность файла.") from exc
        if not any(pages):
            raise DocumentProblem("В PDF нет текстового слоя. OCR не поддерживается.")
        return ParsedDocument(title, pages, language_of(pages))


def page_chunks(pages: list[str], size: int, overlap: int) -> Iterator[tuple[int, str]]:
    if size < 1 or not 0 <= overlap < size:
        raise ValueError("CHUNK_SIZE must be positive and greater than CHUNK_OVERLAP")
    for page, text in enumerate(pages, start=1):
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                cut = text.rfind(" ", start + max(size // 2, overlap + 1), end)
                if cut > start:
                    end = cut
            chunk = text[start:end].strip()
            if chunk:
                yield page, chunk
            if end == len(text):
                break
            start = end - overlap
