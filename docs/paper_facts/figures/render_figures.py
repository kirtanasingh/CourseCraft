"""
Renders Mermaid .mmd diagram files to high-resolution publication PNGs using Playwright.
"""

from __future__ import annotations

import html
import os
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

FIGURES_DIR = Path(__file__).resolve().parent

MMD_FILES = [
    "system_architecture.mmd",
    "three_tier_stack.mmd",
    "agent_dependency_graph.mmd",
    "end_to_end_sequence.mmd",
    "question_paper_studio_flow.mmd",
    "approval_gate_flow.mmd",
    "evidence_chain_worked_example.mmd",
    "api_endpoint_tree.mmd",
]

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    body {{
      margin: 0;
      padding: 30px;
      background-color: #ffffff;
      display: inline-block;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    }}
    .mermaid {{
      font-size: 14px;
    }}
  </style>
</head>
<body>
  <div class="mermaid">
{mermaid_code}
  </div>
  <script>
    mermaid.initialize({{
      startOnLoad: true,
      theme: 'neutral',
      themeVariables: {{
        fontSize: '14px',
        fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
      }},
      flowchart: {{
        useMaxWidth: false,
        htmlLabels: true,
        curve: 'basis'
      }}
    }});
  </script>
</body>
</html>
"""


def render_all():
    print("=" * 70)
    print("Mermaid High-Resolution PNG Generator (Playwright)")
    print(f"Target Directory: {FIGURES_DIR}")
    print("=" * 70)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        # Scale factor 2.5 for crisp 300 DPI publication quality
        page = browser.new_page(device_scale_factor=2.5)

        for mmd_name in MMD_FILES:
            mmd_path = FIGURES_DIR / mmd_name
            png_name = mmd_path.stem + ".png"
            png_path = FIGURES_DIR / png_name

            if not mmd_path.exists():
                print(f"[SKIP] File not found: {mmd_name}")
                continue

            mmd_content = mmd_path.read_text(encoding="utf-8")
            rendered_html = HTML_TEMPLATE.format(mermaid_code=mmd_content)

            print(f"Rendering {mmd_name} -> {png_name} ...", end=" ", flush=True)
            t0 = time.time()

            try:
                page.set_content(rendered_html, wait_until="networkidle")
                # Wait for mermaid to replace .mermaid text with svg
                page.wait_for_selector(".mermaid svg", timeout=15000)
                svg_locator = page.locator(".mermaid svg")
                svg_locator.screenshot(path=str(png_path))
                elapsed = time.time() - t0
                file_size = png_path.stat().st_size
                print(f"[OK] ({file_size:,} bytes, {elapsed:.2f}s)")
            except Exception as e:
                print(f"[ERROR] Failed: {e}")

        browser.close()

    print("\nAll diagram figures rendered successfully.")


if __name__ == "__main__":
    render_all()

