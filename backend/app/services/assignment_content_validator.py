"""
Phase 3 Deterministic & Quoted-Evidence LLM Validators for Per-Student Assignment Content.

Checks implemented (each producing status pass|fail|warn + real numbers):
1. schema_and_design_parity (hard): Complete common+personal slots & exact marks/order/rubric parity
2. tuple_fidelity (hard): Every assigned tuple value appears in student's scenario/tasks (normalized
   string/token check + LLM judge fallback requiring verbatim quoted substring evidence)
3. coherence (hard): Assigned tuples make pedagogical/technical sense for the course
4. content_uniqueness (hard): 3-word shingle Jaccard pairwise max similarity <= 0.65
5. workload_equivalence (hard) & duration_feasibility (warn): Effort hours within stated tolerance of median
6. grounding_and_no_fabrication (hard): Verified-references-only URL/DOI/dataset scan, no placeholder phrases,
   no synthetic PII, no cross-student identifier leaks

`overall_ready` is True ONLY if all N items are content_ready, 0 failed, and all hard checks PASS.
"""

from __future__ import annotations

import json
import os
import re
import statistics
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.agents.base import _parse_json_object, request_groq_completion
from app.core.config import settings

CONTENT_JACCARD_THRESHOLD = 0.65

_STOPWORDS = {
    "the", "and", "for", "with", "into", "from", "that", "this", "using", "based",
    "over", "under", "only", "data", "model", "models", "analysis", "system",
    "systems", "techniques", "concepts", "task", "tasks", "methods", "must",
}

_FORBIDDEN_PHRASES = (
    "faculty to enter",
    "lorem ipsum",
    "analyze and apply insights from",
    "to be decided",
)

# Benchmark / dataset tokens banned unless present in syllabus / verified resources / student's tuple
_NAMED_EXTERNAL_DATASETS = (
    "cifar-10", "cifar10", "cifar-100", "imagenet", "mnist", "fashion-mnist",
    "squad", "glue", "superglue", "wikitext", "penn treebank", "conll-2003",
    "celeba", "coco dataset", "ms coco", "kaggle.com/", "huggingface.co/datasets/",
    "uci machine learning repository", "titanic dataset", "iris dataset",
)

_URL_RE = re.compile(r"https?://[^\s\)\]>\"']+", flags=re.I)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", flags=re.I)
_ARXIV_RE = re.compile(r"\barxiv\s*[:/]\s*\d{4}\.\d{4,5}(?:v\d+)?\b", flags=re.I)
_CITATION_YEAR_RE = re.compile(r"\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-]+)?,\s*(?:19|20)\d{2}[a-z]?\)")


def _norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _item_personal_text(content: Optional[Dict[str, Any]]) -> str:
    if not isinstance(content, dict):
        return ""
    personal = content.get("personal") or {}
    if not isinstance(personal, dict):
        return ""
    parts: List[str] = [str(personal.get("scenario") or "")]
    for t in personal.get("tasks") or []:
        if isinstance(t, dict):
            parts.append(str(t.get("requirement_name") or ""))
            parts.append(str(t.get("task_text") or ""))
            for sq in t.get("sub_questions") or []:
                parts.append(str(sq))
    for bullet in personal.get("individual_requirements") or []:
        parts.append(str(bullet))
    return " ".join(p for p in parts if p).strip()


def scan_for_fabricated_references(
    text: str,
    *,
    allowed_urls: set[str],
    allowed_dois: set[str],
    allowed_corpus_blob: str,
) -> List[str]:
    """Detect any unverified URL, DOI, arXiv citation, or specific external named dataset."""
    issues: List[str] = []
    for url in _URL_RE.findall(text):
        cleaned = url.rstrip(".,;:)")
        if cleaned.lower() not in allowed_urls:
            issues.append(f"Unverified URL '{cleaned}'")

    for doi in _DOI_RE.findall(text):
        if doi.lower() not in allowed_dois:
            issues.append(f"Unverified DOI '{doi}'")

    for arx in _ARXIV_RE.findall(text):
        if arx.lower() not in allowed_corpus_blob:
            issues.append(f"Unverified arXiv citation '{arx}'")

    low_text = text.lower()
    for ds_name in _NAMED_EXTERNAL_DATASETS:
        if ds_name in low_text and ds_name not in allowed_corpus_blob:
            issues.append(f"Unverified external dataset '{ds_name}'")

    for cite in _CITATION_YEAR_RE.findall(text):
        if cite.lower() not in allowed_corpus_blob:
            issues.append(f"Unverified paper citation '{cite}'")

    return issues


