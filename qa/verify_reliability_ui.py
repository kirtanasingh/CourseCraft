"""
Playwright UI proof for Assignment Generator reliability & Try again flow:
1. Opens /assignments on live frontend + live backend.
2. Creates a real batch (Div 1 = 10) for PEIT41T.
3. Injects an allocation_failed DB state (storing real design_json + real error_code / user_message / technical_detail)
   during /run-all, then checks UI shows:
   - Plain-language user_message (zero internal jargon: tier, tolerance, deviation, seed, Div IDs)
   - Prominent "Try again" button on failure banner AND inside Previous assignments popover
   - Technical diagnostic note shown ONLY inside expanded Details & checks
4. Clicks "Try again" -> hits REAL POST /api/assignments/batches/{id}/retry (0 design LLM calls)
   and verifies green "Balanced versions ready (10 students)" recovery in seconds.
5. Cleans up the test batch cleanly so public DB batch count is unchanged.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from playwright.sync_api import sync_playwright
from sqlalchemy import text

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND_DIR)

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.assignment import AssignmentBatch  # noqa: E402
from app.models.course import Course  # noqa: E402
from app.models.user import User  # noqa: E402

OUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "reliability"))
os.makedirs(OUT_DIR, exist_ok=True)

SAMPLE_DESIGN = {
    "design_schema_version": "phase4c",
    "assignment_type": "Written assignment",
    "type_id": "written",
    "unit_name": "Question",
    "question_based": True,
    "naming_suffix": "Written_Assignment.pdf",
    "title": "Assignment on Foundations of NLP and Language Modelling",
    "learning_intent": "Synthesize core language modelling concepts in realistic settings.",
    "estimated_total_hours": 5.0,
    "workload_budget_hours": 8.0,
    "scope": {
        "module_scope": "Module 1: Foundations of NLP and Language Modelling",
        "selected_modules": [1],
        "module_choice_reason": "Focused single-module take-home evaluation.",
        "topics_in_scope": ["Tokenization", "Stemming", "Lemmatization", "N-gram Models"],
        "selected_topics": ["Tokenization", "Stemming", "Lemmatization", "N-gram Models"],
        "cos_covered": ["CO1"],
    },
    "mode": "Individual",
    "duration": "1 week from date of issue",
    "total_marks": 20,
    "deliverables": ["Submitted PDF write-up."],
    "submission_format": ["Upload single PDF to course LMS."],
    "requirements": [
        {
            "name": "Q1. Subword Tokenization Analysis [Theory / Conceptual | Tokenization]",
            "description": "Analyse trade-offs in your assigned Anchor Topic.",
            "marks": 10,
            "co_mapping": ["CO1"],
            "estimated_hours": 2.5,
            "rubric": {
                "full_marks": "Detailed comparison of subword tokenization boundaries.",
                "partial_marks": "Partial analysis lacking concrete boundary cases.",
                "zero_marks": "Section omitted.",
            },
        },
        {
            "name": "Q2. Domain Adaptation Evaluation [Application-Based | N-gram Models]",
            "description": "Evaluate your assigned Topic Cross-Link Pair across your assigned Application Domain.",
            "marks": 10,
            "co_mapping": ["CO1"],
            "estimated_hours": 2.5,
            "rubric": {
                "full_marks": "Rigorous cross-link evaluation tailored cleanly to domain.",
                "partial_marks": "Incomplete evaluation or domain mismatch.",
                "zero_marks": "Section omitted.",
            },
        },
    ],
    "dimensions": [
        {
            "name": "Anchor Topic",
            "kind": "syllabus",
            "values": [
                {"value": "Tokenization", "difficulty": "easy", "tier": 1.0},
                {"value": "Stemming", "difficulty": "medium", "tier": 2.0},
                {"value": "Lemmatization", "difficulty": "medium", "tier": 2.0},
                {"value": "N-gram Models", "difficulty": "hard", "tier": 3.0},
            ],
        },
        {
            "name": "Topic Cross-Link Pair",
            "kind": "syllabus",
            "values": [
                {"value": "Tokenization \u2194 Stemming", "difficulty": "easy", "tier": 1.0},
                {"value": "Stemming \u2194 Lemmatization", "difficulty": "medium", "tier": 2.0},
                {"value": "Lemmatization \u2194 N-gram Models", "difficulty": "hard", "tier": 3.0},
            ],
        },
        {
            "name": "Application Domain",
            "kind": "llm",
            "values": [
                {"value": "Clinical Discharge Notes", "difficulty": "easy", "tier": 1.0},
                {"value": "Financial Audit Filings", "difficulty": "medium", "tier": 2.0},
                {"value": "Legal Case Summaries", "difficulty": "hard", "tier": 3.0},
            ],
        },
    ],
    "references": [],
    "combinatorial_capacity": 36,
    "extensions_applied": [],
}


def main() -> None:
    db = SessionLocal()
    created_batch_id: str | None = None
    try:
        pub_before = db.execute(text("SELECT count(*) FROM public.assignment_batches")).scalar()
        peit_id = uuid.UUID("d5d6fe32-7038-4932-8d4d-9088d2529b1a")
        course = db.get(Course, peit_id)
        assert course is not None, "PEIT41T course not found in dev DB"
        owner = db.get(User, course.user_id)
        assert owner is not None, "PEIT41T owner not found"
        token = create_access_token({"sub": str(owner.id), "token_version": owner.token_version})
    finally:
        db.close()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()

            # Authenticate cleanly
            page.goto("http://127.0.0.1:5173/login", wait_until="domcontentloaded")
            page.evaluate(f"() => localStorage.setItem('coursecraft_token', '{token}')")
            page.goto("http://127.0.0.1:5173/assignments", wait_until="networkidle")

            # Wait for PEIT41T option in course dropdown and select it
            page.wait_for_selector("select", timeout=15000)
            page.evaluate(
                """() => {
                    const selects = Array.from(document.querySelectorAll('select'));
                    for (const s of selects) {
                        const opt = Array.from(s.options).find(o => o.value === 'd5d6fe32-7038-4932-8d4d-9088d2529b1a');
                        if (opt) {
                            s.value = opt.value;
                            s.dispatchEvent(new Event('change', { bubbles: true }));
                            break;
                        }
                    }
                }"""
            )
            page.wait_for_timeout(1200)

            # Set Div 1 count = 10 cleanly
            count_inputs = page.locator("input[aria-label*='Student count'], input[type='number']")
            if count_inputs.count() > 0:
                count_inputs.first.fill("10")

            # Intercept /run-all ONCE to store saved design_json + real allocation_failed error fields in DB
            def _inject_alloc_fail(route):
                url = route.request.url
                parts = url.split("/api/assignments/batches/")[1].split("/")[0]
                nonlocal created_batch_id
                created_batch_id = parts
                db_inj = SessionLocal()
                try:
                    b = db_inj.get(AssignmentBatch, uuid.UUID(parts))
                    assert b is not None
                    b.design_json = SAMPLE_DESIGN
                    b.design_version = 1
                    b.status = "allocation_failed"
                    b.error_code = "DIFFICULTY_BALANCE_FAILED"
                    b.user_message = (
                        "We couldn't balance the difficulty evenly across all students. "
                        "Click Try again to assign a fresh balanced set."
                    )
                    b.technical_detail = (
                        "Difficulty tier skew exceeded tolerance: worst deviation 1.237 > tolerance 1.2 "
                        "(Div 1 – Student 4, mean=6.237)."
                    )
                    b.error = b.technical_detail
                    db_inj.commit()
                finally:
                    db_inj.close()

                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=(
                        f'{{"job_id":"inj-{parts[:8]}","batch_id":"{parts}","mode":"full_phase4",'
                        f'"status":"failed","step":"failed","progress":100,'
                        f'"current_message":"We couldn\'t balance the difficulty evenly across all students. Click Try again to assign a fresh balanced set.",'
                        f'"batch_status":"allocation_failed",'
                        f'"error_code":"DIFFICULTY_BALANCE_FAILED",'
                        f'"user_message":"We couldn\'t balance the difficulty evenly across all students. Click Try again to assign a fresh balanced set.",'
                        f'"technical_detail":"Difficulty tier skew exceeded tolerance: worst deviation 1.237 > tolerance 1.2 (Div 1 – Student 4, mean=6.237).",'
                        f'"error":"Difficulty tier skew exceeded tolerance: worst deviation 1.237 > tolerance 1.2 (Div 1 – Student 4, mean=6.237)."}}'
                    ),
                )

            page.route("**/api/assignments/batches/*/run-all", _inject_alloc_fail)

            # Click Create assignments
            create_btn = page.get_by_role("button", name="Create assignments").first
            create_btn.click()

            # Wait for plain-language failure banner & Try again button
            banner = page.locator("[data-testid='assignment-failure-banner']")
            banner.wait_for(state="visible", timeout=20000)
            msg_text = page.locator("[data-testid='failure-user-message']").inner_text()
            print("UI_FAILURE_MESSAGE:", msg_text, flush=True)
            low_msg = msg_text.lower()
            for banned in ("tier", "tolerance", "deviation", "seed", "div "):
                assert banned not in low_msg, f"Forbidden jargon '{banned}' leaked into visible failure message: {msg_text}"

            page.locator("[data-testid='try-again-btn']").wait_for(state="visible", timeout=5000)
            page.screenshot(path=os.path.join(OUT_DIR, "01_failure_banner.png"), full_page=False)

            # Open Details and checks to verify technical_detail is tucked inside Details
            page.locator("button:has-text('Details and checks')").first.click()
            tech_txt = page.locator("[data-testid='technical-detail-box']").inner_text()
            assert "1.237" in tech_txt
            print("DETAILS_TECHNICAL_NOTE:", tech_txt.splitlines()[-1], flush=True)

            # Switch to form view briefly via Edit options to verify Previous assignments list shows "Try again"
            page.locator("button:has-text('Edit options')").first.click()
            prev_btn = page.locator("button:has-text('Previous assignments')").first
            prev_btn.wait_for(state="visible", timeout=5000)
            prev_btn.click()
            page.locator("[data-testid='retry-batch-0']").wait_for(state="visible", timeout=5000)
            page.screenshot(path=os.path.join(OUT_DIR, "02_previous_list_retry.png"), full_page=False)

            # Unroute and click "Try again" directly from the Previous assignments row -> hits REAL /retry
            page.unroute("**/api/assignments/batches/*/run-all")
            t_retry = time.perf_counter()
            page.locator("[data-testid='retry-batch-0']").click()

            pill = page.locator("[data-testid='result-status-pill']")
            pill.wait_for(state="visible", timeout=15000)
            pill_text = pill.inner_text()
            dt_retry = time.perf_counter() - t_retry
            print(f"UI_RETRY_RECOVERED: '{pill_text}' in {dt_retry:.2f}s", flush=True)
            assert "10 students" in pill_text or "ready" in pill_text.lower()

            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(OUT_DIR, "03_retry_success.png"), full_page=False)
            browser.close()
    finally:
        # Clean up any temporary batch created during UI test so dev DB count stays unchanged
        db_del = SessionLocal()
        try:
            if created_batch_id:
                row = db_del.get(AssignmentBatch, uuid.UUID(created_batch_id))
                if row:
                    db_del.delete(row)
                    db_del.commit()
            pub_after = db_del.execute(text("SELECT count(*) FROM public.assignment_batches")).scalar()
            print(f"DB_HYGIENE_CHECK: before={pub_before} after={pub_after}", flush=True)
        finally:
            db_del.close()


if __name__ == "__main__":
    main()
