import hashlib
import io
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
import pymupdf  # PyMuPDF
import pptx     # python-pptx

from app.core.config import settings
from app.agents.base import request_groq_completion, _parse_json_object

logger = logging.getLogger(__name__)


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
    """Returns directory path for caching OCR results by file SHA-256 hash."""
    for cand in [Path("storage/ocr_cache"), Path("backend/storage/ocr_cache"), Path(__file__).resolve().parent.parent.parent / "storage" / "ocr_cache"]:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            return cand
        except Exception:
            pass
    fallback = Path("storage/ocr_cache")
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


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


def _ocr_worker_init():
    """Initializes RapidOCR once per worker process with bounded thread count."""
    global _worker_ocr
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    try:
        from rapidocr_onnxruntime import RapidOCR
        _worker_ocr = RapidOCR()
    except Exception as e:
        logger.error(f"RapidOCR initialization failed in worker: {e}")


def _ocr_page_worker_task(task_args: Tuple[str, int, int]) -> Tuple[int, str, float, float]:
    """
    Renders page at specified DPI (150) grayscale, crops whitespace margins,
    and runs RapidOCR. Returns (page_num, raw_ocr_text, render_time, ocr_time).
    """
    file_path_str, page_num, dpi = task_args
    global _worker_ocr
    if _worker_ocr is None:
        _ocr_worker_init()

    t_render = 0.0
    t_ocr = 0.0
    ocr_text = ""
    try:
        doc = pymupdf.open(file_path_str)
        page = doc[page_num - 1]

        # Skip blank pages with no text, drawings, or images
        raw_t = page.get_text("text").strip()
        if not raw_t and not page.get_images() and not page.get_drawings():
            doc.close()
            return page_num, "", 0.0, 0.0

        t_r_start = time.time()
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        doc.close()

        png_bytes = pix.tobytes("png")
        try:
            from PIL import Image, ImageChops
            im = Image.open(io.BytesIO(png_bytes))
            inv = ImageChops.invert(im)
            bbox = inv.getbbox()
            if not bbox:
                # Fully blank image with no visible markings
                return page_num, "", time.time() - t_r_start, 0.0
            if bbox != (0, 0, im.width, im.height):
                im = im.crop(bbox)
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                png_bytes = buf.getvalue()
        except Exception:
            pass

        t_render = time.time() - t_r_start

        if _worker_ocr is not None:
            t_o_start = time.time()
            ocr_res, _ = _worker_ocr(png_bytes)
            t_ocr = time.time() - t_o_start
            if ocr_res:
                lines = [line[1] for line in ocr_res if line and len(line) > 1]
                ocr_text = "\n".join(lines)
    except Exception as e:
        logger.error(f"Worker OCR error on page {page_num}: {e}")

    return page_num, ocr_text, t_render, t_ocr


def extract_text_from_pdf(file_path: Path) -> List[Dict[str, Any]]:
    """Extracts text page by page from PDF using PyMuPDF (backwards compatible)."""
    detailed = extract_pdf_detailed(file_path)
    return detailed["pages"]


