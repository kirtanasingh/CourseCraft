"""
Cascade dependency graph for the 14 AAP sections.

When a faculty member edits a section (or it's regenerated), everything that
was built *from* it downstream needs re-checking. `flag_dependents()` walks
the graph from the edited section and returns the full transitive set of
section_keys that should be marked needs_review.

Section keys match app/models/aap_section.py `section_key` values.
"""

# Direct (one-hop) dependencies. Read as: editing KEY invalidates these.
DEPENDENCY_GRAPH: dict[str, list[str]] = {
    "course_objectives": ["course_outcomes"],
    # Editing Course Outcomes invalidates the 6 sections built directly from CO text.
    "course_outcomes": [
        "co_po_mapping",
        "co_pso_mapping",
        "learning_outcomes",
        "lesson_plan",
        "assessment_plan",
        "nba_annexure",
    ],
    "co_po_mapping": ["nba_annexure"],
    "co_pso_mapping": ["nba_annexure"],
    "learning_outcomes": ["lesson_plan", "assignments"],
    "lesson_plan": ["assignments", "lab_practicals"],
    "assessment_plan": ["nba_annexure"],
    "lab_practicals": ["nba_annexure"],
    "research_papers": [],
    "industry_map": [],
    "mooc_recommendations": [],
    "references": [],
    "assignments": ["nba_annexure"],
}

ALL_SECTION_KEYS = [
    "course_objectives",
    "course_outcomes",
    "co_po_mapping",
    "co_pso_mapping",
    "learning_outcomes",
    "lesson_plan",
    "assignments",
    "assessment_plan",
    "lab_practicals",
    "references",
    "research_papers",
    "industry_map",
    "mooc_recommendations",
    "nba_annexure",
]


def flag_dependents(edited_section_key: str) -> list[str]:
    """Returns the transitive closure of sections downstream of the edited
    one, in breadth-first order, deduplicated. Does not include the edited
    section itself."""
    visited: set[str] = set()
    queue = list(DEPENDENCY_GRAPH.get(edited_section_key, []))

    while queue:
        key = queue.pop(0)
        if key in visited:
            continue
        visited.add(key)
        queue.extend(DEPENDENCY_GRAPH.get(key, []))

    return list(visited)
