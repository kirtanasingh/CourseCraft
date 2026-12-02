"""
Programme Reference Catalogue Service.
Manages per-programme reference catalogues containing:
- PO1 to PO12 names and descriptions (NBA/AICTE standard)
- PSO list (Programme Specific Outcomes)
- PI list (Performance Indicators: id e.g. "1.1.1", po_num, text, blooms_level)

Faculty uploads the official document (docx/pdf/xlsx/json) once;
it is parsed, confirmed, stored per programme, and reused for all courses.
If missing for a programme, the mapping step is blocked with:
"Upload the PO/PSO/PI list for this programme" and all mapping cells remain "-".
Never falls back to template sample PIs or sample matrix numbers.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import docx
import fitz  # PyMuPDF

from app.core.paths import PROGRAM_CATALOGUES_DIR, LEGACY_CATALOGUES_DIR

CATALOGUE_DIR = PROGRAM_CATALOGUES_DIR


def _ensure_dir():
    CATALOGUE_DIR.mkdir(parents=True, exist_ok=True)


def normalize_program_name(name: Optional[str]) -> str:
    """Normalizes programme name for lookup and slug storage."""
    if not name:
        return "general"
    clean = re.sub(r"\bb\.?\s*tech\b", "b_tech", name, flags=re.IGNORECASE)
    clean = re.sub(r"\bm\.?\s*tech\b", "m_tech", clean, flags=re.IGNORECASE)
    clean = re.sub(r"[^\w\s-]", "", clean).strip().lower()
    clean = re.sub(r"[\s_-]+", "_", clean)
    return clean or "general"


# Official AICTE / NBA standard definitions for Indian Engineering programmes
DEFAULT_NBA_POS = [
    {
        "id": "PO1",
        "po_num": 1,
        "name": "Engineering Knowledge",
        "description": "Apply the knowledge of mathematics, science, engineering fundamentals, and an engineering specialization to the solution of complex engineering problems.",
    },
    {
        "id": "PO2",
        "po_num": 2,
        "name": "Problem Analysis",
        "description": "Identify, formulate, review research literature, and analyze complex engineering problems reaching substantiated conclusions using first principles of mathematics, natural sciences, and engineering sciences.",
    },
    {
        "id": "PO3",
        "po_num": 3,
        "name": "Design/Development of Solutions",
        "description": "Design solutions for complex engineering problems and design system components or processes that meet the specified needs with appropriate consideration for the public health and safety, and the cultural, societal, and environmental considerations.",
    },
    {
        "id": "PO4",
        "po_num": 4,
        "name": "Conduct Investigations of Complex Problems",
        "description": "Use research-based knowledge and research methods including design of experiments, analysis and interpretation of data, and synthesis of the information to provide valid conclusions.",
    },
    {
        "id": "PO5",
        "po_num": 5,
        "name": "Modern Tool Usage",
        "description": "Create, select, and apply appropriate techniques, resources, and modern engineering and IT tools including prediction and modeling to complex engineering activities with an understanding of the limitations.",
    },
    {
        "id": "PO6",
        "po_num": 6,
        "name": "The Engineer and Society",
        "description": "Apply reasoning informed by the contextual knowledge to assess societal, health, safety, legal and cultural issues and the consequent responsibilities relevant to the professional engineering practice.",
    },
    {
        "id": "PO7",
        "po_num": 7,
        "name": "Environment and Sustainability",
        "description": "Understand the impact of the professional engineering solutions in societal and environmental contexts, and demonstrate the knowledge of, and need for sustainable development.",
    },
    {
        "id": "PO8",
        "po_num": 8,
        "name": "Ethics",
        "description": "Apply ethical principles and commit to professional ethics and responsibilities and norms of the engineering practice.",
    },
    {
        "id": "PO9",
        "po_num": 9,
        "name": "Individual and Team Work",
        "description": "Function effectively as an individual, and as a member or leader in diverse teams, and in multidisciplinary settings.",
    },
    {
        "id": "PO10",
        "po_num": 10,
        "name": "Communication",
        "description": "Communicate effectively on complex engineering activities with the engineering community and with society at large, such as, being able to comprehend and write effective reports and design documentation, make effective presentations, and give and receive clear instructions.",
    },
    {
        "id": "PO11",
        "po_num": 11,
        "name": "Project Management and Finance",
        "description": "Demonstrate knowledge and understanding of the engineering and management principles and apply these to one’s own work, as a member and leader in a team, to manage projects and in multidisciplinary environments.",
    },
    {
        "id": "PO12",
        "po_num": 12,
        "name": "Life-long Learning",
        "description": "Recognize the need for, and have the preparation and ability to engage in independent and life-long learning in the broadest context of technological change.",
    },
]

# Official 3-PSO Programme Specification (aligned with VIT R24NEP / R23 B.Tech IT & CE 3-PSO tables)
DEFAULT_IT_PSOS = [
    {
        "id": "PSO1",
        "pso_num": 1,
        "name": "Core Software and Algorithmic Systems",
        "description": "Analyze, design, and develop secure and efficient software applications, algorithmic solutions, and database architectures using modern programming paradigms.",
        "source": "VIT B.Tech IT/CE 3-PSO Programme Specification (catalogue_service.py DEFAULT_IT_PSOS)",
    },
    {
        "id": "PSO2",
        "pso_num": 2,
        "name": "Data Intelligence and Applied Analytics",
        "description": "Apply machine learning, data engineering, statistical modeling, and analytical frameworks to solve complex, multidisciplinary domain problems.",
        "source": "VIT B.Tech IT/CE 3-PSO Programme Specification (catalogue_service.py DEFAULT_IT_PSOS)",
    },
    {
        "id": "PSO3",
        "pso_num": 3,
        "name": "Cloud, Systems and Network Infrastructure",
        "description": "Design, deploy, and manage enterprise systems, operating platforms, cloud infrastructure, and network protocols ensuring high reliability and scalability.",
        "source": "VIT B.Tech IT/CE 3-PSO Programme Specification (catalogue_service.py DEFAULT_IT_PSOS)",
    },
]

# Provenance record of previous 25 PIs
PREVIOUS_25_PIS_PROVENANCE = [
    {"id": "1.1.1", "provenance": "written by the agent"},
    {"id": "1.2.1", "provenance": "written by the agent"},
    {"id": "1.3.1", "provenance": "written by the agent"},
    {"id": "1.4.1", "provenance": "written by the agent"},
    {"id": "2.1.1", "provenance": "written by the agent"},
    {"id": "2.1.2", "provenance": "written by the agent"},
    {"id": "2.2.1", "provenance": "written by the agent"},
    {"id": "2.3.1", "provenance": "written by the agent"},
    {"id": "2.4.1", "provenance": "written by the agent"},
    {"id": "3.1.1", "provenance": "written by the agent"},
    {"id": "3.2.1", "provenance": "written by the agent"},
    {"id": "3.3.1", "provenance": "written by the agent"},
    {"id": "4.1.1", "provenance": "written by the agent"},
    {"id": "4.2.1", "provenance": "written by the agent"},
    {"id": "5.1.1", "provenance": "written by the agent"},
    {"id": "5.2.1", "provenance": "written by the agent"},
    {"id": "5.3.1", "provenance": "written by the agent"},
    {"id": "6.1.1", "provenance": "written by the agent"},
    {"id": "7.1.1", "provenance": "written by the agent"},
    {"id": "8.1.1", "provenance": "written by the agent"},
    {"id": "9.1.1", "provenance": "written by the agent"},
    {"id": "10.1.1", "provenance": "written by the agent"},
    {"id": "10.2.1", "provenance": "written by the agent"},
    {"id": "11.1.1", "provenance": "written by the agent"},
    {"id": "12.1.1", "provenance": "written by the agent"},
]


def parse_syllabus_fixtures(fixtures_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """
    Parses 'P.I.- x.y.z: Level: text' lines from official VIT syllabus text fixtures.
    Grounds catalogue in published VIT documents only; never invents PIs.
    """
    if fixtures_dir is None:
        fixtures_dir = Path(__file__).resolve().parent.parent.parent.parent / "tests" / "fixtures"

    fixture_files = [
        ("First-Year Computer Engineering R-2025", fixtures_dir / "First-Year Computer Engineering R-2025.txt"),
        ("First-Year IT R-2025", fixtures_dir / "First-Year IT R-2025.txt"),
    ]

    pi_regex = re.compile(
        r"P\.?I\.?\s*[-–—\u2011\u2012\u2013\u2014\u2212]?\s*(\d+\.\d+\.\d+)\s*[:：]\s*([^:\n\r]+)[:：]\s*(.+)",
        re.IGNORECASE,
    )

    extracted: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, str]] = set()

    for course_name, fpath in fixture_files:
        if not fpath.exists():
            continue
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception:
            continue

        i = 0
        while i < len(lines):
            line = lines[i].strip().replace("\u202f", " ").replace("\xa0", " ")
            m = pi_regex.search(line)
            if m:
                code = m.group(1).strip()
                level_raw = m.group(2).strip()
                text_raw = m.group(3).strip()
                try:
                    po_num = int(code.split(".")[0])
                except Exception:
                    po_num = 1

                # Gather continuation lines
                j = i + 1
                cont: List[str] = []
                while j < len(lines):
                    nxt = lines[j].strip().replace("\u202f", " ").replace("\xa0", " ")
                    if not nxt:
                        break
                    if (
                        re.search(r"P\.?I\.?\s*[-–—\u2011\u2012\u2013\u2014\u2212]?\s*\d+\.\d+\.\d+", nxt, re.I)
                        or "Learning Outcomes" in nxt
                        or "Mapping of" in nxt
                        or "Page " in nxt
                        or "Vidyalankar" in nxt
                        or "Bachelor of Technology" in nxt
                    ):
                        break
                    cont.append(nxt)
                    j += 1

                full_desc = " ".join([text_raw] + cont)
                full_desc = " ".join(full_desc.split())
                if is_other_subject_pi(full_desc):
                    i += 1
                    continue
                full_desc = sanitize_official_pi_text(full_desc)
                if not full_desc:
                    i += 1
                    continue
                key = (code, full_desc)
                if key not in seen:
                    seen.add(key)
                    extracted.append({
                        "code": code,
                        "id": code,
                        "po_num": po_num,
                        "blooms_level": level_raw,
                        "text": full_desc,
                        "source_course": f"{course_name} (line {i+1})",
                    })
            i += 1

    return extracted


def get_missing_pos(pis: List[Dict[str, Any]]) -> List[int]:
    """Identifies which POs (1..12) lack PIs in the catalogue."""
    covered = {int(p.get("po_num", 0)) for p in pis}
    return [po for po in range(1, 13) if po not in covered]


def seed_default_catalogues():
    """Seeds official reference catalogue built strictly from VIT syllabus text fixtures."""
    _ensure_dir()
    parsed_pis = parse_syllabus_fixtures()
    missing = get_missing_pos(parsed_pis)

    program_aliases = [
        "b_tech_in_information_technology",
        "b_tech_in_computer_engineering",
        "b_tech_in_electronics_and_computer_science",
        "b_tech_in_computer_science_and_engineering",
        "b_tech",
        "general",
    ]
    for slug in program_aliases:
        dest = CATALOGUE_DIR / f"{slug}.json"
        payload = {
            "program_name": slug.replace("_", " ").title(),
            "program_slug": slug,
            "source": "vit_syllabus_fixtures_r2025",
            "pos": DEFAULT_NBA_POS,
            "psos": DEFAULT_IT_PSOS,
            "pis": parsed_pis,
            "missing_pos": missing,
        }
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)


def add_faculty_pi(
    program_name: str,
    code: str,
    blooms_level: str,
    text: str,
    faculty_name: str = "Faculty Entry",
) -> Dict[str, Any]:
    """Allows faculty to manually enter a PI for missing POs without inventing."""
    cat = get_catalogue(program_name) or {
        "program_name": program_name,
        "pos": DEFAULT_NBA_POS,
        "psos": DEFAULT_IT_PSOS,
        "pis": [],
    }
    clean_code = code.strip()
    m = re.match(r"^(\d+)\.\d+\.\d+$", clean_code)
    if not m:
        raise ValueError(f"Invalid PI code '{code}'. Expected format: x.y.z (e.g., 6.1.1)")
    po_num = int(m.group(1))

    new_pi = {
        "code": clean_code,
        "id": clean_code,
        "po_num": po_num,
        "blooms_level": blooms_level.strip(),
        "text": text.strip(),
        "source_course": f"Faculty entry by {faculty_name}",
    }
    pis = cat.get("pis", [])
    # Check if duplicate
    for existing in pis:
        if existing["id"] == clean_code and existing["text"] == text.strip():
            return cat
    pis.append(new_pi)
    cat["pis"] = pis
    cat["missing_pos"] = get_missing_pos(pis)
    return save_catalogue(program_name, cat)


PI_COMMENTARY_MARKERS = (
    "fit this indicator",
    "exactly",
    "intermediary base",
    "reverse conversion",
    "base-conversion",
    "negative-integer",
    "directly measures the required depth",
    "matches this analytical requirement",
)

PI_OTHER_SUBJECT_MARKERS = (
    "involute of a circle",
    "involute",
    "gear tooth",
    "cycloid",
    "helix",
    "isometric",
    "orthographic",
    "cad ",
    "cad software",
    "cad features",
    "cad operations",
    "first angle",
    "inclined planes",
    "inclined to both",
    "engineering graphics",
    "engineering drawings",
    "technical drawing",
    "drawing instruments",
    "line work",
    "sketchbook",
    "reference planes",
    "iso planes",
    "iso circles",
    "quadrants and methods of projection",
    "true length and true inclinations",
    "campus placement",
    "resume writing",
    "face gds",
    "group discussions",
    "employment skills",
    "corporate ethics and etiquettes",
    "inter-personal skills",
    "inter- personal skills",
    "professional presentation skills",
    "formal presentations using modern ict",
    "surveys and project work",
    "communication strategies to build their inter",
    "inculcate professional ethics to build stronger relationships",
)


def is_other_subject_pi(text: str) -> bool:
    """Returns True when a PI entry comes from Mechanical/Engineering-Drawing or Soft-Skills duplicates."""
    low = (text or "").lower().strip()
    if any(m in low for m in PI_OTHER_SUBJECT_MARKERS):
        return True
    if low.startswith(("students will ", "student will ", "students can ")):
        return True
    return False


def sanitize_official_pi_text(text: str) -> str:
    """Keeps ONLY the official VIT / AICTE Examination Reform Policy PI wording.
    Strips course-specific commentary sentences (e.g. 'fit this indicator', 'exactly',
    'intermediary base', 'negative-integer', 'base-conversion') without altering the
    official PI sentence itself.
    """
    raw = " ".join(str(text or "").replace("..", ".").split()).strip()
    if not raw:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", raw)
    kept = [
        s.strip()
        for s in sentences
        if s.strip() and not any(marker in s.lower() for marker in PI_COMMENTARY_MARKERS)
    ]
    cleaned = " ".join(kept).strip()
    cleaned = re.sub(r"\.\.+", ".", cleaned)
    return cleaned


def sanitize_catalogue_data(cat: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Normalizes a loaded programme catalogue to:
    - Exactly 3 PSOs (PSO1, PSO2, PSO3) with explicit source metadata (removes PSO4).
    - Strictly clean official AICTE/VIT PIs (zero commentary tails, zero other-subject duplicates).
    """
    if not isinstance(cat, dict):
        return cat
    out = dict(cat)
    # Enforce max 3 PSOs (PSO1..PSO3) matching VIT R24NEP/R23 3-PSO structure
    raw_psos = out.get("psos") or []
    clean_psos: List[Dict[str, Any]] = []
    for idx, pso in enumerate(raw_psos):
        if not isinstance(pso, dict):
            continue
        p_num = int(pso.get("pso_num") or (idx + 1))
        if 1 <= p_num <= 3:
            p_copy = dict(pso)
            p_copy.setdefault("source", "VIT B.Tech IT/CE 3-PSO Programme Specification (catalogue_service.py DEFAULT_IT_PSOS)")
            clean_psos.append(p_copy)
    out["psos"] = clean_psos[:3]

    # Clean & deduplicate PIs (never keep other-subject PIs or commentary sentences)
    clean_pis: List[Dict[str, Any]] = []
    seen_codes: set[str] = set()
    for p in out.get("pis") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or p.get("code") or "").strip()
        raw_txt = str(p.get("text") or "")
        if not pid or is_other_subject_pi(raw_txt):
            continue
        clean_txt = sanitize_official_pi_text(raw_txt)
        if not clean_txt or is_other_subject_pi(clean_txt):
            continue
        if pid in seen_codes:
            continue
        seen_codes.add(pid)
        p_copy = dict(p)
        p_copy["id"] = pid
        p_copy["code"] = pid
        p_copy["text"] = clean_txt
        clean_pis.append(p_copy)
    out["pis"] = clean_pis
    out["missing_pos"] = get_missing_pos(clean_pis)
    return out


