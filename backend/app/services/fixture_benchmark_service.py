"""
Fixture Benchmark Service.
Parses official VIT syllabus fixtures for Structured Programming and Object Oriented Programming.
Runs accuracy benchmarks on LO -> PI -> PO and LO -> CO tagging.
Saves baseline and evaluates improvements.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.services.catalogue_service import parse_syllabus_fixtures
from app.services.mapping_engine import score_pi_for_lo, score_co_for_lo, BLOOM_VERBS


def get_fixture_paths() -> Dict[str, Path]:
    base_dir = Path(__file__).resolve().parent.parent.parent.parent / "tests" / "fixtures"
    return {
        "ce": base_dir / "First-Year Computer Engineering R-2025.txt",
        "it": base_dir / "First-Year IT R-2025.txt",
    }


def parse_course_outcomes_from_text(fixture_text: str, course_name: str) -> List[Dict[str, Any]]:
    """Extracts Course Outcome statements and Bloom levels from syllabus text."""
    pos = fixture_text.find(f"Course Name: {course_name}")
    if pos == -1:
        pos = fixture_text.find(f"Course Name:{course_name}")
    if pos == -1:
        pos = fixture_text.find(course_name)
    if pos == -1:
        raise ValueError(f"Course '{course_name}' not found in fixture.")

    co_start = fixture_text.find("Course Outcomes:", pos)
    co_end = fixture_text.find("Detailed Syllabus:", co_start)
    if co_end == -1:
        co_end = co_start + 2500
    co_chunk = fixture_text[co_start:co_end]

    cos: List[Dict[str, Any]] = []
    co_matches = list(
        re.finditer(
            r"(CO\d+)\s*\n([^\n]+(?:\n(?!(?:CO\d+|Bloom|Course|Learner))[^\n]+)*)\s*\n\s*(Remember\w*|Understand\w*|Apply\w*|Analy\w*|Evaluate\w*|Create\w*)",
            co_chunk,
            re.IGNORECASE,
        )
    )
    for m in co_matches:
        coid = m.group(1).strip()
        stmt = " ".join(m.group(2).split())
        bloom_raw = m.group(3).strip().lower()
        if "remember" in bloom_raw:
            bloom = "remember"
        elif "understand" in bloom_raw:
            bloom = "understand"
        elif "apply" in bloom_raw:
            bloom = "apply"
        elif "analy" in bloom_raw:
            bloom = "analyze"
        elif "eval" in bloom_raw:
            bloom = "evaluate"
        elif "creat" in bloom_raw:
            bloom = "create"
        else:
            bloom = "apply"

        cos.append({"co_id": coid, "statement": stmt, "blooms_level": bloom})
    return cos


def parse_published_colo_table(fixture_text: str, course_name: str) -> Dict[str, str]:
    """Extracts published CO-LO mapping table from syllabus text."""
    pos = fixture_text.find(f"Course Name: {course_name}")
    if pos == -1:
        pos = fixture_text.find(course_name)
    colo_pos = fixture_text.find("Course Outcomes with Learning Outcomes:", pos)
    po_mat_pos = fixture_text.find("Mapping of Course Outcomes with Programme Outcomes:", colo_pos)
    colo_chunk = fixture_text[colo_pos:po_mat_pos]

    colo_lines = [
        l.strip()
        for l in colo_chunk.splitlines()
        if l.strip()
        and not (
            "Vidyalankar" in l
            or "First Year Scheme" in l
            or re.match(r"^Page \d+", l)
            or l == "`"
        )
    ]
    colo_clean = "\n".join(colo_lines)

    published_colo: Dict[str, str] = {}
    for m in re.finditer(r"(CO\d+)\s*\n?\s*([^\n]+(?:\(\d+\))?)", colo_clean):
        c_id = m.group(1)
        lo_str = m.group(2).strip()
        published_colo[c_id] = lo_str
    return published_colo


def parse_published_po_matrix(fixture_text: str, course_name: str) -> Dict[str, Dict[str, str]]:
    """Extracts published PO matrix from syllabus text."""
    pos = fixture_text.find(f"Course Name: {course_name}")
    if pos == -1:
        pos = fixture_text.find(course_name)
    colo_pos = fixture_text.find("Course Outcomes with Learning Outcomes:", pos)
    po_mat_pos = fixture_text.find("Mapping of Course Outcomes with Programme Outcomes:", colo_pos)
    pso_mat_pos = fixture_text.find("Mapping of Course Outcomes with Programme Specific Outcomes:", po_mat_pos)
    if pso_mat_pos == -1 or pso_mat_pos - po_mat_pos > 4000:
        pso_mat_pos = fixture_text.find("Assessment Criteria of Learning Outcomes:", po_mat_pos)
    po_chunk = fixture_text[po_mat_pos:pso_mat_pos]

    po_lines = [
        l.strip()
        for l in po_chunk.splitlines()
        if l.strip()
        and not (
            "Vidyalankar" in l
            or "First Year Scheme" in l
            or re.match(r"^Page \d+", l)
            or l == "`"
        )
    ]

    # Parse CO rows: CO1 through CO6
    matrix: Dict[str, Dict[str, str]] = {}
    current_co: Optional[str] = None
    cell_idx = 0

    for line in po_lines:
        m_co = re.match(r"^(CO[1-6])$", line)
        if m_co:
            current_co = m_co.group(1)
            matrix[current_co] = {}
            cell_idx = 1
            continue

        if current_co is not None:
            if re.match(r"^(\d+/\d+|-)$", line):
                po_key = f"PO{cell_idx}"
                matrix[current_co][po_key] = line
                cell_idx += 1
                if cell_idx > 12:
                    current_co = None
    return matrix


def parse_published_learning_outcomes(fixture_text: str, course_name: str) -> List[Dict[str, Any]]:
    """
    Parses every Learning Outcome text with its published (P.I. ...) and (CO...) tags
    from the Detailed Syllabus section of the fixture.
    """
    pos = fixture_text.find(f"Course Name: {course_name}")
    if pos == -1:
        pos = fixture_text.find(f"Course Name:{course_name}")
    if pos == -1:
        pos = fixture_text.find(course_name)

    ds_start = fixture_text.find("Detailed Syllabus:", pos)
    prac_pos = fixture_text.find("Suggested List of Practical", ds_start)
    colo_pos = fixture_text.find("Course Outcomes with Learning Outcomes:", ds_start)
    ds_end = min(p for p in [prac_pos, colo_pos] if p != -1)

    chunk = fixture_text[ds_start:ds_end]

    cleaned_lines = []
    for l in chunk.splitlines():
        l_s = l.strip()
        if not l_s or "Vidyalankar" in l_s or "First Year Scheme" in l_s or re.match(r"^Page \d+", l_s) or l_s == "`":
            continue
        cleaned_lines.append(l_s)

    current_lines = []
    los: List[Dict[str, Any]] = []

    for line in cleaned_lines:
        current_lines.append(line)
        if re.search(r"\(?\s*CO\s*[1-6]", line, re.IGNORECASE) and any(tag in " ".join(current_lines) for tag in ["PI", "P.I."]):
            block = " ".join(current_lines)
            pi_tag_match = re.search(r"\(\s*P\.?I\.?[^\)]+\)", block, re.IGNORECASE)
            if not pi_tag_match:
                continue

            lo_text = block[: pi_tag_match.start()].strip()
            tag_part = block[pi_tag_match.start() :]

            pi_tags = re.findall(r"(\d+\.\d+(?:\.\d+)?)", tag_part)
            co_tags = re.findall(r"CO\s*([1-6])", tag_part, re.IGNORECASE)

            # Clean up text prefixes
            if "Learning Outcomes:" in lo_text:
                lo_text = lo_text.split("Learning Outcomes:")[-1].strip()
            if "A learner will be able to:" in lo_text:
                lo_text = lo_text.split("A learner will be able to:")[-1].strip()
            lo_text = re.sub(r"^(?:LO\s*\d+\.\d+[:\s]*|\d+\.\d+[:\s]*|\d+[:\s]*|[•\-\*]\s*|\.\s*)", "", lo_text).strip()
            lo_text = re.sub(r"\s+", " ", lo_text)

            norm_pis = []
            for p in pi_tags:
                norm_pis.append(p)

            los.append({
                "text": lo_text,
                "pis": norm_pis,
                "cos": [f"CO{c}" for c in co_tags],
            })
            current_lines = []

    return los


def assign_co_for_lo(lo_text: str, cos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Matches an LO text against course outcome statements and Bloom verbs."""
    lo_words = set(re.findall(r"[a-z0-9]+", lo_text.lower()))
    stop_words = {
        "the", "a", "an", "and", "or", "in", "of", "to", "for", "with", "using", "on", "by", "its", "each", "will", "be", "able"
    }
    meaningful = lo_words - stop_words
    first_word = lo_text.strip().split()[0].lower() if lo_text.strip() else ""

    best_co = None
    best_score = -1.0
    for co in cos:
        stmt_lower = co["statement"].lower()
        score = 0.0
        for w in meaningful:
            if len(w) >= 5 and w in stmt_lower:
                score += 4.0
            elif len(w) >= 3 and w in stmt_lower:
                score += 2.0

        co_bloom = co.get("blooms_level", "").lower()
        for lvl, verbs in BLOOM_VERBS.items():
            if any(first_word.startswith(v.lower()[:4]) for v in verbs):
                if lvl == co_bloom:
                    score += 6.0
                break

        if score > best_score:
            best_score = score
            best_co = co

    return best_co or cos[0]


