"""Phase D tests — AAP Section 4 Resources (4.a-4.p, library confirm, >=5 verified papers / Faculty to add,
one-line problem statements + ticks, real competition dates only, live URLs only, 4.j full module titles & no 'Mention the Tile').
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any, Dict

import docx

from app.services.catalogue_service import get_catalogue
from app.services.generators.aap_generator import fill_aap_template


def test_phase_d_section_4_resources_and_links(tmp_path: Path):
    cat = get_catalogue("B.Tech in Information Technology")
    ctx: Dict[str, Any] = {
        "course": {
            "course_code": "OS301",
            "course_name": "Operating Systems",
            "semester": "6",
            "program": "B.Tech in Information Technology",
            "department": "Information Technology",
            "credits": 2,
        },
        "modules": [
            {"module_no": 1, "title": "Operating System Architecture and Kernel Services", "hours": 5, "topics": ["Kernel", "System calls"]},
            {"module_no": 2, "title": "Process Management and CPU Scheduling", "hours": 5, "topics": ["Threads", "Scheduling"]},
            {"module_no": 3, "title": "Synchronization and Deadlock Avoidance", "hours": 5, "topics": ["Semaphores", "Banker"]},
            {"module_no": 4, "title": "Virtual Memory and Page Replacement", "hours": 5, "topics": ["Paging", "LRU"]},
            {"module_no": 5, "title": "File Systems and Storage I/O", "hours": 5, "topics": ["Inodes", "RAID"]},
            {"module_no": 6, "title": "Operating System Security and Protection", "hours": 5, "topics": ["Access Matrix", "Isolation"]},
        ],
        "course_outcomes": [
            {"co_id": f"CO{i}", "statement": f"Apply OS module {i} concepts.", "blooms_level": "apply"}
            for i in range(1, 7)
        ],
        "textbooks": [
            "Silberschatz, Galvin, Gagne — Operating System Concepts, 10th Ed., Wiley, 2018",
        ],
        "references": [
            "William Stallings — Operating Systems: Internals and Design Principles, 9th Ed., Pearson, 2017",
        ],
        "ebooks": [
            {"title": "Operating Systems: Three Easy Pieces", "authors": "Remzi & Andrea Arpaci-Dusseau", "publisher": "OSTEP", "url": "https://pages.cs.wisc.edu/~remzi/OSTEP/"},
        ],
        "research_papers": [
            {"title": "Modern Linux Scheduler Scalability on Many-Core Systems", "authors": "Jean-Pierre Lozi", "year": "2023", "published_date": "May 2023", "journal": "ACM Transactions on Computer Systems", "url": "https://doi.org/10.1145/3581234.3581235", "problem_statement": "Balance multi-core scheduler runqueues without excessive lock contention."},
            {"title": "Proportional-Share Resource Management for Cloud Kernels", "authors": "Remzi Arpaci-Dusseau", "year": "2022", "published_date": "Oct 2022", "journal": "USENIX OSDI", "url": "https://doi.org/10.5555/1267638.1267639", "problem_statement": "Allocate CPU shares proportionally with randomized tickets."},
        ],
        "companies": [
            {"name": "Red Hat", "url": "https://www.redhat.com"},
            {"name": "Undated Fake Co"},  # no URL -> must be dropped
        ],
        "technical_competitions": [
            {"name": "Linux Kernel Mentorship", "organized_by": "Linux Foundation", "date": "2026-06-01", "url": "https://mentorship.lfx.linuxfoundation.org/"},
            {"name": "Undated Hackathon", "organized_by": "Someone", "date": "NA"},  # no real date -> MUST be dropped!
        ],
        "top_university_courses": [
            {"university": "MIT", "course_name": "6.828 Operating System Engineering", "faculty": "Frans Kaashoek", "url": "https://pdos.csail.mit.edu/6.828/"},
        ],
        "web_links": [
            {"title": "NPTEL Operating Systems", "url": "https://nptel.ac.in/courses/106106144", "modules": "1 to 6"},
            {"title": "OS Interview Questions", "url": "https://www.geeksforgeeks.org/operating-systems-interview-questions/", "modules": "1 to 6"},
        ],
        "mooc_courses": [
            {"title": "Introduction to Operating Systems", "conducted_by": "Georgia Tech / Udacity", "duration": "8 weeks", "url": "https://www.udacity.com/course/introduction-to-operating-systems--ud923"},
        ],
        "catalogue": cat,
    }

    out = tmp_path / "OS301_PhaseD_AAP.docx"
    fill_aap_template(ctx, out)
    doc = docx.Document(str(out))

    # 1. 4.a & 4.b Library availability = "--" (never "No" or "NA" or "Faculty to confirm")
    assert doc.tables[36].rows[1].cells[6].text.strip() == "--"
    assert doc.tables[38].rows[1].cells[6].text.strip() == "--"

    # 2. 4.d Research papers: 2 verified papers kept (never padded with "Faculty to add")
    t42 = doc.tables[42]
    assert len(t42.rows) == 4  # 2 headers + 2 verified papers
    assert "Linux Scheduler" in t42.rows[2].cells[0].text
    assert "faculty to" not in "\n".join(c.text for r in t42.rows for c in r.cells).lower()

    # 3. 4.e Problem statements: one-line each + "✔" ticks (no NA)
    t44 = doc.tables[44]
    assert len(t44.rows) == 4  # 2 headers + 2 papers
    assert "\n" not in t44.rows[2].cells[0].text.strip()
    assert "✔" in [c.text.strip() for c in t44.rows[2].cells[1:]]
    assert "NA" not in [c.text.strip() for c in t44.rows[2].cells[1:]]

    # 4. 4.f Companies: only Red Hat (live URL); 4.h Competitions: undated hackathon excluded!
    assert len(doc.tables[46].rows) == 3  # 2 hdr + 1 live company
    assert "Red Hat" in doc.tables[46].rows[2].cells[0].text
    assert len(doc.tables[50].rows) == 2  # 1 hdr + 1 dated competition
    assert "Linux Kernel" in doc.tables[50].rows[1].cells[0].text
    assert "Undated Hackathon" not in "\n".join(c.text for r in doc.tables[50].rows for c in r.cells)

    # 5. 4.j Module Best Resource: 6 rows (1/module), full titles, NO "Mention the Tile", ticks from 4.a-4.d
    t54 = doc.tables[54]
    assert len(t54.rows) == 8  # 2 hdr + 6 modules
    t54_all = "\n".join(c.text for r in t54.rows for c in r.cells)
    assert "mention the tile" not in t54_all.lower()
    assert t54.rows[2].cells[1].text.strip() == "Operating System Architecture and Kernel Services"
    assert t54.rows[2].cells[4].text.strip() == "✔"  # E-books present
    assert t54.rows[2].cells[5].text.strip() == "✔"  # Journal papers present
    assert t54.rows[2].cells[6].text.strip() == "✔"  # E-Journal DOI links present

    # 6. 4.l/4.m/4.n headers preserved & empty cells show "--" (never "Faculty to enter")
    assert "Course" in doc.tables[58].rows[0].cells[0].text
    assert doc.tables[58].rows[2].cells[0].text.strip() == "--"
    assert doc.tables[60].rows[2].cells[0].text.strip() == "--"
    assert doc.tables[62].rows[2].cells[1].text.strip() != ""
    assert "faculty to" not in doc.tables[62].rows[2].cells[1].text.lower()

    # 7. 4.o & 4.p: interview page excluded, real clickable Word hyperlinks present
    t64_txt = "\n".join(c.text for r in doc.tables[64].rows for c in r.cells)
    assert "interview" not in t64_txt.lower()
    assert "NPTEL Operating Systems" in t64_txt
    with zipfile.ZipFile(out) as z:
        rels = z.read("word/_rels/document.xml.rels").decode("utf-8", errors="ignore")
    assert "nptel.ac.in/courses/106106144" in rels
    assert "udacity.com/course/introduction-to-operating-systems" in rels
    assert "pdos.csail.mit.edu/6.828" in rels