def extract_pdf_detailed(
    file_path: Path,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Extracts text page by page from PDF.
    - Fast text-layer check: pages with >= 30 chars use native text layer directly.
    - OCR Cache: instantaneous load for already-analyzed pages (file hash + page num).
    - Blank skipping: pure-image or blank pages with no text content skipped.
    - Parallel OCR: runs across CPU cores minus 1 at 150 DPI grayscale with single model loading per worker.
    - Live progress callback with real completion counts and time estimate.
    """
    file_path = Path(file_path)
    file_bytes = file_path.read_bytes()
    file_hash = hashlib.sha256(file_bytes).hexdigest()

    cache_dir = get_ocr_cache_dir()
    cache_file = cache_dir / f"{file_hash}.json"
    cached_ocr_pages: Dict[int, str] = {}

    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                c_data = json.load(f)
                for cp in c_data.get("pages", []):
                    cached_ocr_pages[cp["page_num"]] = cp.get("ocr_text") or cp.get("text") or ""
        except Exception as e:
            logger.warning(f"Failed to read OCR cache {cache_file}: {e}")

    doc = pymupdf.open(str(file_path))
    total_pages = len(doc)
    pages_raw = []
    pages_needing_ocr = []

    timing_stats = {
        "text_extraction_seconds": 0.0,
        "page_rendering_seconds": 0.0,
        "ocr_total_seconds": 0.0,
        "ocr_pages_count": 0,
        "cleaning_seconds": 0.0,
    }

    t_ext_start = time.time()
    for page_idx in range(total_pages):
        page = doc[page_idx]
        page_num = page_idx + 1
        raw_text = page.get_text("text").strip()

        # Check if text layer is sufficient (>= 30 chars)
        if len(raw_text) >= 30:
            pages_raw.append((page_num, raw_text, False, False))  # (num, text, is_ocr, is_blank)
        elif page_num in cached_ocr_pages:
            pages_raw.append((page_num, cached_ocr_pages[page_num], True, False))
        else:
            # Check if pure blank page
            is_blank = (not raw_text and not page.get_images() and not page.get_drawings())
            if is_blank:
                pages_raw.append((page_num, "", False, True))
            else:
                pages_needing_ocr.append(page_num)
                pages_raw.append((page_num, None, True, False))

    doc.close()
    timing_stats["text_extraction_seconds"] += time.time() - t_ext_start

    # If some pages need OCR, run them in parallel
    newly_ocrd = False
    if pages_needing_ocr:
        max_workers = max(1, min((os.cpu_count() or 4) - 1, 8))
        logger.info(f"Running parallel OCR for {len(pages_needing_ocr)} pages with {max_workers} workers at 150 DPI grayscale...")

        tasks = [(str(file_path), p_num, 150) for p_num in pages_needing_ocr]
        completed_ocr = 0
        total_ocr = len(pages_needing_ocr)
        t_ocr_batch_start = time.time()

        from concurrent.futures import ProcessPoolExecutor, as_completed
        with ProcessPoolExecutor(max_workers=max_workers, initializer=_ocr_worker_init) as executor:
            future_to_page = {executor.submit(_ocr_page_worker_task, t): t[1] for t in tasks}
            for future in as_completed(future_to_page):
                p_num = future_to_page[future]
                completed_ocr += 1
                try:
                    _, ocr_text, t_render, t_ocr = future.result()
                    cached_ocr_pages[p_num] = ocr_text
                    timing_stats["page_rendering_seconds"] += t_render
                    timing_stats["ocr_total_seconds"] += t_ocr
                    timing_stats["ocr_pages_count"] += 1
                    newly_ocrd = True
                except Exception as exc:
                    logger.error(f"OCR page {p_num} generated exception: {exc}")
                    cached_ocr_pages[p_num] = ""

                # Estimate remaining time
                elapsed_batch = time.time() - t_ocr_batch_start
                avg_time = elapsed_batch / completed_ocr
                rem_sec = int((total_ocr - completed_ocr) * avg_time)
                if on_progress:
                    est_str = f"est. {rem_sec}s left" if rem_sec > 0 else "finishing"
                    on_progress(completed_ocr, total_ocr, f"OCR {completed_ocr}/{total_ocr} pages ({est_str})")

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
        })

    # Save cache if we newly OCR'd pages
    if newly_ocrd:
        try:
            cache_payload = {
                "file_hash": file_hash,
                "filename": file_path.name,
                "total_pages": len(pages_data),
                "pages": [
                    {
                        "page_num": p["page_num"],
                        "ocr_text": cached_ocr_pages.get(p["page_num"], p["text"]),
                        "char_count": p["char_count"],
                        "is_ocr": p["is_ocr"],
                        "is_scanned": p["is_scanned"],
                    }
                    for p in pages_data
                ],
            }
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_payload, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"Failed to write OCR cache: {e}")

    text_layer_pages = sum(1 for p in pages_data if not p["is_ocr"] and not p["is_unreadable"])
    ocr_pages = sum(1 for p in pages_data if p["is_ocr"] and not p["is_unreadable"])
    unreadable_pages = sum(1 for p in pages_data if p["is_unreadable"])
    chars_extracted = sum(p["char_count"] for p in pages_data)

    return {
        "pages": pages_data,
        "total_pages": total_pages,
        "scanned_pages": scanned_pages,
        "is_partial": len(scanned_pages) > 0,
        "pages_read": total_pages,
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

    # Slice document into pieces <= 7500 characters
    slices = []
    cur_slice = []
    cur_chars = 0
    for p in readable_pages:
        p_len = len(p["text"])
        if cur_chars + p_len > 7500 and cur_slice:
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


def process_material_file(
    file_path: Path,
    file_type: str,
    modules: Optional[List[str]] = None,
    session_id: Optional[str] = None,
    course_id: Optional[str] = None,
    course_name: str = "",
    on_progress: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Extracts text, builds structured hierarchy, tags content types,
    and returns session-isolated chunks with full analysis details.
    """
    file_path = Path(file_path)
    t_process_start = time.time()
    suffix = file_path.suffix.lower()
    chunks = []
    scanned_pages: List[int] = []
    is_partial = False
    pages_or_slides: List[Dict[str, Any]] = []
    timing_stats: Dict[str, Any] = {}

    if suffix == ".pdf":
        detailed_pdf = extract_pdf_detailed(file_path, on_progress=on_progress)
        pages_or_slides = detailed_pdf["pages"]
        scanned_pages = detailed_pdf["scanned_pages"]
        is_partial = detailed_pdf["is_partial"]
        pages_read = detailed_pdf["pages_read"]
        text_layer_pages = detailed_pdf["text_layer_pages"]
        ocr_pages = detailed_pdf["ocr_pages"]
        unreadable_pages = detailed_pdf["unreadable_pages"]
        chars_extracted = detailed_pdf["chars_extracted"]
        timing_stats = detailed_pdf.get("timing_stats", {})
    elif suffix in (".pptx", ".ppt"):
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
    else:
        raise ValueError(f"Unsupported file extension: {suffix}. Supported formats: PDF, PPTX, PPT.")

    # Grounded hierarchy analysis using whole document Groq call
    hierarchy = analyze_document_with_groq(pages_or_slides, file_type, course_name=course_name, on_progress=on_progress)
    llm_timing = hierarchy.get("llm_timing", {})

    t_merge_start = time.time()
    chunk_id = 1
    modules_list = hierarchy["modules"]

    for item in pages_or_slides:
        t = item.get("text", "")
        if not t:
            continue

        ctypes = classify_content_types(t)
        pos = item.get("page_num") or item.get("slide_num", 1)
        item_type = "page" if "page_num" in item else "slide"

        # Determine mapped module and topic
        matched_mod_num = "1"
        matched_mod_title = modules_list[0]["title"] if modules_list else "Module 1"
        matched_topic = ""

        # First check topic-page mappings
        for m in modules_list:
            for dt in m.get("detailed_topics", []):
                if isinstance(dt, dict) and pos in (dt.get("pages") or []):
                    matched_mod_num = m["module_number"]
                    matched_mod_title = m["title"]
                    matched_topic = dt.get("name", "")
                    break
            if matched_topic:
                break

        # If not directly mapped by page, check title in text
        if not matched_topic:
            for m in modules_list:
                if m["title"].lower() in t.lower() or f"module {m['module_number']}".lower() in t.lower():
                    matched_mod_num = m["module_number"]
                    matched_mod_title = m["title"]
                    matched_topic = m["topics"][0] if m.get("topics") else m["title"]
                    break

        # Fallback to page distribution proportion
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
            "filename": file_path.name,
        })
        chunk_id += 1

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
    }

    return {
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