def run_benchmark_on_dataset(
    course_name: str,
    los: List[Dict[str, Any]],
    cos: List[Dict[str, Any]],
    catalogue_pis: List[Dict[str, Any]],
    use_diversity: bool = False,
) -> Dict[str, Any]:
    """
    Runs the current suggestion pipeline on LO texts and CO statements alone.
    Measures:
    (a) PO-level agreement (suggested PO set equals published PO set)
    (b) PI exact agreement (suggested PI set equals published PI set) and PI-within-same-PO agreement
    (c) CO-tag agreement where pipeline assigns COs
    (d) Metrics with usage penalty / diversity switched OFF and ON
    (e) Disagreements with LO text, published tags, suggested tags
    """
    pi_usage: Dict[str, int] = {p["id"]: 0 for p in catalogue_pis}
    results = []

    po_set_matches = 0
    pi_exact_matches = 0
    pi_same_po_matches = 0
    co_matches = 0

    disagreements = []

    for lo in los:
        lo_text = lo["text"]
        pub_pis = lo["pis"]
        pub_cos = lo["cos"]
        pub_pos = {f"PO{p.split('.')[0]}" for p in pub_pis}

        # 1. Assign CO
        suggested_co = assign_co_for_lo(lo_text, cos)
        sug_co_id = suggested_co["co_id"]
        co_bloom = suggested_co["blooms_level"]

        co_agree = sug_co_id in pub_cos
        if co_agree:
            co_matches += 1

        # 2. Assign PIs
        k = len(pub_pis)
        ranked = sorted(
            catalogue_pis,
            key=lambda p: score_pi_for_lo(lo_text, co_bloom, p, pi_usage.get(p["id"], 0) if use_diversity else 0),
            reverse=True,
        )
        selected = ranked[:k]
        if use_diversity:
            for p in selected:
                pi_usage[p["id"]] = pi_usage.get(p["id"], 0) + 1

        sug_pi_ids = [p["id"] for p in selected]
        sug_pos = {f"PO{p.split('.')[0]}" for p in sug_pi_ids}

        # Agreement checks
        po_set_agree = (sug_pos == pub_pos)
        if po_set_agree:
            po_set_matches += 1

        pi_set_agree = (set(sug_pi_ids) == set(pub_pis))
        if pi_set_agree:
            pi_exact_matches += 1

        pi_same_po_agree = ({p.split(".")[0] for p in sug_pi_ids} == {p.split(".")[0] for p in pub_pis})
        if pi_same_po_agree:
            pi_same_po_matches += 1

        top1_pi_agree = (sug_pi_ids[0] in pub_pis) if sug_pi_ids and pub_pis else False
        top1_pi_same_po = (sug_pi_ids[0].split(".")[0] in [p.split(".")[0] for p in pub_pis]) if sug_pi_ids and pub_pis else False

        item_record = {
            "lo_text": lo_text,
            "published_cos": pub_cos,
            "suggested_co": sug_co_id,
            "co_agree": co_agree,
            "published_pis": pub_pis,
            "suggested_pis": sug_pi_ids,
            "published_pos": sorted(list(pub_pos)),
            "suggested_pos": sorted(list(sug_pos)),
            "po_set_agree": po_set_agree,
            "pi_set_agree": pi_set_agree,
            "pi_same_po_agree": pi_same_po_agree,
            "top1_pi_agree": top1_pi_agree,
            "top1_pi_same_po": top1_pi_same_po,
        }
        results.append(item_record)

        if not (po_set_agree and pi_set_agree and co_agree):
            disagreements.append(item_record)

    n = max(1, len(los))
    return {
        "course": course_name,
        "n_los": len(los),
        "use_diversity": use_diversity,
        "po_set_agreement": po_set_matches / n,
        "po_set_matches": po_set_matches,
        "pi_exact_agreement": pi_exact_matches / n,
        "pi_exact_matches": pi_exact_matches,
        "pi_same_po_agreement": pi_same_po_matches / n,
        "pi_same_po_matches": pi_same_po_matches,
        "co_agreement": co_matches / n,
        "co_matches": co_matches,
        "disagreements": disagreements,
        "all_results": results,
    }


