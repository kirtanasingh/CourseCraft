import hashlib
import io
import json
import logging
import os
import re
import shutil
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
import numpy as np
import pymupdf  # PyMuPDF
import pptx     # python-pptx

from app.core.config import settings
from app.agents.base import request_groq_completion, _parse_json_object

logger = logging.getLogger(__name__)

OCR_DPI = 150
OCR_RETRY_DPI = 200
OCR_LOW_CONF_THRESHOLD = 45.0
MAX_OCR_IMAGE_DIMENSION = 1600
MAX_OCR_WORKERS = max(1, min(11, (os.cpu_count() or 4) - 1))
PER_PAGE_OCR_TIMEOUT_SECONDS = 30.0
OVERALL_EXTRACTION_TIMEOUT_SECONDS = 600.0
EARLY_MODULE_PREVIEW_PAGES = 6


def _find_tesseract_binary() -> Optional[str]:
    env_cmd = os.environ.get("TESSERACT_CMD", "").strip()
    if env_cmd and os.path.exists(env_cmd):
        return env_cmd
    found = shutil.which("tesseract")
    if found:
        return found
    for cand in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if os.path.exists(cand):
            return cand
    return None


class ExtractionCancelledError(Exception):
    """Raised cleanly when user cancels an active extraction job, carrying partial pages read so far."""

    def __init__(self, message: str, partial_result: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.partial_result = partial_result


class ExtractionTimeoutError(Exception):
    """Raised when extraction exceeds overall timeout with zero usable content."""


def _atomic_write_json(path: Path, payload: Any) -> None:
    """Writes JSON via sibling temp file + atomic replace to avoid partial reads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def format_timing_breakdown(timing: Dict[str, Any]) -> str:
    """Formats seconds spent in extraction, rendering, OCR, cleaning, LLM calls, merging, and saving."""
    lines = [
        "================ TIMING BREAKDOWN ================",
        f"File: {timing.get('filename', 'Unknown')} ({timing.get('total_pages', 0)} pages)",
        f"- Text extraction:        {timing.get('text_extraction_seconds', 0.0):.2f}s",
        f"- Page rendering:         {timing.get('page_rendering_seconds', 0.0):.2f}s",
        f"- OCR total:              {timing.get('ocr_total_seconds', 0.0):.2f}s (avg {timing.get('ocr_avg_per_page_seconds', 0.0):.2f}s/page across {timing.get('ocr_pages_count', 0)} pages)",
        f"- Cleaning:               {timing.get('cleaning_seconds', 0.0):.2f}s",
        f"- LLM calls total:        {timing.get('llm_calls_total_seconds', 0.0):.2f}s ({len(timing.get('llm_calls_detail', []))} calls)",
    ]
    for c in timing.get("llm_calls_detail", []):
        lines.append(f"    * Call {c.get('slice')}: {c.get('seconds', 0.0):.2f}s ({c.get('chars', 0)} chars, pages {c.get('pages', '?')})")
    lines.extend([
        f"- Merging:                {timing.get('merging_seconds', 0.0):.2f}s",
        f"- Saving:                 {timing.get('saving_seconds', 0.0):.2f}s",
        f"- Total time:             {timing.get('total_elapsed_seconds', 0.0):.2f}s",
        "==================================================",
    ])
    return "\n".join(lines)


# Content type classification heuristics
CONTENT_TYPE_REGEXES = {
    "definitions": re.compile(r"\b(defined as|definition|means that|refers to|is defined as|is known as|consists of)\b", re.IGNORECASE),
    "formulas": re.compile(r"(=|\+|\*|\/|\bformula\b|\bequation\b|\btheorem\b|\bO\([a-zA-Z0-9\^]+\)|\bsum\b|\bintegral\b|\blambda\b|\bproof\b)", re.IGNORECASE),
    "numerical_problems": re.compile(r"\b(calculate|compute|solve|find the|problem|numerical|example [0-9]|determine the value|given that)\b", re.IGNORECASE),
    "diagrams": re.compile(r"\b(figure\b|fig\.|diagram\b|schematic\b|flowchart\b|architecture\b|graph\b|illustration\b|block diagram)\b", re.IGNORECASE),
    "case_studies": re.compile(r"\b(case study|real-world|industrial application|scenario\b|failure mode|field study|incident report)\b", re.IGNORECASE),
    "derivations": re.compile(r"\b(derivation|derive|differentiating|integrating|substituting|proof|hence proved|theorem)\b", re.IGNORECASE),
    "examples": re.compile(r"\b(for example|e\.g\.|such as|sample\b|illustration\b|consider the following)\b", re.IGNORECASE),
}


def classify_content_types(text: str) -> List[str]:
    """Identifies pedagogical content types present within a text block."""
    matches = []
    for ctype, pattern in CONTENT_TYPE_REGEXES.items():
        if pattern.search(text):
            matches.append(ctype)
    return matches or ["definitions"]


def get_ocr_cache_dir() -> Path:
    """Returns directory path for caching OCR results by file SHA-256 hash.

    Stored under runtime_data/ocr_cache (outside backend/) so uvicorn --reload
    never restarts when OCR caches are written.
    """
    from app.core.paths import OCR_CACHE_DIR
    OCR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return OCR_CACHE_DIR


def get_extraction_cache_dir() -> Path:
    """Returns directory path for full extracted text & chunk caches keyed by file hash."""
    from app.core.paths import EXTRACTION_CACHE_DIR
    EXTRACTION_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return EXTRACTION_CACHE_DIR


def _compute_file_sha256(file_path: Path) -> str:
    """Streams file in 1 MB chunks so 50 MB PDFs don't spike RAM during hashing."""
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def clean_extracted_text(text: str) -> str:
    """Strips browser print headers/footers, timestamps, URLs, page numbers, and site chrome."""
    if not text:
        return ""
    # 1. Strip URLs
    text = re.sub(r"https?://\S+", "", text)
    # 2. Strip timestamps like "1/14/26, 5:38 PM" or "1/14/26,5:38 PM"
    text = re.sub(r"\b\d{1,2}/\d{1,2}/\d{2,4}\s*,\s*\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?\b", "", text)
    # 3. Strip page numbers like "1/47" or "Page 1 of 46"
    text = re.sub(r"(?m)^\s*\d+\s*/\s*\d+\s*$", "", text)
    text = re.sub(r"(?i)\bpage\s+\d+\s*(?:of\s*\d+)?\b", "", text)
    # 4. Strip browser chrome / site headers
    chrome_patterns = [
        r"(?i)MachineLearning\s*Interview\s*Questions\s*(?:and|\&)?\s*Answers\s*-\s*GeeksforGeeks",
        r"(?i)\bGeeksforGeeks\b",
        r"(?i)^\s*(?:Tutorials|Courses|Practice|Feedback|Share|Sign In|Search\.\.\.|Jobs)\s*$",
    ]
    for cp in chrome_patterns:
        text = re.sub(cp, "", text)
    # 5. Clean excessive blank lines and leading/trailing whitespace
    lines = [l.strip() for l in text.split("\n")]
    cleaned_lines = []
    for l in lines:
        if not l:
            if cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
        elif len(l) == 1 and not l.isalnum():
            continue
        elif l.lower() in ("8g", "home", "search", "menu"):
            continue
        else:
            cleaned_lines.append(l)
    return "\n".join(cleaned_lines).strip()


_worker_ocr = None
_worker_tess_bin: Optional[str] = None


def _ocr_worker_init():
    """Initializes preferred fast OCR engine (Tesseract --oem 1 --psm 6 when available, else RapidOCR) per worker."""
    global _worker_ocr, _worker_tess_bin
    os.environ["OMP_THREAD_LIMIT"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    _worker_tess_bin = _find_tesseract_binary()
    if _worker_tess_bin:
        try:
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = _worker_tess_bin
            return
        except Exception as e:
            logger.warning(f"pytesseract setup failed, falling back to RapidOCR: {e}")
            _worker_tess_bin = None
    try:
        from rapidocr_onnxruntime import RapidOCR
        _worker_ocr = RapidOCR()
    except Exception as e:
        logger.error(f"RapidOCR initialization failed in worker: {e}")


def _crop_grayscale_array(arr: "np.ndarray") -> Tuple["np.ndarray", float, bool]:
    """Fast blank/uniform check + margin crop + paper-background ratio without PNG encoding."""
    if arr.size == 0 or float(arr.std()) < 6.0:
        return arr, 0.0, True
    if float(np.mean(arr < 200)) < 0.0012:
        return arr, 1.0, True
    mask = arr < 245
    if not mask.any():
        return arr, 1.0, True
    ys, xs = np.where(mask)
    cropped = arr[int(ys.min()) : int(ys.max()) + 1, int(xs.min()) : int(xs.max()) + 1]
    if max(cropped.shape) > MAX_OCR_IMAGE_DIMENSION:
        from PIL import Image
        im = Image.fromarray(cropped)
        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
        im.thumbnail((MAX_OCR_IMAGE_DIMENSION, MAX_OCR_IMAGE_DIMENSION), resample)
        cropped = np.asarray(im)
    white_bg_ratio = float(np.mean(cropped > 215))
    return cropped, white_bg_ratio, False


def _run_ocr_on_array(arr_crop: "np.ndarray") -> Tuple[str, float]:
    """Runs Tesseract --oem 1 --psm 6 (default fast engine) or RapidOCR fallback on numpy grayscale image."""
    global _worker_ocr, _worker_tess_bin
    if _worker_tess_bin is None and _worker_ocr is None:
        _ocr_worker_init()

    if _worker_tess_bin:
        import pytesseract
        from PIL import Image

        pytesseract.pytesseract.tesseract_cmd = _worker_tess_bin
        im = Image.fromarray(arr_crop)
        data = pytesseract.image_to_data(im, config="--oem 1 --psm 6", output_type=pytesseract.Output.DICT)
        confs: List[float] = []
        lines_map: Dict[Tuple[int, int, int], List[str]] = {}
        n = len(data.get("text", []))
        for i in range(n):
            w = (data["text"][i] or "").strip()
            if not w:
                continue
            try:
                c = float(data["conf"][i])
            except Exception:
                c = -1.0
            if c >= 0:
                confs.append(c)
            key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
            lines_map.setdefault(key, []).append(w)
        text = "\n".join(" ".join(words) for _, words in sorted(lines_map.items()))
        mean_conf = (sum(confs) / len(confs)) if confs else 0.0
        return text, mean_conf

    if _worker_ocr is not None:
        ocr_res, _ = _worker_ocr(arr_crop)
        if ocr_res:
            texts: List[str] = []
            confs_r: List[float] = []
            for item in ocr_res:
                if item and len(item) >= 2 and item[1]:
                    texts.append(str(item[1]))
                    if len(item) >= 3 and isinstance(item[2], (int, float)):
                        confs_r.append(float(item[2]) * 100.0)
            return "\n".join(texts), (sum(confs_r) / len(confs_r)) if confs_r else 65.0
    return "", 0.0


def _page_is_blank_fast(doc: Any, page: Any, raw_text: str) -> bool:
    """Fast blank check using page.get_contents() stream size (avoids slow get_drawings())."""
    if raw_text:
        return False
    if page.get_images():
        return False
    contents = page.get_contents() or []
    if not contents:
        return True
    total_stream_bytes = 0
    for xref in contents:
        try:
            stream = doc.xref_stream(xref)
            if stream:
                total_stream_bytes += len(stream)
                if total_stream_bytes >= 20:
                    return False
        except Exception:
            return False
    return total_stream_bytes < 20


def _ocr_page_worker_task(task_args: Tuple[str, int, int]) -> Tuple[int, str, float, float]:
    """
    Renders page at 150 DPI grayscale (retrying at 200 DPI only on low-confidence non-photo scans),
    skips blank and pure-image pages quickly, and runs Tesseract/RapidOCR without PNG encode overhead.
    Returns (page_num, raw_ocr_text, render_time, ocr_time).
    """
    file_path_str, page_num, dpi = task_args
    global _worker_ocr, _worker_tess_bin
    if _worker_tess_bin is None and _worker_ocr is None:
        _ocr_worker_init()

    t_render = 0.0
    t_ocr = 0.0
    ocr_text = ""
    try:
        doc = pymupdf.open(file_path_str)
        page = doc[page_num - 1]

        raw_t = page.get_text("text").strip()
        if _page_is_blank_fast(doc, page, raw_t):
            doc.close()
            return page_num, "", 0.0, 0.0

        t_r_start = time.time()
        safe_dpi = max(120, min(int(dpi or OCR_DPI), OCR_RETRY_DPI))
        pix = page.get_pixmap(dpi=safe_dpi, colorspace=pymupdf.csGRAY)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        arr_crop, white_bg_ratio, is_blank_img = _crop_grayscale_array(arr)
        t_render += time.time() - t_r_start

        if is_blank_img:
            doc.close()
            return page_num, "", t_render, 0.0

        t_o_start = time.time()
        text_150, conf_150 = _run_ocr_on_array(arr_crop)
        t_ocr += time.time() - t_o_start
        ocr_text = text_150

        # Pure continuous-tone image/diagram check: low bright-paper ratio & sparse text -> skip 200 DPI retry
        is_pure_image = (white_bg_ratio < 0.35 and len(text_150.strip()) < 25)
        needs_hi_dpi = (
            safe_dpi < OCR_RETRY_DPI
            and not is_pure_image
            and (conf_150 < OCR_LOW_CONF_THRESHOLD or len(text_150.strip()) < 40)
            and white_bg_ratio >= 0.40
        )
        if needs_hi_dpi:
            t_r2 = time.time()
            pix2 = page.get_pixmap(dpi=OCR_RETRY_DPI, colorspace=pymupdf.csGRAY)
            arr2 = np.frombuffer(pix2.samples, dtype=np.uint8).reshape(pix2.height, pix2.width)
            arr_crop2, _, is_blank2 = _crop_grayscale_array(arr2)
            t_render += time.time() - t_r2
            if not is_blank2:
                t_o2 = time.time()
                text_200, conf_200 = _run_ocr_on_array(arr_crop2)
                t_ocr += time.time() - t_o2
                if (len(text_200.strip()) * max(1.0, conf_200)) > (len(text_150.strip()) * max(1.0, conf_150)):
                    ocr_text = text_200

        doc.close()
    except Exception as e:
        logger.error(f"Worker OCR error on page {page_num}: {e}")

    return page_num, ocr_text, t_render, t_ocr


def _terminate_executor_workers(executor: Any) -> None:
    """Force-terminates child OCR worker processes cleanly on cancel or timeout."""
    procs = getattr(executor, "_processes", None)
    if isinstance(procs, dict):
        for proc in list(procs.values()):
            try:
                if proc.is_alive():
                    proc.terminate()
            except Exception:
                pass


def extract_text_from_pdf(file_path: Path) -> List[Dict[str, Any]]:
    """Extracts text page by page from PDF using PyMuPDF (backwards compatible)."""
    detailed = extract_pdf_detailed(file_path)
    return detailed["pages"]


def _save_ocr_cache_snapshot(
    cache_file: Path,
    file_hash: str,
    filename: str,
    total_pages: int,
    cached_ocr_pages: Dict[int, str],
) -> None:
    try:
        payload = {
            "file_hash": file_hash,
            "filename": filename,
            "total_pages": total_pages,
            "pages": [
                {
                    "page_num": pnum,
                    "ocr_text": txt,
                    "char_count": len(txt or ""),
                    "is_ocr": True,
                }
                for pnum, txt in sorted(cached_ocr_pages.items())
            ],
        }
        _atomic_write_json(cache_file, payload)
    except Exception as exc:
        logger.warning(f"Failed to write OCR cache {cache_file}: {exc}")


def _build_preview_modules(pages_data: List[Dict[str, Any]], file_type: str, course_name: str) -> List[Dict[str, Any]]:
    """Lightweight deterministic module preview from readable pages so far."""
    readable = [p for p in pages_data if len((p.get("text") or "").strip()) >= 30]
    if len(readable) < 2:
        return []
    try:
        preview = extract_hierarchy_from_text(readable, file_type, course_name=course_name)
        return list(preview.get("modules") or [])[:8]
    except Exception:
        return []


def extract_pdf_detailed(
    file_path: Path,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    *,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    per_page_timeout: Optional[float] = None,
    overall_timeout: Optional[float] = None,
    file_hash: Optional[str] = None,
    file_type: str = "textbook",
    course_name: str = "",
) -> Dict[str, Any]:
    """
    Extracts text page by page from PDF.
    - Streams SHA-256 hash and checks runtime_data/ocr_cache.
    - Reads native text-layer pages first with fast stream blank detection.
    - Runs bounded parallel OCR (<=4 workers, 150 DPI grayscale, max 1800px) only on non-text pages.
    - Enforces per-page timeout (default 20s) and overall extraction timeout (default 300s).
    - Emits real-time per-page telemetry (pages_read, text_layer_pages, ocr_pages, unreadable_pages,
      chars_extracted, eta_seconds, partial_modules) via on_event + on_progress.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Uploaded file not found on disk: {file_path}")

    resolved_hash = file_hash or _compute_file_sha256(file_path)
    cache_dir = get_ocr_cache_dir()
    cache_file = cache_dir / f"{resolved_hash}.json"
    cached_ocr_pages: Dict[int, str] = {}

    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                c_data = json.load(f)
                for cp in c_data.get("pages", []):
                    cached_ocr_pages[int(cp["page_num"])] = cp.get("ocr_text") or cp.get("text") or ""
        except Exception as e:
            logger.warning(f"Failed to read OCR cache {cache_file}: {e}")

    try:
        doc = pymupdf.open(str(file_path))
    except Exception as exc:
        raise ValueError(f"Corrupt or unreadable PDF '{file_path.name}': {exc}") from exc

    total_pages = len(doc)
    if total_pages == 0:
        doc.close()
        raise ValueError(f"PDF '{file_path.name}' contains 0 pages.")

    page_timeout_s = float(per_page_timeout if per_page_timeout is not None else PER_PAGE_OCR_TIMEOUT_SECONDS)
    total_timeout_s = float(overall_timeout if overall_timeout is not None else OVERALL_EXTRACTION_TIMEOUT_SECONDS)
    t_overall_start = time.time()

    pages_raw: List[Tuple[int, Optional[str], bool, bool]] = []
    pages_needing_ocr: List[int] = []
    readable_preview_buf: List[Dict[str, Any]] = []
    text_layer_count = 0
    ocr_completed_count = 0
    unreadable_count = 0
    pages_read_so_far = 0
    chars_so_far = 0
    early_modules_sent = False

    def _emit(stage: str, msg: str, eta_s: Optional[int] = None, extra: Optional[Dict[str, Any]] = None) -> None:
        if on_progress:
            on_progress(pages_read_so_far, total_pages, msg)
        if on_event:
            pct = min(65, max(5, int(5 + (pages_read_so_far / max(1, total_pages)) * 60)))
            payload = {
                "stage": stage,
                "message": msg,
                "percent": pct,
                "pages_read": pages_read_so_far,
                "total_pages": total_pages,
                "text_layer_pages": text_layer_count,
                "ocr_pages": ocr_completed_count,
                "unreadable_pages": unreadable_count,
                "chars_extracted": chars_so_far,
                "eta_seconds": eta_s,
            }
            if extra:
                payload.update(extra)
            on_event(payload)

    timing_stats = {
        "text_extraction_seconds": 0.0,
        "page_rendering_seconds": 0.0,
        "ocr_total_seconds": 0.0,
        "ocr_pages_count": 0,
        "cleaning_seconds": 0.0,
    }

    def _assemble_partial_snapshot() -> Dict[str, Any]:
        p_pages = []
        p_scanned: List[int] = []
        for page_num, raw_val, is_ocr, is_blank in pages_raw:
            val = cached_ocr_pages.get(page_num, "") if raw_val is None else raw_val
            txt = clean_extracted_text(val) if not is_blank else ""
            is_unreadable = len(txt) < 30 and not is_blank
            if raw_val is None and page_num not in cached_ocr_pages:
                continue  # not yet processed
            if is_unreadable:
                p_scanned.append(page_num)
            p_pages.append({
                "page_num": page_num,
                "text": txt,
                "char_count": len(txt),
                "is_ocr": is_ocr,
                "is_scanned": is_unreadable,
                "is_unreadable": is_unreadable,
            })
        return {
            "file_hash": resolved_hash,
            "pages": p_pages,
            "total_pages": total_pages,
            "scanned_pages": p_scanned,
            "is_partial": True,
            "pages_read": len(p_pages),
            "text_layer_pages": sum(1 for p in p_pages if not p["is_ocr"] and not p["is_unreadable"] and p["char_count"] >= 30),
            "ocr_pages": sum(1 for p in p_pages if p["is_ocr"] and not p["is_unreadable"]),
            "unreadable_pages": sum(1 for p in p_pages if p["is_unreadable"]),
            "chars_extracted": sum(p["char_count"] for p in p_pages),
            "timing_stats": dict(timing_stats),
        }

    t_ext_start = time.time()
    try:
        for page_idx in range(total_pages):
            if cancel_check and cancel_check():
                raise ExtractionCancelledError("Extraction cancelled by user.", _assemble_partial_snapshot())
            if time.time() - t_overall_start > total_timeout_s:
                if pages_read_so_far > 0 and chars_so_far >= 30:
                    break
                raise ExtractionTimeoutError(
                    f"PDF extraction timed out after {int(total_timeout_s)}s before reading readable text."
                )

            page = doc[page_idx]
            page_num = page_idx + 1
            raw_text = page.get_text("text").strip()

            if len(raw_text) >= 30:
                cleaned_p = clean_extracted_text(raw_text)
                pages_raw.append((page_num, raw_text, False, False))
                text_layer_count += 1
                pages_read_so_far += 1
                chars_so_far += len(cleaned_p)
                if len(cleaned_p) >= 30:
                    readable_preview_buf.append({"page_num": page_num, "text": cleaned_p})
            elif page_num in cached_ocr_pages:
                cached_t = cached_ocr_pages[page_num]
                cleaned_c = clean_extracted_text(cached_t)
                pages_raw.append((page_num, cached_t, True, False))
                if len(cleaned_c) >= 30:
                    ocr_completed_count += 1
                    chars_so_far += len(cleaned_c)
                    readable_preview_buf.append({"page_num": page_num, "text": cleaned_c})
                else:
                    unreadable_count += 1
                pages_read_so_far += 1
            else:
                if _page_is_blank_fast(doc, page, raw_text):
                    pages_raw.append((page_num, "", False, True))
                    pages_read_so_far += 1
                else:
                    pages_needing_ocr.append(page_num)
                    pages_raw.append((page_num, None, True, False))

            # Emit smooth progress every page (or every 3 pages for giant docs) and early partial modules
            should_emit = (total_pages <= 100) or (page_num % 3 == 0) or (page_num == total_pages)
            extra_mod: Optional[Dict[str, Any]] = None
            if not early_modules_sent and len(readable_preview_buf) >= EARLY_MODULE_PREVIEW_PAGES:
                preview_mods = _build_preview_modules(readable_preview_buf, file_type, course_name)
                if preview_mods:
                    early_modules_sent = True
                    extra_mod = {"partial_modules": preview_mods}
            if should_emit or extra_mod:
                elapsed_scan = max(0.01, time.time() - t_ext_start)
                rate = (page_num) / elapsed_scan
                eta_s = int((total_pages - page_num) / max(0.1, rate)) if pages_needing_ocr == [] else None
                _emit(
                    "extracting",
                    f"Extracting {page_num} of {total_pages} pages ({text_layer_count} text layer, {len(pages_needing_ocr)} need OCR)...",
                    eta_s=eta_s,
                    extra=extra_mod,
                )
    finally:
        doc.close()

    timing_stats["text_extraction_seconds"] += time.time() - t_ext_start

    # Pass 2: Priority-ordered parallel bounded OCR only for pages without text layer.
    # Contents/Index pages & first ~8 pages run FIRST so modules appear in <15s while remaining pages OCR.
    newly_ocrd = False
    timed_out_partial = False
    timed_out_pages: List[int] = []
    page_failure_reasons: Dict[int, str] = {}
    overall_timeout_msg: Optional[str] = None

    if pages_needing_ocr:
        toc_hint_pages = [
            pnum
            for pnum, raw_val, _, is_blank in pages_raw
            if not is_blank
            and isinstance(raw_val, str)
            and any(kw in raw_val.lower() for kw in ("table of contents", "contents", "index", "syllabus"))
        ]
        need_set = set(pages_needing_ocr)
        priority_head: List[int] = []
        for p in toc_hint_pages + list(range(1, min(9, total_pages + 1))):
            if p in need_set and p not in priority_head:
                priority_head.append(p)
        ordered_ocr_pages = priority_head + [p for p in pages_needing_ocr if p not in set(priority_head)]

        max_workers = max(1, min((os.cpu_count() or 4) - 1, MAX_OCR_WORKERS, len(ordered_ocr_pages)))
        logger.info(
            f"Running parallel OCR for {len(ordered_ocr_pages)} pages with {max_workers} workers (priority={len(priority_head)}) at {OCR_DPI} DPI grayscale..."
        )

        completed_ocr = 0
        total_ocr = len(ordered_ocr_pages)
        t_ocr_batch_start = time.time()
        pending_iter = iter(ordered_ocr_pages)
        executor = ProcessPoolExecutor(max_workers=max_workers, initializer=_ocr_worker_init)
        active: Dict[Any, Tuple[int, float]] = {}

        def _recycle_executor(requeue_pages: List[int]) -> None:
            nonlocal executor, pending_iter
            _terminate_executor_workers(executor)
            try:
                executor.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            remaining = list(pending_iter)
            pending_iter = iter(requeue_pages + remaining)
            executor = ProcessPoolExecutor(max_workers=max_workers, initializer=_ocr_worker_init)

        def _fill_pool() -> None:
            nonlocal completed_ocr, pages_read_so_far, unreadable_count
            while len(active) < max_workers:
                try:
                    next_p = next(pending_iter)
                except StopIteration:
                    break
                try:
                    fut = executor.submit(_ocr_page_worker_task, (str(file_path), next_p, OCR_DPI))
                    active[fut] = (next_p, time.time())
                except BrokenProcessPool as bpe:
                    logger.warning("OCR worker pool broke on submit (%s); recreating pool", bpe)
                    requeue = [info[0] for info in active.values()]
                    active.clear()
                    _recycle_executor([next_p] + requeue)
                    break

        try:
            _fill_pool()
            while active:
                if cancel_check and cancel_check():
                    _terminate_executor_workers(executor)
                    if newly_ocrd:
                        _save_ocr_cache_snapshot(cache_file, resolved_hash, file_path.name, total_pages, cached_ocr_pages)
                    raise ExtractionCancelledError("Extraction cancelled by user.", _assemble_partial_snapshot())

                if time.time() - t_overall_start > total_timeout_s:
                    _terminate_executor_workers(executor)
                    if pages_read_so_far > 0 and chars_so_far >= 30:
                        timed_out_partial = True
                        overall_timeout_msg = (
                            f"Overall extraction timeout ({int(total_timeout_s)}s) reached after reading "
                            f"{pages_read_so_far} of {total_pages} pages; continuing with partial text."
                        )
                        logger.warning(overall_timeout_msg)
                        break
                    raise ExtractionTimeoutError(
                        f"Extraction timed out after {int(total_timeout_s)}s with no readable text extracted."
                    )

                done, _ = wait(list(active.keys()), timeout=0.5, return_when=FIRST_COMPLETED)
                now = time.time()
                pool_broken = False

                for fut in done:
                    p_num, _started_at = active.pop(fut)
                    completed_ocr += 1
                    pages_read_so_far += 1
                    try:
                        _, ocr_text, t_render, t_ocr = fut.result()
                        cached_ocr_pages[p_num] = ocr_text
                        timing_stats["page_rendering_seconds"] += t_render
                        timing_stats["ocr_total_seconds"] += t_ocr
                        timing_stats["ocr_pages_count"] += 1
                        newly_ocrd = True
                        cleaned_o = clean_extracted_text(ocr_text)
                        if len(cleaned_o) >= 30:
                            ocr_completed_count += 1
                            chars_so_far += len(cleaned_o)
                            readable_preview_buf.append({"page_num": p_num, "text": cleaned_o})
                        else:
                            unreadable_count += 1
                            page_failure_reasons[p_num] = "OCR produced insufficient text (<30 chars)"
                    except BrokenProcessPool as exc:
                        logger.error(f"OCR worker crashed on page {p_num}: {exc}")
                        cached_ocr_pages[p_num] = ""
                        unreadable_count += 1
                        page_failure_reasons[p_num] = f"Worker crashed: {exc}"
                        pool_broken = True
                    except Exception as exc:
                        logger.error(f"OCR page {p_num} generated exception: {exc}")
                        cached_ocr_pages[p_num] = ""
                        unreadable_count += 1
                        page_failure_reasons[p_num] = f"OCR failed: {exc}"

                if pool_broken:
                    requeue = [info[0] for info in active.values()]
                    active.clear()
                    _recycle_executor(requeue)

                # Check per-page timeouts for still-running futures (allow +15s cold spawn grace on initial worker wave)
                startup_grace_s = 15.0 if completed_ocr < max_workers else 0.0
                effective_page_timeout_s = page_timeout_s + startup_grace_s
                stuck_futs = [
                    (f, info) for f, info in active.items() if (now - info[1]) > effective_page_timeout_s
                ]
                if stuck_futs:
                    for f, (stuck_p, _) in stuck_futs:
                        active.pop(f, None)
                        completed_ocr += 1
                        pages_read_so_far += 1
                        unreadable_count += 1
                        timed_out_pages.append(stuck_p)
                        cached_ocr_pages[stuck_p] = ""
                        page_failure_reasons[stuck_p] = f"OCR timed out after {int(page_timeout_s)}s"
                        logger.warning(f"OCR page {stuck_p} exceeded {page_timeout_s}s per-page timeout; skipping.")
                    requeue = [info[0] for info in active.values()]
                    active.clear()
                    _recycle_executor(requeue)

                if done or stuck_futs:
                    elapsed_batch = max(0.01, time.time() - t_ocr_batch_start)
                    avg_time = elapsed_batch / max(1, completed_ocr)
                    rem_sec = int((total_ocr - completed_ocr) * avg_time)
                    extra_mod = None
                    if not early_modules_sent and len(readable_preview_buf) >= min(EARLY_MODULE_PREVIEW_PAGES, total_pages):
                        preview_mods = _build_preview_modules(readable_preview_buf, file_type, course_name)
                        if preview_mods:
                            early_modules_sent = True
                            extra_mod = {"partial_modules": preview_mods}
                    _emit(
                        "ocr",
                        f"OCR {completed_ocr} of {total_ocr} pages ({pages_read_so_far}/{total_pages} read, est. {rem_sec}s left)",
                        eta_s=rem_sec,
                        extra=extra_mod,
                    )
                    if newly_ocrd and completed_ocr % 5 == 0:
                        _save_ocr_cache_snapshot(cache_file, resolved_hash, file_path.name, total_pages, cached_ocr_pages)

                _fill_pool()
        finally:
            try:
                _terminate_executor_workers(executor)
                executor.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass

    # Assemble all pages_data in sequential order and clean text
    pages_data = []
    scanned_pages: List[int] = []

    for page_num, raw_val, is_ocr, is_blank in pages_raw:
        if raw_val is None:
            raw_val = cached_ocr_pages.get(page_num, "")

        t_cl = time.time()
        text = clean_extracted_text(raw_val) if not is_blank else ""
        timing_stats["cleaning_seconds"] += time.time() - t_cl

        is_scanned = False
        is_unreadable = False
        if len(text) < 30 and not is_blank:
            is_scanned = True
            is_unreadable = True
            scanned_pages.append(page_num)

        pages_data.append({
            "page_num": page_num,
            "text": text,
            "char_count": len(text),
            "is_ocr": is_ocr,
            "is_scanned": is_scanned,
            "is_unreadable": is_unreadable,
            "failure_reason": page_failure_reasons.get(page_num),
        })

    if newly_ocrd:
        _save_ocr_cache_snapshot(cache_file, resolved_hash, file_path.name, total_pages, cached_ocr_pages)

    text_layer_pages = sum(1 for p in pages_data if not p["is_ocr"] and not p["is_unreadable"] and p["char_count"] >= 30)
    ocr_pages = sum(1 for p in pages_data if p["is_ocr"] and not p["is_unreadable"])
    unreadable_pages = sum(1 for p in pages_data if p["is_unreadable"])
    chars_extracted = sum(p["char_count"] for p in pages_data)
    pages_read_final = sum(1 for p in pages_data if p["char_count"] > 0 or not p["is_ocr"] or p["is_unreadable"])

    return {
        "file_hash": resolved_hash,
        "pages": pages_data,
        "total_pages": total_pages,
        "scanned_pages": scanned_pages,
        "timed_out_pages": timed_out_pages,
        "timed_out_partial": timed_out_partial,
        "timeout_message": overall_timeout_msg,
        "is_partial": len(scanned_pages) > 0 or timed_out_partial,
        "pages_read": pages_read_final,
        "text_layer_pages": text_layer_pages,
        "ocr_pages": ocr_pages,
        "unreadable_pages": unreadable_pages,
        "chars_extracted": chars_extracted,
        "timing_stats": timing_stats,
    }


def extract_text_from_pptx(file_path: Path) -> List[Dict[str, Any]]:
    """Extracts slide text, tables, and speaker notes from PPTX (backwards compatible)."""
    detailed = extract_pptx_detailed(file_path)
    return detailed["slides"]


def extract_pptx_detailed(file_path: Path) -> Dict[str, Any]:
    """Extracts slide text, tables, and speaker notes from PPTX with detailed metadata."""
    prs = pptx.Presentation(str(file_path))
    slides_data = []

    for slide_idx, slide in enumerate(prs.slides):
        slide_texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    t = paragraph.text.strip()
                    if t:
                        slide_texts.append(t)
            if shape.has_table:
                for row in shape.table.rows:
                    row_texts = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_texts:
                        slide_texts.append(" | ".join(row_texts))

        notes_text = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()

        combined = "\n".join(slide_texts)
        if notes_text:
            combined += f"\n[Notes: {notes_text}]"

        clean_t = clean_extracted_text(combined.strip())
        is_unreadable = len(clean_t) < 15

        slides_data.append({
            "slide_num": slide_idx + 1,
            "text": clean_t,
            "has_notes": bool(notes_text),
            "char_count": len(clean_t),
            "is_ocr": False,
            "is_scanned": False,
            "is_unreadable": is_unreadable,
        })

    total_slides = len(slides_data)
    unreadable = sum(1 for s in slides_data if s["is_unreadable"])
    chars_extracted = sum(s["char_count"] for s in slides_data)

    return {
        "slides": slides_data,
        "pages": slides_data,
        "total_slides": total_slides,
        "total_pages": total_slides,
        "scanned_pages": [],
        "is_partial": False,
        "pages_read": total_slides,
        "text_layer_pages": total_slides - unreadable,
        "ocr_pages": 0,
        "unreadable_pages": unreadable,
        "chars_extracted": chars_extracted,
    }


def consolidate_modules(slice_results: List[Tuple[int, int, Dict[str, Any]]], target_modules_count: int = 5) -> List[Dict[str, Any]]:
    """Consolidates document slice outputs into 2 to 5 high-level course modules."""
    if not slice_results:
        return []

    total_slices = len(slice_results)
    num_mods = min(target_modules_count, total_slices)
    slices_per_mod = max(1, total_slices // num_mods)

    modules = []
    current_slice_idx = 0
    for mod_idx in range(1, num_mods + 1):
        if mod_idx == num_mods:
            mod_slices = slice_results[current_slice_idx:]
        else:
            mod_slices = slice_results[current_slice_idx : current_slice_idx + slices_per_mod]
            current_slice_idx += slices_per_mod

        if not mod_slices:
            continue

        first_s_data = mod_slices[0][2] if isinstance(mod_slices[0][2], dict) else {}
        first_title = first_s_data.get("module_title", f"Module {mod_idx}")
        title = first_title.split(":")[0] if ":" in first_title else first_title
        title = re.sub(r"^(?:Module|Unit|Chapter)\s*\d+[\s:\-_]*", "", title, flags=re.IGNORECASE).strip()

        topics_dict: Dict[str, set] = {}
        all_ctypes = set()
        for _, _, s_data in mod_slices:
            if not isinstance(s_data, dict):
                continue
            for ct in s_data.get("content_types", []):
                all_ctypes.add(ct)
            for t in s_data.get("topics", []):
                if isinstance(t, str):
                    t_name = t.strip()
                    t_pages = []
                elif isinstance(t, dict):
                    t_name = str(t.get("name", "")).strip()
                    t_pages = t.get("pages", []) or []
                else:
                    continue
                if t_name:
                    if t_name not in topics_dict:
                        topics_dict[t_name] = set(t_pages)
                    else:
                        topics_dict[t_name].update(t_pages)

        topics_list = [
            {"name": name, "pages": sorted(list(pages))}
            for name, pages in topics_dict.items()
        ]
        topic_names = [t["name"] for t in topics_list]

        modules.append({
            "module_number": str(mod_idx),
            "title": f"Module {mod_idx}: {title}",
            "topics": topic_names,
            "detailed_topics": topics_list,
            "content_types": sorted(list(all_ctypes)) or ["definitions"],
            "confidence": 0.95,
            "low_confidence": False,
        })

    return modules


def analyze_document_with_groq(
    pages_or_slides: List[Dict[str, Any]],
    file_type: str,
    course_name: str = "",
    on_progress: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Analyzes whole document text using Groq to extract authentic modules,
    topics with source page numbers, and pedagogical content types.
    Strictly forbids any hardcoded fallback strings.
    """
    readable_pages = [p for p in pages_or_slides if len(p.get("text", "").strip()) >= 30]
    if not readable_pages:
        raise ValueError(
            "Document extraction failed: No readable text could be extracted from the uploaded file."
        )

    # Slice document dynamically (capped at 6 balanced slices <= 14000 chars for fast parallel analysis even on 100p+ PDFs)
    total_readable_chars = sum(len(p["text"]) for p in readable_pages)
    slice_budget = max(7500, min(14000, max(1, total_readable_chars // 6)))
    slices = []
    cur_slice = []
    cur_chars = 0
    for p in readable_pages:
        p_len = len(p["text"])
        if cur_chars + p_len > slice_budget and cur_slice and len(slices) < 5:
            slices.append(cur_slice)
            cur_slice = [p]
            cur_chars = p_len
        else:
            cur_slice.append(p)
            cur_chars += p_len
    if cur_slice:
        slices.append(cur_slice)

    slice_results: List[Tuple[int, int, Dict[str, Any]]] = []
    llm_call_timings: List[Dict[str, Any]] = []
    t_llm_start_all = time.time()

    system_prompt = (
        "You are an expert university curriculum analyst. Analyze the following academic document excerpt "
        "and extract its high-level thematic module title, key topics (with source page numbers), and detected pedagogical content types. "
        "Output MUST be valid JSON adhering strictly to the schema:\n"
        "{\n"
        '  "module_title": "Descriptive title of the thematic unit or module covering this section",\n'
        '  "topics": [\n'
        '    {"name": "Specific technical topic", "pages": [page_numbers]}\n'
        "  ],\n"
        '  "content_types": ["definitions", "formulas", "numerical_problems", "diagrams", "case_studies", "derivations", "examples"]\n'
        "}"
    )

    if getattr(settings, "GROQ_API_KEY", None):
        max_llm_workers = max(1, min(len(slices), 6))
        slice_tasks = [(i, s) for i, s in enumerate(slices)]

        def _analyze_single_slice(task):
            idx, s = task
            pnums = [p.get("page_num") or p.get("slide_num", 1) for p in s]
            doc_part = "\n\n".join([
                f"--- Page {p.get('page_num') or p.get('slide_num', 1)} ---\n{p['text']}"
                for p in s
            ])
            user_prompt = f"Document Excerpt (Pages {min(pnums)}-{max(pnums)}):\n\n{doc_part}"
            purpose = f"Extract modules, topics, and content types for pages {min(pnums)} to {max(pnums)}"
            input_chars = len(system_prompt) + len(user_prompt)

            t_call_start = time.time()
            parsed_json = None
            try:
                response = request_groq_completion(
                    model=settings.GROQ_MODEL,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    json_mode=True,
                    temperature=0.1,
                )
                call_sec = time.time() - t_call_start
                try:
                    parsed_json = _parse_json_object(response.choices[0].message.content)
                except Exception:
                    parsed_json = None
            except Exception as e:
                logger.error(f"Groq analysis call failed for slice {idx+1}: {e}")
                call_sec = time.time() - t_call_start

            call_timing = {
                "slice": idx + 1,
                "pages": f"{min(pnums)}-{max(pnums)}",
                "chars": input_chars,
                "seconds": round(call_sec, 3),
            }
            return (idx, min(pnums), max(pnums), parsed_json, call_timing)

        from concurrent.futures import ThreadPoolExecutor, as_completed
        completed_slices = 0
        total_slices = len(slice_tasks)
        t_slices_start = time.time()
        raw_results = []

        with ThreadPoolExecutor(max_workers=max_llm_workers) as executor:
            future_to_task = {executor.submit(_analyze_single_slice, t): t for t in slice_tasks}
            for future in as_completed(future_to_task):
                completed_slices += 1
                try:
                    res = future.result()
                    raw_results.append(res)
                except Exception as exc:
                    logger.error(f"Slice LLM error: {exc}")
                if on_progress:
                    elapsed = time.time() - t_slices_start
                    avg_c = elapsed / completed_slices
                    rem = int((total_slices - completed_slices) * avg_c)
                    rem_str = f"est. {rem}s left" if rem > 0 else "finishing"
                    on_progress(completed_slices, total_slices, f"Analysis {completed_slices}/{total_slices} chunks ({rem_str})")

        raw_results.sort(key=lambda r: r[0])
        for idx, min_p, max_p, p_json, c_timing in raw_results:
            llm_call_timings.append(c_timing)
            if p_json:
                slice_results.append((min_p, max_p, p_json))

    llm_total_seconds = time.time() - t_llm_start_all

    # Fallback to heading extraction ONLY if Groq was unavailable or produced no slices
    if not slice_results:
        hierarchy = extract_hierarchy_from_text(readable_pages, file_type, course_name=course_name)
        hierarchy["llm_timing"] = {
            "llm_calls_total_seconds": round(llm_total_seconds, 3),
            "llm_calls_detail": llm_call_timings,
        }
        return hierarchy

    modules = consolidate_modules(slice_results, target_modules_count=5)
    if not modules:
        raise ValueError("Document analysis failed: Could not determine course modules from extracted text.")

    return {
        "modules": modules,
        "total_modules": len(modules),
        "has_low_confidence": False,
        "llm_timing": {
            "llm_calls_total_seconds": round(llm_total_seconds, 3),
            "llm_calls_detail": llm_call_timings,
        },
    }


def extract_hierarchy_from_text(
    pages_or_slides: List[Dict[str, Any]],
    file_type: str,
    course_name: str = "",
) -> Dict[str, Any]:
    """
    Extracts modules and topics strictly from extracted text headings.
    NEVER introduces hardcoded fake topics.
    """
    full_text = "\n\n".join([p["text"] for p in pages_or_slides if p.get("text")])

    mod_pattern = re.compile(
        r"(?:^|\n)\s*(?:Module|Chapter|Unit)\s*([0-9IVX]+)[\s:.\-_]+([^\n\r]+)",
        re.IGNORECASE,
    )
    matches = mod_pattern.findall(full_text)

    modules_dict: Dict[str, Dict[str, Any]] = {}

    if matches:
        for m_num, m_title in matches:
            clean_num = m_num.strip().upper()
            clean_title = m_title.strip()
            clean_title = re.sub(r"\(.*?\)", "", clean_title).strip()
            if len(clean_title) > 2 and clean_num not in modules_dict:
                modules_dict[clean_num] = {
                    "module_number": clean_num,
                    "title": f"Module {clean_num}: {clean_title}",
                    "topics": [],
                    "content_types": set(),
                    "confidence": 0.92,
                    "low_confidence": False,
                }

    if not modules_dict:
        extracted_headings = []
        for item in pages_or_slides:
            lines = [l.strip() for l in item["text"].split("\n") if l.strip()]
            if lines:
                first_line = lines[0]
                if 3 < len(first_line) < 70 and not first_line.endswith("."):
                    if first_line not in extracted_headings:
                        extracted_headings.append(first_line)

        if extracted_headings:
            cluster_size = max(1, len(extracted_headings) // 4)
            cluster_idx = 1
            for i in range(0, min(len(extracted_headings), 24), cluster_size):
                chunk_headings = extracted_headings[i : i + cluster_size]
                if chunk_headings:
                    m_key = str(cluster_idx)
                    modules_dict[m_key] = {
                        "module_number": m_key,
                        "title": f"Module {m_key}: {chunk_headings[0]}",
                        "topics": chunk_headings[1:] if len(chunk_headings) > 1 else [chunk_headings[0]],
                        "content_types": set(),
                        "confidence": 0.65,
                        "low_confidence": False,
                    }
                    cluster_idx += 1
        else:
            raise ValueError(
                "Document extraction failed: No structure or headings could be extracted from the uploaded file."
            )

    modules_list = list(modules_dict.values())
    for item in pages_or_slides:
        t = item["text"]
        if not t:
            continue
        ctypes = classify_content_types(t)
        matched_mod = None
        for mod in modules_list:
            if mod["title"].lower() in t.lower() or f"module {mod['module_number']}".lower() in t.lower():
                matched_mod = mod
                break
        if not matched_mod and modules_list:
            pos = item.get("page_num") or item.get("slide_num", 1)
            prop_idx = min(len(modules_list) - 1, int((pos - 1) / max(1, len(pages_or_slides)) * len(modules_list)))
            matched_mod = modules_list[prop_idx]

        if matched_mod:
            for ct in ctypes:
                matched_mod["content_types"].add(ct)
            sub_matches = re.findall(r"(?:^|\n)\s*[•\-\*0-9.]+\s*([A-Z][A-Za-z0-9\s,\-_]{4,55})", t)
            for sm in sub_matches[:3]:
                clean_sm = sm.strip()
                if clean_sm not in matched_mod["topics"] and len(matched_mod["topics"]) < 6:
                    matched_mod["topics"].append(clean_sm)

    final_modules = []
    for mod in modules_list:
        final_modules.append({
            "module_number": mod["module_number"],
            "title": mod["title"],
            "topics": mod["topics"][:8],
            "content_types": sorted(list(mod["content_types"])) or ["definitions"],
            "confidence": mod["confidence"],
            "low_confidence": mod["low_confidence"],
        })

    return {
        "modules": final_modules,
        "total_modules": len(final_modules),
        "has_low_confidence": any(m["low_confidence"] for m in final_modules),
    }


def build_chunks_from_pages(
    pages_or_slides: List[Dict[str, Any]],
    hierarchy: Dict[str, Any],
    filename: str,
    modules: Optional[List[str]] = None,
    session_id: Optional[str] = None,
    course_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Builds module-tagged searchable chunks from extracted pages/slides."""
    chunks: List[Dict[str, Any]] = []
    chunk_id = 1
    modules_list = hierarchy.get("modules") or []

    for item in pages_or_slides:
        t = item.get("text", "")
        if not t:
            continue

        ctypes = classify_content_types(t)
        pos = item.get("page_num") or item.get("slide_num", 1)
        item_type = "page" if "page_num" in item else "slide"

        matched_mod_num = "1"
        matched_mod_title = modules_list[0]["title"] if modules_list else "Module 1"
        matched_topic = ""

        for m in modules_list:
            for dt in m.get("detailed_topics", []):
                if isinstance(dt, dict) and pos in (dt.get("pages") or []):
                    matched_mod_num = m["module_number"]
                    matched_mod_title = m["title"]
                    matched_topic = dt.get("name", "")
                    break
            if matched_topic:
                break

        if not matched_topic:
            for m in modules_list:
                if m["title"].lower() in t.lower() or f"module {m['module_number']}".lower() in t.lower():
                    matched_mod_num = m["module_number"]
                    matched_mod_title = m["title"]
                    matched_topic = m["topics"][0] if m.get("topics") else m["title"]
                    break

        if not matched_topic and modules_list:
            prop_idx = min(len(modules_list) - 1, int((pos - 1) / max(1, len(pages_or_slides)) * len(modules_list)))
            matched_mod_num = modules_list[prop_idx]["module_number"]
            matched_mod_title = modules_list[prop_idx]["title"]
            matched_topic = modules_list[prop_idx]["topics"][0] if modules_list[prop_idx].get("topics") else modules_list[prop_idx]["title"]

        chunks.append({
            "chunk_id": chunk_id,
            "session_id": session_id or "",
            "course_id": str(course_id) if course_id else "",
            "page_or_slide": pos,
            "type": item_type,
            "text": t,
            "module_no": matched_mod_num,
            "module": matched_mod_title,
            "modules": [matched_mod_title] if not modules else modules,
            "topic": matched_topic,
            "content_types": ctypes,
            "filename": filename,
        })
        chunk_id += 1
    return chunks


def build_partial_material_result(
    partial_snapshot: Dict[str, Any],
    file_type: str,
    filename: str,
    *,
    session_id: Optional[str] = None,
    course_id: Optional[str] = None,
    course_name: str = "",
) -> Optional[Dict[str, Any]]:
    """Turns a partial page snapshot into usable chunks + heading modules when extraction is cancelled."""
    pages = partial_snapshot.get("pages") or []
    readable = [p for p in pages if len((p.get("text") or "").strip()) >= 30]
    if not readable:
        return None
    try:
        hierarchy = extract_hierarchy_from_text(readable, file_type, course_name=course_name)
    except Exception:
        hierarchy = {
            "modules": [
                {
                    "module_number": "1",
                    "title": f"Module 1: {course_name or Path(filename).stem}",
                    "topics": [Path(filename).stem],
                    "content_types": ["definitions"],
                    "confidence": 0.5,
                    "low_confidence": True,
                }
            ],
            "total_modules": 1,
            "has_low_confidence": True,
        }
    chunks = build_chunks_from_pages(
        pages, hierarchy, filename, session_id=session_id, course_id=course_id
    )
    return {
        "chunks": chunks,
        "hierarchy": hierarchy,
        "analysis_details": {
            "pages_read": partial_snapshot.get("pages_read", len(pages)),
            "text_layer_pages": partial_snapshot.get("text_layer_pages", 0),
            "ocr_pages": partial_snapshot.get("ocr_pages", 0),
            "unreadable_pages": partial_snapshot.get("unreadable_pages", 0),
            "chars_extracted": partial_snapshot.get("chars_extracted", 0),
            "chunks_count": len(chunks),
            "detected_modules": hierarchy.get("modules") or [],
        },
        "scanned_pages": partial_snapshot.get("scanned_pages") or [],
        "status": "partial",
        "is_partial": True,
        "extracted_text": "\n\n".join([c["text"] for c in chunks[:10]]),
        "total_items": partial_snapshot.get("total_pages", len(pages)),
    }


def process_material_file(
    file_path: Path,
    file_type: str,
    modules: Optional[List[str]] = None,
    session_id: Optional[str] = None,
    course_id: Optional[str] = None,
    course_name: str = "",
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    *,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    per_page_timeout: Optional[float] = None,
    overall_timeout: Optional[float] = None,
    allow_cache: bool = True,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Extracts text, builds structured hierarchy, tags content types,
    caches full extraction result by file SHA-256 hash, and returns session-isolated
    chunks with full timing & progress telemetry.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Uploaded file not found: {file_path}")

    t_process_start = time.time()
    suffix = file_path.suffix.lower()
    if suffix not in (".pdf", ".pptx", ".ppt"):
        raise ValueError(f"Unsupported file extension: {suffix}. Supported formats: PDF, PPTX, PPT.")

    file_hash = _compute_file_sha256(file_path)
    ext_cache_dir = get_extraction_cache_dir()
    ext_cache_file = ext_cache_dir / f"{file_hash}_{file_type}.json"

    if allow_cache and not force_refresh and ext_cache_file.exists():
        try:
            cached_payload = json.loads(ext_cache_file.read_text(encoding="utf-8"))
            cached_chunks = cached_payload.get("chunks") or []
            cached_hierarchy = cached_payload.get("hierarchy") or {}
            cached_details = dict(cached_payload.get("analysis_details") or {})
            if cached_chunks and isinstance(cached_hierarchy, dict):
                restamped_chunks = []
                for c in cached_chunks:
                    c_copy = dict(c)
                    c_copy["session_id"] = session_id or ""
                    c_copy["course_id"] = str(course_id) if course_id else ""
                    c_copy["filename"] = file_path.name
                    restamped_chunks.append(c_copy)
                total_it = int(cached_payload.get("total_items") or len(restamped_chunks))
                cached_details["from_cache"] = True
                cached_details["cache_hit_seconds"] = round(time.time() - t_process_start, 4)
                if on_progress:
                    on_progress(total_it, total_it, f"Loaded instant cache ({total_it} pages, {cached_details.get('chars_extracted', 0):,} chars)")
                if on_event:
                    on_event({
                        "stage": cached_payload.get("status", "complete"),
                        "message": f"Loaded cached extraction for {file_path.name}",
                        "percent": 100,
                        "pages_read": cached_details.get("pages_read", total_it),
                        "total_pages": total_it,
                        "text_layer_pages": cached_details.get("text_layer_pages", 0),
                        "ocr_pages": cached_details.get("ocr_pages", 0),
                        "unreadable_pages": cached_details.get("unreadable_pages", 0),
                        "chars_extracted": cached_details.get("chars_extracted", 0),
                        "chunks_count": len(restamped_chunks),
                        "eta_seconds": 0,
                        "from_cache": True,
                    })
                return {
                    "file_hash": file_hash,
                    "from_cache": True,
                    "chunks": restamped_chunks,
                    "hierarchy": cached_hierarchy,
                    "analysis_details": cached_details,
                    "scanned_pages": cached_payload.get("scanned_pages") or [],
                    "status": cached_payload.get("status", "complete"),
                    "is_partial": bool(cached_payload.get("is_partial")),
                    "extracted_text": cached_payload.get("extracted_text") or "",
                    "total_items": total_it,
                    "timing_breakdown": {
                        **(cached_details.get("timing_breakdown") or {}),
                        "from_cache": True,
                        "total_elapsed_seconds": round(time.time() - t_process_start, 4),
                    },
                }
        except Exception as exc:
            logger.warning(f"Failed to read extraction cache {ext_cache_file}: {exc}")

    scanned_pages: List[int] = []
    is_partial = False
    pages_or_slides: List[Dict[str, Any]] = []
    timing_stats: Dict[str, Any] = {}
    timeout_message: Optional[str] = None

    if suffix == ".pdf":
        detailed_pdf = extract_pdf_detailed(
            file_path,
            on_progress=on_progress,
            on_event=on_event,
            cancel_check=cancel_check,
            per_page_timeout=per_page_timeout,
            overall_timeout=overall_timeout,
            file_hash=file_hash,
            file_type=file_type,
            course_name=course_name,
        )
        pages_or_slides = detailed_pdf["pages"]
        scanned_pages = detailed_pdf["scanned_pages"]
        is_partial = detailed_pdf["is_partial"]
        pages_read = detailed_pdf["pages_read"]
        text_layer_pages = detailed_pdf["text_layer_pages"]
        ocr_pages = detailed_pdf["ocr_pages"]
        unreadable_pages = detailed_pdf["unreadable_pages"]
        chars_extracted = detailed_pdf["chars_extracted"]
        timing_stats = detailed_pdf.get("timing_stats", {})
        timeout_message = detailed_pdf.get("timeout_message")
    else:
        detailed_pptx = extract_pptx_detailed(file_path)
        pages_or_slides = detailed_pptx["slides"]
        scanned_pages = detailed_pptx["scanned_pages"]
        is_partial = detailed_pptx["is_partial"]
        pages_read = detailed_pptx["pages_read"]
        text_layer_pages = detailed_pptx["text_layer_pages"]
        ocr_pages = detailed_pptx["ocr_pages"]
        unreadable_pages = detailed_pptx["unreadable_pages"]
        chars_extracted = detailed_pptx["chars_extracted"]
        timing_stats = detailed_pptx.get("timing_stats", {})
        if on_event:
            on_event({
                "stage": "extracting",
                "message": f"Extracted {pages_read} slides from {file_path.name}",
                "percent": 60,
                "pages_read": pages_read,
                "total_pages": len(pages_or_slides),
                "text_layer_pages": text_layer_pages,
                "ocr_pages": 0,
                "unreadable_pages": unreadable_pages,
                "chars_extracted": chars_extracted,
                "eta_seconds": 0,
            })

    if cancel_check and cancel_check():
        partial_snap = {
            "file_hash": file_hash,
            "pages": pages_or_slides,
            "total_pages": len(pages_or_slides),
            "scanned_pages": scanned_pages,
            "pages_read": pages_read,
            "text_layer_pages": text_layer_pages,
            "ocr_pages": ocr_pages,
            "unreadable_pages": unreadable_pages,
            "chars_extracted": chars_extracted,
        }
        raise ExtractionCancelledError("Extraction cancelled by user.", partial_snap)

    if on_event:
        on_event({
            "stage": "analyzing",
            "message": f"Detecting modules & topics across {pages_read} pages...",
            "percent": 70,
            "pages_read": pages_read,
            "total_pages": len(pages_or_slides),
            "text_layer_pages": text_layer_pages,
            "ocr_pages": ocr_pages,
            "unreadable_pages": unreadable_pages,
            "chars_extracted": chars_extracted,
        })

    # Grounded hierarchy analysis using extracted readable pages
    hierarchy = analyze_document_with_groq(pages_or_slides, file_type, course_name=course_name, on_progress=on_progress)
    llm_timing = hierarchy.get("llm_timing", {})

    t_merge_start = time.time()
    modules_list = hierarchy["modules"]
    chunks = build_chunks_from_pages(
        pages_or_slides,
        hierarchy,
        file_path.name,
        modules=modules,
        session_id=session_id,
        course_id=course_id,
    )

    merging_seconds = round(time.time() - t_merge_start, 3)
    text_summary = "\n\n".join([c["text"] for c in chunks[:10]])
    status = "partial" if is_partial else ("complete" if chunks else "error")

    timing_breakdown = {
        "filename": file_path.name,
        "total_pages": len(pages_or_slides),
        "text_extraction_seconds": round(timing_stats.get("text_extraction_seconds", 0.0), 3),
        "page_rendering_seconds": round(timing_stats.get("page_rendering_seconds", 0.0), 3),
        "ocr_total_seconds": round(timing_stats.get("ocr_total_seconds", 0.0), 3),
        "ocr_avg_per_page_seconds": round(timing_stats.get("ocr_total_seconds", 0.0) / max(1, timing_stats.get("ocr_pages_count", 0)), 3) if timing_stats.get("ocr_pages_count", 0) else 0.0,
        "ocr_pages_count": timing_stats.get("ocr_pages_count", 0),
        "cleaning_seconds": round(timing_stats.get("cleaning_seconds", 0.0), 3),
        "llm_calls_total_seconds": round(llm_timing.get("llm_calls_total_seconds", 0.0), 3),
        "llm_calls_detail": llm_timing.get("llm_calls_detail", []),
        "merging_seconds": merging_seconds,
        "saving_seconds": 0.0,
        "total_elapsed_seconds": round(time.time() - t_process_start, 3),
    }
    print(format_timing_breakdown(timing_breakdown), flush=True)

    analysis_details = {
        "pages_read": pages_read,
        "text_layer_pages": text_layer_pages,
        "ocr_pages": ocr_pages,
        "unreadable_pages": unreadable_pages,
        "chars_extracted": chars_extracted,
        "chunks_count": len(chunks),
        "detected_modules": modules_list,
        "timing_breakdown": timing_breakdown,
        "from_cache": False,
        "timeout_message": timeout_message,
    }

    result_payload = {
        "file_hash": file_hash,
        "from_cache": False,
        "chunks": chunks,
        "hierarchy": hierarchy,
        "analysis_details": analysis_details,
        "scanned_pages": scanned_pages,
        "status": status,
        "is_partial": is_partial,
        "extracted_text": text_summary,
        "total_items": len(pages_or_slides),
        "timing_breakdown": timing_breakdown,
    }

    # Cache full extraction + modules by file hash when we finished normally (not partial timeout)
    if allow_cache and chunks and not detailed_pdf_timed_out(detailed_pdf if suffix == ".pdf" else None):
        try:
            _atomic_write_json(ext_cache_file, {
                "file_hash": file_hash,
                "filename": file_path.name,
                "status": status,
                "is_partial": is_partial,
                "total_items": len(pages_or_slides),
                "scanned_pages": scanned_pages,
                "extracted_text": text_summary,
                "hierarchy": hierarchy,
                "analysis_details": analysis_details,
                "chunks": chunks,
            })
        except Exception as exc:
            logger.warning(f"Failed to write extraction cache {ext_cache_file}: {exc}")

    return result_payload


def detailed_pdf_timed_out(detailed_pdf: Optional[Dict[str, Any]]) -> bool:
    return bool(detailed_pdf and (detailed_pdf.get("timed_out_partial") or detailed_pdf.get("timed_out_pages")))


def search_chunks(
    chunks: List[Dict[str, Any]],
    query_terms: List[str],
    target_module: Optional[str] = None,
    session_id: Optional[str] = None,
    target_content_type: Optional[str] = None,
    preferred_pages: Optional[List[int]] = None,
    top_k: int = 4,
    min_score_threshold: float = 1.0,
    allowed_material_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Ranks chunks based on term matching, module tagging, session isolation, preferred pages, and content type.
    Strictly enforces session and allowed_material_ids scoping. Never returns unrelated chunks with score < min_score_threshold.
    """
    scored = []
    
    STOPWORDS = {
        "the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "for",
        "with", "by", "from", "as", "is", "are", "was", "were", "be", "been",
        "this", "that", "these", "those", "what", "which", "how", "why", "when"
    }
    phrases = [qt.strip().lower() for qt in query_terms if qt and len(qt.strip()) > 2]
    q_words: set[str] = set()
    for qt in query_terms:
        if not qt:
            continue
        words = re.findall(r"[a-zA-Z0-9_\-\.]+", qt.lower())
        for w in words:
            if len(w) > 2 and w not in STOPWORDS:
                q_words.add(w)

    pref_pages_set = set(preferred_pages or [])

    for c in chunks:
        # Enforce material_id isolation if specified
        if allowed_material_ids and c.get("material_id") and str(c.get("material_id")) not in allowed_material_ids:
            continue

        # Enforce session isolation ONLY when material_id is unassigned and session_id is provided
        if not allowed_material_ids and session_id and not c.get("material_id") and c.get("session_id") and c.get("session_id") != session_id:
            continue

        score = 0
        c_text = c.get("text", "").lower()
        c_topic = str(c.get("topic", "")).lower()
        c_mod_no = str(c.get("module_no", "")).lower()
        c_page = c.get("page_or_slide") or c.get("page")
        c_mods = [str(m).lower() for m in c.get("modules", [])]
        if c.get("module"):
            c_mods.append(str(c["module"]).lower())

        # Preferred pages bonus: high priority for pages recorded during analysis for this topic
        if pref_pages_set and c_page in pref_pages_set:
            score += 40

        # Exact phrase match in topic or text
        for phr in phrases:
            if phr in c_topic:
                score += 30
            if phr in c_text:
                score += 20

        # Sub-word match
        term_matched = False
        for qw in q_words:
            if qw in c_topic:
                score += 10
                term_matched = True
            if qw in c_text:
                score += 3 + min(8, c_text.count(qw) * 2)
                term_matched = True

        # Module match bonus ONLY if there is at least some topical match or preferred page or no query words
        if target_module:
            tm_str = str(target_module).lower()
            if tm_str == c_mod_no or any(tm_str in m for m in c_mods):
                if term_matched or (pref_pages_set and c_page in pref_pages_set) or not q_words:
                    score += 15

        # Content type match bonus
        if target_content_type and target_content_type.lower() in [ct.lower() for ct in c.get("content_types", [])]:
            score += 5

        # Only return chunks meeting or exceeding the minimum score threshold
        if score >= min_score_threshold:
            scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:top_k]]


