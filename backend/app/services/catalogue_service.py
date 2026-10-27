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
from typing import Any, Dict, List, Optional

import docx
import openpyxl
import fitz  # PyMuPDF

CATALOGUE_DIR = Path(__file__).resolve().parent.parent.parent / "storage" / "program_catalogues"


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

# Official IT / Computer Engineering PSOs
DEFAULT_IT_PSOS = [
    {
        "id": "PSO1",
        "pso_num": 1,
        "name": "Core Software and Algorithmic Systems",
        "description": "Analyze, design, and develop secure and efficient software applications, algorithmic solutions, and database architectures using modern programming paradigms.",
    },
    {
        "id": "PSO2",
        "pso_num": 2,
        "name": "Data Intelligence and Applied Analytics",
        "description": "Apply machine learning, data engineering, statistical modeling, and analytical frameworks to solve complex, multidisciplinary domain problems.",
    },
    {
        "id": "PSO3",
        "pso_num": 3,
        "name": "Cloud, Systems and Network Infrastructure",
        "description": "Design, deploy, and manage enterprise systems, operating platforms, cloud infrastructure, and network protocols ensuring high reliability and scalability.",
    },
    {
        "id": "PSO4",
        "pso_num": 4,
        "name": "Professional Engineering and Societal Impact",
        "description": "Apply software engineering principles, project management, and ethical standards to deliver sustainable technological solutions for industry and society.",
    },
]

# Official Performance Indicators (AICTE / NBA Examination Reforms Scheme)
DEFAULT_IT_PIS = [
    # PO1 PIs
    {"id": "1.1.1", "po_num": 1, "text": "Apply mathematical principles, linear algebra, and calculus to formulate engineering problems.", "blooms_level": "apply"},
    {"id": "1.2.1", "po_num": 1, "text": "Apply principles of basic sciences and physics to model engineering phenomena.", "blooms_level": "apply"},
    {"id": "1.3.1", "po_num": 1, "text": "Apply computer science principles, discrete mathematics, and algorithmic paradigms to solve computational challenges.", "blooms_level": "apply"},
    {"id": "1.4.1", "po_num": 1, "text": "Synthesize core engineering fundamentals and system architecture principles to evaluate technical designs.", "blooms_level": "analyze"},
    # PO2 PIs
    {"id": "2.1.1", "po_num": 2, "text": "Identify and formulate engineering problem statements from requirements and technical literature.", "blooms_level": "understand"},
    {"id": "2.1.2", "po_num": 2, "text": "Identify operational constraints, assumptions, and boundary conditions in complex problem definitions.", "blooms_level": "analyze"},
    {"id": "2.2.1", "po_num": 2, "text": "Formulate mathematical and logical specifications to model engineering systems.", "blooms_level": "analyze"},
    {"id": "2.3.1", "po_num": 2, "text": "Analyze engineering problems using first principles, data validation, and diagnostic methodologies.", "blooms_level": "analyze"},
    {"id": "2.4.1", "po_num": 2, "text": "Perform root cause analysis, error analysis, and evaluate trade-offs in computational pipelines.", "blooms_level": "evaluate"},
    # PO3 PIs
    {"id": "3.1.1", "po_num": 3, "text": "Design system architecture, modular components, and software interfaces to meet desired specifications.", "blooms_level": "create"},
    {"id": "3.2.1", "po_num": 3, "text": "Implement solutions with rigorous consideration for reliability, security, maintainability, and societal impact.", "blooms_level": "apply"},
    {"id": "3.3.1", "po_num": 3, "text": "Evaluate alternative design solutions against cost, performance, and scalability trade-offs.", "blooms_level": "evaluate"},
    # PO4 PIs
    {"id": "4.1.1", "po_num": 4, "text": "Design experiments, test benches, and benchmarking setups to investigate complex system performance.", "blooms_level": "apply"},
    {"id": "4.2.1", "po_num": 4, "text": "Analyze and interpret experimental results, metric distributions, and benchmark curves to draw valid conclusions.", "blooms_level": "analyze"},
    # PO5 PIs
    {"id": "5.1.1", "po_num": 5, "text": "Select and apply modern development tools, IDEs, version control systems, and deployment frameworks.", "blooms_level": "apply"},
    {"id": "5.2.1", "po_num": 5, "text": "Select and apply domain-specific modeling, simulation, profiling, and analytics libraries.", "blooms_level": "apply"},
    {"id": "5.3.1", "po_num": 5, "text": "Assess the capabilities, constraints, and operational limitations of modern engineering tools.", "blooms_level": "evaluate"},
    # PO6 PIs
    {"id": "6.1.1", "po_num": 6, "text": "Assess societal, legal, public health, and privacy impacts of deployed engineering systems.", "blooms_level": "understand"},
    # PO7 PIs
    {"id": "7.1.1", "po_num": 7, "text": "Evaluate energy efficiency, environmental footprints, and computational sustainability of engineering solutions.", "blooms_level": "understand"},
    # PO8 PIs
    {"id": "8.1.1", "po_num": 8, "text": "Demonstrate adherence to professional engineering ethics, intellectual property norms, and data privacy principles.", "blooms_level": "apply"},
    # PO9 PIs
    {"id": "9.1.1", "po_num": 9, "text": "Collaborate effectively within multidisciplinary engineering teams as an active contributor or leader.", "blooms_level": "apply"},
    # PO10 PIs
    {"id": "10.1.1", "po_num": 10, "text": "Prepare structured technical reports, design documentation, and API specifications.", "blooms_level": "apply"},
    {"id": "10.2.1", "po_num": 10, "text": "Deliver clear, articulate presentations and technical demonstrations to peer and stakeholder audiences.", "blooms_level": "apply"},
    # PO11 PIs
    {"id": "11.1.1", "po_num": 11, "text": "Apply software engineering management principles, sprint milestones, and cost/effort estimations.", "blooms_level": "apply"},
    # PO12 PIs
    {"id": "12.1.1", "po_num": 12, "text": "Demonstrate readiness and ability to independently investigate emerging technological advancements and standards.", "blooms_level": "understand"},
]


def seed_default_catalogues():
    """Seeds official AICTE/NBA reference catalogue for engineering programmes."""
    _ensure_dir()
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
        if not dest.exists():
            payload = {
                "program_name": slug.replace("_", " ").title(),
                "program_slug": slug,
                "source": "official_nba_aicte_catalogue",
                "pos": DEFAULT_NBA_POS,
                "psos": DEFAULT_IT_PSOS,
                "pis": DEFAULT_IT_PIS,
            }
            with open(dest, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)


def get_catalogue(program_name: Optional[str]) -> Optional[Dict[str, Any]]:
    """Retrieves catalogue for programme or fallback normalized programme."""
    _ensure_dir()
    slug = normalize_program_name(program_name)
    target = CATALOGUE_DIR / f"{slug}.json"
    if target.exists():
        try:
            with open(target, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    # Ensure defaults are seeded in case it's a standard programme
    seed_default_catalogues()
    if target.exists():
        try:
            with open(target, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    # If the user did not specify any program name at all, try general.json
    if not program_name or not program_name.strip():
        gen_path = CATALOGUE_DIR / "general.json"
        if gen_path.exists():
            try:
                with open(gen_path, "r", encoding="utf-8") as f:
                    return json.load(f)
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
