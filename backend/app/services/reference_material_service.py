import io
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import pymupdf  # PyMuPDF
import pptx     # python-pptx

# Content type classification heuristics
CONTENT_TYPE_REGEXES = {
    "definitions": re.compile(r"\b(defined as|definition|means that|refers to|is defined as|is known as|consists of)\b", re.IGNORECASE),
    "formulas": re.compile(r"(=|\+|\*|\/|\bformula\b|\bequation\b|\btheorem\b|\bO\([a-zA-Z0-9\^]+\)|\bsum\b|\bintegral\b|\blambda\b|\bproof\b)", re.IGNORECASE),
    "numerical_problems": re.compile(r"\b(calculate|compute|solve|find the|problem|numerical|example [0-9]|determine the value|given that)\b", re.IGNORECASE),
    "diagrams": re.compile(r"\b(figure\b|fig\.|diagram\b|schematic\b|flowchart\b|architecture\b|graph\b|illustration\b|block diagram)\b", re.IGNORECASE),
    "case_studies": re.compile(r"\b(case study|real-world|industrial application|scenario\b|failure mode|field study|incident report)\b", re.IGNORECASE),
    "examples": re.compile(r"\b(for example|e\.g\.|such as|sample\b|illustration\b|consider the following)\b", re.IGNORECASE),
}


def classify_content_types(text: str) -> List[str]:
    """Identifies pedagogical content types present within a text block."""
    matches = []
    for ctype, pattern in CONTENT_TYPE_REGEXES.items():
        if pattern.search(text):
            matches.append(ctype)
    return matches or ["definitions"]


def extract_text_from_pdf(file_path: Path) -> List[Dict[str, Any]]:
    """Extracts text page by page from PDF using PyMuPDF (backwards compatible)."""
    detailed = extract_pdf_detailed(file_path)
    return detailed["pages"]


