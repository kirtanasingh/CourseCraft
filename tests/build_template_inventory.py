"""
Script to build template_sample_inventory.json by diffing original templates
against fixed VIT wording and extracting all course-specific sample text
(names, dates, links, numbers, topics, venues, codes).
"""
import re
import json
from pathlib import Path
import docx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PROJECT_ROOT / "templates"
OUTPUT_FILE = PROJECT_ROOT / "tests" / "template_sample_inventory.json"

# Fixed VIT institutional boilerplate strings that are structural (not course-specific)
FIXED_BOILERPLATE_SUBSTRINGS = [
    "vidyalankar institute of technology",
    "an autonomous institute affiliated to university of mumbai",
    "programme structure (r-2023)",
    "bachelor of technology",
    "course academic administration plan",
    "consolidated academic administration plan",
    "advice to students",
    "attend every class",
    "collaboration policy",
    "we encourage discussion between students",
    "note: office hours should be after academic hours",
    "note: - as an attachment annexure is required",
    "students can view lectures by vit professors",
    "activity/ies should be designed as per reference of credit structure",
    "if the subject is of 2 credit",
    "analysis of assignment / tutorial questions and related resources",
    "part a1- weightage of modules covered in mse",
    "if mse is based only on module 1 and 2",
    "part a2- weightage as per blooms taxonomy",
    "part b-question paper audit",
    "part c-auditor’s remarks",
    "part c-auditor's remarks",
    "mention all course outcomes as per syllabus",
    "reference for above image: bloom’s taxonomy",
    "course scheme",
    "assessment guidelines",
    "the assessment guidelines for the courses",
    "preamble",
    "course objectives",
    "course outcomes",
    "learner will be able to",
    "detailed syllabus",
    "suggested list of practicals",
    "performance indicators",
    "mapping of course outcomes with learning outcomes",
    "mapping of cos with pos",
    "mapping of cos with psos",
    "textbooks:",
    "reference books:",
    "online reference material:",
    "assessment criteria of learning outcomes",
    "table of contents",
    "1. module overview",
    "2. learning outcomes and assessment criteria",
    "3. syllabus",
    "4. resources",
    "5. pedagogic approach",
    "6. assessment",
    "7. further reading list",
    "lecturer guide: this guide contains notes",
    "course delivery: course delivery would be",
    "student guide: this guides the student",
    "all laboratory sessions require some setting up",
    "the teacher-led classroom focusses on lectures",
    "in this course, practicals are an essential",
    "guided learning hours",
    "suggested learning hours",
    "private study",
    "contact hours",
    "credits assigned",
    "theory",
    "practical",
    "subject code",
    "subject name",
    "course code",
    "course name",
    "examination scheme",
    "teaching scheme",
    "verticals",
    "bsc/esc",
    "program courses",
    "multidisciplinary courses",
    "skill courses",
    "open electives",
    "humanities",
    "environmental studies",
    "tick suitable category",
    "module no.",
    "module title",
    "teaching hrs.",
    "teaching hours",
    "hours",
    "sr. no",
    "sr no.",
    "no.",
    "statements",
    "related module",
    "mapped to learning outcomes",
    "knowledge a",
    "analysis",
    "design",
    "investigation",
    "modern tools",
    "society",
    "environment &sustainability",
    "ethics t",
    "teamwork c",
    "communication",
    "project mgt",
    "lifelong learning",
    "q, no",
    "divisions",
    "day",
    "time",
    "venue",
    "target",
    "details",
    "year",
    "initials of teacher",
    "% result",
    "topper's score",
    "author/s",
    "publisher",
    "edition",
    "name of paper",
    "published in",
    "problem statement",
    "used in",
    "name of the company",
    "student internship",
    "student final placement",
    "designation",
    "organized by",
    "university",
    "type of collaboration",
    "best practices identified",
    "websites / links",
    "module nos.",
    "mooc course link",
    "course conducted by",
    "duration",
    "week",
    "lecture no.",
    "lecture topics",
    "rubric",
    "class participation",
    "assignment / tutorial no.",
    "title of the assignments",
    "revised bloom’s taxonomy level",
    "co map",
    "tests",
    "test dates",
    "title of the experiments",
    "type of the activity",
    "activities planned",
    "target audience",
    "compliance",
    "auditor’s remark",
    "auditor's remark",
    "mention modifications",
    "yes",
    "no",
    "reason for modification",
    "modified question",
    "name of the paper setter",
    "name of the cluster mentor",
    "dated signature",
    "learning outcomes: the learner",
    "assessment criteria: the learner",
    "evaluated in",
    "head of learning",
    "proportion",
    "content",
    "page no:",
    "self-score",
    "auditor’s score",
    "score scale",
    "question category",
    "syllabus unit",
    "30% (from assignments)",
    "40% (other than assignments & advanced)",
    "30% (gate /thought provoking)",
    "total proposed marks as per above",
    "attempt any two",
    "attempt any one",
    "solve any two",
    "solve any one",
    "what do you want students to know",
    "what do you want students to think",
    "what do you want students to be able to do",
    "cognitive",
    "affective",
    "behavioural",
    "vmis (erp)",
    "v-refer and v-live",
    "vit library",
    "vac & mooc courses",
    "institute & department vision",
    "former ia question papers",
    "books in library",
    "courses available on edx",
    "are the questions in this paper as per",
    "are the questions correctly mapped to",
    "whether the diagram and data are clearly",
    "is there any discrepancy or missing data",
    "whether the handwritten model solution is",
    "is the same question repeated",
    "does the questions in the paper need",
]

