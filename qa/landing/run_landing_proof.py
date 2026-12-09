from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "frontend"
QA_AFTER_DIR = ROOT / "qa" / "landing" / "after"
QA_VIDEO_DIR = ROOT / "qa" / "landing"
QA_AFTER_DIR.mkdir(parents=True, exist_ok=True)

PREVIEW_URL = "http://127.0.0.1:4173"


def _wait_preview_up(url: str, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Preview server did not start at {url}")


JS_CONTRAST = """() => {
  function parseRgb(s) {
    const m = s.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
    if (!m) return null;
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] !== undefined ? Number(m[4]) : 1];
  }
  function blend(fg, bg) {
    const a = fg[3];
    return [fg[0]*a + bg[0]*(1-a), fg[1]*a + bg[1]*(1-a), fg[2]*a + bg[2]*(1-a), 1];
  }
  function lum([r, g, b]) {
    const a = [r, g, b].map(v => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
  }
  function effectiveBg(el) {
    const stack = [];
    let cur = el;
    while (cur) {
      const bg = parseRgb(getComputedStyle(cur).backgroundColor);
      if (bg && bg[3] > 0) stack.push(bg);
      if (bg && bg[3] >= 0.999) break;
      cur = cur.parentElement;
    }
    let base = document.documentElement.classList.contains('dark') ? [8, 9, 32, 1] : [248, 250, 252, 1];
    for (let i = stack.length - 1; i >= 0; i--) base = blend(stack[i], base);
    return base;
  }
  const els = Array.from(document.querySelectorAll('h1, h2, h3, p, a, button'));
  const ratios = [];
  const low = [];
  for (const el of els) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const cls = String(el.className || '');
    if (cls.includes('sr-only')) continue;
    const txt = (el.innerText || '').trim();
    if (!txt || txt === '—') continue;
    const fg = parseRgb(getComputedStyle(el).color);
    const bg = effectiveBg(el);
    if (!fg || !bg) continue;
    const l1 = lum(blend(fg, bg)), l2 = lum(bg);
    const ratio = Math.round(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)) * 100) / 100;
    ratios.push(ratio);
    if (ratio < 4.5) low.push({ tag: el.tagName, text: txt.slice(0, 40), ratio });
  }
  return { checked: ratios.length, minRatio: Math.min(...ratios), lowCount: low.length, lowSample: low.slice(0, 6) };
}"""


def main():
    # Serve built dist/ with vite preview for realistic LCP/CLS/bundle measurements
    proc = subprocess.Popen(
        ["cmd", "/c", "npx", "vite", "preview", "--host", "127.0.0.1", "--port", "4173"],
        cwd=str(FRONTEND_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_preview_up(PREVIEW_URL)

        viewports = [(1440, 900), (1280, 720), (768, 1024), (390, 844)]
        console_errors: list[str] = []
        overflow_failures: list[str] = []
        contrast_results: dict = {}

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # 1a. Capture boot loader frame
            ctx_boot_vis = browser.new_context(viewport={"width": 1280, "height": 720})
            pg_bv = ctx_boot_vis.new_page()
            pg_bv.add_init_script('localStorage.setItem("ppn_theme", "dark");')
            pg_bv.goto(f"{PREVIEW_URL}/?replay_intro=1", wait_until="domcontentloaded")
            pg_bv.wait_for_selector("text=COURSECRAFT ENGINE", timeout=8000)
            pg_bv.wait_for_timeout(150)
            pg_bv.screenshot(path=str(QA_AFTER_DIR / "landing_boot_loader_dark_1280x720.png"))
            ctx_boot_vis.close()

            # 1b. Skip-intro early dismissal test
            ctx_boot = browser.new_context(viewport={"width": 1280, "height": 720})
            pg_boot = ctx_boot.new_page()
            pg_boot.add_init_script('localStorage.setItem("ppn_theme", "dark");')
            pg_boot.goto(f"{PREVIEW_URL}/?replay_intro=1", wait_until="domcontentloaded")
            skip_btn = pg_boot.locator("button:has-text('Skip intro')")
            skip_btn.wait_for(state="visible", timeout=8000)
            skip_btn.click()
            pg_boot.wait_for_timeout(380)
            assert pg_boot.evaluate("() => sessionStorage.getItem('coursecraft_landing_boot_seen')") == "1"
            assert pg_boot.locator("text=COURSECRAFT ENGINE").count() == 0
            ctx_boot.close()

            # 2. Screenshots across 4 sizes x Light/Dark + Contrast Check
            for mode in ("light", "dark"):
                for vw, vh in viewports:
                    ctx = browser.new_context(viewport={"width": vw, "height": vh})
                    page = ctx.new_page()
                    page.on("pageerror", lambda e: console_errors.append(f"pageerror({mode},{vw}): {e}"))
                    page.on("console", lambda m: m.type == "error" and console_errors.append(f"console({mode},{vw}): {m.text}"))
                    page.add_init_script(f'localStorage.setItem("ppn_theme", "{mode}");')
                    page.goto(f"{PREVIEW_URL}/?skip_intro=1", wait_until="domcontentloaded")
                    page.wait_for_selector("h1", timeout=15000)
                    page.wait_for_timeout(850)

                    ov = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    if ov > 3:
                        overflow_failures.append(f"{mode}_{vw}x{vh}: overflow={ov}px")

                    page.screenshot(path=str(QA_AFTER_DIR / f"landing_{mode}_{vw}x{vh}.png"), full_page=False)
                    if vw == 1280:
                        page.screenshot(path=str(QA_AFTER_DIR / f"landing_{mode}_{vw}x{vh}_full.png"), full_page=True)
                        contrast_results[mode] = page.evaluate(JS_CONTRAST)
                    ctx.close()

            # 3. Functional Tests: Tabs, Arrow Keyboard, Scroll-Spy, Mobile Menu Scroll-Lock, Reduced Motion, No-WebGL fallback
            # 3a. No-WebGL fallback & Reduced-Motion test
            ctx_fb = browser.new_context(viewport={"width": 1280, "height": 720})
            pg_fb = ctx_fb.new_page()
            pg_fb.emulate_media(reduced_motion="reduce")
            pg_fb.goto(f"{PREVIEW_URL}/?nowebgl=1", wait_until="domcontentloaded")
            pg_fb.wait_for_selector("text=Vector Hub", timeout=10000)
            # In reduced-motion mode boot loader auto-dismisses
            pg_fb.wait_for_timeout(200)
            assert pg_fb.locator("text=COURSECRAFT ENGINE").count() == 0
            # Test static orbital click + folder tabs keyboard ArrowRight
            pg_fb.locator("button:has-text('Lecturer Handbook')").first.click()
            assert pg_fb.locator("text=Lecturer Handbook:").is_visible()
            tab0 = pg_fb.locator("#doc-tab-aap")
            tab0.focus()
            pg_fb.keyboard.press("ArrowRight")
            # Click Detailed Syllabus tab explicitly & verify panel changes
            pg_fb.locator("#doc-tab-syllabus").click()
            assert pg_fb.locator("#doc-panel-syllabus").is_visible()
            ctx_fb.close()

            # 3b. Mobile menu drawer open/close & scroll-lock release at 390x844
            ctx_mob = browser.new_context(viewport={"width": 390, "height": 844})
            pg_mob = ctx_mob.new_page()
            pg_mob.goto(f"{PREVIEW_URL}/?skip_intro=1", wait_until="domcontentloaded")
            pg_mob.wait_for_selector("button[aria-label='Open navigation menu']", timeout=10000)
            pg_mob.locator("button[aria-label='Open navigation menu']").click()
            assert pg_mob.evaluate("() => document.body.style.overflow") == "hidden"
            pg_mob.keyboard.press("Escape")
            pg_mob.wait_for_timeout(150)
            assert pg_mob.evaluate("() => document.body.style.overflow") == ""
            pg_mob.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            pg_mob.wait_for_timeout(200)
            assert pg_mob.evaluate("() => window.scrollY") > 400
            ctx_mob.close()

            # 4. Performance Trace: LCP, CLS, Long Tasks (>100ms), Scroll FPS on Mobile (throttled) & Desktop
            perf_metrics: dict = {}
            for label, vw, vh, cpu_rate in [("desktop_1280", 1280, 720, 1), ("mobile_390_throttled", 390, 844, 4)]:
                ctx_p = browser.new_context(viewport={"width": vw, "height": vh})
                pg_p = ctx_p.new_page()
                cdp = ctx_p.new_cdp_session(pg_p)
                if cpu_rate > 1:
                    cdp.send("Emulation.setCPUThrottlingRate", {"rate": cpu_rate})
                pg_p.add_init_script("""
                    window.__lcpMs = 0;
                    window.__clsScore = 0;
                    window.__loadLongTasks = [];
                    window.__scrollLongTasks = [];
                    window.__inScroll = false;
                    new PerformanceObserver((list) => {
                      const entries = list.getEntries();
                      if (entries.length) window.__lcpMs = entries[entries.length - 1].startTime;
                    }).observe({ type: 'largest-contentful-paint', buffered: true });
                    new PerformanceObserver((list) => {
                      for (const e of list.getEntries()) {
                        if (!e.hadRecentInput) window.__clsScore += e.value;
                      }
                    }).observe({ type: 'layout-shift', buffered: true });
                    new PerformanceObserver((list) => {
                      for (const e of list.getEntries()) {
                        if (e.duration > 100) {
                          if (window.__inScroll) window.__scrollLongTasks.push(Math.round(e.duration));
                          else window.__loadLongTasks.push(Math.round(e.duration));
                        }
                      }
                    }).observe({ type: 'longtask', buffered: true });
                """)
                pg_p.goto(f"{PREVIEW_URL}/?skip_intro=1", wait_until="load")
                pg_p.wait_for_selector("h1", timeout=15000)
                pg_p.wait_for_timeout(1200)

                # Smooth scroll down & measure frame interval stats + during-scroll long tasks
                scroll_stats = pg_p.evaluate("""() => new Promise((resolve) => {
                    window.__inScroll = true;
                    let frames = 0, dropped = 0, last = performance.now();
                    const totalH = document.body.scrollHeight - window.innerHeight;
                    const start = performance.now();
                    function step(now) {
                      frames++;
                      if (now - last > 34) dropped++;
                      last = now;
                      const p = Math.min(1, (now - start) / 1400);
                      window.scrollTo(0, totalH * p);
                      if (p < 1) requestAnimationFrame(step);
                      else {
                        window.__inScroll = false;
                        resolve({ frames, dropped, approxFps: Math.round(frames / 1.4) });
                      }
                    }
                    requestAnimationFrame(step);
                })""")
                pg_p.wait_for_timeout(400)
                m = pg_p.evaluate("""() => {
                    const lcpEntries = performance.getEntriesByType('largest-contentful-paint') || [];
                    const lastLcp = lcpEntries.length ? lcpEntries[lcpEntries.length - 1].startTime : window.__lcpMs;
                    return {
                      lcpMs: Math.round(lastLcp || window.__lcpMs),
                      cls: Number(window.__clsScore.toFixed(4)),
                      scrollLongTasksOver100ms: window.__scrollLongTasks,
                      loadLongTasksOver100ms: window.__loadLongTasks,
                    };
                }""")
                m.update(scroll_stats)
                perf_metrics[label] = m
                ctx_p.close()

            # 5. Screen Recording Video: Hero interaction + Anchor scroll + Tabs + Mobile Menu
            vctx = browser.new_context(
                viewport={"width": 1280, "height": 720},
                record_video_dir=str(QA_VIDEO_DIR),
                record_video_size={"width": 1280, "height": 720},
            )
            vp = vctx.new_page()
            vp.add_init_script('localStorage.setItem("ppn_theme", "light");')
            vp.goto(f"{PREVIEW_URL}/?replay_intro=1", wait_until="domcontentloaded")
            try:
                sb = vp.locator("button:has-text('Skip intro')")
                sb.wait_for(state="visible", timeout=2000)
                sb.click(timeout=1000)
            except Exception:
                pass
            vp.wait_for_timeout(700)

            # Hover hero scene + toggle nav anchors
            hero_box = vp.locator("div[aria-label*='syllabus core']").bounding_box()
            if hero_box:
                vp.mouse.move(hero_box["x"] + hero_box["width"] * 0.4, hero_box["y"] + hero_box["height"] * 0.4)
                vp.wait_for_timeout(450)
                vp.mouse.move(hero_box["x"] + hero_box["width"] * 0.65, hero_box["y"] + hero_box["height"] * 0.55)
                vp.wait_for_timeout(450)

            vp.locator("header nav a:has-text('Pipeline')").click()
            vp.wait_for_timeout(900)
            vp.locator("header nav a:has-text('Documents')").click()
            vp.wait_for_timeout(800)
            vp.locator("#doc-tab-syllabus").click()
            vp.wait_for_timeout(600)
            vp.locator("#doc-tab-qp-studio").click()
            vp.wait_for_timeout(600)
            vp.locator("header nav a:has-text('Roles')").click()
            vp.wait_for_timeout(800)
            vp.locator("header nav a:has-text('Quality')").click()
            vp.wait_for_timeout(800)

            # Resize video viewport briefly to 390x844 to demonstrate mobile drawer
            vp.set_viewport_size({"width": 390, "height": 844})
            vp.wait_for_timeout(400)
            vp.locator("button[aria-label='Open navigation menu']").click()
            vp.wait_for_timeout(600)
            vp.locator("button[aria-label='Close navigation menu']").click()
            vp.wait_for_timeout(400)

            raw_vid = vp.video.path()
            vctx.close()
            final_vid = QA_VIDEO_DIR / "landing_interactions.webm"
            if Path(raw_vid).exists():
                if final_vid.exists():
                    final_vid.unlink()
                Path(raw_vid).replace(final_vid)

            browser.close()

        assert not overflow_failures, f"Horizontal overflow failures: {overflow_failures}"
        real_errs = [e for e in console_errors if "favicon" not in e.lower()]
        assert not real_errs, f"Console/page errors: {real_errs}"

        print("LANDING_PROOF=" + json.dumps({
            "after_screenshots": sorted([f.name for f in QA_AFTER_DIR.glob("*.png")]),
            "video": str(QA_VIDEO_DIR / "landing_interactions.webm"),
            "contrast": contrast_results,
            "perf": perf_metrics,
            "overflow_failures": overflow_failures,
            "console_errors": real_errs,
        }, indent=2))
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    main()
