import os
import sys
from pathlib import Path
from typing import Any, Dict, List

# Ensure backend is on sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "backend"))

import docx
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.handbook_generator import fill_handbook_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.audit_generator import fill_audit_template
from app.services.generators.question_paper_generator import fill_question_paper_template
from app.services.question_paper_service import prepare_audit_feed_from_paper

OUTPUT_DIR = BASE_DIR / "storage" / "test_outputs" / "leak_test"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FORBIDDEN_PATTERNS = [
    "it41t",
    "pe-6",
    "text, web",
    "text web",
    "santosh",
    "neha",
    "icon 2026",
    "social media mining",
]

def build_novel_course_context() -> Dict[str, Any]:
    return {
        "course": {
            "course_name": "Operating Systems",
            "course_code": "CS302",
            "semester": "V",
            "department": "Computer Engineering",
            "program": "Computer Engineering",
            "vertical": "Systems Core",
            "academic_year": "2026-27",
            "faculty_name": "Dr. Alan Turing",
            "faculty_list": "Dr. Alan Turing, Prof. Ada Lovelace",
            "prerequisites": "Data Structures, Digital Logic Design, C Programming",
        },
        "course_objectives": {
            "cognitive": "Master kernel architecture, process management, memory paging, and storage subsystems.",
            "affective": "Appreciate concurrency safety, deadlock vulnerabilities, and distributed coordination.",
            "behavioural": "Implement systems-level utilities, synchronization primitives, and custom scheduling algorithms.",
        },
        "course_outcomes": [
            {"co_id": "CO1", "statement": "Explain the architecture, system calls, and execution states of an operating system kernel.", "blooms_level": "Understand", "related_modules": ["Module 1"]},
            {"co_id": "CO2", "statement": "Analyze CPU scheduling algorithms and process lifecycle dynamics to optimize execution throughput.", "blooms_level": "Analyze", "related_modules": ["Module 2"]},
            {"co_id": "CO3", "statement": "Design deadlock prevention, avoidance, and concurrency control algorithms for shared resources.", "blooms_level": "Apply", "related_modules": ["Module 3"]},
            {"co_id": "CO4", "statement": "Evaluate physical and virtual memory management schemes including paging, segmentation, and replacement policies.", "blooms_level": "Evaluate", "related_modules": ["Module 4"]},
            {"co_id": "CO5", "statement": "Implement file system architectures, directory structures, and mass storage allocation mechanisms.", "blooms_level": "Apply", "related_modules": ["Module 5"]},
            {"co_id": "CO6", "statement": "Formulate robust access control models, protection domains, and hardware-assisted virtualization strategies.", "blooms_level": "Create", "related_modules": ["Module 6"]},
        ],
        "modules": [
            {"title": "Kernel Structures and System Calls", "hours": 6, "content": "OS architecture, monolithic vs microkernels, system calls, booting, interrupts."},
            {"title": "Process Management and Scheduling", "hours": 6, "content": "Process states, PCB, threads, multicore scheduling, CFS, real-time scheduling."},
            {"title": "Synchronization and Deadlocks", "hours": 6, "content": "Critical section, semaphores, mutexes, monitors, Banker's algorithm, deadlock detection."},
            {"title": "Memory Architecture and Virtual Memory", "hours": 6, "content": "Contiguous allocation, paging, segmentation, TLB, demand paging, page replacement (LRU, Clock)."},
            {"title": "Storage and File Systems", "hours": 6, "content": "File organization, directory implementation, inode design, FAT, ext4, disk scheduling (SSTF, SCAN)."},
            {"title": "Protection, Security and Virtualization", "hours": 6, "content": "Access matrices, capability lists, isolation, hypervisors, containers, microVMs."},
        ],
        "lab_practicals": [
            {"title": "Linux Kernel System Calls and Shell Scripting Automation"},
            {"title": "Multiprocess Programming with fork, execve, and waitpid in C"},
            {"title": "Multithreaded Matrix Operations using POSIX Pthreads"},
            {"title": "Simulating CPU Scheduling Algorithms (FCFS, SJF, Round Robin, Priority)"},
            {"title": "Thread Synchronization and Race Conditions using Mutex and Semaphores"},
            {"title": "Producer-Consumer and Readers-Writers Concurrency Implementation"},
            {"title": "Banker's Algorithm Simulation for Deadlock Avoidance"},
            {"title": "Virtual Memory Simulation: FIFO, LRU, and Optimal Page Replacement"},
            {"title": "Custom Memory Allocator Simulation (First-Fit, Best-Fit, Worst-Fit)"},
            {"title": "UNIX Inode File System Traversal and Metadata Parsing"},
            {"title": "Disk Head Scheduling Simulation (FCFS, SSTF, SCAN, C-SCAN)"},
            {"title": "Container Isolation and Namespaces Exploration using Linux cgroups"},
        ],
        "textbooks": [
            {"title": "Operating System Concepts, 10th Edition", "author": "Silberschatz, Galvin, Gagne", "publisher": "Wiley", "edition": "10th Edition, 2021"},
            {"title": "Modern Operating Systems, 4th Edition", "author": "Andrew S. Tanenbaum, Herbert Bos", "publisher": "Pearson", "edition": "4th Edition, 2023"},
            {"title": "Operating Systems: Internals and Design Principles", "author": "William Stallings", "publisher": "Pearson", "edition": "9th Edition, 2022"},
        ],
        "references": [
            {"title": "The Design of the UNIX Operating System", "author": "Maurice J. Bach", "publisher": "Prentice Hall", "edition": "1st Edition, 2019"},
            {"title": "Linux Kernel Development", "author": "Robert Love", "publisher": "Addison-Wesley", "edition": "3rd Edition, 2021"},
        ],
        "annexure": [
            {"lo": "1.1 Explain kernel architecture and system call execution pathways.", "criteria": "Demonstrate clear comprehension of trap mechanisms and kernel privilege rings.", "evaluated_in": "ISA, MSE"},
            {"lo": "2.1 Analyze CPU scheduling and thread execution timelines.", "criteria": "Calculate turnaround, waiting, and response times for given workloads.", "evaluated_in": "ISA, MSE"},
            {"lo": "3.1 Solve race conditions using synchronization primitives.", "criteria": "Construct deadlock-free synchronization code for shared resources.", "evaluated_in": "ISA, MSE, ESE"},
            {"lo": "4.1 Evaluate address translation and page fault rates.", "criteria": "Demonstrate two-level paging and calculate effective memory access time.", "evaluated_in": "ISA, MSE, ESE"},
            {"lo": "5.1 Design directory indexing and block allocation schemes.", "criteria": "Compare contiguous, linked, and indexed block allocations.", "evaluated_in": "ISA, MSE, ESE"},
            {"lo": "6.1 Formulate access control matrices and protection policies.", "criteria": "Evaluate security trade-offs in multi-tenant environments.", "evaluated_in": "ISA, ESE"},
        ],
        "co_po_mapping": [
            {"co_id": "CO1", "mappings": {"PO1": "3", "PO2": "2", "PO3": "1"}},
            {"co_id": "CO2", "mappings": {"PO1": "3", "PO2": "3", "PO3": "2"}},
            {"co_id": "CO3", "mappings": {"PO1": "3", "PO2": "3", "PO3": "3", "PO4": "2"}},
            {"co_id": "CO4", "mappings": {"PO1": "3", "PO2": "3", "PO3": "2"}},
            {"co_id": "CO5", "mappings": {"PO1": "3", "PO2": "2", "PO3": "3"}},
            {"co_id": "CO6", "mappings": {"PO1": "3", "PO2": "3", "PO3": "3", "PO5": "2"}},
        ],
        "co_pso_mapping": [
            {"co_id": "CO1", "mappings": {"PSO1": "3", "PSO2": "1"}},
            {"co_id": "CO2", "mappings": {"PSO1": "3", "PSO2": "2"}},
            {"co_id": "CO3", "mappings": {"PSO1": "3", "PSO2": "3"}},
            {"co_id": "CO4", "mappings": {"PSO1": "3", "PSO2": "2"}},
            {"co_id": "CO5", "mappings": {"PSO1": "3", "PSO2": "2"}},
            {"co_id": "CO6", "mappings": {"PSO1": "3", "PSO2": "3"}},
        ],
    }


