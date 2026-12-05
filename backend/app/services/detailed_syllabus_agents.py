"""
Modular agents for Detailed Syllabus Studio.

Every section is independently generable, regenerable, editable, and approvable:
- preamble
- objectives (3 Course Objectives)
- course_outcomes (5-6 COs with verb-based Bloom's level)
- module_co_map
- learning_outcomes (5-6 LOs per module: "LOx.y <statement> <PI code>", 1-3 official PIs from
  the Phase A sanitized programme catalogue + 3-PSO mapping)
- matrices (STRICTLY derived via canonical `compute_mappings`, N = total LOs, 3 PSO cols, zero LLM math)
- assessment_criteria (Annexure per LO/module with ISA/MSE/ESE/LAB)
- resources (Textbooks, Reference Books, Online References verified via Open Library / Crossref / HTTP 200;
  unverifiable entries dropped and marked "Faculty to add")

STRICT RULE:
Credits, hours, marks, vertical, and semester come ONLY from `confirmed_structure_facts`.
Never from the LLM.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from app.services.catalogue_service import get_catalogue, sanitize_catalogue_data
from app.services.external_verifier_service import (
    verify_book_with_open_library,
    verify_web_resource,
)
from app.services.generators.base_generator import (
    classify_bloom_from_verb,
    parse_textbook_citation,
)
from app.services.mapping_engine import (
    BLOOM_VERBS,
    build_catalogue_pi_index,
    compute_mappings,
    is_non_core_pi_text,
    pick_clean_pi_for_po,
    resolve_co_module_mapping,
    score_pi_for_lo,
    select_pso_for_lo,
)

logger = logging.getLogger(__name__)

VALID_BLOOM_LABELS = {
    "remember": "Remembering",
    "remembering": "Remembering",
    "understand": "Understanding",
    "understanding": "Understanding",
    "apply": "Applying",
    "applying": "Applying",
    "analyze": "Analysing",
    "analyzing": "Analysing",
    "analyse": "Analysing",
    "analysing": "Analysing",
    "evaluate": "Evaluating",
    "evaluating": "Evaluating",
    "create": "Creating",
    "creating": "Creating",
}


def _call_groq_json(prompt: str, *, allow_llm: bool = True, max_tokens: int = 1800) -> Optional[Dict[str, Any]]:
    """Optional Groq JSON call; returns None cleanly if offline or key unavailable."""
    if not allow_llm:
        return None
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from groq import Groq

        client = Groq(api_key=api_key)
        resp = client.chat.completions.create(
            model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
        raw = (resp.choices[0].message.content or "").strip()
        return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning("Detailed Syllabus agent LLM call fell back to deterministic builder: %s", exc)
        return None


def _clean_generated_topics(raw_list: Any) -> List[str]:
    from app.services.detailed_syllabus_parser import is_syllabus_metadata_line

    out: List[str] = []
    for t in (raw_list or []):
        s = re.sub(r"^[\-\*\d\.\)\s]+", "", str(t or "")).strip(" .,:;")
        if len(s) >= 4 and s.upper() != "NA" and not is_syllabus_metadata_line(s) and s not in out:
            out.append(s)
    return out


def _deterministic_module_topics(module_title: str, course_name: str) -> List[str]:
    """Generate clean subtopics from module title and course domain when syllabus omits topic lines."""
    mt = re.sub(r"\s+", " ", (module_title or "").strip())
    cn = re.sub(r"\s+", " ", (course_name or "").strip())
    low_m = mt.lower()
    low_c = cn.lower()

    # Exact, non-generic breakdown keyed by common engineering syllabus phrases & course context
    topics: List[str] = []
    if "probability" in low_m and "graph" in low_m:
        topics = [
            "Sample space, random variables, joint and conditional probability distributions",
            "Bayes' theorem, chain rule, marginalization, and conditional independence",
            "Directed and undirected graph fundamentals: paths, trails, cliques, and DAGs",
            "Representation of dependencies using graphical structures",
        ]
    elif "bayesian network" in low_m:
        topics = [
            "Directed acyclic graphs (DAGs) and local Conditional Probability Distributions (CPDs)",
            "D-separation, Markov blanket, and factorization in Bayesian Networks",
            "Exact inference via Variable Elimination and Clique Tree Propagation",
            "Approximate inference using ancestral, rejection, and Gibbs sampling",
        ]
    elif "markov network" in low_m or "markov random" in low_m:
        topics = [
            "Undirected graphical models, clique potentials, and Gibbs distributions",
            "Pairwise and factor graph representations and log-linear models",
            "Global, local, and pairwise Markov properties (Hammersley-Clifford theorem)",
            "Exact and loopy Belief Propagation for inference on Markov Networks",
        ]
    elif "hidden markov" in low_m or "hmm" in low_m:
        topics = [
            "Markov chains, hidden states, observation emission and transition probabilities",
            "Filtering and smoothing with the Forward-Backward algorithm",
            "Most probable state sequence decoding using the Viterbi algorithm",
            "Unsupervised parameter estimation via Expectation-Maximization (Baum-Welch)",
        ]
    elif ("learning" in low_m and ("action" in low_m or "decision" in low_m)) or "decision" in low_m:
        topics = [
            "Maximum Likelihood (MLE) and Bayesian parameter estimation with complete and incomplete data",
            "Structure learning: score-based search and constraint-based independence tests",
            "Influence diagrams: chance, decision, and utility nodes and expected utility",
            "Policy evaluation and Sequential Decision Problems / Markov Decision Processes",
        ]
    elif "application" in low_m:
        domain_hint = f" in {cn}" if cn else ""
        topics = [
            f"Computer vision and image segmentation applications{domain_hint}",
            f"Natural language processing and sequence tagging applications{domain_hint}",
            f"Bioinformatics and gene regulatory network modeling{domain_hint}",
            f"Medical diagnosis, risk assessment, and end-to-end case studies{domain_hint}",
        ]
    else:
        # Generic-free combinatorial subtopic breakdown grounded strictly in `module_title` & `course_name`
        chunks = [
            re.sub(r"^\b(introduction to|fundamentals of|overview of|advanced)\b\s*", "", p, flags=re.IGNORECASE).strip()
            for p in re.split(r"\s*(?:&|,|/|\band\b)\s*", mt, flags=re.IGNORECASE)
            if p.strip()
        ]
        head = chunks[0] if chunks else mt
        tail = chunks[1] if len(chunks) > 1 else head
        topics = [
            f"Core principles, formal definitions, and mathematical basis of {head}",
            f"Models, algorithms, and design techniques for {tail}",
            f"Analytical comparison, complexity, and trade-offs in {mt}",
            f"Applied workflows and problem solving with {mt}" + (f" for {cn}" if cn else ""),
        ]
    return topics[:6]


def ensure_module_topics_and_content(
    modules: List[Dict[str, Any]],
    *,
    course_name: str = "",
    course_code: str = "",
    allow_llm: bool = True,
) -> List[Dict[str, Any]]:
    """
    Guarantee every module has non-empty clean topic text:
    - Always scrubs document headers/footers/course-code banners first.
    - When a module lacks topic text (uploaded syllabus gave titles/hours only),
      generates module topics from the module title + course context and marks
      `topics_status = "generated - review"`.
    """
    from app.services.detailed_syllabus_parser import is_syllabus_metadata_line, sanitize_module_text, _split_topics

    cleaned_in: List[Dict[str, Any]] = []
    need_gen_indices: List[int] = []

    for idx, mod in enumerate(modules or []):
        mc = dict(mod)
        m_no = int(mc.get("module_no") or mc.get("module_number") or (idx + 1))
        mc["module_no"] = m_no
        title = str(mc.get("title") or mc.get("module_name") or f"Module {m_no}").strip()
        mc["title"] = title

        raw_c = sanitize_module_text(str(mc.get("content") or ""))
        raw_topics = [
            sanitize_module_text(str(t))
            for t in (mc.get("topics") or [])
            if str(t or "").strip() and not is_syllabus_metadata_line(str(t))
        ]
        clean_topics = [t for t in raw_topics if t and t.upper() != "NA"]
        if not clean_topics and raw_c and raw_c.upper() != "NA":
            clean_topics = _split_topics(raw_c)

        if clean_topics:
            mc["topics"] = clean_topics
            mc["content"] = "; ".join(clean_topics) if (not raw_c or raw_c.upper() == "NA") else raw_c
            mc.setdefault("topics_status", "from_syllabus")
        else:
            mc["topics"] = []
            mc["content"] = ""
            need_gen_indices.append(idx)
        cleaned_in.append(mc)

    if need_gen_indices:
        llm_topics_by_no: Dict[int, List[str]] = {}
        if allow_llm:
            missing_list = [
                {
                    "module_no": cleaned_in[i]["module_no"],
                    "title": cleaned_in[i]["title"],
                    "hours": cleaned_in[i].get("hours"),
                }
                for i in need_gen_indices
            ]
            prompt = (
                f"Generate 4-5 concise university syllabus subtopics for each module of '{course_name or course_code}'.\n"
                f"Modules missing topics: {json.dumps(missing_list)}\n"
                "Rules: subtopics must stay strictly within each module's title and course subject; no headers/course codes/NA.\n"
                'Return JSON: {"modules": [{"module_no": 1, "topics": ["...", "..."]}]}'
            )
            data = _call_groq_json(prompt, allow_llm=True, max_tokens=1400)
            if isinstance(data, dict):
                for item in (data.get("modules") or []):
                    if isinstance(item, dict) and item.get("module_no") is not None:
                        tlist = _clean_generated_topics(item.get("topics"))
                        if tlist:
                            llm_topics_by_no[int(item["module_no"])] = tlist

        for i in need_gen_indices:
            mc = cleaned_in[i]
            m_no = int(mc["module_no"])
            tlist = llm_topics_by_no.get(m_no) or _deterministic_module_topics(mc["title"], course_name)
            mc["topics"] = tlist
            mc["content"] = "; ".join(tlist)
            mc["topics_status"] = "generated - review"

    return cleaned_in


def generate_suggested_practicals(
    modules: List[Dict[str, Any]],
    *,
    course_name: str = "",
    course_code: str = "",
    existing_practicals: Optional[List[Dict[str, Any]]] = None,
    allow_llm: bool = True,
) -> List[Dict[str, Any]]:
    """
    If `existing_practicals` has valid non-empty items, normalize & return them.
    Otherwise generate 6-8 domain-grounded lab practical titles mapped across the modules,
    marked `status = "suggested"`.
    """
    kept: List[Dict[str, Any]] = []
    for p in (existing_practicals or []):
        if isinstance(p, dict):
            title = str(p.get("title") or p.get("experiment_name") or p.get("topic") or "").strip()
        else:
            title = str(p or "").strip()
        if title and title.upper() != "NA":
            kept.append({
                "sr_no": len(kept) + 1,
                "title": title,
                "topic": title,
                "module_no": (p.get("module_no") if isinstance(p, dict) else None),
                "status": (p.get("status") if isinstance(p, dict) and p.get("status") else "from_syllabus"),
            })
    if kept:
        return kept

    mods = modules or []
    target = max(6, min(8, len(mods) + 1 if mods else 6))
    generated: List[Dict[str, Any]] = []

    if allow_llm and mods:
        mod_ctx = [
            {
                "module_no": m.get("module_no"),
                "title": m.get("title"),
                "topics": (m.get("topics") or [])[:4],
            }
            for m in mods
        ]
        prompt = (
            f"Suggest {target} hands-on laboratory practicals for course '{course_code} {course_name}' "
            f"covering at least one practical per syllabus module.\nModules: {json.dumps(mod_ctx)}\n"
            'Return JSON: {"practicals": [{"sr_no": 1, "title": "...", "module_no": 1}]}'
        )
        data = _call_groq_json(prompt, allow_llm=True, max_tokens=1000)
        if isinstance(data, dict):
            for idx, item in enumerate((data.get("practicals") or [])[:8], start=1):
                if isinstance(item, dict) and str(item.get("title") or "").strip():
                    t = str(item["title"]).strip()
                    generated.append({
                        "sr_no": len(generated) + 1,
                        "title": t,
                        "topic": t,
                        "module_no": item.get("module_no") or ((idx - 1) % max(1, len(mods)) + 1),
                        "status": "suggested",
                    })

    if not generated:
        verbs = ["Implement and test", "Design and simulate", "Model and evaluate", "Build and analyze", "Develop and benchmark", "Apply and validate"]
        idx = 0
        # Ensure at least one practical per module, topped up to >= 6
        base_mods = mods if mods else [{"module_no": i + 1, "title": f"{course_name or 'Core'} Topic {i + 1}", "topics": []} for i in range(6)]
        while len(generated) < max(6, len(base_mods)) and len(generated) < 8:
            m = base_mods[idx % len(base_mods)]
            m_no = int(m.get("module_no") or ((idx % len(base_mods)) + 1))
            m_title = str(m.get("title") or f"Module {m_no}").strip()
            t_list = m.get("topics") or []
            focus = str(t_list[idx // len(base_mods)]).strip() if (idx // len(base_mods)) < len(t_list) else (str(t_list[0]).strip() if t_list else m_title)
            verb = verbs[idx % len(verbs)]
            p_title = f"{verb} {focus} ({m_title}) [Suggested]" if course_name else f"{verb} {focus} [Suggested]"
            generated.append({
                "sr_no": len(generated) + 1,
                "title": p_title,
                "topic": p_title,
                "module_no": m_no,
                "status": "suggested",
            })
            idx += 1

    return generated[:8]


def _module_summary_text(modules: List[Dict[str, Any]]) -> str:
    parts = []
    for m in modules:
        topics = ", ".join((m.get("topics") or [])[:8]) or (m.get("content") or "")[:180]
        parts.append(f"Module {m.get('module_no')}: {m.get('title')} ({m.get('hours')} hrs) — {topics}")
    return "\n".join(parts)


def build_header_from_confirmed_facts(
    confirmed_structure_facts: Dict[str, Any],
    *,
    prerequisites_input: str = "",
    prerequisite_for_input: str = "",
    ksa_mapping: str = "",
) -> Dict[str, Any]:
    """
    Build the Detailed Syllabus header strictly from `confirmed_structure_facts`.
    Credits, hours, marks, vertical, and semester NEVER come from the LLM.
    Missing optional fields use 'Faculty to enter: <field>'.
    """
    cf_course = confirmed_structure_facts.get("course") or {}
    paired_lab = confirmed_structure_facts.get("paired_lab_course")
    prereqs_res = confirmed_structure_facts.get("prerequisites_resolved") or {}

    course_name = str(cf_course.get("title") or "").strip() or "Faculty to enter: Course Name"
    course_code = str(cf_course.get("code") or "").strip() or "Faculty to enter: Course Code"
    vertical = str(cf_course.get("vertical") or "").strip() or "Faculty to enter: Vertical/ Sub-Vertical"
    sem_val = cf_course.get("preferred_semester")
    recommended_semester = str(sem_val).strip() if sem_val is not None and str(sem_val).strip() else "Faculty to enter: Recommended Semester"

    if ksa_mapping and ksa_mapping.strip():
        ksa = ksa_mapping.strip()
    elif paired_lab or (cf_course.get("practical_hours") or 0) > 0:
        ksa = "Knowledge & Skill"
    else:
        ksa = "Knowledge & Skill"

    def _fmt_resolved(items: List[Dict[str, Any]], fallback_text: str, field_label: str) -> str:
        formatted: List[str] = []
        for it in items or []:
            code = str(it.get("code") or it.get("input") or "").strip()
            title = str(it.get("title") or "").strip()
            sem = it.get("semester")
            if code and title and sem is not None:
                formatted.append(f"{code} ({title}, Sem {sem})")
            elif code and title:
                formatted.append(f"{code} ({title})")
            elif code:
                formatted.append(code)
        if formatted:
            return ", ".join(formatted)
        fb = (fallback_text or "").strip()
        if fb:
            return fb
        return f"Faculty to enter: {field_label}"

    prereq_str = _fmt_resolved(
        prereqs_res.get("prerequisites") or [],
        prerequisites_input,
        "Pre-requisite required",
    )
    prereq_for_str = _fmt_resolved(
        prereqs_res.get("prerequisite_for") or [],
        prerequisite_for_input,
        "Pre-requisite for",
    )

    return {
        "course_name": course_name,
        "course_code": course_code,
        "vertical": vertical,
        "ksa_mapping": ksa,
        "prerequisites": prereq_str,
        "prerequisite_for": prereq_for_str,
        "recommended_semester": recommended_semester,
    }


# ---------------------------------------------------------------------------
# Agent 1: Preamble
# ---------------------------------------------------------------------------


def generate_preamble(
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    *,
    instruction: Optional[str] = None,
    allow_llm: bool = True,
) -> str:
    c = confirmed_structure_facts.get("course") or {}
    title = c.get("title") or "this course"
    code = c.get("code") or ""
    mod_titles = [str(m.get("title") or "").strip() for m in modules if m.get("title")]

    prompt = (
        f"Write a concise, authoritative academic Preamble (1 paragraph, 60-110 words) for the university "
        f"B.Tech course '{title}' ({code}). Ground it ONLY in these syllabus modules:\n"
        f"{_module_summary_text(modules)}\n"
        f"{f'Faculty instruction: {instruction}' if instruction else ''}\n"
        'Return strict JSON: {"preamble": "..."}'
    )
    llm_res = _call_groq_json(prompt, allow_llm=allow_llm, max_tokens=400)
    if llm_res and isinstance(llm_res.get("preamble"), str) and len(llm_res["preamble"].strip()) >= 40:
        return llm_res["preamble"].strip()

    listed = ", ".join(mod_titles[:5]) if mod_titles else "core theoretical and applied concepts"
    return (
        f"This course introduces learners to the foundational principles, algorithms, and engineering practices "
        f"of {title}. Through structured coverage of {listed}, students build analytical and practical competence "
        f"to model, implement, and evaluate real-world computing solutions relevant to modern software systems."
    )


# ---------------------------------------------------------------------------
# Agent 2: 3 Course Objectives
# ---------------------------------------------------------------------------


def generate_objectives(
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    *,
    instruction: Optional[str] = None,
    allow_llm: bool = True,
) -> List[str]:
    c = confirmed_structure_facts.get("course") or {}
    title = c.get("title") or "this course"
    mod_titles = [str(m.get("title") or "").strip() for m in modules if m.get("title")]

    prompt = (
        f"Write EXACTLY 3 concise academic Course Objectives for '{title}', each starting with 'To enable learners to...' "
        f"or 'To provide...'. Ground them strictly in these modules:\n{_module_summary_text(modules)}\n"
        f"{f'Faculty instruction: {instruction}' if instruction else ''}\n"
        'Return strict JSON: {"objectives": ["...", "...", "..."]}'
    )
    llm_res = _call_groq_json(prompt, allow_llm=allow_llm, max_tokens=450)
    if llm_res and isinstance(llm_res.get("objectives"), list):
        cleaned = [str(o).strip().lstrip("•-*0123456789. ") for o in llm_res["objectives"] if str(o).strip()]
        if len(cleaned) >= 3:
            return cleaned[:3]

    first_group = ", ".join(mod_titles[:2]) if mod_titles else f"the core foundations of {title}"
    mid_group = ", ".join(mod_titles[2:4]) if len(mod_titles) > 2 else f"key algorithms and techniques in {title}"
    end_group = ", ".join(mod_titles[4:]) if len(mod_titles) > 4 else f"advanced applications of {title}"
    return [
        f"To enable learners to understand the foundational principles and conceptual frameworks of {title}, including {first_group}.",
        f"To enable learners to apply analytical methods and algorithmic techniques for {mid_group}.",
        f"To enable learners to design, implement, and evaluate practical systems covering {end_group}.",
    ]


# ---------------------------------------------------------------------------
# Agent 3: 5-6 Course Outcomes with verb-based Bloom's level
# ---------------------------------------------------------------------------


def generate_course_outcomes(
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    *,
    instruction: Optional[str] = None,
    allow_llm: bool = True,
) -> List[Dict[str, Any]]:
    c = confirmed_structure_facts.get("course") or {}
    title = c.get("title") or "this course"
    target_count = 6 if len(modules) >= 6 else max(5, min(6, len(modules) or 5))

    prompt = (
        f"Generate EXACTLY {target_count} Course Outcomes (CO1..CO{target_count}) for '{title}' "
        f"aligned to these syllabus modules:\n{_module_summary_text(modules)}\n"
        "Each CO statement MUST start with a clear Bloom's action verb (Explain, Apply, Implement, Analyze, Evaluate, Design). "
        "Include `related_modules` (list of 1-based module numbers).\n"
        f"{f'Faculty instruction: {instruction}' if instruction else ''}\n"
        'Return strict JSON: {"course_outcomes": [{"co_id": "CO1", "statement": "...", "related_modules": [1]}]}'
    )
    llm_res = _call_groq_json(prompt, allow_llm=allow_llm, max_tokens=900)
    cos_out: List[Dict[str, Any]] = []
    if llm_res and isinstance(llm_res.get("course_outcomes"), list):
        for idx, item in enumerate(llm_res["course_outcomes"][:6]):
            if not isinstance(item, dict):
                continue
            stmt = str(item.get("statement") or "").strip()
            if not stmt:
                continue
            co_id = f"CO{idx + 1}"
            bloom = classify_bloom_from_verb(stmt, str(item.get("blooms_level") or ""))
            rel = item.get("related_modules")
            rel_nums = [int(x) for x in rel if str(x).isdigit()] if isinstance(rel, list) else []
            cos_out.append({
                "co_id": co_id,
                "statement": stmt,
                "blooms_level": bloom,
                "related_modules": rel_nums,
            })

    if len(cos_out) >= 5:
        return cos_out

    # Deterministic domain-grounded fallback (5-6 COs with verb-driven Bloom progression)
    verb_templates = [
        ("Explain", "core concepts, principles, and foundational models of {topic}."),
        ("Apply", "algorithmic techniques and computational methods for {topic}."),
        ("Implement", "structured models and practical procedures covering {topic}."),
        ("Analyze", "trade-offs, complexity, and system behavior across {topic}."),
        ("Evaluate", "methods, performance metrics, and design alternatives in {topic}."),
        ("Design", "integrated solutions and applications utilizing {topic}."),
    ]
    cos_out = []
    for i in range(target_count):
        verb, tmpl = verb_templates[i % len(verb_templates)]
        if i < len(modules):
            m = modules[i]
            m_no = int(m.get("module_no") or (i + 1))
            m_title = str(m.get("title") or f"Module {m_no}").strip().rstrip(".")
            top_topics = ", ".join((m.get("topics") or [])[:3])
            topic_phrase = f"{m_title} ({top_topics})" if top_topics and len(top_topics) < 90 else m_title
            rel_mods = [m_no]
        else:
            topic_phrase = f"advanced engineering applications of {title}"
            rel_mods = [int(modules[-1].get("module_no") or len(modules))] if modules else [1]
        stmt = f"{verb} {tmpl.format(topic=topic_phrase)}"
        bloom = classify_bloom_from_verb(stmt)
        cos_out.append({
            "co_id": f"CO{i + 1}",
            "statement": stmt,
            "blooms_level": bloom,
            "related_modules": rel_mods,
        })
    return cos_out


# ---------------------------------------------------------------------------
# Agent 4: Module -> CO Mapping + 5-6 LOs per Module with Official PIs & PSOs
# ---------------------------------------------------------------------------


def generate_module_co_mapping(
    modules: List[Dict[str, Any]],
    course_outcomes: List[Dict[str, Any]],
) -> Dict[str, List[str]]:
    """Return `{str(module_no): [co_id, ...]}` deterministically aligned with Phase A."""
    co_to_mods, mod_to_co = resolve_co_module_mapping(course_outcomes, modules)
    out: Dict[str, List[str]] = {}
    for idx, m in enumerate(modules):
        m_no = int(m.get("module_no") or (idx + 1))
        existing = [c.replace(" ", "").upper() for c in (m.get("mapped_cos") or []) if str(c).strip()]
        if existing:
            out[str(m_no)] = existing
        else:
            owner = mod_to_co.get(m_no)
            if not owner and course_outcomes:
                owner = course_outcomes[min(idx, len(course_outcomes) - 1)]["co_id"]
            out[str(m_no)] = [owner or f"CO{min(m_no, 6)}"]
    return out


def _pick_official_pis_for_lo(
    lo_text: str,
    co_bloom: str,
    pi_index: Dict[str, Dict[str, Any]],
    candidate_pis: Optional[List[str]] = None,
    max_pis: int = 2,
) -> List[str]:
    """
    Validate or select 1-3 official PIs strictly from the Phase A sanitized catalogue.
    Drops any polluted/non-core/unknown PI and replaces with a clean official PI.
    """
    valid: List[str] = []
    for raw_pid in (candidate_pis or []):
        pid = str(raw_pid).strip()
        if pid in pi_index and not is_non_core_pi_text(pi_index[pid].get("text", "")):
            if pid not in valid:
                valid.append(pid)
        elif re.match(r"^(\d{1,2})\.", pid):
            po_num = int(pid.split(".")[0])
            alt = pick_clean_pi_for_po(po_num, lo_text, co_bloom, pi_index, set(valid))
            if alt and alt not in valid:
                valid.append(alt)

    if valid:
        return valid[:3]

    # Deterministic scoring against sanitized official PI catalogue
    scored: List[Tuple[float, str]] = []
    for pid, info in pi_index.items():
        if is_non_core_pi_text(info.get("text", "")):
            continue
        sc = score_pi_for_lo(lo_text, co_bloom, info)
        scored.append((sc, pid))
    scored.sort(key=lambda x: (-x[0], x[1]))

    chosen: List[str] = []
    seen_pos = set()
    for sc, pid in scored:
        po_num = int(pid.split(".")[0])
        if not chosen or (len(chosen) < max_pis and po_num not in seen_pos and sc >= (scored[0][0] * 0.78)):
            chosen.append(pid)
            seen_pos.add(po_num)
        if len(chosen) >= max_pis:
            break
    if not chosen and scored:
        chosen.append(scored[0][1])
    return chosen[:3]


def generate_learning_outcomes(
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    course_outcomes: List[Dict[str, Any]],
    module_co_map: Dict[str, List[str]],
    *,
    program: Optional[str] = None,
    instruction: Optional[str] = None,
    allow_llm: bool = True,
) -> List[Dict[str, Any]]:
    """
    Generate 5-6 Learning Outcomes per module formatted as 'LOx.y <statement> <PI code>',
    each carrying 1-3 official PIs from the sanitized Phase A catalogue and 3-PSO tags.
    """
    catalogue = get_catalogue(program or "B.Tech in Information Technology")
    clean_cat = sanitize_catalogue_data(catalogue) or {}
    pi_index = build_catalogue_pi_index(clean_cat)
    catalogue_psos = [p for p in (clean_cat.get("psos") or []) if int(p.get("pso_num") or 0) in (1, 2, 3)][:3]

    co_bloom_by_id = {
        c["co_id"]: str(c.get("blooms_level") or "Applying").lower()
        for c in course_outcomes
    }
    target_per_mod = 6 if len(modules) <= 6 else 5
    course_title = (confirmed_structure_facts.get("course") or {}).get("title") or "this course"

    # Try single structured LLM pass for rich module-specific LO statements (PIs still sanitized strictly!)
    llm_los_by_mod: Dict[int, List[Dict[str, Any]]] = {}
    if allow_llm and modules:
        prompt = (
            f"Generate EXACTLY {target_per_mod} concise, measurable Learning Outcomes (LOx.1..LOx.{target_per_mod}) "
            f"for EACH module of '{course_title}'.\n"
            f"Modules:\n{_module_summary_text(modules)}\n"
            "Rules:\n"
            "- Each LO is ONE specific sentence starting with a Bloom action verb matching the module's CO.\n"
            "- Cover every major topic of the module.\n"
            f"{f'Faculty instruction: {instruction}' if instruction else ''}\n"
            'Return strict JSON: {"modules": [{"module_no": 1, "los": [{"text": "..."}]}]}'
        )
        llm_res = _call_groq_json(prompt, allow_llm=allow_llm, max_tokens=2600)
        if llm_res and isinstance(llm_res.get("modules"), list):
            for m_item in llm_res["modules"]:
                if isinstance(m_item, dict) and str(m_item.get("module_no", "")).isdigit():
                    m_no = int(m_item["module_no"])
                    raw_list = [x for x in (m_item.get("los") or []) if isinstance(x, dict) and str(x.get("text") or "").strip()]
                    if len(raw_list) >= 5:
                        llm_los_by_mod[m_no] = raw_list[:6]

    learning_outcomes: List[Dict[str, Any]] = []
    for idx, m in enumerate(modules):
        m_no = int(m.get("module_no") or (idx + 1))
        m_title = str(m.get("title") or f"Module {m_no}").strip().rstrip(".")
        topics = [t.strip() for t in (m.get("topics") or []) if str(t).strip()]
        if not topics:
            topics = [m_title]
        mapped_cos = module_co_map.get(str(m_no)) or [course_outcomes[min(idx, max(0, len(course_outcomes) - 1))]["co_id"] if course_outcomes else f"CO{m_no}"]
        owner_co = mapped_cos[0]
        raw_bloom = co_bloom_by_id.get(owner_co, "applying")
        bloom_key = next((k for k in BLOOM_VERBS if raw_bloom.startswith(k[:4])), "apply")
        verbs = BLOOM_VERBS.get(bloom_key, BLOOM_VERBS["apply"])

        mod_lo_texts: List[str] = []
        if m_no in llm_los_by_mod:
            mod_lo_texts = [str(x["text"]).strip() for x in llm_los_by_mod[m_no][:target_per_mod]]

        # Pad / build deterministically from real module topics so EVERY module has 5-6 specific LOs
        while len(mod_lo_texts) < target_per_mod:
            k = len(mod_lo_texts)
            verb = verbs[k % len(verbs)]
            topic = topics[k % len(topics)]
            if k < len(topics):
                stmt = f"{verb} {topic} in the context of {m_title}."
            elif k == target_per_mod - 1:
                stmt = f"{verb} integrated solutions combining {topics[0]} and {topics[-1]} for {m_title}."
            else:
                stmt = f"{verb} practical techniques and trade-offs of {topic} within {m_title}."
            mod_lo_texts.append(stmt)

        for lo_idx, stmt in enumerate(mod_lo_texts[:target_per_mod], start=1):
            # Strip any accidental leading LOx.y prefix or trailing PI code from LLM text
            clean_stmt = re.sub(r"^LO\s*\d+\.\d+\s*[:\-\.]?\s*", "", stmt, flags=re.IGNORECASE).strip()
            clean_stmt = re.sub(r"\s*\(?\b\d{1,2}\.\d+\.\d+\b\)?\s*$", "", clean_stmt).strip()
            if clean_stmt and clean_stmt[-1] not in ".!?":
                clean_stmt += "."

            # Every LO belongs to exactly ONE CO derived from this module's mapped_cos.
            # When a module maps to multiple COs (e.g. CG Modules 3 & 4 -> [CO3, CO5]),
            # distribute LOs evenly across them so no mapped CO is left with 0 LOs.
            lo_co = mapped_cos[(lo_idx - 1) % len(mapped_cos)]
            lo_raw_bloom = co_bloom_by_id.get(lo_co, raw_bloom)
            lo_bloom_key = next((k for k in BLOOM_VERBS if lo_raw_bloom.startswith(k[:4])), bloom_key)

            pi_ids = _pick_official_pis_for_lo(clean_stmt, lo_bloom_key, pi_index, max_pis=1)
            pso_ids = select_pso_for_lo(clean_stmt, catalogue_psos) or ["PSO1"]

            lo_code = f"LO{m_no}.{lo_idx}"
            pi_str = ", ".join(pi_ids)
            learning_outcomes.append({
                "id": lo_code,
                "lo_id": f"{m_no}.{lo_idx}",
                "module_num": m_no,
                "text": clean_stmt,
                "formatted": f"{lo_code}\t{clean_stmt}\t{pi_str}".rstrip(),
                "co_ids": [lo_co],
                "co_tags": [lo_co],
                "pi_ids": pi_ids,
                "pi_tags": pi_ids,
                "primary_pi_id": pi_ids[0] if pi_ids else None,
                "pso_ids": pso_ids,
                "pso_tags": pso_ids,
            })

    return learning_outcomes


# ---------------------------------------------------------------------------
# Agent 5: Matrices strictly via canonical compute_mappings (zero LLM math)
# ---------------------------------------------------------------------------


def compute_studio_matrices(
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    course_outcomes: List[Dict[str, Any]],
    learning_outcomes: List[Dict[str, Any]],
    *,
    program: Optional[str] = None,
) -> Dict[str, Any]:
    """Derive CO-LO, CO-PO, and CO-PSO matrices deterministically using `compute_mappings`."""
    cf_course = confirmed_structure_facts.get("course") or {}
    catalogue = get_catalogue(program or "B.Tech in Information Technology")

    ctx = {
        "course": {
            "course_name": cf_course.get("title") or "",
            "course_code": cf_course.get("code") or "",
            "program": program or "B.Tech in Information Technology",
        },
        "modules": modules,
        "course_outcomes": course_outcomes,
        "curriculum_mapping": {
            "status": "faculty_edited",
            "faculty_edited": True,
            "learning_outcomes": [dict(lo) for lo in learning_outcomes],
        },
    }
    derived = compute_mappings(ctx, catalogue)
    if not derived:
        co_keys = [c["co_id"] for c in course_outcomes]
        return {
            "co_keys": co_keys,
            "co_lo_pi_text": {},
            "co_po": {co: {f"PO{i}": "" for i in range(1, 13)} for co in co_keys},
            "co_pso": {co: {f"PSO{i}": "" for i in range(1, 4)} for co in co_keys},
            "denominator": len(learning_outcomes),
            "active_pis": [],
        }

    # Build clean "LOx.y\t<statement>\t<PI code>" text per CO
    co_keys = derived.get("co_keys") or [c["co_id"] for c in course_outcomes]
    co_lo_pi_text: Dict[str, str] = {}
    for co in co_keys:
        co_los = [lo for lo in learning_outcomes if co in (lo.get("co_ids") or lo.get("co_tags") or [])]
        co_lo_pi_text[co] = "\n".join(
            f"{lo['id']}\t{lo['text']}\t{', '.join(lo.get('pi_ids') or [])}".rstrip()
            for lo in co_los
        )

    return {
        "co_keys": co_keys,
        "co_lo_pi_text": co_lo_pi_text,
        "co_po": derived.get("co_po") or {},
        "co_pso": derived.get("co_pso") or {},
        "co_module_map": derived.get("co_module_map") or {},
        "denominator": derived.get("total_los") or len(learning_outcomes),
        "active_pis": derived.get("active_pis") or [],
        "validation_errors": derived.get("validation_errors") or [],
    }


# ---------------------------------------------------------------------------
# Agent 6: Annexure Assessment Criteria per LO/module (ISA/MSE/ESE/LAB)
# ---------------------------------------------------------------------------


def generate_assessment_criteria(
    modules: List[Dict[str, Any]],
    learning_outcomes: List[Dict[str, Any]],
    *,
    has_paired_lab: bool = False,
    instruction: Optional[str] = None,
    allow_llm: bool = True,
) -> List[Dict[str, Any]]:
    """Generate Annexure Assessment Criteria rows (one row per module) with ISA/MSE/ESE/LAB."""
    rows: List[Dict[str, Any]] = []
    for idx, m in enumerate(modules):
        m_no = int(m.get("module_no") or (idx + 1))
        mod_los = [lo for lo in learning_outcomes if int(lo.get("module_num") or 0) == m_no]
        if not mod_los:
            continue

        lo_block = "\n".join(f"{lo['id']} {lo['text']}" for lo in mod_los)
        criteria_bullets = []
        for lo in mod_los:
            # Convert LO statement into an observable assessment criterion bullet
            stmt = str(lo.get("text") or "").strip().rstrip(".")
            criteria_bullets.append(f"• {stmt} accurately in written or practical assessment.")
        criteria_block = "\n".join(criteria_bullets)

        # Determine ISA/MSE/ESE/LAB tag (introductory Module 1 typically theory; hands-on modules include LAB when paired lab exists)
        if has_paired_lab and (m_no >= 2 or any(w in lo_block.lower() for w in ("implement", "apply", "develop", "design", "construct"))):
            eval_mode = "ISA/MSE/ESE/LAB"
        else:
            eval_mode = "ISA/MSE/ESE"

        rows.append({
            "module_no": m_no,
            "lo": lo_block,
            "criteria": criteria_block,
            "evaluated_in": eval_mode,
        })
    return rows


# ---------------------------------------------------------------------------
# Agent 7: Resource Verification (Open Library / Crossref / HTTP 200)
# ---------------------------------------------------------------------------


def _verify_book_with_crossref(title: str, author: str = "") -> Optional[Dict[str, Any]]:
    """Fallback bibliographic check against Crossref API."""
    query = f"{title} {author}".strip()
    if len(query) < 4:
        return None
    try:
        resp = requests.get(
            "https://api.crossref.org/works",
            params={"query.bibliographic": query, "rows": 1},
            headers={"User-Agent": "CourseCraft-AcademicVerifier/1.0"},
            timeout=6,
        )
        if resp.status_code != 200:
            return None
        items = (resp.json().get("message") or {}).get("items") or []
        if not items:
            return None
        top = items[0]
        found_title = ((top.get("title") or [""])[0] or "").strip()
        if not found_title:
            return None
        # Token overlap check so unrelated works are not accepted
        q_tokens = {w for w in re.findall(r"[a-z]{3,}", title.lower())}
        f_tokens = {w for w in re.findall(r"[a-z]{3,}", found_title.lower())}
        overlap = len(q_tokens & f_tokens) / max(1, len(q_tokens))
        if overlap < 0.45:
            return None
        return {
            "source": "crossref",
            "matched_title": found_title,
            "doi": top.get("DOI"),
        }
    except Exception:
        return None


def verify_resources(
    textbooks: List[str],
    reference_books: List[str],
    online_references: List[Dict[str, str]],
    *,
    allow_network: bool = True,
) -> Dict[str, Any]:
    """
    Verify textbooks & reference books against Open Library / Crossref and online links
    for HTTP 200. Unverifiable entries are dropped and recorded in `dropped`; empty
    buckets surface `"Faculty to add"` cleanly in the UI and DOCX.
    """
    verified_textbooks: List[Any] = []
    verified_refs: List[Any] = []
    verified_online: List[Dict[str, str]] = []
    dropped: List[Dict[str, str]] = []

    def _check_book(raw_citation: Any, bucket: str) -> Optional[Any]:
        if isinstance(raw_citation, dict):
            title = str(raw_citation.get("title") or "").strip()
            author = str(raw_citation.get("authors") or raw_citation.get("author") or "").strip()
            clean = title
        else:
            clean = str(raw_citation or "").strip()
            parsed = parse_textbook_citation(clean)
            title = parsed.get("title") or clean
            author = parsed.get("authors") or ""
        if not clean:
            return None
        if not allow_network:
            return raw_citation if isinstance(raw_citation, dict) else clean
        from app.services.aap_section4_verifier import _verify_book_google_books, _verify_book_open_library_full

        hit = (
            _verify_book_open_library_full(title, author)
            or _verify_book_google_books(title, author)
            or _verify_book_with_crossref(title, author)
        )
        if hit:
            if isinstance(raw_citation, dict):
                out_d = dict(raw_citation)
                out_d.setdefault("url", hit.get("url") or "")
                out_d["available_in_library"] = "--"
                return out_d
            doi_url = f"https://doi.org/{hit['doi']}" if hit.get("doi") and not hit.get("url") else (hit.get("url") or "")
            return {
                "title": hit.get("matched_title") or hit.get("title") or title,
                "authors": hit.get("authors") or author or "--",
                "publisher": hit.get("publisher") or "--",
                "edition": hit.get("edition") or hit.get("year") or "--",
                "year": hit.get("year") or "--",
                "url": doi_url,
                "available_in_library": "--",
                "verified": True,
            }
        dropped.append({
            "bucket": bucket,
            "entry": clean,
            "reason": "Could not verify via Open Library, Google Books, or Crossref — excluded (--).",
        })
        return None

    for tb in textbooks or []:
        checked = _check_book(tb, "textbooks")
        if checked is not None:
            verified_textbooks.append(checked)

    for rb in reference_books or []:
        checked = _check_book(rb, "reference_books")
        if checked is not None:
            verified_refs.append(checked)

    for item in online_references or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or url).strip()
        if not url or not re.match(r"^https?://", url, re.IGNORECASE):
            dropped.append({
                "bucket": "online_references",
                "entry": title or url,
                "reason": "Missing or invalid HTTP(S) URL — excluded (--).",
            })
            continue
        if not allow_network:
            verified_online.append({"title": title, "url": url})
            continue
        ok, reason, meta = verify_web_resource(url)
        if ok:
            verified_online.append({"title": title, "url": meta.get("url") or url})
        else:
            dropped.append({
                "bucket": "online_references",
                "entry": f"{title} ({url})",
                "reason": f"Link verification failed ({reason}) — excluded (--).",
            })

    return {
        "textbooks": verified_textbooks,
        "reference_books": verified_refs,
        "online_references": verified_online,
        "dropped": dropped,
        "network_verified": allow_network,
    }


# ---------------------------------------------------------------------------
# Full Pipeline Runner (used by Background Job & Tests)
# ---------------------------------------------------------------------------


def run_detailed_syllabus_agents(
    *,
    confirmed_structure_facts: Dict[str, Any],
    modules: List[Dict[str, Any]],
    program: Optional[str] = None,
    prerequisites_input: str = "",
    prerequisite_for_input: str = "",
    ksa_mapping: str = "",
    textbooks: Optional[List[str]] = None,
    reference_books: Optional[List[str]] = None,
    online_references: Optional[List[Dict[str, str]]] = None,
    practicals: Optional[List[Dict[str, Any]]] = None,
    allow_llm: bool = True,
    allow_network: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Run all Detailed Syllabus agents sequentially and assemble the canonical Studio JSON."""

    def _step(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    _step(10, "Locking confirmed Programme Structure facts, module topics, and hours...")
    header = build_header_from_confirmed_facts(
        confirmed_structure_facts,
        prerequisites_input=prerequisites_input,
        prerequisite_for_input=prerequisite_for_input,
        ksa_mapping=ksa_mapping,
    )
    c_info = confirmed_structure_facts.get("course") or {}
    modules = ensure_module_topics_and_content(
        modules,
        course_name=str(c_info.get("title") or header.get("course_name") or ""),
        course_code=str(c_info.get("code") or header.get("course_code") or ""),
        allow_llm=allow_llm,
    )

    _step(25, "Generating Preamble and 3 Course Objectives...")
    preamble = generate_preamble(confirmed_structure_facts, modules, allow_llm=allow_llm)
    objectives = generate_objectives(confirmed_structure_facts, modules, allow_llm=allow_llm)

    _step(40, "Generating Course Outcomes (verb-based Bloom's level) and Module→CO mapping...")
    course_outcomes = generate_course_outcomes(confirmed_structure_facts, modules, allow_llm=allow_llm)
    module_co_map = generate_module_co_mapping(modules, course_outcomes)

    # Annotate each module with its mapped COs
    enriched_modules: List[Dict[str, Any]] = []
    for m in modules:
        mc = dict(m)
        m_no = int(mc.get("module_no") or (len(enriched_modules) + 1))
        mc["module_no"] = m_no
        mc["mapped_cos"] = module_co_map.get(str(m_no)) or []
        enriched_modules.append(mc)

    _step(60, "Generating 5–6 Learning Outcomes per module with official PIs & PSO tags...")
    learning_outcomes = generate_learning_outcomes(
        confirmed_structure_facts,
        enriched_modules,
        course_outcomes,
        module_co_map,
        program=program,
        allow_llm=allow_llm,
    )

    _step(75, "Computing CO-LO, CO-PO, and CO-PSO matrices (canonical mapping engine)...")
    matrices = compute_studio_matrices(
        confirmed_structure_facts,
        enriched_modules,
        course_outcomes,
        learning_outcomes,
        program=program,
    )

    _step(85, "Generating Annexure Assessment Criteria (ISA/MSE/ESE/LAB)...")
    has_paired_lab = bool(confirmed_structure_facts.get("paired_lab_course"))
    assessment_criteria = generate_assessment_criteria(
        enriched_modules,
        learning_outcomes,
        has_paired_lab=has_paired_lab,
        allow_llm=allow_llm,
    )

    _step(92, "Verifying Textbooks, Reference Books & Online Links...")
    res_check = verify_resources(
        textbooks or [],
        reference_books or [],
        online_references or [],
        allow_network=allow_network,
    )
    final_practicals = generate_suggested_practicals(
        enriched_modules,
        course_name=str(c_info.get("title") or header.get("course_name") or ""),
        course_code=str(c_info.get("code") or header.get("course_code") or ""),
        existing_practicals=practicals,
        allow_llm=allow_llm,
    )

    return {
        "source_type": "generated",
        "header": header,
        "confirmed_structure_facts": confirmed_structure_facts,
        "preamble": preamble,
        "objectives": objectives,
        "course_outcomes": course_outcomes,
        "modules": enriched_modules,
        "module_co_map": module_co_map,
        "learning_outcomes": learning_outcomes,
        "matrices": matrices,
        "assessment_criteria": assessment_criteria,
        "textbooks": res_check["textbooks"],
        "reference_books": res_check["reference_books"],
        "online_references": res_check["online_references"],
        "dropped_resources": res_check["dropped"],
        "practicals": final_practicals,
        "section_approvals": {
            "preamble": False,
            "objectives": False,
            "course_outcomes": False,
            "modules": False,
            "learning_outcomes": False,
            "matrices": False,
            "assessment_criteria": False,
            "resources": False,
        },
    }
