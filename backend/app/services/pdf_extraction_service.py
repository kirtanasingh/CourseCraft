"""
PDF extraction service.

Optimized pipeline:
  1. SHA-256 file-hash caching for instant reuse of previously extracted documents.
  2. PyMuPDF (fitz) -> ultra-fast native text extraction per page.
  3. If a page has near-zero extractable text -> treat as scanned, run local RapidOCR (ONNX).
  4. PyMuPDF native table extraction (no Ghostscript/Camelot overhead).
  5. Deterministic keyword extraction (<1ms, no network/KeyBERT overhead).
"""

import hashlib
import io
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image

logger = logging.getLogger(__name__)

EXTRACTION_CACHE_DIR = Path(os.getenv("EXTRACTION_CACHE_DIR", "storage/extraction_cache"))
EXTRACTION_CACHE_DIR.mkdir(parents=True, exist_ok=True)

_ocr_instance = None

def _get_ocr():
    global _ocr_instance
    if _ocr_instance is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _ocr_instance = RapidOCR()
        except Exception as e:
            logger.warning("RapidOCR initialization failed: %s", e)
            _ocr_instance = None
    return _ocr_instance

MIN_CHARS_FOR_NATIVE_TEXT = 30  # below this, assume page needs OCR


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


def compute_file_hash(file_path: str) -> str:
    """Computes SHA-256 hash of file content for safe caching."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _ocr_page(page: "fitz.Page") -> str:
    """Renders page at 150 DPI and runs RapidOCR with zero external binary dependency."""
    try:
        pix = page.get_pixmap(dpi=150)
        png_bytes = pix.tobytes("png")
        ocr = _get_ocr()
        if ocr is not None:
            ocr_res, _ = ocr(png_bytes)
            if ocr_res:
                return "\n".join(line[1] for line in ocr_res if line and len(line) > 1)
    except Exception as e:
        logger.warning("OCR failed for page: %s", e)
    return ""


def _clean_text(raw: str) -> str:
    """Strip repeated headers/footers, collapse whitespace, drop page-number-only lines."""
    lines = [ln.strip() for ln in raw.splitlines()]
    lines = [ln for ln in lines if ln and not re.fullmatch(r"page\s*\d+(\s*of\s*\d+)?", ln, re.I)]
    text = "\n".join(lines)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_tables(page: "fitz.Page") -> list[list[list[str]]]:
    """Native PyMuPDF table extraction. Extremely fast, C-level, requires no Ghostscript."""
    try:
        tabs = page.find_tables()
        if tabs and tabs.tables:
            return [t.extract() for t in tabs.tables]
    except Exception:
        pass
    return []


def extract_pdf(pdf_path: str, extract_tables: bool = True, use_cache: bool = True) -> DocumentExtraction:
    """
    Extracts text and structure from a PDF.
    Uses SHA-256 content caching to eliminate redundant processing.
    """
    file_hash = compute_file_hash(pdf_path)
    cache_path = EXTRACTION_CACHE_DIR / f"{file_hash}.json"

    if use_cache and cache_path.exists():
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            pages = [
                PageExtraction(
                    page_number=p["page_number"],
                    text=p["text"],
                    used_ocr=p.get("used_ocr", False),
                    tables=p.get("tables", []),
                )
                for p in data.get("pages", [])
            ]
            logger.info("Using cached PDF extraction for %s (hash: %s)", pdf_path, file_hash[:8])
            return DocumentExtraction(
                pages=pages,
                full_text=data.get("full_text", ""),
                keywords=data.get("keywords", []),
            )
        except Exception as e:
            logger.warning("Cache read failed for %s: %s", pdf_path, e)

    doc = fitz.open(pdf_path)
    pages: list[PageExtraction] = []

    for i, page in enumerate(doc, start=1):
        raw_text = page.get_text("text")
        used_ocr = False

        if len(raw_text.strip()) < MIN_CHARS_FOR_NATIVE_TEXT:
            raw_text = _ocr_page(page)
            used_ocr = True

        cleaned = _clean_text(raw_text)
        tables = _extract_tables(page) if extract_tables else []

        pages.append(PageExtraction(page_number=i, text=cleaned, used_ocr=used_ocr, tables=tables))

    doc.close()

    full_text = "\n\n".join(p.text for p in pages)
    keywords = extract_keywords(full_text)
    extraction = DocumentExtraction(pages=pages, full_text=full_text, keywords=keywords)

    if use_cache:
        try:
            cache_data = {
                "hash": file_hash,
                "full_text": full_text,
                "keywords": keywords,
                "pages": [asdict(p) for p in pages],
            }
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(cache_data, f, ensure_ascii=False)
        except Exception as e:
            logger.warning("Could not write extraction cache: %s", e)

    return extraction


def extract_keywords(text: str, top_n: int = 15) -> list[str]:
    """Fast, deterministic keyword extraction using regex tokenization and frequency ranking."""
    if not text.strip():
        return []
    words = re.findall(r"\b[A-Za-z][A-Za-z0-9_-]{2,}\b", text.lower())
    common = {
        "this", "that", "with", "from", "have", "course", "unit", "module",
        "will", "shall", "each", "both", "their", "about", "which", "there",
        "been", "were", "when", "where", "into", "more", "such", "than",
        "then", "also", "only", "other", "some", "time", "very", "what",
        "these", "those", "after", "before", "during", "while", "using",
        "based", "used", "must", "make", "made", "good", "well", "page",
        "university", "department", "semester", "academic", "student", "faculty"
    }
    filtered = [w for w in words if w not in common and len(w) > 3]
    from collections import Counter
    return [w for w, _ in Counter(filtered).most_common(top_n)]


def sentence_chunks(text: str, target_chars: int = 1000, overlap_sentences: int = 2) -> list[str]:
    """Fast sentence-aware chunking without neural model pipeline overhead."""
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