# Course-specific sample indicators (from TWSMA, previous courses, and dummy numbers)
SAMPLE_KEYWORDS = [
    "text, web", "text web", "social media", "twsma", "it41t", "it41p", "peit33t&p", "pe-6",
    "santosh tamboli", "neha kudu", "nkr", "abhishek thakur", "prasad shetty", "colgate-palmolive",
    "colgate", "boost.ai", "inft staffroom (e 105)", "inft staffroom", "e 105",
    "iit kharagpur", "university of munich", "iit madras", "iit delhi", "iiit delhi",
    "kharagpur", "munich", "tanmoy chakraborty", "prapti",
    "may 2025", "dec 2024", "may 2024", "05/10/2026", "6/07/2026", "23/10/2026",
    "9:45am", "10:45am", "01:00", "9:45", "10:45",
    "icon 2026", "sem vii division a and b (33 students)", "33 students",
    "introduction to databases and data models", "databases and data models",
    "clustering and classification", "web-minning", "web minning", "web usage mining",
    "social media mining", "search engine", "session and visitor", "homophily",
    "document sentiment", "sentiment classification", "latent semantic indexing",
    "opinion spam", "named entity recognition", "opinion mining", "movie recommendations on netflix",
    "classical recommendation", "jurafsky", "alex gonçalves", "alex gon", "szabo",
    "probabilistic graphical models", "pgms", "engineering chemistry laboratory",
    "markov random fields", "factor graphs", "satisfies all academic rigor",
    "the question paper does not need any modifications",
    "yes  i shall upload the solution on vrefer", "yes  the above details are verified",
    "coursera.org/specializations/social-media-analytics",
    "coursera.org/specializations/data-mining",
    "geeksforgeeks.org/data-science",
    "ws.engr.illinois.edu", "engineering.purdue.edu", "datasciencedojo.com",
    "simplilearn.com", "intechopen.com", "alison.com",
]

SAMPLE_NUMBER_PATTERNS = [
    re.compile(r"\b\d+/45\b"),  # e.g., 3/45, 7/45, 11/45, 1/45, 10/45, 12/45
    re.compile(r"\b(50%|57\.14%|42\.85%)\b"),
    re.compile(r"^\s*(35|72|100%)\s*$"),
]


