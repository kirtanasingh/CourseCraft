import os
import sys
import uuid
import io
import requests

# Add backend directory to sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User
from app.models.course import Course
from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft

BASE_URL = "http://127.0.0.1:8000"

def run_tests():
    db = SessionLocal()
    user_id = uuid.UUID("fa9823f7-6457-4d87-b87a-86253d58db19")
    user = db.get(User, user_id)
    if not user:
        user = db.query(User).first()
        user_id = user.id
    token = create_access_token({"sub": str(user_id), "token_version": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}
    db.close()

    results = []

    # 1. GET /api/courses
    r = requests.get(f"{BASE_URL}/api/courses", headers=headers)
    print(f"[TEST 1] GET /api/courses -> Status: {r.status_code}")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
    courses_list = r.json()
    print(f"         Loaded {len(courses_list)} courses for user.")
    pe_course = next((c for c in courses_list if c["course_code"] == "PE1011"), None)
    if pe_course:
        print(f"         PE1011 found with program: {repr(pe_course.get('program'))}")
    results.append(("GET /api/courses", r.status_code, "PASS"))

    # 2. GET /api/courses/{id} for PE1011
    target_course_id = pe_course["id"] if pe_course else courses_list[0]["id"]
    r = requests.get(f"{BASE_URL}/api/courses/{target_course_id}", headers=headers)
    print(f"[TEST 2] GET /api/courses/{target_course_id} -> Status: {r.status_code}")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
    course_detail = r.json()
    print(f"         Course: {course_detail['course_code']} ({course_detail['course_name']}), Program: {repr(course_detail.get('program'))}")
    results.append(("GET /api/courses/{id}", r.status_code, "PASS"))

    # 3. GET /api/generate/{course_id}/documents/missing-data
    r = requests.get(f"{BASE_URL}/api/generate/{target_course_id}/documents/missing-data", headers=headers)
    print(f"[TEST 3] GET /api/generate/{target_course_id}/documents/missing-data -> Status: {r.status_code}")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
    missing_report = r.json()
    print(f"         Report ready: {missing_report.get('ready')}, Summary: {repr(missing_report.get('summary'))}")
    results.append(("GET /api/generate/{id}/documents/missing-data", r.status_code, "PASS"))

    # 4. Course deletion with reference materials (cascade cleanup verification)
    # Create temporary course
    create_body = {
        "course_name": "Temporary Cascade Verification Course",
        "code": "CASC101",
        "semester": "Semester I",
        "program": "B.Tech (All Branches)"
    }
    r_create = requests.post(f"{BASE_URL}/api/courses", json=create_body, headers=headers)
    print(f"[TEST 4a] Create temp course -> Status: {r_create.status_code}")
    assert r_create.status_code == 201, f"Failed to create temp course: {r_create.text}"
    temp_course = r_create.json()
    temp_id = uuid.UUID(temp_course["id"])

    # Insert a dummy ReferenceMaterial and QuestionPaperWorkflowDraft for this course
    db = SessionLocal()
    ref_mat = ReferenceMaterial(
        id=uuid.uuid4(),
        course_id=temp_id,
        filename="dummy_material.pdf",
        file_path="storage/reference_materials/dummy.pdf",
        file_type="reference_book",
        status="ready"
    )
    draft = QuestionPaperWorkflowDraft(
        id=uuid.uuid4(),
        user_id=user_id,
        course_id=temp_id,
        session_id=str(uuid.uuid4()),
        current_stage="upload"
    )
    db.add(ref_mat)
    db.add(draft)
    db.commit()
    db.close()
    print("          Inserted dummy ReferenceMaterial & QuestionPaperWorkflowDraft records.")

    # Call DELETE /api/courses/{temp_id}
    r_del = requests.delete(f"{BASE_URL}/api/courses/{temp_id}", headers=headers)
    print(f"[TEST 4b] DELETE /api/courses/{temp_id} -> Status: {r_del.status_code}")
    assert r_del.status_code == 204, f"Delete failed: {r_del.status_code} - {r_del.text}"

    # Verify records are gone
    db = SessionLocal()
    c_check = db.get(Course, temp_id)
    r_check = db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == temp_id).first()
    d_check = db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == temp_id).first()
    db.close()
    assert c_check is None, "Course record still exists in DB!"
    assert r_check is None, "ReferenceMaterial was not cascaded!"
    assert d_check is None, "QuestionPaperWorkflowDraft was not cascaded!"
    print("          Verified Course, ReferenceMaterial, and Draft were completely deleted without FK violations.")
    results.append(("DELETE /api/courses/{id} with ReferenceMaterial cascade", r_del.status_code, "PASS"))

    # 5. Reference material upload with valid and invalid files
    # 5a. Disallowed extension (.exe)
    files = {"file": ("malicious.exe", io.BytesIO(b"executable content"), "application/octet-stream")}
    r_bad_ext = requests.post(f"{BASE_URL}/api/question-paper/{target_course_id}/materials", files=files, headers=headers)
    print(f"[TEST 5a] Upload .exe -> Status: {r_bad_ext.status_code} (Expected 400)")
    assert r_bad_ext.status_code == 400, f"Expected 400, got {r_bad_ext.status_code}"
    print(f"          Detail: {r_bad_ext.json().get('detail')}")

    # 5b. Invalid content magic (.pdf extension with non-PDF content)
    files = {"file": ("fake.pdf", io.BytesIO(b"MZ this is not a pdf file"), "application/pdf")}
    r_bad_magic = requests.post(f"{BASE_URL}/api/question-paper/{target_course_id}/materials", files=files, headers=headers)
    print(f"[TEST 5b] Upload fake .pdf (no %PDF- header) -> Status: {r_bad_magic.status_code} (Expected 400)")
    assert r_bad_magic.status_code == 400, f"Expected 400, got {r_bad_magic.status_code}"
    print(f"          Detail: {r_bad_magic.json().get('detail')}")

    # 5c. Oversized file (> 25MB)
    huge_bytes = b"%PDF-1.4 " + (b"0" * (26 * 1024 * 1024))
    files = {"file": ("oversized.pdf", io.BytesIO(huge_bytes), "application/pdf")}
    r_huge = requests.post(f"{BASE_URL}/api/question-paper/{target_course_id}/materials", files=files, headers=headers)
    print(f"[TEST 5c] Upload oversized 26MB file -> Status: {r_huge.status_code} (Expected 413)")
    assert r_huge.status_code == 413, f"Expected 413, got {r_huge.status_code}"
    print(f"          Detail: {r_huge.json().get('detail')}")

    # 5d. Valid PDF upload
    valid_pdf_content = b"%PDF-1.4\n1 0 obj\n<<\n/Type /Catalog\n>>\nendobj\ntrailer\n<<\n/Root 1 0 R\n>>\n%%EOF"
    files = {"file": ("valid_sample.pdf", io.BytesIO(valid_pdf_content), "application/pdf")}
    r_valid = requests.post(f"{BASE_URL}/api/question-paper/{target_course_id}/materials", files=files, headers=headers)
    print(f"[TEST 5d] Upload valid PDF -> Status: {r_valid.status_code} (Expected 200)")
    assert r_valid.status_code == 200, f"Expected 200, got {r_valid.status_code}: {r_valid.text}"
    valid_resp = r_valid.json()
    print(f"          Material created with ID: {valid_resp.get('id')}, Status: {valid_resp.get('status')}")
    results.append(("Reference material upload (valid and invalid files)", "400/413/200", "PASS"))

    # Cleanup valid test material from DB
    db = SessionLocal()
    created_mat = db.get(ReferenceMaterial, uuid.UUID(valid_resp["id"]))
    if created_mat:
        db.delete(created_mat)
        db.commit()
    db.close()

    print("\nALL BACKEND API VERIFICATIONS PASSED!")
    for name, code, status in results:
        print(f"  {status}: {name} ({code})")

if __name__ == "__main__":
    run_tests()
