from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = ROOT / "frontend"
QA_AFTER_DIR = ROOT / "qa" / "landing" / "fix" / "after"
QA_VIDEO_DIR = ROOT / "qa" / "landing" / "fix"
QA_AFTER_DIR.mkdir(parents=True, exist_ok=True)

URL = "http://127.0.0.1:4175"


def _wait_up(url: str):
    for _ in range(50):
        try:
            if urllib.request.urlopen(url, timeout=1).status == 200:
                return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Preview server failed to listen on {url}")


def _assert_centered_webgl(telemetry: dict, label: str):
    fw = telemetry["frameW"]
    fh = telemetry["frameH"]
    cx = telemetry["coreX"]
    cy = telemetry["coreY"]
    assert abs(cx - fw / 2) <= 22, f"{label}: coreX={cx} vs frameW/2={fw/2}"
    assert abs(cy - fh / 2) <= 22, f"{label}: coreY={cy} vs frameH/2={fh/2}"
    cards = telemetry["cards"]
    assert len(cards) == 7, f"{label}: expected 7 cards, got {len(cards)}"
    for c in cards:
        assert c["left"] >= -2, f"{label} card {c['id']} clipped left: {c}"
        assert c["right"] <= fw + 2, f"{label} card {c['id']} clipped right ({c['right']} > {fw}): {c}"
        assert c["top"] >= -2, f"{label} card {c['id']} clipped top: {c}"
        assert c["bottom"] <= fh + 2, f"{label} card {c['id']} clipped bottom ({c['bottom']} > {fh}): {c}"
        dist = ((c["cx"] - cx) ** 2 + (c["cy"] - cy) ** 2) ** 0.5
        assert dist >= 42, f"{label} card {c['id']} overlaps core center (dist={dist:.1f}px)"