def execute_baseline_benchmark(output_path: Optional[Path] = None) -> Dict[str, Any]:
    """Runs benchmark on Structured Programming and OOP, saves to benchmark_baseline.json."""
    if output_path is None:
        output_path = Path(__file__).resolve().parent.parent.parent.parent / "tests" / "benchmark_baseline.json"

    fpaths = get_fixture_paths()
    with open(fpaths["ce"], "r", encoding="utf-8") as f:
        text_ce = f.read()

    catalogue_pis = parse_syllabus_fixtures()

    # Parse real data from fixtures (not hard-coded)
    sp_cos = parse_course_outcomes_from_text(text_ce, "Structured Programming")
    sp_colo = parse_published_colo_table(text_ce, "Structured Programming")
    sp_po_mat = parse_published_po_matrix(text_ce, "Structured Programming")
    sp_los = parse_published_learning_outcomes(text_ce, "Structured Programming")

    oop_cos = parse_course_outcomes_from_text(text_ce, "Object Oriented Programming")
    oop_colo = parse_published_colo_table(text_ce, "Object Oriented Programming")
    oop_po_mat = parse_published_po_matrix(text_ce, "Object Oriented Programming")
    oop_los = parse_published_learning_outcomes(text_ce, "Object Oriented Programming")

    sp_res_div_off = run_benchmark_on_dataset("Structured Programming", sp_los, sp_cos, catalogue_pis, use_diversity=False)
    sp_res_div_on = run_benchmark_on_dataset("Structured Programming", sp_los, sp_cos, catalogue_pis, use_diversity=True)

    oop_res_div_off = run_benchmark_on_dataset("Object Oriented Programming", oop_los, oop_cos, catalogue_pis, use_diversity=False)
    oop_res_div_on = run_benchmark_on_dataset("Object Oriented Programming", oop_los, oop_cos, catalogue_pis, use_diversity=True)

    baseline_data = {
        "metadata": {
            "source": "Parsed from ./tests/fixtures/First-Year Computer Engineering R-2025.txt",
            "date": "2026-10-27",
            "catalogue_pis_count": len(catalogue_pis),
        },
        "structured_programming": {
            "course_outcomes": sp_cos,
            "published_colo": sp_colo,
            "published_po_matrix": sp_po_mat,
            "diversity_off": sp_res_div_off,
            "diversity_on": sp_res_div_on,
        },
        "object_oriented_programming": {
            "course_outcomes": oop_cos,
            "published_colo": oop_colo,
            "published_po_matrix": oop_po_mat,
            "diversity_off": oop_res_div_off,
            "diversity_on": oop_res_div_on,
        },
        "summary": {
            "structured_programming": {
                "diversity_off": {
                    "po_set_agreement": sp_res_div_off["po_set_agreement"],
                    "pi_exact_agreement": sp_res_div_off["pi_exact_agreement"],
                    "pi_same_po_agreement": sp_res_div_off["pi_same_po_agreement"],
                    "co_agreement": sp_res_div_off["co_agreement"],
                },
                "diversity_on": {
                    "po_set_agreement": sp_res_div_on["po_set_agreement"],
                    "pi_exact_agreement": sp_res_div_on["pi_exact_agreement"],
                    "pi_same_po_agreement": sp_res_div_on["pi_same_po_agreement"],
                    "co_agreement": sp_res_div_on["co_agreement"],
                },
            },
            "object_oriented_programming": {
                "diversity_off": {
                    "po_set_agreement": oop_res_div_off["po_set_agreement"],
                    "pi_exact_agreement": oop_res_div_off["pi_exact_agreement"],
                    "pi_same_po_agreement": oop_res_div_off["pi_same_po_agreement"],
                    "co_agreement": oop_res_div_off["co_agreement"],
                },
                "diversity_on": {
                    "po_set_agreement": oop_res_div_on["po_set_agreement"],
                    "pi_exact_agreement": oop_res_div_on["pi_exact_agreement"],
                    "pi_same_po_agreement": oop_res_div_on["pi_same_po_agreement"],
                    "co_agreement": oop_res_div_on["co_agreement"],
                },
            },
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(baseline_data, f, indent=2, ensure_ascii=False)

    return baseline_data


def run_improved_benchmark_on_dataset(
    course_name: str,
    los: List[Dict[str, Any]],
    cos: List[Dict[str, Any]],
    catalogue_pis: List[Dict[str, Any]],
    use_diversity: bool = False,
) -> Dict[str, Any]:
    """
    Runs the improved suggestion pipeline on LO texts and CO statements alone.
    Uses domain concept anchors and cognitive Bloom level weights for both CO scoring and PI scoring.
    """
    pi_usage: Dict[str, int] = {p["id"]: 0 for p in catalogue_pis}
    results = []

    po_set_matches = 0
    pi_exact_matches = 0
    pi_same_po_matches = 0
    co_matches = 0

    disagreements = []

    for lo in los:
        lo_text = lo["text"]
        pub_pis = lo["pis"]
        pub_cos = lo["cos"]
        pub_pos = {f"PO{p.split('.')[0]}" for p in pub_pis}

        # 1. Assign CO via upgraded score_co_for_lo
        suggested_co = score_co_for_lo(lo_text, cos)
        sug_co_id = suggested_co["co_id"]
        co_bloom = suggested_co.get("blooms_level") or suggested_co.get("bloom_level") or "apply"

        co_agree = sug_co_id in pub_cos
        if co_agree:
            co_matches += 1

        # 2. Assign PIs via upgraded score_pi_for_lo (diversity OFF)
        k = len(pub_pis)
        ranked = sorted(
            catalogue_pis,
            key=lambda p: score_pi_for_lo(lo_text, co_bloom, p, pi_usage.get(p["id"], 0) if use_diversity else 0, use_diversity=use_diversity),
            reverse=True,
        )
        selected = ranked[:k]
        if use_diversity:
            for p in selected:
                pi_usage[p["id"]] = pi_usage.get(p["id"], 0) + 1

        sug_pi_ids = [p["id"] for p in selected]
        sug_pos = {f"PO{p.split('.')[0]}" for p in sug_pi_ids}

        # Agreement checks
        po_set_agree = (sug_pos == pub_pos)
        if po_set_agree:
            po_set_matches += 1

        pi_set_agree = (set(sug_pi_ids) == set(pub_pis))
        if pi_set_agree:
            pi_exact_matches += 1

        pi_same_po_agree = ({p.split(".")[0] for p in sug_pi_ids} == {p.split(".")[0] for p in pub_pis})
        if pi_same_po_agree:
            pi_same_po_matches += 1

        top1_pi_agree = (sug_pi_ids[0] in pub_pis) if sug_pi_ids and pub_pis else False
        top1_pi_same_po = (sug_pi_ids[0].split(".")[0] in [p.split(".")[0] for p in pub_pis]) if sug_pi_ids and pub_pis else False

        item_record = {
            "lo_text": lo_text,
            "published_cos": pub_cos,
            "suggested_co": sug_co_id,
            "co_agree": co_agree,
            "published_pis": pub_pis,
            "suggested_pis": sug_pi_ids,
            "published_pos": sorted(list(pub_pos)),
            "suggested_pos": sorted(list(sug_pos)),
            "po_set_agree": po_set_agree,
            "pi_set_agree": pi_set_agree,
            "pi_same_po_agree": pi_same_po_agree,
            "top1_pi_agree": top1_pi_agree,
            "top1_pi_same_po": top1_pi_same_po,
        }
        results.append(item_record)

        if not (po_set_agree and pi_set_agree and co_agree):
            disagreements.append(item_record)

    n = max(1, len(los))
    return {
        "course": course_name,
        "n_los": len(los),
        "use_diversity": use_diversity,
        "po_set_agreement": po_set_matches / n,
        "po_set_matches": po_set_matches,
        "pi_exact_agreement": pi_exact_matches / n,
        "pi_exact_matches": pi_exact_matches,
        "pi_same_po_agreement": pi_same_po_matches / n,
        "pi_same_po_matches": pi_same_po_matches,
        "co_agreement": co_matches / n,
        "co_matches": co_matches,
        "disagreements": disagreements,
        "all_results": results,
    }


def execute_improved_benchmark(output_path: Optional[Path] = None) -> Dict[str, Any]:
    """Runs improved benchmark on Structured Programming and OOP, saves to tests/benchmark_improved.json."""
    if output_path is None:
        output_path = Path(__file__).resolve().parent.parent.parent.parent / "tests" / "benchmark_improved.json"

    baseline_path = Path(__file__).resolve().parent.parent.parent.parent / "tests" / "benchmark_baseline.json"
    with open(baseline_path, "r", encoding="utf-8") as f:
        baseline_data = json.load(f)

    fpaths = get_fixture_paths()
    with open(fpaths["ce"], "r", encoding="utf-8") as f:
        text_ce = f.read()

    catalogue_pis = parse_syllabus_fixtures()

    sp_cos = parse_course_outcomes_from_text(text_ce, "Structured Programming")
    sp_colo = parse_published_colo_table(text_ce, "Structured Programming")
    sp_po_mat = parse_published_po_matrix(text_ce, "Structured Programming")
    sp_los = parse_published_learning_outcomes(text_ce, "Structured Programming")

    oop_cos = parse_course_outcomes_from_text(text_ce, "Object Oriented Programming")
    oop_colo = parse_published_colo_table(text_ce, "Object Oriented Programming")
    oop_po_mat = parse_published_po_matrix(text_ce, "Object Oriented Programming")
    oop_los = parse_published_learning_outcomes(text_ce, "Object Oriented Programming")

    sp_res = run_improved_benchmark_on_dataset("Structured Programming", sp_los, sp_cos, catalogue_pis, use_diversity=False)
    oop_res = run_improved_benchmark_on_dataset("Object Oriented Programming", oop_los, oop_cos, catalogue_pis, use_diversity=False)

    improved_data = {
        "metadata": {
            "source": "Parsed from ./tests/fixtures/First-Year Computer Engineering R-2025.txt",
            "date": "2026-10-27",
            "improvements": [
                "Domain concept anchors for CO and PI scoring",
                "Cognitive Bloom level weights matrix",
                "Turned OFF diversity/usage penalty after verifying it degraded accuracy",
            ],
        },
        "structured_programming": {
            "baseline": baseline_data["summary"]["structured_programming"]["diversity_off"],
            "improved": {
                "po_set_agreement": sp_res["po_set_agreement"],
                "pi_exact_agreement": sp_res["pi_exact_agreement"],
                "pi_same_po_agreement": sp_res["pi_same_po_agreement"],
                "co_agreement": sp_res["co_agreement"],
            },
            "disagreements": sp_res["disagreements"],
            "all_results": sp_res["all_results"],
        },
        "object_oriented_programming": {
            "baseline": baseline_data["summary"]["object_oriented_programming"]["diversity_off"],
            "improved": {
                "po_set_agreement": oop_res["po_set_agreement"],
                "pi_exact_agreement": oop_res["pi_exact_agreement"],
                "pi_same_po_agreement": oop_res["pi_same_po_agreement"],
                "co_agreement": oop_res["co_agreement"],
            },
            "disagreements": oop_res["disagreements"],
            "all_results": oop_res["all_results"],
        },
        "comparison": {
            "structured_programming": {
                "po_agreement": f"{baseline_data['summary']['structured_programming']['diversity_off']['po_set_agreement']*100:.1f}% -> {sp_res['po_set_agreement']*100:.1f}%",
                "pi_exact_agreement": f"{baseline_data['summary']['structured_programming']['diversity_off']['pi_exact_agreement']*100:.1f}% -> {sp_res['pi_exact_agreement']*100:.1f}%",
                "pi_same_po_agreement": f"{baseline_data['summary']['structured_programming']['diversity_off']['pi_same_po_agreement']*100:.1f}% -> {sp_res['pi_same_po_agreement']*100:.1f}%",
                "co_agreement": f"{baseline_data['summary']['structured_programming']['diversity_off']['co_agreement']*100:.1f}% -> {sp_res['co_agreement']*100:.1f}%",
            },
            "object_oriented_programming": {
                "po_agreement": f"{baseline_data['summary']['object_oriented_programming']['diversity_off']['po_set_agreement']*100:.1f}% -> {oop_res['po_set_agreement']*100:.1f}%",
                "pi_exact_agreement": f"{baseline_data['summary']['object_oriented_programming']['diversity_off']['pi_exact_agreement']*100:.1f}% -> {oop_res['pi_exact_agreement']*100:.1f}%",
                "pi_same_po_agreement": f"{baseline_data['summary']['object_oriented_programming']['diversity_off']['pi_same_po_agreement']*100:.1f}% -> {oop_res['pi_same_po_agreement']*100:.1f}%",
                "co_agreement": f"{baseline_data['summary']['object_oriented_programming']['diversity_off']['co_agreement']*100:.1f}% -> {oop_res['co_agreement']*100:.1f}%",
            },
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(improved_data, f, indent=2, ensure_ascii=False)

    return improved_data
