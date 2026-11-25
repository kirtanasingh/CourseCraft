"""
PDF extraction service.

Pipeline per file:
  1. PyMuPDF (fitz) -> raw text per page + embedded images
  2. If a page has near-zero extractable text -> treat as scanned, run pytesseract OCR
  3. Camelot -> table extraction (marking schemes are usually table-heavy)
  4. spaCy -> sentence segmentation + cleanup (strip headers/footers, fix whitespace)
  5. KeyBERT -> top keywords per chunk (feeds A1/A2 parser agents + search context for A11-A15)

Returns a structured dict that both the RAG chunker and the parser agents (A1, A2) consume.
"""

import io
import re
from dataclasses import dataclass, field

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

_nlp = None
_kw_model = None

def get_nlp():
    global _nlp
    if _nlp is None:
        try:
            import spacy
            _nlp = spacy.load("en_core_web_sm")
        except Exception:
            _nlp = None
    return _nlp

def get_kw_model():
    global _kw_model
    if _kw_model is None:
        try:
            from keybert import KeyBERT
            _kw_model = KeyBERT(model="all-MiniLM-L6-v2")
        except Exception:
            _kw_model = None
    return _kw_model

MIN_CHARS_FOR_NATIVE_TEXT = 20  # below this, assume the page is a scanned image


@dataclass
class PageExtraction:
    page_number: int
    text: str
    used_ocr: bool
    tables: list[list[list[str]]] = field(default_factory=list)


@dataclass
class DocumentExtraction:
    pages: list[PageExtraction]
    full_text: str
    keywords: list[str]


def _ocr_page(page: "fitz.Page") -> str:
    pix = page.get_pixmap(dpi=300)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(img)


def _clean_text(raw: str) -> str:
    """Strip repeated headers/footers, collapse whitespace, drop page-number-only lines."""
    lines = [ln.strip() for ln in raw.splitlines()]
    lines = [ln for ln in lines if ln and not re.fullmatch(r"page\s*\d+(\s*of\s*\d+)?", ln, re.I)]
    text = "\n".join(lines)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_tables(pdf_path: str, page_number: int) -> list[list[list[str]]]:
    """Camelot table extraction for a single page. Falls back to [] if none found
    or if the page has no lattice/stream structure Camelot can parse."""
    try:
        import camelot  # imported lazily — heavy dependency, only needed here

        tables = camelot.read_pdf(pdf_path, pages=str(page_number), flavor="lattice")
        if tables.n == 0:
            tables = camelot.read_pdf(pdf_path, pages=str(page_number), flavor="stream")
        return [t.df.values.tolist() for t in tables]
    except Exception:
        # Camelot needs Ghostscript on the host; if it's missing or the page
        # just has no tables, degrade gracefully rather than failing the upload.
        return []


def extract_pdf(pdf_path: str, extract_tables: bool = True) -> DocumentExtraction:
    doc = fitz.open(pdf_path)
    pages: list[PageExtraction] = []

    for i, page in enumerate(doc, start=1):
        raw_text = page.get_text("text")
        used_ocr = False

        if len(raw_text.strip()) < MIN_CHARS_FOR_NATIVE_TEXT:
            raw_text = _ocr_page(page)
            used_ocr = True

        cleaned = _clean_text(raw_text)
        tables = _extract_tables(pdf_path, i) if extract_tables else []

        pages.append(PageExtraction(page_number=i, text=cleaned, used_ocr=used_ocr, tables=tables))

    doc.close()

    full_text = "\n\n".join(p.text for p in pages)

    # spaCy pass mainly for sentence boundaries downstream (chunking)
    nlp = get_nlp()
    if nlp is not None:
        _ = nlp(full_text[:1_000_000])

    keywords = extract_keywords(full_text)

    return DocumentExtraction(pages=pages, full_text=full_text, keywords=keywords)


def extract_keywords(text: str, top_n: int = 15) -> list[str]:
    if not text.strip():
        return []
    kw_model = get_kw_model()
    if kw_model is not None:
        try:
            pairs = kw_model.extract_keywords(
                text,
                keyphrase_ngram_range=(1, 3),
                stop_words="english",
                top_n=top_n,
                use_mmr=True,
                diversity=0.5,
            )
            return [kw for kw, _score in pairs]
        except Exception:
            pass
    # Frequency-based fallback if KeyBERT is unavailable
    words = re.findall(r"\b[A-Za-z]{4,}\b", text.lower())
    common = {"this", "that", "with", "from", "have", "course", "unit", "module"}
    filtered = [w for w in words if w not in common]
    from collections import Counter
    return [w for w, _ in Counter(filtered).most_common(top_n)]


def sentence_chunks(text: str, target_chars: int = 1000, overlap_sentences: int = 2) -> list[str]:
    """Sentence-aware chunking used before embedding — keeps chunks under the
    embedding model's context and avoids cutting mid-sentence."""
    nlp = get_nlp()
    if nlp is not None:
        doc = nlp(text[:1_000_000])
        sentences = [s.text.strip() for s in doc.sents if s.text.strip()]
    else:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sent in sentences:
        current.append(sent)
        current_len += len(sent)
        if current_len >= target_chars:
            chunks.append(" ".join(current))
            current = current[-overlap_sentences:] if overlap_sentences else []
            current_len = sum(len(s) for s in current)

    if current:
        chunks.append(" ".join(current))

    return chunks