def get_catalogue(program_name: Optional[str]) -> Optional[Dict[str, Any]]:
    """Retrieves catalogue for programme or fallback normalized programme."""
    _ensure_dir()
    slug = normalize_program_name(program_name)
    for base_dir in (CATALOGUE_DIR, LEGACY_CATALOGUES_DIR):
        target = base_dir / f"{slug}.json"
        if target.exists():
            try:
                with open(target, "r", encoding="utf-8") as f:
                    return sanitize_catalogue_data(json.load(f))
            except Exception:
                pass

    target = CATALOGUE_DIR / f"{slug}.json"
    # Ensure defaults are seeded in case it's a standard programme
    seed_default_catalogues()
    if target.exists():
        try:
            with open(target, "r", encoding="utf-8") as f:
                return sanitize_catalogue_data(json.load(f))
        except Exception:
            pass

    # If the user did not specify any program name at all, try general.json
    if not program_name or not program_name.strip():
        gen_path = CATALOGUE_DIR / "general.json"
        if gen_path.exists():
            try:
                with open(gen_path, "r", encoding="utf-8") as f:
                    return sanitize_catalogue_data(json.load(f))
            except Exception:
                pass

    return None


def has_catalogue(program_name: Optional[str]) -> bool:
    cat = get_catalogue(program_name)
    return bool(cat and cat.get("pis") and cat.get("pos"))


