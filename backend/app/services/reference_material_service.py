import io
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import pymupdf  # PyMuPDF
import pptx     # python-pptx


def extract_text_from_pdf(file_path: Path) -> List[Dict[str, Any]]:
    """Extracts text page by page from PDF using PyMuPDF with clean chunking."""
    doc = pymupdf.open(str(file_path))
    pages_data = []
    for page_idx in range(len(doc)):
        page = doc[page_idx]
        text = page.get_text("text").strip()
        # If page has minimal text, check if scanned (OCR fallback placeholder)
        if len(text) < 30:
            # We still record the page
            pass
        pages_data.append({
            "page_num": page_idx + 1,
            "text": text,
        })
    doc.close()
    return pages_data


def extract_text_from_pptx(file_path: Path) -> List[Dict[str, Any]]:
    """Extracts slide text and speaker notes from PPTX."""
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
        # Check notes slide
        notes_text = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()

        combined = "\n".join(slide_texts)
        if notes_text:
            combined += f"\n[Notes: {notes_text}]"

        slides_data.append({
            "slide_num": slide_idx + 1,
            "text": combined.strip(),
        })
    return slides_data


def process_material_file(file_path: Path, file_type: str, modules: List[str]) -> List[Dict[str, Any]]:
    """Extracts text and chunks reference material by page/slide."""
    suffix = file_path.suffix.lower()
    chunks = []
    chunk_id = 1

    if suffix == ".pdf":
        pages = extract_text_from_pdf(file_path)
        for p in pages:
            t = p["text"]
            if t:
                chunks.append({
                    "chunk_id": chunk_id,
                    "page_or_slide": p["page_num"],
                    "type": "page",
                    "text": t[:1800],  # cap chunk size for token efficiency
                    "modules": modules,
                    "filename": file_path.name,
                })
                chunk_id += 1
    elif suffix in (".pptx", ".ppt"):
        slides = extract_text_from_pptx(file_path)
        for s in slides:
            t = s["text"]
            if t:
                chunks.append({
                    "chunk_id": chunk_id,
                    "page_or_slide": s["slide_num"],
                    "type": "slide",
                    "text": t[:1800],
                    "modules": modules,
                    "filename": file_path.name,
                })
                chunk_id += 1
    return chunks


def search_chunks(chunks: List[Dict[str, Any]], query_terms: List[str], target_module: Optional[str] = None, top_k: int = 4) -> List[Dict[str, Any]]:
    """Ranks chunks based on term matching and module tagging."""
    scored = []
    q_words = [w.lower() for w in query_terms if len(w) > 2]
    
    for c in chunks:
        score = 0
        c_text = c["text"].lower()
        c_mods = [str(m).lower() for m in c.get("modules", [])]
        
        # Module match bonus
        if target_module and any(target_module.lower() in m for m in c_mods):
            score += 10
            
        for qw in q_words:
            if qw in c_text:
                score += 2 + c_text.count(qw)
                
        if score > 0 or len(chunks) <= top_k:
            scored.append((score, c))
            
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:top_k]]