def scan_docx_for_leaks(doc_path: Path) -> List[Dict[str, Any]]:
    """Scans all paragraphs, tables, headers, footers, and raw XML text for forbidden strings."""
    doc = docx.Document(str(doc_path))
    leaks = []

    def check_text(location: str, text: str):
        low = text.lower()
        for pat in FORBIDDEN_PATTERNS:
            if pat in low:
                snippet_start = max(0, low.find(pat) - 20)
                snippet_end = min(len(text), low.find(pat) + len(pat) + 20)
                leaks.append({
                    "pattern": pat,
                    "location": location,
                    "snippet": text[snippet_start:snippet_end].replace("\n", " "),
                })

    # 1. Paragraphs
    for p_idx, p in enumerate(doc.paragraphs):
        if p.text.strip():
            check_text(f"Body Paragraph {p_idx}", p.text)

    # 2. Tables
    for t_idx, tbl in enumerate(doc.tables):
        for r_idx, row in enumerate(tbl.rows):
            for c_idx, cell in enumerate(row.cells):
                for p_idx, p in enumerate(cell.paragraphs):
                    if p.text.strip():
                        check_text(f"Table {t_idx} Row {r_idx} Col {c_idx} Para {p_idx}", p.text)

    # 3. Headers and Footers
    for s_idx, sec in enumerate(doc.sections):
        headers = [sec.header]
        if hasattr(sec, "first_page_header") and sec.first_page_header:
            headers.append(sec.first_page_header)
        if hasattr(sec, "even_page_header") and sec.even_page_header:
            headers.append(sec.even_page_header)
        for h_idx, h in enumerate(headers):
            for p_idx, p in enumerate(h.paragraphs):
                if p.text.strip():
                    check_text(f"Section {s_idx} Header {h_idx} Para {p_idx}", p.text)
            for t_idx, tbl in enumerate(h.tables):
                for r_idx, row in enumerate(tbl.rows):
                    for c_idx, cell in enumerate(row.cells):
                        if cell.text.strip():
                            check_text(f"Section {s_idx} Header {h_idx} Table {t_idx} R{r_idx}C{c_idx}", cell.text)

        footers = [sec.footer]
        if hasattr(sec, "first_page_footer") and sec.first_page_footer:
            footers.append(sec.first_page_footer)
        if hasattr(sec, "even_page_footer") and sec.even_page_footer:
            footers.append(sec.even_page_footer)
        for f_idx, f in enumerate(footers):
            for p_idx, p in enumerate(f.paragraphs):
                if p.text.strip():
                    check_text(f"Section {s_idx} Footer {f_idx} Para {p_idx}", p.text)
            for t_idx, tbl in enumerate(f.tables):
                for r_idx, row in enumerate(tbl.rows):
                    for c_idx, cell in enumerate(row.cells):
                        if cell.text.strip():
                            check_text(f"Section {s_idx} Footer {f_idx} Table {t_idx} R{r_idx}C{c_idx}", cell.text)

    # 4. Raw OOXML scan (<w:t> tags)
    for elem in doc._element.iter():
        if elem.tag.endswith("}t") and elem.text:
            check_text("Raw OOXML element <w:t>", elem.text)

    return leaks


