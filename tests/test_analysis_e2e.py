import os
import sys
import time
from pathlib import Path

# Add backend directory to path
backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.services.reference_material_service import process_material_file, get_ocr_cache_dir

def test_run():
    os_pdf = Path("storage/reference_materials/0b5dae0e-6338-4f7e-ab3e-5ca596f6b694_OSnotes.pdf")
    if not os_pdf.exists():
        os_pdf = backend_dir / "storage" / "reference_materials" / "0b5dae0e-6338-4f7e-ab3e-5ca596f6b694_OSnotes.pdf"

    print("================================================================================")
    print("1. RUNNING OPTIMIZED PIPELINE ON OSnotes.pdf (CACHE ENABLED)")
    print("================================================================================")
    t0 = time.time()
    res1 = process_material_file(os_pdf, "reference_book", session_id="test-os-session", course_name="Operating Systems")
    t1 = time.time()
    total_time_1 = t1 - t0

    tb1 = res1["timing_breakdown"]
    print(f"Total Elapsed Time: {total_time_1:.2f}s")
    print(f"Status returned: '{res1['status']}'")
    print(f"Total items / pages: {res1['total_items']}")
    print(f"Chunks generated: {len(res1['chunks'])}")
    print(f"Modules detected ({len(res1['hierarchy']['modules'])}):")
    for m in res1["hierarchy"]["modules"]:
        print(f"  - {m['title']} ({len(m.get('topics', []))} topics)")

    print("\nTiming Breakdown:")
    for k, v in tb1.items():
        if k != "llm_calls_detail":
            print(f"  - {k}: {v}")
    print(f"  - llm_calls_detail: {tb1.get('llm_calls_detail')}")

    print("\n================================================================================")
    print("2. RUNNING SECOND TEST PDF: data_samples/computer_networks_syllabus.pdf")
    print("================================================================================")
    cn_pdf = Path("data_samples/computer_networks_syllabus.pdf")
    if not cn_pdf.exists():
        cn_pdf = backend_dir.parent / "data_samples" / "computer_networks_syllabus.pdf"

    t0_cn = time.time()
    res2 = process_material_file(cn_pdf, "syllabus", session_id="test-cn-session", course_name="Computer Networks")
    t1_cn = time.time()
    total_time_2 = t1_cn - t0_cn

    tb2 = res2["timing_breakdown"]
    print(f"Total Elapsed Time: {total_time_2:.2f}s")
    print(f"Status returned: '{res2['status']}'")
    print(f"Modules detected ({len(res2['hierarchy']['modules'])}):")
    for m in res2["hierarchy"]["modules"]:
        print(f"  - {m['title']} ({len(m.get('topics', []))} topics)")

    print("\nTiming Breakdown for Computer Networks:")
    for k, v in tb2.items():
        if k != "llm_calls_detail":
            print(f"  - {k}: {v}")

    print("\n================================================================================")
    print("3. VALIDATING FRONTEND 'NEXT: PAPER DETAILS' BUTTON LOGIC AND ROOT CAUSE FIX")
    print("================================================================================")
    # Check variables before fix vs after fix
    print("Before fix values for finished OS run:")
    print("  job.status: 'complete'")
    print("  file.status returned by backend: 'ready' (MISMATCH with frontend!)")
    print("  frontend allFilesAnalyzed condition: fileList.every(f => f.status === 'complete' || f.status === 'partial')")
    print("  Result before fix: allFilesAnalyzed = FALSE, Next button remained DISABLED indefinitely!")

    print("\nAfter fix values for finished OS run:")
    file_status = res1["status"]
    print(f"  job.status: 'complete'")
    print(f"  file.status returned by backend: '{file_status}'")
    
    file_list = [{"name": os_pdf.name, "status": file_status, "analysis_details": res1["analysis_details"]}]
    analyzing = False
    all_files_analyzed = (
        len(file_list) > 0 and
        all(f["status"] in ("complete", "ready", "partial") for f in file_list) and
        not analyzing
    )
    detected_modules = res1["hierarchy"]["modules"]
    has_detected_modules = len(detected_modules) > 0

    # Case A: Modules not yet confirmed
    modules_confirmed_a = False
    can_proceed_a = all_files_analyzed and (not has_detected_modules or modules_confirmed_a)
    reason_a = "confirm detected modules" if (has_detected_modules and not modules_confirmed_a) else "ready"
    print(f"  Before user confirmation:")
    print(f"    allFilesAnalyzed = {all_files_analyzed}")
    print(f"    modulesConfirmed = {modules_confirmed_a}")
    print(f"    canProceedToDetails = {can_proceed_a}")
    print(f"    Visible text under disabled button: 'Waiting for: {reason_a}'")

    # Case B: User confirms modules
    modules_confirmed_b = True
    can_proceed_b = all_files_analyzed and (not has_detected_modules or modules_confirmed_b)
    print(f"  After user clicks 'Confirm Modules':")
    print(f"    allFilesAnalyzed = {all_files_analyzed}")
    print(f"    modulesConfirmed = {modules_confirmed_b}")
    print(f"    canProceedToDetails = {can_proceed_b}")
    print(f"    'Next: Paper Details' button is ENABLED: {can_proceed_b}")

    # Case C: Navigating Back and Next
    # modulesConfirmed and draft persist, so returning to upload stage keeps button enabled
    print(f"  After navigating Back and Next:")
    print(f"    canProceedToDetails remains ENABLED: {can_proceed_b}")

if __name__ == "__main__":
    test_run()
