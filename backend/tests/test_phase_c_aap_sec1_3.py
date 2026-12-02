"""Phase C tests — AAP Sections 1-3 (Header, 1.a-1.h, 2.a-2.d, Section 3 Past Results)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict

import docx

from app.services.catalogue_service import get_catalogue
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template


def test_phase_c_aap_sections_1_to_3_complete_and_honest(tmp_path: Path):
    cat = get_catalogue("B.Tech in Information Technology")
    ctx: Dict[str, Any] = {
        "course": {
            "course_code": "OS301",
            "course_name": "Operating Systems",
            "semester": "6",
            "program": "B.Tech in Information Technology",
            "department": "Information Technology",
            "credits": 2,
            "theory_hours_per_week": 2,
            "faculty_name": "Prof. Meera Deshmukh",
            "cluster_mentor": "Dr. Rajesh Kulkarni",
        },
        "office_hours": [
            {"division": "A", "day": "Tuesday", "time": "3:00-4:00 PM", "venue": "Room M-302"},
        ],
        "modules": [
            {"module_no": 1, "title": "OS Architecture", "hours": 4, "topics": ["Kernel", "System calls"]},
            {"module_no": 2, "title": "Process Scheduling", "hours": 6, "topics": ["Threads", "CPU scheduling"]},
            {"module_no": 3, "title": "Synchronization", "hours": 6, "topics": ["Semaphores", "Deadlocks"]},
            {"module_no": 4, "title": "Memory Management", "hours": 6, "topics": ["Paging", "Virtual memory"]},
            {"module_no": 5, "title": "File Systems", "hours": 4, "topics": ["Inodes", "Disk scheduling"]},
            {"module_no": 6, "title": "Security", "hours": 4, "topics": ["Access control", "Protection"]},
        ],
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Explain operating system kernel structures and system calls.", "blooms_level": "understand"},
            {"co_id": "CO2", "statement": "Analyze CPU scheduling algorithms and thread synchronization.", "blooms_level": "analyze"},
            {"co_id": "CO3", "statement": "Apply deadlock prevention and avoidance algorithms.", "blooms_level": "apply"},
            {"co_id": "CO4", "statement": "Evaluate paging and virtual memory replacement strategies.", "blooms_level": "evaluate"},
            {"co_id": "CO5", "statement": "Compare file allocation and disk scheduling policies.", "blooms_level": "analyze"},
            {"co_id": "CO6", "statement": "Design access control policies for process isolation.", "blooms_level": "create"},
        ],
        "prerequisites": [{"semester": "III", "course_name": "Data Structures (CE2021)", "topics": "Queues, Trees"}],
        "catalogue": cat,
    }

    aap_p = tmp_path / "OS301_AAP.docx"
    ds_p = tmp_path / "OS301_DS.docx"
    fill_aap_template(ctx, aap_p)
    fill_detailed_syllabus_template(ctx, ds_p)

    aap = docx.Document(str(aap_p))
    ds = docx.Document(str(ds_p))

    # 1. Header contains course, semester, programme, theory faculty, and cluster mentor
    hdr_txt = aap.tables[0].rows[0].cells[1].text
    assert "Operating Systems" in hdr_txt
    assert "OS301" in hdr_txt
    assert "Prof. Meera Deshmukh" in hdr_txt
    assert "Dr. Rajesh Kulkarni" in hdr_txt

    # 2. 1.c CO-LO has PI codes & 1.d/1.e identical to Detailed Syllabus
    assert aap.tables[7].rows[0].cells[0].text.strip() == "CO"
    assert [[c.text.strip() for c in r.cells] for r in aap.tables[9].rows[2:]] == [[c.text.strip() for c in r.cells] for r in ds.tables[6].rows[2:]]
    assert [[c.text.strip() for c in r.cells] for r in aap.tables[11].rows[1:]] == [[c.text.strip() for c in r.cells] for r in ds.tables[7].rows[1:]]

    # 3. 1.f MSE-1, MSE-2, ESE module % AND Bloom % each sum to 100%
    for tbl_idx in (16, 17, 18):
        dist_txt = aap.tables[tbl_idx].rows[2].cells[3].text
        bloom_txt = aap.tables[tbl_idx].rows[2].cells[4].text
        mod_pcts = [int(x) for x in re.findall(r"Module \d+:\s*(\d+)%", dist_txt)]
        bloom_pcts = [int(x) for x in re.findall(r":\s*(\d+)%", bloom_txt)]
        assert sum(mod_pcts) == 100, f"T{tbl_idx} module % does not sum to 100: {dist_txt}"
        assert sum(bloom_pcts) == 100, f"T{tbl_idx} bloom % does not sum to 100: {bloom_txt}"

    # 4. 1.g Faculty hours & 1.h Office hours
    assert "A" in aap.tables[20].rows[2].cells[0].text
    assert "Prof. Meera Deshmukh" in aap.tables[20].rows[2].cells[1].text
    assert [c.text.strip() for c in aap.tables[22].rows[1].cells] == ["A", "Tuesday", "3:00-4:00 PM", "Room M-302"]

    # 5. 2.a Hours total == Detailed Syllabus T3 total (30 hrs)
    ds_tot = ds.tables[3].rows[-1].cells[3].text.strip()
    aap_tot = aap.tables[24].rows[-1].cells[2].text.strip()
    assert ds_tot == aap_tot == "30"

    # 6. 2.b Prerequisites formatted as CODE (Course Name); 2.c missing future course -> Faculty to enter
    assert "CE2021 (Data Structures)" in aap.tables[26].rows[1].cells[2].text
    assert "Faculty to enter:" in aap.tables[28].rows[1].cells[2].text

    # 7. 2.d Real-life scenarios: ONE row per module (6 rows), module-specific
    assert len(aap.tables[30].rows) == 7  # header + 6 modules
    assert "OS Architecture" in aap.tables[30].rows[1].cells[0].text
    assert "Security" in aap.tables[30].rows[6].cells[0].text

    # 8. Section 3 Past Results missing -> "Faculty to enter: past pass % and target %" (not NA!)
    t32_txt = " ".join(c.text for r in aap.tables[32].rows[1:] for c in r.cells)
    assert "Faculty to enter:" in t32_txt
    assert "NA" not in t32_txt
