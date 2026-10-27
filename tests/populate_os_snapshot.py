import sys
from pathlib import Path
sys.path.insert(0, str(Path("backend")))

from app.core.database import SessionLocal
from app.models.course import Course

db = SessionLocal()
c = db.query(Course).filter(Course.course_code == "OS003").first()
if c:
    snap = dict(c.context_snapshot or {})
    snap["modules"] = [
        {
            "module_no": 1,
            "title": "Operating System Architecture",
            "hours": 6,
            "topics": ["Kernel structures", "System calls", "OS services", "Virtual machines"],
            "content": "Kernel structures, System calls, OS services, Virtual machines",
        },
        {
            "module_no": 2,
            "title": "Process Management and Scheduling",
            "hours": 6,
            "topics": ["Process Control Block (PCB)", "CPU scheduling algorithms", "Context switching", "Threads"],
            "content": "Process Control Block (PCB), CPU scheduling algorithms, Context switching, Threads",
        },
        {
            "module_no": 3,
            "title": "Inter-Process Communication and Synchronization",
            "hours": 6,
            "topics": ["Semaphores", "Mutex locks", "Critical section problem", "Deadlocks and avoidance"],
            "content": "Semaphores, Mutex locks, Critical section problem, Deadlocks and avoidance",
        },
        {
            "module_no": 4,
            "title": "Memory Management",
            "hours": 6,
            "topics": ["Paging and Segmentation", "Virtual memory", "Page replacement algorithms", "Thrashing"],
            "content": "Paging and Segmentation, Virtual memory, Page replacement algorithms, Thrashing",
        },
        {
            "module_no": 5,
            "title": "Storage and File Systems",
            "hours": 6,
            "topics": ["File organization", "Directory structures", "Disk scheduling algorithms", "RAID systems"],
            "content": "File organization, Directory structures, Disk scheduling algorithms, RAID systems",
        },
        {
            "module_no": 6,
            "title": "Security and Protection",
            "hours": 6,
            "topics": ["Access matrix", "Protection domains", "Authentication mechanisms", "Buffer overflow defenses"],
            "content": "Access matrix, Protection domains, Authentication mechanisms, Buffer overflow defenses",
        },
    ]
    snap["textbooks"] = [
        "Silberschatz, A., Galvin, P. B., & Gagne, G. - Operating System Concepts, 10th Edition, Wiley, 2018",
        "Tanenbaum, A. S., & Bos, H. - Modern Operating Systems, 4th Edition, Pearson, 2014",
    ]
    snap["references"] = [
        "Stallings, W. - Operating Systems: Internals and Design Principles, 9th Edition, Pearson, 2017",
        "Arpaci-Dusseau, R. H., & Arpaci-Dusseau, A. C. - Operating Systems: Three Easy Pieces, CreateSpace, 2018",
    ]
    snap["lab_practicals"] = [
        {"title": "Implementation of Linux system calls for process creation (fork, exec, wait)", "module_no": 1},
        {"title": "Simulation of FCFS and Round Robin CPU scheduling algorithms", "module_no": 2},
        {"title": "Solving the Producer-Consumer problem using POSIX semaphores and mutex locks", "module_no": 3},
        {"title": "Implementation of Banker's Algorithm for deadlock avoidance", "module_no": 3},
        {"title": "Simulation of FIFO and LRU page replacement algorithms", "module_no": 4},
        {"title": "Simulation of SCAN and C-SCAN disk scheduling algorithms", "module_no": 5},
    ]
    snap["course_outcomes"] = [
        {"co_id": "CO1", "statement": "Understand operating system structures, kernel architecture, and system calls.", "blooms_level": "understand"},
        {"co_id": "CO2", "statement": "Analyze CPU scheduling algorithms, thread states, and process management techniques.", "blooms_level": "analyze"},
        {"co_id": "CO3", "statement": "Apply synchronization primitives, POSIX semaphores, and deadlock avoidance algorithms.", "blooms_level": "apply"},
        {"co_id": "CO4", "statement": "Evaluate memory management schemes, paging, segmentation, and virtual memory thrashing.", "blooms_level": "evaluate"},
        {"co_id": "CO5", "statement": "Analyze file systems, storage architecture, disk scheduling, and RAID configurations.", "blooms_level": "analyze"},
        {"co_id": "CO6", "statement": "Apply protection models, access matrices, and security mechanisms to isolate processes.", "blooms_level": "apply"},
    ]
    c.program = "B.Tech in Information Technology"
    c.context_snapshot = snap
    db.commit()
    print("Successfully populated OS003 context_snapshot with 6 modules, 6 COs, 36 hours, textbooks, and practicals.")
db.close()
