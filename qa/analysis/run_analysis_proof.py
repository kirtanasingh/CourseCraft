from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]  # CourseCraft/CourseCraft
BACKEND_DIR = ROOT / "backend"
QA_AFTER_DIR = ROOT / "qa" / "analysis" / "after"
QA_VIDEO_DIR = ROOT / "qa" / "analysis"
QA_AFTER_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.course import Course  # noqa: E402
from app.models.user import User  # noqa: E402


FRONTEND_URL = "http://127.0.0.1:5173"
API_URL = "http://127.0.0.1:8000"


def _make_auth(email: str) -> tuple[str, User]:
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == email).one()
        tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
        return tok, u
    finally:
        db.close()


def _api_get(path: str, tok: str) -> dict:
    req = urllib.request.Request(f"{API_URL}{path}", headers={"Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _verify_real_db_parity() -> dict:
    db = SessionLocal()
    try:
        targets = [
            ("AEC01T", "d6eda5ba-34e0-4b7b-9a0a-5d2e52e50713"),
            ("PEIT41T", "ce4853de-d4e9-4fdb-a83d-92fc24c8f520"),
            ("PEIT29T", "6a088bc3-fac3-4ba3-9c79-2a4a62b2ddef"),
            ("PCIT05T", "4a9b73ef-e174-4f1f-bc5a-30fc62e45fc8"),
            ("PCIT15T", "c4333c4b-9e8a-46e2-bd79-6cbb5d1ffbe9"),
        ]
        summary = {}
        for code, cid in targets:
            c = db.get(Course, cid)
            u = db.get(User, c.user_id)
            tok = create_access_token({"sub": str(u.id), "token_version": u.token_version})
            t0 = time.perf_counter()
            res1 = _api_get(f"/api/analytics/workspace?course_id={cid}", tok)
            cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            t1 = time.perf_counter()
            res2 = _api_get(f"/api/analytics/workspace?course_id={cid}", tok)
            warm_ms = round((time.perf_counter() - t1) * 1000.0, 2)

            # Compare CO-PO against derived_mappings verbatim
            dm = (c.context_snapshot or {}).get("derived_mappings") or {}
            dm_copo = dm.get("co_po") or {}
            ws_cells = {(x["co"], x["col"]): x["raw"] for x in res1["co_po_matrix"]["po_cells"]}
            mismatches = []
            for co, row in dm_copo.items():
                if isinstance(row, dict):
                    for po, val in row.items():
                        if str(val).strip() and str(val).strip() not in ("0", "0/0", "-"):
                            got = ws_cells.get((co, po), "")
                            if got != str(val).strip():
                                mismatches.append((co, po, val, got))

            summary[code] = {
                "course_id": cid,
                "user_email": u.email,
                "cold_ms": cold_ms,
                "warm_ms": warm_ms,
                "cached_on_2nd": res2["cached"],
                "co_po_mismatches": mismatches,
                "total_los": res1["co_po_matrix"]["total_los"],
                "modules": len(res1["hours_and_weightage"]["modules"]),
                "credits": res1["hours_and_weightage"]["credits"],
                "bloom_gaps": res1["bloom_analytics"]["gaps"],
                "verified_pct": res1["resource_quality"]["verified_pct"],
                "review_submissions": len(res1["review_progress"]["submissions"]),
                "assignment_batches": len(res1["assignment_analytics"]["batches"]),
            }
            assert not mismatches, f"{code} CO-PO parity mismatch: {mismatches}"
        return summary
    finally:
        db.close()


def _wait_analytics_loaded(page):
    page.wait_for_selector("h1:has-text('Curriculum Analytics')", timeout=25000)
    page.wait_for_selector("#analytics-co-po", timeout=25000)
    page.wait_for_timeout(450)


def run_browser_proof() -> dict:
    parity = _verify_real_db_parity()
    print("REAL_DB_PARITY=" + json.dumps(parity, indent=2))

    meera_tok, meera_u = _make_auth("meera.iyer@vit.edu")
    kirtana_tok, kirtana_u = _make_auth("singhkirtana17@gmail.com")

    course_specs = [
        ("PEIT41T", "ce4853de-d4e9-4fdb-a83d-92fc24c8f520", meera_tok, meera_u),
        ("AEC01T", "d6eda5ba-34e0-4b7b-9a0a-5d2e52e50713", meera_tok, meera_u),
        ("PCIT15T", "c4333c4b-9e8a-46e2-bd79-6cbb5d1ffbe9", kirtana_tok, kirtana_u),
    ]
    viewports = [(1440, 900), (1280, 720), (768, 1024), (390, 844)]
    modes = ["light", "dark"]

    console_errors: list[str] = []
    overflow_failures: list[str] = []
    screenshots_taken: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # 1. Matrix screenshots across 3 courses x 4 widths x 2 themes (24 PNGs) + PEIT29T batch showcase
        for code, cid, tok, u in course_specs:
            user_obj = {"id": str(u.id), "email": u.email, "full_name": u.full_name, "roles": ["faculty"]}
            for mode in modes:
                for vw, vh in viewports:
                    ctx = browser.new_context(viewport={"width": vw, "height": vh})
                    page = ctx.new_page()
                    page.on("pageerror", lambda err: console_errors.append(f"pageerror({code},{mode},{vw}): {err}"))
                    page.on("console", lambda msg: msg.type == "error" and console_errors.append(f"console({code},{mode},{vw}): {msg.text}"))

                    page.add_init_script(f"""
                        localStorage.setItem("coursecraft_token", {json.dumps(tok)});
                        localStorage.setItem("ppn_theme", {json.dumps(mode)});
                        localStorage.setItem("coursecraft_sidebar_collapsed", "0");
                    """)
                    page.goto(f"{FRONTEND_URL}/analytics", wait_until="domcontentloaded")
                    _wait_analytics_loaded(page)

                    # Select target course explicitly in dropdown and wait for header badge match
                    course_sel = page.locator("select[aria-label='Filter by course']")
                    if course_sel.count() > 0:
                        course_sel.select_option(cid)
                        page.wait_for_selector(f"header span:text-is('{code}')", timeout=15000)
                        page.wait_for_timeout(450)

                    # Horizontal overflow check
                    overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    if overflow > 3:
                        overflow_failures.append(f"{code}_{mode}_{vw}x{vh}: overflow={overflow}px")

                    out_name = f"{code}_{mode}_{vw}x{vh}.png"
                    page.screenshot(path=str(QA_AFTER_DIR / out_name), full_page=True)
                    screenshots_taken.append(out_name)

                    if vw == 1280 and code in ("AEC01T", "PEIT41T"):
                        # Scroll inner .cc-page-scroll to capture Bloom, Coverage, Hours, Resources, Review & Portfolio sections
                        page.locator("#analytics-bloom").scroll_into_view_if_needed()
                        page.wait_for_timeout(350)
                        page.screenshot(path=str(QA_AFTER_DIR / f"{code}_{mode}_mid_1280x720.png"))
                        page.locator("#analytics-review").scroll_into_view_if_needed()
                        page.wait_for_timeout(350)
                        page.screenshot(path=str(QA_AFTER_DIR / f"{code}_{mode}_low_1280x720.png"))
                    ctx.close()

        # Also capture PEIT29T Assignment Batch Showcase at 1280x720 light & dark
        for mode in modes:
            ctx = browser.new_context(viewport={"width": 1280, "height": 720})
            page = ctx.new_page()
            user_obj = {"id": str(meera_u.id), "email": meera_u.email, "full_name": meera_u.full_name, "roles": ["faculty"]}
            page.add_init_script(f"""
                localStorage.setItem("coursecraft_token", {json.dumps(meera_tok)});
                localStorage.setItem("ppn_theme", {json.dumps(mode)});
            """)
            page.goto(f"{FRONTEND_URL}/analytics", wait_until="domcontentloaded")
            _wait_analytics_loaded(page)
            page.locator("select[aria-label='Filter by course']").select_option("6a088bc3-fac3-4ba3-9c79-2a4a62b2ddef")
            page.wait_for_selector("header span:text-is('PEIT29T')", timeout=15000)
            page.locator("#analytics-assignments").scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            out_name = f"PEIT29T_batch_{mode}_1280x720.png"
            page.screenshot(path=str(QA_AFTER_DIR / out_name), full_page=True)
            screenshots_taken.append(out_name)
            ctx.close()

        # 2. Interactive Walkthrough + Video Recording + Accessibility + Reduced Motion
        video_ctx = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(QA_VIDEO_DIR),
            record_video_size={"width": 1280, "height": 720},
            accept_downloads=True,
        )
        vpage = video_ctx.new_page()
        user_obj = {"id": str(meera_u.id), "email": meera_u.email, "full_name": meera_u.full_name, "roles": ["faculty"]}
        vpage.add_init_script(f"""
            localStorage.setItem("coursecraft_token", {json.dumps(meera_tok)});
            localStorage.setItem("ppn_theme", "light");
        """)
        vpage.goto(f"{FRONTEND_URL}/analytics", wait_until="domcontentloaded")
        _wait_analytics_loaded(vpage)

        # Interaction 1: switch course to PEIT41T then AEC01T
        vpage.locator("select[aria-label='Filter by course']").select_option("ce4853de-d4e9-4fdb-a83d-92fc24c8f520")
        vpage.wait_for_timeout(700)
        vpage.locator("select[aria-label='Filter by course']").select_option("d6eda5ba-34e0-4b7b-9a0a-5d2e52e50713")
        vpage.wait_for_timeout(800)

        # Interaction 2: Click CO2 row to cross-filter across charts
        vpage.locator("#analytics-co-po button:has-text('CO2')").first.click()
        vpage.wait_for_timeout(700)
        assert vpage.locator("text=Cross-filtering workspace by").is_visible()

        # Interaction 3: Toggle Flow view on CO-PO card then back
        vpage.locator("#analytics-co-po button:has-text('Flow')").click()
        vpage.wait_for_timeout(700)
        vpage.locator("#analytics-co-po button:has-text('Heatmap')").click()
        vpage.wait_for_timeout(500)

        # Interaction 4: Clear cross-filter, drill-down on Module 1 in Hours card
        vpage.locator("button:has-text('Clear filter')").click()
        vpage.wait_for_timeout(400)
        mod1_btn = vpage.locator("#analytics-hours button:has-text('Module 1')").first
        mod1_btn.scroll_into_view_if_needed()
        mod1_btn.click()
        vpage.wait_for_timeout(700)
        assert vpage.locator("text=Drill-down: Module 1").is_visible()

        # Interaction 5: Toggle Chart / Table fallback + Export CSV
        vpage.locator("#analytics-co-po button:has-text('Table')").click()
        vpage.wait_for_timeout(700)
        assert vpage.locator("#analytics-co-po table").is_visible()
        with vpage.expect_download() as dl_info:
            vpage.locator("#analytics-co-po button[aria-label*='Export CSV']").click()
        dl = dl_info.value
        assert dl.suggested_filename.endswith(".csv")
        vpage.locator("#analytics-co-po button:has-text('Chart')").click()
        vpage.wait_for_timeout(400)

        # Interaction 6: Keyboard Tab focus check & ARIA audit + Reduced motion check
        vpage.locator("select[aria-label='Filter by course']").focus()
        for _ in range(6):
            vpage.keyboard.press("Tab")
        active_tag = vpage.evaluate("() => document.activeElement?.tagName")
        assert active_tag in ("BUTTON", "SELECT", "A", "INPUT"), f"Unexpected active tag: {active_tag}"

        vpage.emulate_media(reduced_motion="reduce")
        vpage.locator("#analytics-bloom button:has-text('Radar')").click()
        vpage.wait_for_timeout(500)

        raw_vid = vpage.video.path()
        video_ctx.close()

        # Move/rename recorded webm to standard filename
        final_vid = QA_VIDEO_DIR / "analysis_interactions.webm"
        if Path(raw_vid).exists():
            if final_vid.exists():
                final_vid.unlink()
            Path(raw_vid).replace(final_vid)

        browser.close()

    assert not overflow_failures, f"Horizontal overflow detected: {overflow_failures}"
    # Allow only empty console_errors (filter out benign favicon 404 if any)
    real_errors = [e for e in console_errors if "favicon" not in e.lower()]
    assert not real_errors, f"Console/page errors detected: {real_errors}"

    return {
        "screenshots_count": len(screenshots_taken),
        "screenshots": screenshots_taken,
        "video": str(QA_VIDEO_DIR / "analysis_interactions.webm"),
        "overflow_failures": overflow_failures,
        "console_errors": real_errors,
    }


if __name__ == "__main__":
    res = run_browser_proof()
    print("PROOF_OK=" + json.dumps(res, indent=2))