def main():
    proc = subprocess.Popen(
        ["cmd", "/c", "npx", "vite", "preview", "--host", "127.0.0.1", "--port", "4175"],
        cwd=str(FRONTEND_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_up(URL)
        sizes = [(1440, 900), (1280, 720), (1024, 768), (768, 1024), (390, 844)]
        centering_report = {}
        console_errors: list[str] = []

        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)

            # 1. Screenshots across 5 sizes x Light/Dark + Bounds/Centering proof
            for mode in ("light", "dark"):
                for vw, vh in sizes:
                    ctx = b.new_context(viewport={"width": vw, "height": vh})
                    pg = ctx.new_page()
                    pg.on("pageerror", lambda e: console_errors.append(f"pageerror({mode},{vw}): {e}"))
                    pg.on("console", lambda m: m.type == "error" and console_errors.append(f"console({mode},{vw}): {m.text}"))
                    pg.add_init_script(f'localStorage.setItem("ppn_theme", "{mode}");')
                    pg.goto(f"{URL}/?skip_intro=1", wait_until="domcontentloaded")
                    pg.wait_for_selector("div[aria-label*='syllabus core']", timeout=15000)
                    pg.wait_for_timeout(950)

                    # Assert dynamic footer text
                    assert pg.locator("text=7 outputs · 1 source").is_visible(), f"{mode}_{vw} missing '7 outputs · 1 source'"

                    if vw >= 768:
                        # Test static AND 4-corner pointer tilt bounds on WebGL telemetry
                        raw = pg.evaluate("() => document.querySelector(\"div[aria-label*='syllabus core'] > div.relative\")?.dataset.heroTelemetry || null")
                        assert raw, f"Missing telemetry at {mode}_{vw}x{vh}"
                        tel = json.loads(raw)
                        _assert_centered_webgl(tel, f"{mode}_{vw}x{vh}_rest")

                        box = pg.locator("div[aria-label*='syllabus core'] > div.relative").bounding_box()
                        corner_ok = True
                        if box:
                            for px_frac, py_frac, cname in [(0.08, 0.08, "TL"), (0.92, 0.08, "TR"), (0.92, 0.92, "BR"), (0.08, 0.92, "BL")]:
                                pg.mouse.move(box["x"] + box["width"] * px_frac, box["y"] + box["height"] * py_frac)
                                pg.wait_for_timeout(240)
                                c_tel = json.loads(pg.evaluate("() => document.querySelector(\"div[aria-label*='syllabus core'] > div.relative\").dataset.heroTelemetry"))
                                _assert_centered_webgl(c_tel, f"{mode}_{vw}x{vh}_{cname}")
                            pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                            pg.wait_for_timeout(220)

                        centering_report[f"{mode}_{vw}x{vh}"] = {
                            "mode": "webgl",
                            "frameW": tel["frameW"],
                            "frameH": tel["frameH"],
                            "coreX": tel["coreX"],
                            "coreY": tel["coreY"],
                            "coreOffsetX": round(tel["coreX"] - tel["frameW"] / 2, 1),
                            "coreOffsetY": round(tel["coreY"] - tel["frameH"] / 2, 1),
                            "cardsCount": len(tel["cards"]),
                            "allInsideWithCorners": corner_ok,
                        }
                    else:
                        # Mobile 390x844 radial SVG fallback centering & bounds check
                        mob = pg.evaluate("""() => {
                          const frame = document.querySelector("div[aria-label*='syllabus core'] > div.relative");
                          const fr = frame.getBoundingClientRect();
                          const cards = Array.from(frame.querySelectorAll('[data-orbit-card]')).map(el => {
                            const r = el.getBoundingClientRect();
                            return { id: el.getAttribute('data-orbit-card'), left: r.left - fr.left, right: r.right - fr.left, top: r.top - fr.top, bottom: r.bottom - fr.top };
                          });
                          return {
                            frameW: Math.round(fr.width),
                            frameH: Math.round(fr.height),
                            leftMargin: Math.round(fr.left),
                            rightMargin: Math.round(window.innerWidth - fr.right),
                            cards,
                          };
                        }""")
                        assert abs(mob["leftMargin"] - mob["rightMargin"]) <= 2, f"Mobile frame asymmetric margins: {mob}"
                        assert len(mob["cards"]) == 7
                        for c in mob["cards"]:
                            assert c["left"] >= 0 and c["right"] <= mob["frameW"] and c["top"] >= 0 and c["bottom"] <= mob["frameH"], f"Mobile card clipped: {c}"
                        centering_report[f"{mode}_{vw}x{vh}"] = {
                            "mode": "vector_fallback",
                            "frameW": mob["frameW"],
                            "leftMargin": mob["leftMargin"],
                            "rightMargin": mob["rightMargin"],
                            "cardsCount": len(mob["cards"]),
                            "allInside": True,
                        }

                    pg.screenshot(path=str(QA_AFTER_DIR / f"hero_{mode}_{vw}x{vh}.png"), full_page=False)
                    ctx.close()

            # 2. Verify reduced-motion + ?nowebgl=1 with 7 cards + Studio & Assignment Tabs + Screenshots
            ctx_t = b.new_context(viewport={"width": 1280, "height": 720})
            pg_t = ctx_t.new_page()
            pg_t.emulate_media(reduced_motion="reduce")
            pg_t.goto(f"{URL}/?nowebgl=1", wait_until="domcontentloaded")
            pg_t.wait_for_selector("text=Vector Hub", timeout=10000)
            assert pg_t.locator("[data-orbit-card]").count() == 7
            assert pg_t.locator("text=7 outputs · 1 source").is_visible()

            pg_t.locator("#doc-tab-qp-studio").scroll_into_view_if_needed()
            pg_t.locator("#doc-tab-qp-studio").click()
            pg_t.wait_for_selector("#doc-panel-qp-studio", timeout=5000)
            assert pg_t.locator("text=Question Paper Studio (Custom Paper + Audit)").is_visible()
            pg_t.screenshot(path=str(QA_AFTER_DIR / "tab_qp_studio_light_1280x720.png"))

            pg_t.locator("#doc-tab-assignments").click()
            pg_t.wait_for_selector("#doc-panel-assignments", timeout=5000)
            assert pg_t.locator("text=Personalised Assignment Generator").is_visible()
            assert pg_t.locator("#doc-panel-assignments >> text=No repeats").is_visible()
            pg_t.screenshot(path=str(QA_AFTER_DIR / "tab_assignments_light_1280x720.png"))
            ctx_t.close()

            # 3. Video recording of hero hover + new Studio & Assignment tabs + new Scroll Story steps
            vctx = b.new_context(
                viewport={"width": 1280, "height": 720},
                record_video_dir=str(QA_VIDEO_DIR),
                record_video_size={"width": 1280, "height": 720},
            )
            vp = vctx.new_page()
            vp.add_init_script('localStorage.setItem("ppn_theme", "dark");')
            vp.goto(f"{URL}/?skip_intro=1", wait_until="domcontentloaded")
            vp.wait_for_selector("div[aria-label*='syllabus core']", timeout=15000)
            vp.wait_for_timeout(700)

            box = vp.locator("div[aria-label*='syllabus core'] > div.relative").bounding_box()
            if box:
                for fx, fy in [(0.2, 0.3), (0.8, 0.3), (0.75, 0.75), (0.25, 0.7), (0.5, 0.5)]:
                    vp.mouse.move(box["x"] + box["width"] * fx, box["y"] + box["height"] * fy)
                    vp.wait_for_timeout(350)

            vp.locator("text=Set the question paper").scroll_into_view_if_needed()
            vp.wait_for_timeout(700)
            vp.locator("#doc-tab-qp-studio").scroll_into_view_if_needed()
            vp.locator("#doc-tab-qp-studio").click()
            vp.wait_for_timeout(1200)
            vp.locator("#doc-tab-assignments").click()
            vp.wait_for_timeout(1200)

            raw_vid = vp.video.path()
            vctx.close()
            final_vid = QA_VIDEO_DIR / "landing_fix_interactions.webm"
            if Path(raw_vid).exists():
                if final_vid.exists():
                    final_vid.unlink()
                Path(raw_vid).replace(final_vid)

            b.close()

        real_errs = [e for e in console_errors if "favicon" not in e.lower()]
        assert not real_errs, f"Console/page errors: {real_errs}"
        print("FIX_PROOF=" + json.dumps({
            "centering": centering_report,
            "screenshots": sorted([f.name for f in QA_AFTER_DIR.glob("*.png")]),
            "video": str(QA_VIDEO_DIR / "landing_fix_interactions.webm"),
            "console_errors": real_errs,
        }, indent=2))
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    main()
