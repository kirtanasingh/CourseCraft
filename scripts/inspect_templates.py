import os
import zipfile
import json
from pathlib import Path
import xml.etree.ElementTree as ET

TEMPLATES_DIR = Path("templates")
OUT_DIR = Path("inspected_templates")
OUT_DIR.mkdir(exist_ok=True)

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "v": "urn:schemas-microsoft-com:vml"
}
W_NS = NS["w"]
R_NS = NS["r"]

TEMPLATES = [
    ("AAP template.docx", "AAP_template"),
    ("hand book.docx", "hand_book"),
    ("detailed syllabus.docx", "detailed_syllabus"),
    ("audit.docx", "audit"),
    ("question paper format.docx", "question_paper_format")
]

def analyze_template(filename: str, report_slug: str):
    file_path = TEMPLATES_DIR / filename
    if not file_path.exists():
        print(f"ERROR: {file_path} does not exist!")
        return None

    dump_dir = OUT_DIR / report_slug
    dump_dir.mkdir(exist_ok=True)

    with zipfile.ZipFile(file_path, "r") as zf:
        namelist = zf.namelist()
        
        # Dump core XML files
        target_files = [n for n in namelist if n.startswith("word/") and (
            n == "word/document.xml" or
            n == "word/styles.xml" or
            n == "word/numbering.xml" or
            n.startswith("word/header") or
            n.startswith("word/footer") or
            n.startswith("word/media/") or
            n.startswith("word/_rels/")
        )]
        
        for name in target_files:
            target_out = dump_dir / name
            target_out.parent.mkdir(parents=True, exist_ok=True)
            with open(target_out, "wb") as f:
                f.write(zf.read(name))

        # Read document.xml
        doc_xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(doc_xml_bytes)

        # Parse sections
        sectPr_elements = root.findall(".//w:sectPr", NS)
        sections_info = []
        for i, sect in enumerate(sectPr_elements):
            type_el = sect.find("w:type", NS)
            sect_type = type_el.attrib.get(f"{{{W_NS}}}val", "default") if type_el is not None else "default"
            pgSz = sect.find("w:pgSz", NS)
            w_val = pgSz.attrib.get(f"{{{W_NS}}}w") if pgSz is not None else None
            h_val = pgSz.attrib.get(f"{{{W_NS}}}h") if pgSz is not None else None
            orient = pgSz.attrib.get(f"{{{W_NS}}}orient", "portrait") if pgSz is not None else "portrait"
            
            headers = []
            for h in sect.findall("w:headerReference", NS):
                headers.append({
                    "type": h.attrib.get(f"{{{W_NS}}}type"),
                    "rId": h.attrib.get(f"{{{R_NS}}}id")
                })
            footers = []
            for f_el in sect.findall("w:footerReference", NS):
                footers.append({
                    "type": f_el.attrib.get(f"{{{W_NS}}}type"),
                    "rId": f_el.attrib.get(f"{{{R_NS}}}id")
                })

            sections_info.append({
                "section_index": i + 1,
                "type": sect_type,
                "width": w_val,
                "height": h_val,
                "orientation": orient,
                "headers": headers,
                "footers": footers
            })

        # Parse tables
        tables_info = []
        tables = root.findall(".//w:tbl", NS)
        for t_idx, tbl in enumerate(tables):
            rows = tbl.findall("w:tr", NS)
            row_count = len(rows)
            grid_cols = len(tbl.findall("w:tblGrid/w:gridCol", NS))
            
            merged_cells_count = 0
            vmerge_cells_count = 0
            sample_header = []
            
            row_details = []
            for r_idx, r in enumerate(rows):
                cells = r.findall("w:tc", NS)
                cell_count = len(cells)
                cell_texts = []
                for c_idx, cell in enumerate(cells):
                    tcPr = cell.find("w:tcPr", NS)
                    grid_span = 1
                    v_merge = None
                    if tcPr is not None:
                        gs_el = tcPr.find("w:gridSpan", NS)
                        if gs_el is not None:
                            grid_span = int(gs_el.attrib.get(f"{{{W_NS}}}val", "1"))
                            merged_cells_count += 1
                        vm_el = tcPr.find("w:vMerge", NS)
                        if vm_el is not None:
                            v_merge = vm_el.attrib.get(f"{{{W_NS}}}val", "continue")
                            vmerge_cells_count += 1
                    
                    # text
                    text_parts = [t.text for t in cell.findall(".//w:t", NS) if t.text]
                    full_text = " ".join(text_parts).strip()
                    cell_texts.append(full_text)
                    if r_idx == 0 and len(sample_header) < 5:
                        sample_header.append(full_text[:30])

                row_details.append({
                    "row_index": r_idx,
                    "cell_count": cell_count
                })

            tables_info.append({
                "table_index": t_idx,
                "row_count": row_count,
                "grid_cols": grid_cols,
                "first_row_cells": row_details[0]["cell_count"] if row_details else 0,
                "horizontal_merges": merged_cells_count,
                "vertical_merges": vmerge_cells_count,
                "header_preview": " | ".join(sample_header)[:100]
            })

        # Parse fields
        fld_simples = root.findall(".//w:fldSimple", NS)
        instr_texts = root.findall(".//w:instrText", NS)
        fields = []
        for fs in fld_simples:
            instr = fs.attrib.get(f"{{{W_NS}}}instr", "")
            fields.append(instr.strip())
        for it in instr_texts:
            if it.text:
                fields.append(it.text.strip())

        # Also check headers/footers for fields
        header_footer_files = [n for n in namelist if n.startswith("word/header") or n.startswith("word/footer")]
        hf_fields = []
        for hf_name in header_footer_files:
            hf_root = ET.fromstring(zf.read(hf_name))
            for fs in hf_root.findall(".//w:fldSimple", NS):
                instr = fs.attrib.get(f"{{{W_NS}}}instr", "").strip()
                hf_fields.append(f"{hf_name}: {instr}")
            for it in hf_root.findall(".//w:instrText", NS):
                if it.text:
                    hf_fields.append(f"{hf_name}: {it.text.strip()}")

        # Parse images (blips)
        blips = root.findall(".//a:blip", NS)
        vml_imagedata = root.findall(".//v:imagedata", NS)
        images = []
        for b in blips:
            embed_id = b.attrib.get(f"{{{R_NS}}}embed")
            images.append({"type": "drawing", "rId": embed_id})
        for v in vml_imagedata:
            embed_id = v.attrib.get(f"{{{R_NS}}}id")
            images.append({"type": "vml", "rId": embed_id})

        # Parse media folder files
        media_files = [n for n in namelist if n.startswith("word/media/")]

        # Headings & Sections found in text
        headings = []
        for p in root.findall(".//w:p", NS):
            pPr = p.find("w:pPr", NS)
            pStyle = None
            if pPr is not None:
                pStyle_el = pPr.find("w:pStyle", NS)
                if pStyle_el is not None:
                    pStyle = pStyle_el.attrib.get(f"{{{W_NS}}}val")
            text = "".join([t.text for t in p.findall(".//w:t", NS) if t.text]).strip()
            if text:
                if pStyle and "heading" in pStyle.lower():
                    headings.append(f"[{pStyle}] {text}")
                elif any(text.startswith(prefix) for prefix in ["1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.", "10.", "11.", "12.", "Annexure", "Part A", "Part B", "Part C"]):
                    headings.append(f"[Numbered] {text[:80]}")

    report = {
        "filename": filename,
        "sections_count": len(sections_info),
        "sections": sections_info,
        "tables_count": len(tables_info),
        "tables": tables_info,
        "images_count": len(images),
        "images": images,
        "media_files": media_files,
        "fields": list(set(fields)),
        "hf_fields": list(set(hf_fields)),
        "headings": headings[:30]
    }

    with open(dump_dir / "report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    md_report = f"# Structure Report: {filename}\n\n"
    md_report += f"- **Total Sections**: {len(sections_info)}\n"
    md_report += f"- **Total Tables**: {len(tables_info)}\n"
    md_report += f"- **Total Images/Drawings in doc**: {len(images)} (Media files in package: {len(media_files)})\n"
    md_report += f"- **Document Fields**: {', '.join(set(fields)) or 'None'}\n"
    md_report += f"- **Header/Footer Fields**: {', '.join(set(hf_fields)) or 'None'}\n\n"
    
    md_report += "## Sections Breakdown\n"
    for s in sections_info:
        md_report += f"- Section {s['section_index']}: Orientation={s['orientation']}, Width={s['width']}, Height={s['height']}, Headers={len(s['headers'])}, Footers={len(s['footers'])}\n"
    
    md_report += "\n## Tables Summary\n"
    md_report += "| Table # | Rows | Grid Cols | Merged H | Merged V | Preview Header |\n"
    md_report += "|---|---|---|---|---|---|\n"
    for t in tables_info:
        md_report += f"| {t['table_index']} | {t['row_count']} | {t['grid_cols']} | {t['horizontal_merges']} | {t['vertical_merges']} | {t['header_preview']} |\n"

    md_report += "\n## Key Headings Detected\n"
    for h in headings[:30]:
        md_report += f"- {h}\n"

    with open(dump_dir / "report.md", "w", encoding="utf-8") as f:
        f.write(md_report)

    print(f"Generated report for {filename}: {len(tables_info)} tables, {len(sections_info)} sections, {len(images)} images, {len(media_files)} media files.")
    return report

def main():
    all_reports = {}
    for fn, slug in TEMPLATES:
        rep = analyze_template(fn, slug)
        if rep:
            all_reports[slug] = rep
            
    summary_path = OUT_DIR / "all_templates_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(all_reports, f, indent=2)
    print("All template reports saved to", OUT_DIR)

if __name__ == "__main__":
    main()