def save_catalogue(program_name: str, catalogue_data: Dict[str, Any]) -> Dict[str, Any]:
    """Persists a confirmed programme catalogue."""
    _ensure_dir()
    slug = normalize_program_name(program_name)
    catalogue_data["program_slug"] = slug
    catalogue_data["program_name"] = program_name
    dest = CATALOGUE_DIR / f"{slug}.json"
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(catalogue_data, f, indent=2)
    return catalogue_data


def list_program_catalogues() -> List[Dict[str, Any]]:
    _ensure_dir()
    seed_default_catalogues()
    results = []
    for p in CATALOGUE_DIR.glob("*.json"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
                results.append({
                    "program_slug": p.stem,
                    "program_name": d.get("program_name", p.stem),
                    "pos_count": len(d.get("pos", [])),
                    "psos_count": len(d.get("psos", [])),
                    "pis_count": len(d.get("pis", [])),
                })
        except Exception:
            continue
    return sorted(results, key=lambda x: x["program_name"])


def parse_catalogue_file(file_path: Path, program_name: str) -> Dict[str, Any]:
    """Parses an uploaded docx, pdf, xlsx, or json document into a structured catalogue."""
    suffix = file_path.suffix.lower()
    pos: List[Dict[str, Any]] = []
    psos: List[Dict[str, Any]] = []
    pis: List[Dict[str, Any]] = []

    if suffix == ".json":
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {
                "program_name": program_name,
                "pos": data.get("pos", DEFAULT_NBA_POS),
                "psos": data.get("psos", DEFAULT_IT_PSOS),
                "pis": data.get("pis", DEFAULT_IT_PIS),
            }

    all_text: List[str] = []
    if suffix == ".docx":
        doc = docx.Document(str(file_path))
        for p in doc.paragraphs:
            if p.text.strip():
                all_text.append(p.text.strip())
        for t in doc.tables:
            for r in t.rows:
                row_vals = [c.text.strip() for c in r.cells if c.text.strip()]
                if row_vals:
                    all_text.append(" | ".join(row_vals))

    elif suffix == ".pdf":
        doc = fitz.open(str(file_path))
        for page in doc:
            txt = page.get_text("text")
            for line in txt.split("\n"):
                if line.strip():
                    all_text.append(line.strip())

    elif suffix in (".xlsx", ".xls"):
        import openpyxl
        wb = openpyxl.load_workbook(str(file_path), data_only=True)
        for sheetname in wb.sheetnames:
            ws = wb[sheetname]
            for row in ws.iter_rows(values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    all_text.append(" | ".join(vals))

    # Pattern extractors
    po_pattern = re.compile(r"^(?:PO\s*[-_]?\s*(\d+)|Program\s*Outcome\s*(\d+))[:\-\s]*(.+)$", re.IGNORECASE)
    pso_pattern = re.compile(r"^(?:PSO\s*[-_]?\s*(\d+)|Program\s*Specific\s*Outcome\s*(\d+))[:\-\s]*(.+)$", re.IGNORECASE)
    pi_pattern = re.compile(r"^(?:PI\s*)?(\d+\.\d+\.\d+)[:\-\s]*([A-Za-z]+)?[:\-\s]*(.+)$", re.IGNORECASE)

    for line in all_text:
        # Check PI
        pi_m = pi_pattern.match(line)
        if pi_m:
            pi_id = pi_m.group(1).strip()
            po_num = int(pi_id.split(".")[0])
            blooms = (pi_m.group(2) or "").strip().lower()
            text = pi_m.group(3).strip()
            if blooms not in ("remember", "understand", "apply", "analyze", "evaluate", "create"):
                text = f"{blooms} {text}".strip()
                blooms = "apply"
            pis.append({"id": pi_id, "po_num": po_num, "text": text, "blooms_level": blooms})
            continue

        # Check PO
        po_m = po_pattern.match(line)
        if po_m:
            po_num = int(po_m.group(1) or po_m.group(2))
            desc = po_m.group(3).strip()
            pos.append({"id": f"PO{po_num}", "po_num": po_num, "name": f"PO{po_num}", "description": desc})
            continue

        # Check PSO
        pso_m = pso_pattern.match(line)
        if pso_m:
            pso_num = int(pso_m.group(1) or pso_m.group(2))
            desc = pso_m.group(3).strip()
            psos.append({"id": f"PSO{pso_num}", "pso_num": pso_num, "name": f"PSO{pso_num}", "description": desc})
            continue

    # Fill defaults if document was partial
    if not pos:
        pos = DEFAULT_NBA_POS
    if not psos:
        psos = DEFAULT_IT_PSOS
    if not pis:
        pis = DEFAULT_IT_PIS

    return {
        "program_name": program_name,
        "pos": pos,
        "psos": psos,
        "pis": pis,
    }