def classify_text(text: str) -> bool:
    """Returns True if text contains course-specific sample text, False if boilerplate."""
    clean = text.strip()
    if not clean:
        return False
    lower = clean.lower()

    # Exact match or starts with fixed structural headers
    for b in FIXED_BOILERPLATE_SUBSTRINGS:
        if lower == b or lower.startswith(b + ":") or lower.startswith(b + " -"):
            return False

    # Check for direct sample keyword match
    for kw in SAMPLE_KEYWORDS:
        if kw in lower:
            return True

    # Check for sample numbers
    for pat in SAMPLE_NUMBER_PATTERNS:
        if pat.search(clean):
            return True

    return False


def extract_sample_strings_from_text(text: str) -> list:
    """Extracts the specific sample strings/tokens from a piece of text."""
    found = []
    clean = text.strip()
    lower = clean.lower()
    for kw in SAMPLE_KEYWORDS:
        if kw in lower:
            found.append(kw)
    for pat in SAMPLE_NUMBER_PATTERNS:
        m = pat.findall(clean)
        if m:
            found.extend(m if isinstance(m, list) else [m])
    return list(set(found))


def build_inventory() -> dict:
    inventory = {
        "metadata": {
            "description": "Inventory of course-specific sample text in original ./templates/*.docx",
            "total_templates": 5,
        },
        "banned_sample_strings": sorted(list(set(SAMPLE_KEYWORDS + ["3/45", "7/45", "11/45", "1/45", "10/45", "12/45", "2/45", "4/45", "5/45"]))),
        "templates": {},
    }

    template_files = {
        "aap": "AAP template.docx",
        "audit": "audit.docx",
        "detailed_syllabus": "detailed syllabus.docx",
        "handbook": "hand book.docx",
        "question_paper": "question paper format.docx",
    }

    for key, filename in template_files.items():
        doc_path = TEMPLATES_DIR / filename
        if not doc_path.exists():
            continue
        doc = docx.Document(str(doc_path))

        template_items = []

        # 1. Headers & Footers
        for s_idx, sec in enumerate(doc.sections):
            for h_type, header_footer in [("header", sec.header), ("footer", sec.footer)]:
                for p_idx, p in enumerate(header_footer.paragraphs):
                    txt = p.text.strip()
                    if classify_text(txt):
                        template_items.append({
                            "element_type": f"{h_type}_paragraph",
                            "section_index": s_idx,
                            "paragraph_index": p_idx,
                            "text": txt,
                            "detected_samples": extract_sample_strings_from_text(txt),
                        })
                for t_idx, t in enumerate(header_footer.tables):
                    for r_idx, r in enumerate(t.rows):
                        for c_idx, c in enumerate(r.cells):
                            txt = c.text.strip()
                            if classify_text(txt):
                                template_items.append({
                                    "element_type": f"{h_type}_table_cell",
                                    "section_index": s_idx,
                                    "table_index": t_idx,
                                    "row_index": r_idx,
                                    "col_index": c_idx,
                                    "text": txt,
                                    "detected_samples": extract_sample_strings_from_text(txt),
                                })

        # 2. Document Paragraphs
        for p_idx, p in enumerate(doc.paragraphs):
            txt = p.text.strip()
            if classify_text(txt):
                template_items.append({
                    "element_type": "paragraph",
                    "paragraph_index": p_idx,
                    "text": txt,
                    "detected_samples": extract_sample_strings_from_text(txt),
                })

        # 3. Document Tables
        for t_idx, t in enumerate(doc.tables):
            for r_idx, r in enumerate(t.rows):
                for c_idx, c in enumerate(r.cells):
                    txt = c.text.strip()
                    if classify_text(txt):
                        template_items.append({
                            "element_type": "table_cell",
                            "table_index": t_idx,
                            "row_index": r_idx,
                            "col_index": c_idx,
                            "text": txt,
                            "detected_samples": extract_sample_strings_from_text(txt),
                        })

        inventory["templates"][filename] = {
            "file_name": filename,
            "sample_elements_count": len(template_items),
            "elements": template_items,
        }

    return inventory


if __name__ == "__main__":
    inv = build_inventory()
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(inv, f, indent=2, ensure_ascii=False)
    print(f"Successfully generated inventory at {OUTPUT_FILE}")
    for t_name, data in inv["templates"].items():
        print(f"  {t_name}: {data['sample_elements_count']} sample elements detected")