def main():
    print("================================================================")
    print("CourseCraft Phase 4: Standalone Template Residual Leak Test")
    print("================================================================")
    context = build_novel_course_context()
    course = context["course"]
    print(f"Target Novel Course: {course['course_name']} ({course['course_code']})")
    print(f"Faculty: {course['faculty_list']}")
    print(f"Department: {course['department']} | Semester: {course['semester']}")
    print("----------------------------------------------------------------")

    # Generate Question Paper Data
    paper_data = {
        "course_name": course["course_name"],
        "course_code": course["course_code"],
        "semester": course["semester"],
        "department": "CMPN",
        "exam_type": "MSE-2",
        "exam_date": "15/10/2026",
        "duration": "45 min",
        "total_marks": 20,
        "faculty_name": "Dr. Alan Turing",
        "questions": [
            {
                "question_number": 1,
                "sub_letter": "A",
                "choice_rule": "Solve any two (5 marks each)",
                "question_text": "An embedded operating system handles sensor interrupts and periodic worker threads. Explain the process state transitions that occur during an I/O completion interrupt and compare preemptive vs non-preemptive kernel designs.",
                "module_no": "1",
                "co_mapped": "CO1",
                "bloom_level": "Understand",
                "category": "30% From Assignments",
                "marks": 5,
            },
            {
                "question_number": 1,
                "sub_letter": "B",
                "choice_rule": "Solve any two (5 marks each)",
                "question_text": "Consider four processes with arrival times [0, 2, 4, 6] and burst times [8, 4, 2, 1]. Compute the average waiting time using Shortest Remaining Time First (SRTF) scheduling and draw the Gantt chart.",
                "module_no": "2",
                "co_mapped": "CO2",
                "bloom_level": "Analyze",
                "category": "40% Other than Assignments & Advanced",
                "marks": 5,
            },
            {
                "question_number": 1,
                "sub_letter": "C",
                "choice_rule": "Solve any two (5 marks each)",
                "question_text": "A database server maintains a shared buffer pool accessed concurrently by reader and writer transactions. Formulate a starvation-free solution using POSIX counting semaphores.",
                "module_no": "3",
                "co_mapped": "CO3",
                "bloom_level": "Apply",
                "category": "30% GATE / Thought Provoking",
                "marks": 5,
            },
            {
                "question_number": 2,
                "sub_letter": "A",
                "choice_rule": "Solve any one (10 marks each)",
                "question_text": "A memory management unit employs a two-level page table for a 32-bit virtual address space with 4KB pages and 4-byte PTEs. Derive the maximum physical memory addressable and design the address translation pipeline including TLB lookup.",
                "module_no": "4",
                "co_mapped": "CO4",
                "bloom_level": "Evaluate",
                "category": "40% Other than Assignments & Advanced",
                "marks": 10,
            },
            {
                "question_number": 2,
                "sub_letter": "B",
                "choice_rule": "Solve any one (10 marks each)",
                "question_text": "A storage subsystem utilizes an ext4 inode structure with direct, indirect, and doubly-indirect pointers. Calculate the maximum reachable file size with 4KB block size and propose an indexing optimization for large video files.",
                "module_no": "5",
                "co_mapped": "CO5",
                "bloom_level": "Create",
                "category": "30% GATE / Thought Provoking",
                "marks": 10,
            },
        ],
        "course_outcomes": context["course_outcomes"],
    }

    audit_feed = prepare_audit_feed_from_paper(paper_data, context)

    generated_docs = {
        "AAP": (fill_aap_template, context, OUTPUT_DIR / "CS302_1_AAP.docx"),
        "Handbook": (fill_handbook_template, context, OUTPUT_DIR / "CS302_2_Handbook.docx"),
        "Detailed Syllabus": (fill_detailed_syllabus_template, context, OUTPUT_DIR / "CS302_3_Detailed_Syllabus.docx"),
        "Audit": (fill_audit_template, audit_feed, OUTPUT_DIR / "CS302_4_Audit.docx"),
        "Question Paper": (fill_question_paper_template, paper_data, OUTPUT_DIR / "CS302_5_Question_Paper.docx"),
    }

    all_passed = True
    total_leaks = 0

    print("\nGenerating all 5 documents and scanning for forbidden residuals...")
    for doc_type, (gen_fn, data, out_path) in generated_docs.items():
        print(f"\n[+] Generating {doc_type} -> {out_path.name}...")
        try:
            gen_fn(data, out_path)
            file_size_kb = out_path.stat().st_size / 1024
            print(f"    Saved successfully ({file_size_kb:.1f} KB). Scanning...")
        except Exception as e:
            print(f"    ERROR generating {doc_type}: {e}")
            all_passed = False
            continue

        leaks = scan_docx_for_leaks(out_path)
        if leaks:
            all_passed = False
            total_leaks += len(leaks)
            print(f"    FAILED: Found {len(leaks)} forbidden string leaks in {doc_type}:")
            for lk in leaks:
                print(f"      - Matched [{lk['pattern']}] at {lk['location']}: \"{lk['snippet']}\"")
        else:
            print(f"    PASSED: 0 residual leaks found in {doc_type}.")

    print("\n================================================================")
    if all_passed and total_leaks == 0:
        print("ALL 5 DOCUMENTS PASSED LEAK TEST: ZERO RESIDUAL STRINGS DETECTED!")
        print("================================================================")
        sys.exit(0)
    else:
        print(f"LEAK TEST FAILED: TOTAL {total_leaks} LEAKS DETECTED.")
        print("================================================================")
        sys.exit(1)


if __name__ == "__main__":
    main()