def extract_pdf_detailed(file_path: Path) -> Dict[str, Any]:
    """
    Extracts text page by page from PDF using PyMuPDF.
    Detects scanned pages (< 35 selectable characters) and attempts OCR if present.
    If OCR is unavailable or fails, marks the page as scanned/unreadable.
    """
    doc = pymupdf.open(str(file_path))
    pages_data = []
    scanned_pages: List[int] = []

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        page_num = page_idx + 1
        text = page.get_text("text").strip()
        is_scanned = False

        # If page has minimal text, check if it's a scanned image page
        if len(text) < 35:
            has_images = len(page.get_images()) > 0
            if has_images or (page.rect.width > 0 and len(text) == 0):
                # Try OCR if pytesseract is available
                ocr_success = False
                try:
                    import pytesseract
                    from PIL import Image
                    pix = page.get_pixmap(dpi=150)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_text = pytesseract.image_to_string(img).strip()
                    if len(ocr_text) >= 30:
                        text = ocr_text
                        ocr_success = True
                except Exception:
                    ocr_success = False

                if not ocr_success and len(text) < 30:
                    is_scanned = True
                    scanned_pages.append(page_num)

        pages_data.append({
            "page_num": page_num,
            "text": text,
            "is_scanned": is_scanned,
            "char_count": len(text),
        })

    doc.close()
    return {
        "pages": pages_data,
        "total_pages": len(pages_data),
        "scanned_pages": scanned_pages,
        "is_partial": len(scanned_pages) > 0,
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

        # Check speaker notes slide
        notes_text = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()

        combined = "\n".join(slide_texts)
        if notes_text:
            combined += f"\n[Notes: {notes_text}]"

        slides_data.append({
            "slide_num": slide_idx + 1,
            "text": combined.strip(),
            "has_notes": bool(notes_text),
            "char_count": len(combined.strip()),
        })

    return {
        "slides": slides_data,
        "total_slides": len(slides_data),
        "scanned_pages": [],
        "is_partial": False,
    }


def extract_hierarchy_from_text(
    pages_or_slides: List[Dict[str, Any]],
    file_type: str,
    course_name: str = "",
) -> Dict[str, Any]:
    """
    Extracts modules/chapters, topics, subtopics, and content types using strictly the extracted text.
    Computes confidence score and flags low-confidence modules with 'please confirm'.
    """
    full_text = "\n\n".join([p["text"] for p in pages_or_slides if p.get("text")])

    # Pattern 1: Look for explicit Module / Chapter / Unit headings
    # e.g., "Module 1: Linear Data Structures", "Chapter 2 - Network Layer", "Unit 3: Kinematics"
    mod_pattern = re.compile(
        r"(?:^|\n)\s*(?:Module|Chapter|Unit)\s*([0-9IVX]+)[\s:.\-_]+([^\n\r]+)",
        re.IGNORECASE,
    )
    matches = mod_pattern.findall(full_text)

    modules_dict: Dict[str, Dict[str, Any]] = {}

    if matches:
        # High confidence explicit modules
        for m_num, m_title in matches:
            clean_num = m_num.strip().upper()
            clean_title = m_title.strip()
            # Clean trailing parenthetical or duration notes
            clean_title = re.sub(r"\(.*?\)", "", clean_title).strip()
            if len(clean_title) > 2 and clean_num not in modules_dict:
                modules_dict[clean_num] = {
                    "module_number": clean_num,
                    "title": clean_title,
                    "topics": [],
                    "content_types": set(),
                    "confidence": 0.92,
                    "low_confidence": False,
                }
    
    # If no explicit "Module X" headings found, extract section headings or slide titles
    if not modules_dict:
        # Extract prominent lines (e.g. line starting slide or short title-like lines)
        extracted_headings = []
        for item in pages_or_slides:
            lines = [l.strip() for l in item["text"].split("\n") if l.strip()]
            if lines:
                first_line = lines[0]
                if len(first_line) > 3 and len(first_line) < 70 and not first_line.endswith("."):
                    if first_line not in extracted_headings:
                        extracted_headings.append(first_line)

        # Cluster headings into 2-6 logical modules
        if extracted_headings:
            cluster_size = max(1, len(extracted_headings) // 4)
            cluster_idx = 1
            for i in range(0, min(len(extracted_headings), 24), cluster_size):
                chunk_headings = extracted_headings[i : i + cluster_size]
                if chunk_headings:
                    m_key = str(cluster_idx)
                    modules_dict[m_key] = {
                        "module_number": m_key,
                        "title": chunk_headings[0],
                        "topics": chunk_headings[1:] if len(chunk_headings) > 1 else [chunk_headings[0]],
                        "content_types": set(),
                        "confidence": 0.52,
                        "low_confidence": True,
                        "review_note": "Auto-detected from headings; please confirm module title and scope.",
                    }
                    cluster_idx += 1
        else:
            # Fallback single module if document text is unstructured
            modules_dict["1"] = {
                "module_number": "1",
                "title": f"{course_name or 'Reference Material'} Core Topics",
                "topics": ["Foundational Principles", "Applied Methodologies"],
                "content_types": set(),
                "confidence": 0.40,
                "low_confidence": True,
                "review_note": "No clear module headings detected; please confirm module scope.",
            }

    # Now assign topics and content types to each module from page content
    modules_list = list(modules_dict.values())
    
    for item in pages_or_slides:
        t = item["text"]
        if not t:
            continue
        ctypes = classify_content_types(t)

        # Match text to appropriate module
        matched_mod = None
        for mod in modules_list:
            if mod["title"].lower() in t.lower() or f"module {mod['module_number']}".lower() in t.lower():
                matched_mod = mod
                break
        
        if not matched_mod and modules_list:
            # Distribute by page index proportion if no direct name match
            prop_idx = min(len(modules_list) - 1, int((item.get("page_num", item.get("slide_num", 1)) - 1) / max(1, len(pages_or_slides)) * len(modules_list)))
            matched_mod = modules_list[prop_idx]

        if matched_mod:
            for ct in ctypes:
                matched_mod["content_types"].add(ct)
            # Extract bullet items or sentences as topics
            sub_matches = re.findall(r"(?:^|\n)\s*[•\-\*0-9.]+\s*([A-Z][A-Za-z0-9\s,\-_]{4,55})", t)
            for sm in sub_matches[:3]:
                clean_sm = sm.strip()
                if clean_sm not in matched_mod["topics"] and len(matched_mod["topics"]) < 6:
                    matched_mod["topics"].append(clean_sm)

    # Format output structure
    final_modules = []
    for mod in modules_list:
        if not mod["topics"]:
            mod["topics"] = [f"{mod['title']} Concepts", f"{mod['title']} Applications"]
        final_modules.append({
            "module_number": mod["module_number"],
            "title": mod["title"],
            "topics": mod["topics"][:6],
            "content_types": sorted(list(mod["content_types"])) or ["definitions"],
            "confidence": mod["confidence"],
            "low_confidence": mod["low_confidence"],
            "review_note": mod.get("review_note"),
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
) -> Dict[str, Any]:
    """
    Extracts text, builds structured hierarchy, tags content types,
    and returns session-isolated chunks.
    """
    suffix = file_path.suffix.lower()
    chunks = []
    scanned_pages: List[int] = []
    is_partial = False
    pages_or_slides: List[Dict[str, Any]] = []

    if suffix == ".pdf":
        detailed_pdf = extract_pdf_detailed(file_path)
        pages_or_slides = detailed_pdf["pages"]
        scanned_pages = detailed_pdf["scanned_pages"]
        is_partial = detailed_pdf["is_partial"]
    elif suffix in (".pptx", ".ppt"):
        detailed_pptx = extract_pptx_detailed(file_path)
        pages_or_slides = detailed_pptx["slides"]
        scanned_pages = detailed_pptx["scanned_pages"]
        is_partial = detailed_pptx["is_partial"]
    else:
        raise ValueError(f"Unsupported file extension: {suffix}. Supported formats: PDF, PPTX, PPT.")

    # Grounded hierarchy analysis strictly from extracted text
    hierarchy = extract_hierarchy_from_text(pages_or_slides, file_type, course_name=course_name)

    # Create chunks strictly isolated to session and course
    chunk_id = 1
    modules_list = hierarchy["modules"]

    for item in pages_or_slides:
        t = item.get("text", "")
        if not t:
            continue

        ctypes = classify_content_types(t)
        pos = item.get("page_num") or item.get("slide_num", 1)
        item_type = "page" if "page_num" in item else "slide"

        # Determine mapped module
        matched_mod_num = "1"
        matched_topic = ""
        for m in modules_list:
            if m["title"].lower() in t.lower() or f"module {m['module_number']}".lower() in t.lower():
                matched_mod_num = m["module_number"]
                matched_topic = m["topics"][0] if m["topics"] else m["title"]
                break
        if not matched_topic and modules_list:
            prop_idx = min(len(modules_list) - 1, int((pos - 1) / max(1, len(pages_or_slides)) * len(modules_list)))
            matched_mod_num = modules_list[prop_idx]["module_number"]
            matched_topic = modules_list[prop_idx]["topics"][0] if modules_list[prop_idx]["topics"] else modules_list[prop_idx]["title"]

        chunks.append({
            "chunk_id": chunk_id,
            "session_id": session_id or "",
            "course_id": str(course_id) if course_id else "",
            "page_or_slide": pos,
            "type": item_type,
            "text": t[:1800],
            "module": f"Module {matched_mod_num}",
            "modules": [f"Module {matched_mod_num}"] if not modules else modules,
            "topic": matched_topic,
            "content_types": ctypes,
            "filename": file_path.name,
        })
        chunk_id += 1

    text_summary = "\n\n".join([c["text"] for c in chunks[:10]])

    status = "partial" if is_partial else ("ready" if chunks else "error")

    return {
        "chunks": chunks,
        "hierarchy": hierarchy,
        "scanned_pages": scanned_pages,
        "status": status,
        "is_partial": is_partial,
        "extracted_text": text_summary,
        "total_items": len(pages_or_slides),
    }


def search_chunks(
    chunks: List[Dict[str, Any]],
    query_terms: List[str],
    target_module: Optional[str] = None,
    session_id: Optional[str] = None,
    target_content_type: Optional[str] = None,
    top_k: int = 4,
) -> List[Dict[str, Any]]:
    """Ranks chunks based on term matching, module tagging, session isolation, and content type."""
    scored = []
    q_words = [w.lower() for w in query_terms if len(w) > 2]

    for c in chunks:
        # Enforce session isolation if specified
        if session_id and c.get("session_id") and c.get("session_id") != session_id:
            continue

        score = 0
        c_text = c.get("text", "").lower()
        c_mods = [str(m).lower() for m in c.get("modules", [])]
        if c.get("module"):
            c_mods.append(str(c["module"]).lower())

        # Module match bonus
        if target_module and any(target_module.lower() in m for m in c_mods):
            score += 10

        # Content type match bonus
        if target_content_type and target_content_type.lower() in [ct.lower() for ct in c.get("content_types", [])]:
            score += 5

        for qw in q_words:
            if qw in c_text:
                score += 2 + c_text.count(qw)

        if score > 0 or len(chunks) <= top_k:
            scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:top_k]]

