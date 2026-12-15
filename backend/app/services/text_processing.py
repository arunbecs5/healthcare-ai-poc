from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from pypdf import PdfReader

ALLOWED_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}


@dataclass
class PageText:
    page_number: int | None
    text: str


@dataclass
class TextChunk:
    index: int
    text: str
    page_number: int | None
    char_count: int


def normalize(text: str) -> str:
    cleaned = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def validate_upload(filename: str, content: bytes, max_bytes: int) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".markdown":
        suffix = ".md"
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("Upload a PDF, DOCX, TXT, or Markdown file.")
    if not content:
        raise ValueError("The file is empty.")
    if len(content) > max_bytes:
        raise ValueError(f"The file exceeds the {max_bytes // (1024 * 1024)} MB upload limit.")
    if suffix == ".pdf" and not content.startswith(b"%PDF"):
        raise ValueError("The file does not look like a PDF.")
    if suffix == ".docx" and not content.startswith(b"PK"):
        raise ValueError("The file does not look like a DOCX document.")
    if suffix in {".txt", ".md"}:
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Text uploads must be UTF-8.") from exc
    return suffix


def extract_pages(path: Path) -> list[PageText]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages = [PageText(index, normalize(page.extract_text() or "")) for index, page in enumerate(reader.pages, start=1)]
        pages = [page for page in pages if page.text]
        if not pages:
            raise ValueError("No text could be read from this PDF.")
        return pages
    if suffix == ".docx":
        document = Document(str(path))
        text = normalize("\n\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()))
        if not text:
            raise ValueError("No text could be read from this document.")
        return [PageText(None, text)]
    if suffix in {".txt", ".md"}:
        text = normalize(path.read_text(encoding="utf-8"))
        if not text:
            raise ValueError("The text file is empty after normalization.")
        return [PageText(None, text)]
    raise ValueError("Unsupported file type.")


def chunk_pages(pages: list[PageText], size: int, overlap: int) -> list[TextChunk]:
    if size < 200 or size > 4000:
        raise ValueError("Chunk size must be between 200 and 4000 characters.")
    if overlap < 0 or overlap >= size:
        raise ValueError("Chunk overlap must be zero or smaller than the chunk size.")
    chunks: list[TextChunk] = []
    buffer = ""
    buffer_page: int | None = None
    for page in pages:
        if buffer and page.page_number != buffer_page:
            chunks.append(TextChunk(len(chunks), buffer, buffer_page, len(buffer)))
            tail = buffer[-overlap:].strip() if overlap else ""
            buffer = tail
            buffer_page = page.page_number
        paragraphs = [part.strip() for part in page.text.split("\n\n") if part.strip()]
        for paragraph in paragraphs:
            pieces = [paragraph[start : start + size] for start in range(0, len(paragraph), size)] if len(paragraph) > size else [paragraph]
            for piece in pieces:
                if buffer and len(buffer) + 2 + len(piece) > size:
                    chunks.append(TextChunk(len(chunks), buffer, buffer_page, len(buffer)))
                    tail = buffer[-overlap:].strip() if overlap else ""
                    buffer = f"{tail}\n\n{piece}".strip() if tail else piece
                    buffer_page = page.page_number
                else:
                    if not buffer:
                        buffer_page = page.page_number
                    buffer = piece if not buffer else f"{buffer}\n\n{piece}"
    if buffer:
        chunks.append(TextChunk(len(chunks), buffer, buffer_page, len(buffer)))
    if len(chunks) > 2000:
        raise ValueError("This document produced more than 2000 chunks. Raise the chunk size or split the file.")
    if not chunks:
        raise ValueError("The document did not produce any chunks.")
    return chunks


_KEYWORD_STOPWORDS = {
    "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
    "should", "would", "could", "does", "did", "doing", "have", "has", "had",
    "this", "that", "these", "those", "with", "from", "into", "about", "your",
    "their", "there", "here", "please", "tell", "give", "need", "want",
    "explain", "describe", "general",
}

# Words that appear in every sample file header, so they do not mean the question is about that file.
_DOCUMENT_BOILERPLATE = {
    "fictional", "training", "material", "hospital", "northwind", "community",
    "invented", "demonstration", "software", "document", "exercise",
}

# Words the sample files use only to say they are not medical advice.
_GENERIC_CLINICAL = {
    "symptom", "symptoms", "fever", "medicine", "medicines", "patient", "patients",
    "health", "emergency", "clinical", "diagnosis", "diagnose", "treatment",
    "illness", "disease", "dose", "doses", "prescribe", "prescription", "pain",
    "drug", "drugs", "triage", "test", "tests",
}


def content_terms(query: str) -> set[str]:
    """Terms that can show a trained document. Question words and disclaimer words do not count."""
    return {
        token
        for token in re.findall(r"[a-z0-9]+", query.lower())
        if len(token) > 2
        and token not in _KEYWORD_STOPWORDS
        and token not in _DOCUMENT_BOILERPLATE
        and token not in _GENERIC_CLINICAL
    }


def keyword_score(query: str, text: str) -> float:
    query_terms = content_terms(query)
    if not query_terms:
        return 0.0
    body = set(re.findall(r"[a-z0-9]+", text.lower()))
    if not body:
        return 0.0
    return len(query_terms & body) / len(query_terms)


# Phrases the assistant adds from its instructions, plus disclaimer words that appear in every sample file.
_ANSWER_BOILERPLATE = _DOCUMENT_BOILERPLATE | _GENERIC_CLINICAL | {
    "qualified", "healthcare", "professional", "contact", "indexed", "excerpt",
    "excerpts", "citation", "citations", "assistant", "proof", "concept",
    "education", "educational", "information", "reference", "please", "someone",
    "anyone", "medical", "advice", "guidance", "policy", "care", "real",
    "substitute", "purposes", "testing", "sample", "basic", "concepts",
}

_EXCERPTS_MISS = re.compile(
    r"excerpts?.{0,80}(?:do not|don't|does not|did not).{0,40}(?:contain|include|answer|explain|cover|mention)",
    re.IGNORECASE,
)


_COMMON_WORDS = {
    "type", "types", "common", "conditions", "condition", "loss", "cells", "cell",
    "blood", "body", "group", "normal", "higher", "make", "enough", "usually",
    "requires", "into", "than", "when", "with", "have", "does", "cannot", "can",
    "not", "for", "and", "the", "are", "was", "were", "you", "your", "they",
    "them", "their", "also", "other", "such", "more", "most", "some", "very",
    "just", "like", "main", "many", "may", "vary", "replace",
}


def _overlap_terms(text: str) -> set[str]:
    terms = set()
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        token = _stem(token)
        if (
            len(token) >= 4
            and token not in _KEYWORD_STOPWORDS
            and token not in _ANSWER_BOILERPLATE
            and token not in _COMMON_WORDS
        ):
            terms.add(token)
    return terms


def sources_used_by_answer(answer: str, sources: list[dict], question: str = "") -> list[dict]:
    """Keep excerpts the answer actually uses. A retrieved chunk the reply does not repeat is dropped."""
    if _EXCERPTS_MISS.search(answer):
        return []
    answer_terms = _overlap_terms(answer)
    question_terms = {_stem(token) for token in content_terms(question)}
    kept: list[dict] = []
    for source in sources:
        excerpt = str(source.get("text") or source.get("snippet") or "")
        excerpt_terms = _overlap_terms(excerpt)
        if not excerpt_terms or not answer_terms:
            continue
        if question_terms:
            specific = {token for token in question_terms if token not in _COMMON_WORDS and len(token) >= 4}
            hits = specific & excerpt_terms
            needed = 1 if len(specific) <= 1 else 2
            if len(hits) < needed or not (hits & answer_terms):
                continue
            kept.append(source)
            continue
        overlap = excerpt_terms & answer_terms
        needed = 1 if len(excerpt_terms) == 1 else 2
        if len(overlap) >= needed:
            kept.append(source)
    return kept


def _stem(token: str) -> str:
    if token.endswith("s") and not token.endswith("ss") and len(token) > 4:
        return token[:-1]
    return token