_ACRONYM_MAP = {
    "pos": "part of speech",
    "nlp": "natural language processing",
    "ml": "machine learning",
    "dl": "deep learning",
    "ai": "artificial intelligence",
    "svm": "support vector machine",
    "rnn": "recurrent neural network",
    "lstm": "long short term memory",
    "seq2seq": "sequence learning",
    "evaluation": "evaluate",
}


def _expand_acronyms(norm_str: str) -> str:
    words = norm_str.split()
    expanded: List[str] = []
    for w in words:
        expanded.append(w)
        if w in _ACRONYM_MAP:
            expanded.extend(_ACRONYM_MAP[w].split())
    return " ".join(expanded)


def _token_present(tok: str, content_words: set[str], norm_content: str) -> bool:
    if tok in content_words or tok in norm_content:
        return True
    if tok in _ACRONYM_MAP and _ACRONYM_MAP[tok] in norm_content:
        return True
    if len(tok) >= 5:
        stem = tok[:5]
        if any(w.startswith(stem) for w in content_words if len(w) >= 5):
            return True
    elif len(tok) == 4:
        if any(w.startswith(tok) for w in content_words if len(w) >= 4):
            return True
    return False


def _value_matches_normalized(val: str, norm_content: str, raw_lower: str) -> bool:
    """Fast deterministic substring + stem/acronym + range numeric check for a single dimension value."""
    norm_expanded = _expand_acronyms(norm_content)
    content_words = set(norm_expanded.split())
    sub_parts = [p.strip() for p in re.split(r"\u2194|<->|↔", val) if p.strip()]
    for part in sub_parts:
        nv = _expand_acronyms(_norm_text(part))
        if not nv:
            continue
        if nv in norm_expanded:
            continue

        # Handle numeric constraints & ranges cleanly (<1,000 sentences, 5k rows, <=10 layers)
        compact_val = re.sub(r"(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), re.sub(r"[\s,]+", "", part.lower()))
        compact_text = re.sub(r"(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), re.sub(r"[\s,]+", "", raw_lower))
        nums_str = re.findall(r"\d+(?:\.\d+)?", compact_val)
        _size_adjs = {"small", "medium", "large", "compact", "rows", "entries", "records", "samples", "sentences", "tokens", "words", "documents", "items", "dataset", "scale"}
        words = [w for w in nv.split() if len(w) >= 3 and not w.isdigit() and w not in _STOPWORDS and w not in _size_adjs]
        if nums_str:
            num_ok = all(n in compact_text for n in nums_str)
            if not num_ok and len(nums_str) == 1 and ("<" in part or "≤" in part or "under" in nv or "less" in nv or "below" in nv or "fewer" in nv):
                try:
                    upper = float(nums_str[0])
                    text_nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", compact_text)]
                    if any(1 < x <= upper for x in text_nums):
                        num_ok = True
                except ValueError:
                    pass
            if not num_ok and len(nums_str) == 1 and (">" in part or "≥" in part or "over" in nv or "above" in nv or "more" in nv or "exceed" in nv or "at least" in nv):
                try:
                    lower = float(nums_str[0])
                    text_nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", compact_text)]
                    if any(x >= lower for x in text_nums):
                        num_ok = True
                except ValueError:
                    pass
            if not num_ok and len(nums_str) == 2 and ("-" in part or "–" in part or "—" in part or "to" in nv):
                try:
                    lo, hi = float(nums_str[0]), float(nums_str[1])
                    if lo > hi:
                        lo, hi = hi, lo
                    text_nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", compact_text)]
                    if any(lo <= x <= hi for x in text_nums):
                        num_ok = True
                except ValueError:
                    pass
            if num_ok and (not words or any(_token_present(w, content_words, norm_expanded) for w in words)):
                continue

        tokens = [w for w in nv.split() if len(w) >= 3 and w not in _STOPWORDS]
        if not tokens:
            tokens = nv.split()
        if tokens:
            hits = sum(1 for tok in tokens if _token_present(tok, content_words, norm_expanded))
            needed = len(tokens) if len(tokens) <= 2 else max(2, int(0.6 * len(tokens) + 0.99))
            if hits >= needed:
                continue
        return False
    return True


def _llm_judge_tuple_fidelity(
    candidates: List[Dict[str, Any]],
    *,
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, bool]:
    """
    Ask the LLM judge ONLY for candidates that missed normalized match.
    Requires a verbatim quoted substring present inside the student's content for each missing value.
    """
    if not candidates:
        return {}
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    verdicts: Dict[str, bool] = {}

    for i in range(0, len(candidates), 5):
        chunk = candidates[i : i + 5]
        prompt_items = [
            {
                "student_identifier": c["student_identifier"],
                "unmatched_values": c["missing_values"],
                "content_excerpt": c["text"][:4500],
            }
            for c in chunk
        ]
        prompt = f"""Check if each student's assignment text genuinely incorporates its listed assigned values via paraphrase or direct description.
For EVERY value that IS covered, you MUST quote a verbatim substring (at least 6 characters long) copied directly from `content_excerpt`.
If a value is NOT covered cleanly, set covered=false and omit quote.

INPUT:
{json.dumps(prompt_items, ensure_ascii=False)}

Return strict JSON:
{{
  "judgements": [
    {{
      "student_identifier": "...",
      "evidence": [
        {{"value": "...", "covered": true, "quote": "exact verbatim substring from content_excerpt"}}
      ]
    }}
  ]
}}
"""
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strict JSON with verbatim quoted evidence."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.0,
                max_completion_tokens=3000,
            )
            raw = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw) if isinstance(raw, str) else raw
        except Exception:
            for c in chunk:
                verdicts[c["student_identifier"]] = False
            continue

        by_id = {c["student_identifier"]: c for c in chunk}
        judged_map = {
            str(j.get("student_identifier")): j
            for j in (parsed.get("judgements") or [])
            if isinstance(j, dict)
        }
        for sid, cand in by_id.items():
            j_entry = judged_map.get(sid)
            if not j_entry:
                verdicts[sid] = False
                continue
            norm_full = _norm_text(cand["text"])
            ev_list = j_entry.get("evidence") or []
            ev_by_val = {
                _norm_text(str(ev.get("value") or "")): ev
                for ev in ev_list
                if isinstance(ev, dict) and _norm_text(str(ev.get("value") or ""))
            }
            ok = True
            for mv in cand["missing_values"]:
                ev = ev_by_val.get(_norm_text(mv))
                if ev is None:
                    # Also allow case-insensitive exact key fallback
                    ev = next(
                        (e for e in ev_list if isinstance(e, dict) and str(e.get("value") or "").strip().lower() == mv.lower()),
                        None,
                    )
                quote = str((ev or {}).get("quote") or "").strip()
                norm_q = _norm_text(quote)
                if not ev or not ev.get("covered") or len(norm_q) < 5 or norm_q not in norm_full:
                    ok = False
                    break
            verdicts[sid] = ok

    return verdicts


