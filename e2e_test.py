import requests
import time

BASE_URL = "http://localhost:8000"
SYLLABUS_PDF_PATH = r"C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\backend\uploads\afcd1786-81c8-4818-ac9a-c1e201ca4073-syllabus.pdf"
MARKING_PDF_PATH = r"C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\backend\uploads\6a5b08c5-cf94-4ba4-a25e-35ee56502823-marking-scheme.pdf"


def show(label, response):
    print(f"\n=== {label} ===")
    print(f"Status: {response.status_code}")
    try:
        print(f"Body: {response.json()}")
    except Exception:
        print(f"Body (raw): {response.text[:500]}")
    return response


def main():
    email = f"e2e-test-{int(time.time())}@example.com"

    r = show("REGISTER", requests.post(
        f"{BASE_URL}/api/auth/register",
        json={
            "email": email,
            "password": "TestPass123!",
            "full_name": "E2E Test User",
            "department": "INFT",
            "program": "B.Tech in Information Technology",
        },
    ))
    if r.status_code >= 400:
        print("\nSTOPPED at register.")
        return
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    r = show("CREATE COURSE", requests.post(
        f"{BASE_URL}/api/courses",
        json={
            "course_name": "E2E Test Course",
            "code": "E2E-101",
            "semester": "5",
            "program": "B.Tech in Information Technology",
        },
        headers=headers,
    ))
    if r.status_code >= 400:
        print("\nSTOPPED at course creation.")
        return
    course_id = r.json()["id"]
    print(f"\ncourse_id = {course_id}")

    with open(SYLLABUS_PDF_PATH, "rb") as f:
        r = show("UPLOAD SYLLABUS", requests.post(
            f"{BASE_URL}/api/upload/syllabus",
            params={"course_id": course_id},
            files={"file": ("syllabus.pdf", f, "application/pdf")},
            headers=headers,
        ))
    if r.status_code >= 400:
        print("\nSTOPPED at syllabus upload.")
        return

    with open(MARKING_PDF_PATH, "rb") as f:
        r = show("UPLOAD MARKING SCHEME", requests.post(
            f"{BASE_URL}/api/upload/marking-scheme",
            params={"course_id": course_id},
            files={"file": ("marking-scheme.pdf", f, "application/pdf")},
            headers=headers,
        ))
    if r.status_code >= 400:
        print("\nSTOPPED at marking scheme upload.")
        return

    print("\n=== ALL UPLOAD STEPS PASSED ===")

    r = show("START GENERATION", requests.post(
        f"{BASE_URL}/api/generate/{course_id}",
        headers=headers,
    ))
    if r.status_code >= 400:
        print("\nSTOPPED at generation start.")
        return
    job_id = r.json()["job_id"]
    print(f"\njob_id = {job_id}")

    print("\n=== WATCHING PROGRESS (this may take a minute or two — real Groq calls) ===")
    with requests.get(
        f"{BASE_URL}/api/generate/progress/{job_id}",
        headers=headers,
        stream=True,
        timeout=180,
    ) as resp:
        for line in resp.iter_lines():
            if line:
                print(line.decode("utf-8"))

    print("\n=== DONE WATCHING PROGRESS ===")


if __name__ == "__main__":
    main()