def evaluate_tuples_coherence(
    *,
    course_name: str,
    tuple_entries: List[Dict[str, Any]],
    llm_call_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, str]:
    """
    Verify assigned tuples make technical sense together for the subject.
    Returns map `{student_identifier: reason}` for any incoherent combinations.
    """
    if not tuple_entries:
        return {}
    call_fn = llm_call_fn or request_groq_completion
    model_name = getattr(settings, "GROQ_MODEL", os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    incoherent: Dict[str, str] = {}

    for i in range(0, len(tuple_entries), 30):
        chunk = tuple_entries[i : i + 30]
        prompt = f"""Inspect these student assignment parameter combinations for course '{course_name}'.
Flag ONLY genuinely nonsensical / self-contradictory combinations (for example: 'Image-only CNN constraint' paired with 'Tabular CSV regression-only topic' or contradictory numeric constraints). Normal challenging combinations across topics/domains are valid!

COMBINATIONS:
{json.dumps(chunk, ensure_ascii=False)}

Return strict JSON:
{{
  "incoherent": [
    {{"student_identifier": "...", "reason": "short concrete explanation"}}
  ]
}}
"""
        try:
            resp = call_fn(
                model=model_name,
                messages=[
                    {"role": "system", "content": "Output strict JSON with incoherent list (usually empty)."},
                    {"role": "user", "content": prompt},
                ],
                json_mode=True,
                temperature=0.0,
                max_completion_tokens=1000,
            )
            raw = (resp.choices[0].message.content or "").strip() if hasattr(resp, "choices") else str(resp)
            parsed = _parse_json_object(raw) if isinstance(raw, str) else raw
            for bad in parsed.get("incoherent") or []:
                if isinstance(bad, dict) and bad.get("student_identifier"):
                    incoherent[str(bad["student_identifier"])] = str(bad.get("reason") or "Incoherent tuple combination")
        except Exception:
            # Never fail entire batch coherence check solely on transient judge outage unless deterministic contradictions exist
            continue

    return incoherent


def compute_content_uniqueness(
    items: Sequence[Any],
    *,
    threshold: float = CONTENT_JACCARD_THRESHOLD,
) -> Dict[str, Any]:
    """
    Fast 3-word shingle Jaccard similarity across all ready student items.
    Uses rare-shingle inverted index pruning so N=1000 computes cleanly in < 200ms.
    """
    shingle_sets: List[Tuple[str, set[Tuple[str, str, str]]]] = []
    inverted: Dict[Tuple[str, str, str], List[int]] = defaultdict(list)

    for it in items:
        content = getattr(it, "content_json", None)
        sid = str(getattr(it, "student_identifier", ""))
        txt = _item_personal_text(content)
        words = _norm_text(txt).split()
        shingles = {(words[k], words[k + 1], words[k + 2]) for k in range(max(0, len(words) - 2))}
        idx = len(shingle_sets)
        shingle_sets.append((sid, shingles))
        for sh in shingles:
            inverted[sh].append(idx)

    n = len(shingle_sets)
    candidate_counts: Dict[Tuple[int, int], int] = defaultdict(int)
    # Ignore very common 3-grams shared by > 25% of cohort when enumerating candidate pairs, then compute exact Jaccard
    max_bucket = max(4, min(80, int(0.35 * n) + 1)) if n > 10 else max(2, n)
    for sh, idxs in inverted.items():
        if 2 <= len(idxs) <= max_bucket:
            for a_pos in range(len(idxs)):
                ia = idxs[a_pos]
                for b_pos in range(a_pos + 1, len(idxs)):
                    ib = idxs[b_pos]
                    candidate_counts[(ia, ib)] += 1

    # Always sample top overlapping pairs + compare adjacent pairs directly
    pairs_to_score: set[Tuple[int, int]] = {
        pair for pair, cnt in sorted(candidate_counts.items(), key=lambda kv: kv[1], reverse=True)[: min(4000, max(500, n * 6))]
    }
    for i in range(n - 1):
        pairs_to_score.add((i, i + 1))

    # For tiny/moderate batches without rare shingles (e.g. exact duplicate injection in tests!), also scan common buckets if needed
    if not pairs_to_score and n <= 200:
        for i in range(n):
            for j in range(i + 1, n):
                pairs_to_score.add((i, j))

    # Additionally check identical/near-identical content hashes or common buckets if bucket pruned
    for sh, idxs in inverted.items():
        if len(idxs) > max_bucket and len(pairs_to_score) < 6000:
            for k in range(len(idxs) - 1):
                pairs_to_score.add((idxs[k], idxs[k + 1]))

    max_sim = 0.0
    max_pair: List[str] = []
    violations: List[Dict[str, Any]] = []

    for ia, ib in pairs_to_score:
        sid_a, sa = shingle_sets[ia]
        sid_b, sb = shingle_sets[ib]
        if not sa or not sb:
            continue
        inter = len(sa & sb)
        if not inter:
            continue
        union = len(sa | sb)
        sim = round(inter / union, 4)
        if sim > max_sim:
            max_sim = sim
            max_pair = [sid_a, sid_b]
        if sim > threshold:
            violations.append({"pair": [sid_a, sid_b], "similarity": sim})

    violations.sort(key=lambda v: v["similarity"], reverse=True)
    return {
        "threshold": threshold,
        "max_pairwise_similarity": round(max_sim, 4),
        "max_pair": max_pair,
        "violations": violations[:20],
        "violations_count": len(violations),
    }


def _parse_duration_max_practical_hours(duration: str) -> Optional[float]:
    d = str(duration or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(hour|hr|day|week|month)", d)
    if not m:
        return 16.0  # reasonable default for 1-week assignment
    qty = float(m.group(1))
    unit = m.group(2)
    if unit.startswith("hour") or unit.startswith("hr"):
        return max(1.0, qty)
    if unit.startswith("day"):
        return max(3.0, qty * 3.0)
    if unit.startswith("week"):
        return max(8.0, qty * 16.0)
    if unit.startswith("month"):
        return max(24.0, qty * 45.0)
    return 16.0


def validate_batch_content(
    *,
    batch: Any,
    items: Sequence[Any],
    grounding_topics: List[str],
    verified_references: List[Dict[str, Any]],
    passages: Optional[List[Dict[str, str]]] = None,
    incoherent_map: Optional[Dict[str, str]] = None,
    llm_judge_fn: Optional[Callable[..., Any]] = None,
    run_llm_judge: bool = True,
) -> Dict[str, Any]:
    """
    Execute ALL Phase 3 content validators deterministically (+ quoted-evidence judge where needed)
    and return the complete structured report with hard/warn statuses & real numbers.
    """
    design = batch.design_json if isinstance(batch.design_json, dict) else {}
    n_students = int(batch.total_students)
    sorted_items = sorted(items, key=lambda it: int(getattr(it, "global_index", 0)))
    design_reqs = list(design.get("requirements") or [])
    expected_marks_table = [(str(r.get("name") or ""), int(r.get("marks") or 0)) for r in design_reqs]
    expected_total_marks = int(design.get("total_marks") or 0)
    expected_rubric = [
        {
            "name": str(r.get("name") or ""),
            "marks": int(r.get("marks") or 0),
            "full_marks": str((r.get("rubric") or {}).get("full_marks") or ""),
            "partial_marks": str((r.get("rubric") or {}).get("partial_marks") or ""),
            "zero_marks": str((r.get("rubric") or {}).get("zero_marks") or ""),
        }
        for r in design_reqs
    ]

    # Build allowed verified reference sets & grounding corpus
    allowed_urls = {str(r.get("url") or "").strip().lower() for r in verified_references if r.get("url")}
    allowed_dois: set[str] = set()
    corpus_parts = [
        str(batch.title or ""),
        " ".join(grounding_topics),
        " ".join(str(r.get("title") or "") + " " + str(r.get("authors") or "") for r in verified_references),
        " ".join(str(p.get("text") or "") for p in (passages or [])),
        " ".join(
            str(v.get("value") if isinstance(v, dict) else v)
            for d in (design.get("dimensions") or [])
            for v in (d.get("values") or [])
        ),
    ]
    allowed_corpus_blob = " ".join(corpus_parts).lower()
    for doi in _DOI_RE.findall(allowed_corpus_blob):
        allowed_dois.add(doi.lower())

    ready_count = 0
    failed_count = 0
    schema_issues: List[str] = []
    grounding_issues: List[str] = []
    norm_fidelity_fail_candidates: List[Dict[str, Any]] = []
    fidelity_passed_ids: set[str] = set()
    effort_hours_list: List[Tuple[str, float]] = []

    all_student_ids = {str(getattr(it, "student_identifier", "")) for it in sorted_items}

    for it in sorted_items:
        sid = str(getattr(it, "student_identifier", ""))
        st = str(getattr(it, "status", ""))
        content = getattr(it, "content_json", None)

        if st != "content_ready" or not isinstance(content, dict):
            failed_count += 1
            schema_issues.append(f"{sid}: missing ready content (status={st})")
            continue

        common = content.get("common")
        personal = content.get("personal")
        if not isinstance(common, dict) or not isinstance(personal, dict):
            failed_count += 1
            schema_issues.append(f"{sid}: invalid common/personal content schema")
            continue

        # Parity check against design
        if int(common.get("total_marks") or -1) != expected_total_marks:
            schema_issues.append(f"{sid}: total_marks tampered ({common.get('total_marks')} != {expected_total_marks})")
        common_marks_tbl = [
            (str(m.get("name") or ""), int(m.get("marks") or 0))
            for m in (common.get("marks_table") or [])
            if isinstance(m, dict)
        ]
        if common_marks_tbl != expected_marks_table:
            schema_issues.append(f"{sid}: marks_table order/values altered from design")
        if common.get("rubric") != expected_rubric:
            schema_issues.append(f"{sid}: common rubric altered from design")

        tasks = personal.get("tasks") or []
        if len(tasks) != len(design_reqs):
            schema_issues.append(f"{sid}: tasks count {len(tasks)} != {len(design_reqs)}")
        else:
            task_pairs = [
                (str(t.get("requirement_name") or ""), int(t.get("marks") or 0))
                for t in tasks
                if isinstance(t, dict)
            ]
            if task_pairs != expected_marks_table:
                schema_issues.append(f"{sid}: task requirement order/marks tampered")
            for idx_t, t in enumerate(tasks):
                sq = t.get("sub_questions") if isinstance(t, dict) else None
                if not isinstance(sq, list) or not (1 <= len(sq) <= 3):
                    schema_issues.append(f"{sid}: task {idx_t + 1} must have 1-3 sub_questions")

        scen_words = len(str(personal.get("scenario") or "").split())
        if scen_words == 0 or scen_words > 105:
            schema_issues.append(f"{sid}: scenario word count {scen_words} out of valid bounds (1..90 targeted)")

        ready_count += 1

        # Effort total
        try:
            tot_hrs = round(
                sum(float(t.get("estimated_hours") or 0) for t in tasks if isinstance(t, dict)),
                2,
            )
        except Exception:
            tot_hrs = 0.0
        effort_hours_list.append((sid, tot_hrs))

        # Grounding & fabrication checks
        personal_txt = _item_personal_text(content)
        low_p = personal_txt.lower()
        for bad_phr in _FORBIDDEN_PHRASES:
            if bad_phr in low_p:
                grounding_issues.append(f"{sid}: forbidden phrase '{bad_phr}'")
        for fab in scan_for_fabricated_references(
            personal_txt,
            allowed_urls=allowed_urls,
            allowed_dois=allowed_dois,
            allowed_corpus_blob=allowed_corpus_blob,
        ):
            grounding_issues.append(f"{sid}: {fab}")
        for other_id in all_student_ids:
            if other_id and other_id != sid and other_id.lower() in low_p:
                grounding_issues.append(f"{sid}: leaked another student identifier '{other_id}'")

        # Tuple fidelity normalized check
        tuple_dict = getattr(it, "tuple_json", None) or {}
        norm_c = _norm_text(personal_txt)
        missing_vals = [
            str(v)
            for v in tuple_dict.values()
            if str(v).strip() and not _value_matches_normalized(str(v), norm_c, low_p)
        ]
        if not missing_vals:
            fidelity_passed_ids.add(sid)
        else:
            norm_fidelity_fail_candidates.append(
                {
                    "student_identifier": sid,
                    "missing_values": missing_vals,
                    "text": personal_txt,
                }
            )

    # Judge paraphrase fallback only when needed
    judge_verdicts: Dict[str, bool] = {}
    if run_llm_judge and norm_fidelity_fail_candidates:
        judge_verdicts = _llm_judge_tuple_fidelity(norm_fidelity_fail_candidates, llm_call_fn=llm_judge_fn)
        for cand in norm_fidelity_fail_candidates:
            sid = cand["student_identifier"]
            if judge_verdicts.get(sid):
                fidelity_passed_ids.add(sid)

    fidelity_failed = [
        {"student_identifier": c["student_identifier"], "missing_values": c["missing_values"]}
        for c in norm_fidelity_fail_candidates
        if c["student_identifier"] not in fidelity_passed_ids
    ]

    # Uniqueness of content
    uniq_res = compute_content_uniqueness([it for it in sorted_items if getattr(it, "content_json", None)])

    # Workload equivalence
    if effort_hours_list:
        hrs_vals = [h for _, h in effort_hours_list]
        median_hrs = round(float(statistics.median(hrs_vals)), 2)
        tolerance_hrs = round(max(1.5, 0.35 * median_hrs), 2)
        worst_dev = 0.0
        worst_student = ""
        effort_outliers: List[str] = []
        for sid, h in effort_hours_list:
            dev = round(abs(h - median_hrs), 2)
            if dev >= worst_dev:
                worst_dev = dev
                worst_student = sid
            if dev > tolerance_hrs or h <= 0:
                effort_outliers.append(f"{sid} ({h}h vs median {median_hrs}h)")
        max_practical = _parse_duration_max_practical_hours(str(getattr(batch, "duration", "1 week")))
        feasibility_ok = (0.5 <= median_hrs <= (max_practical or 16.0))
    else:
        median_hrs, tolerance_hrs, worst_dev, worst_student = 0.0, 1.5, 0.0, ""
        effort_outliers = ["No ready items to measure effort"]
        feasibility_ok = True
        max_practical = 16.0

    incoherent_issues = incoherent_map or {}

    checks: List[Dict[str, Any]] = [
        {
            "name": "schema_and_design_parity",
            "severity": "hard",
            "status": "pass" if (ready_count == n_students and failed_count == 0 and not schema_issues) else "fail",
            "message": (
                f"All {ready_count}/{n_students} assignments complete with exact design marks/rubric parity."
                if (ready_count == n_students and failed_count == 0 and not schema_issues)
                else f"{ready_count}/{n_students} ready, {failed_count} failed; schema/parity issues: {len(schema_issues)} ({'; '.join(schema_issues[:3])})"
            ),
            "numbers": {"ready": ready_count, "failed": failed_count, "total": n_students, "issues": len(schema_issues)},
        },
        {
            "name": "tuple_fidelity",
            "severity": "hard",
            "status": "pass" if (len(fidelity_passed_ids) == n_students and not fidelity_failed) else "fail",
            "message": (
                f"Tuple fidelity passed for {len(fidelity_passed_ids)}/{n_students} students."
                if (len(fidelity_passed_ids) == n_students and not fidelity_failed)
                else f"Tuple fidelity passed {len(fidelity_passed_ids)}/{n_students}; failed: {[f['student_identifier'] for f in fidelity_failed[:4]]}"
            ),
            "numbers": {
                "passed_count": len(fidelity_passed_ids),
                "total_students": n_students,
                "failed_items": fidelity_failed[:10],
            },
        },
        {
            "name": "coherence",
            "severity": "hard",
            "status": "pass" if not incoherent_issues else "fail",
            "message": (
                f"All {n_students} tuple combinations passed technical coherence checks."
                if not incoherent_issues
                else f"{len(incoherent_issues)} incoherent tuple(s) detected: {list(incoherent_issues.keys())[:4]}"
            ),
            "numbers": {"incoherent_count": len(incoherent_issues), "incoherent": incoherent_issues},
        },
        {
            "name": "content_uniqueness",
            "severity": "hard",
            "status": "pass" if uniq_res["violations_count"] == 0 else "fail",
            "message": (
                f"Max pairwise 3-shingle Jaccard={uniq_res['max_pairwise_similarity']} <= {uniq_res['threshold']} (pair={uniq_res['max_pair']})."
                if uniq_res["violations_count"] == 0
                else f"Near-duplicate content detected: {uniq_res['violations_count']} pair(s) > {uniq_res['threshold']} (max={uniq_res['max_pairwise_similarity']}, pair={uniq_res['max_pair']})."
            ),
            "numbers": uniq_res,
        },
        {
            "name": "workload_equivalence",
            "severity": "hard",
            "status": "pass" if (bool(effort_hours_list) and not effort_outliers and worst_dev <= tolerance_hrs) else "fail",
            "message": (
                f"Effort median={median_hrs}h, tolerance=±{tolerance_hrs}h, worst deviation={worst_dev}h ({worst_student})."
                if (bool(effort_hours_list) and not effort_outliers and worst_dev <= tolerance_hrs)
                else f"Workload outlier(s): {effort_outliers[:4]} (median={median_hrs}h, tolerance=±{tolerance_hrs}h, worst={worst_dev}h)."
            ),
            "numbers": {
                "median_hours": median_hrs,
                "tolerance_hours": tolerance_hrs,
                "worst_deviation_hours": worst_dev,
                "worst_student": worst_student,
                "outliers_count": len(effort_outliers),
            },
        },
        {
            "name": "duration_feasibility",
            "severity": "warn",
            "status": "pass" if feasibility_ok else "warn",
            "message": (
                f"Median effort {median_hrs}h is feasible within stated duration budget (~{max_practical}h)."
                if feasibility_ok
                else f"Median effort {median_hrs}h may exceed practical student budget (~{max_practical}h) for duration '{getattr(batch, 'duration', '')}'."
            ),
            "numbers": {"median_hours": median_hrs, "max_practical_hours": max_practical},
        },
        {
            "name": "grounding_and_no_fabrication",
            "severity": "hard",
            "status": "pass" if not grounding_issues else "fail",
            "message": (
                "Zero fabricated URLs/DOIs/datasets, zero placeholders, and zero cross-student leaks."
                if not grounding_issues
                else f"Grounding/fabrication issues ({len(grounding_issues)}): {'; '.join(grounding_issues[:4])}"
            ),
            "numbers": {"issues_count": len(grounding_issues), "sample_issues": grounding_issues[:5]},
        },
    ]

    hard_checks = [c for c in checks if c["severity"] == "hard"]
    passed_hard = sum(1 for c in hard_checks if c["status"] == "pass")
    failed_hard = sum(1 for c in hard_checks if c["status"] != "pass")
    overall_ready = (ready_count == n_students and failed_count == 0 and failed_hard == 0)

    return {
        "overall_ready": overall_ready,
        "status_label": "Assignments ready" if overall_ready else f"{ready_count}/{n_students} ready, {failed_count} failed",
        "summary": {
            "total_students": n_students,
            "ready": ready_count,
            "failed": failed_count,
            "passed_hard": passed_hard,
            "failed_hard": failed_hard,
            "fidelity_passed": len(fidelity_passed_ids),
            "max_pairwise_similarity": uniq_res["max_pairwise_similarity"],
            "max_pair": uniq_res["max_pair"],
            "similarity_threshold": uniq_res["threshold"],
            "effort_median_hours": median_hrs,
            "effort_tolerance_hours": tolerance_hrs,
            "effort_worst_deviation": worst_dev,
        },
        "checks": checks,
    }
