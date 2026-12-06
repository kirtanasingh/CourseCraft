from __future__ import annotations

import os
import time
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest

from app.services import reference_material_service as rms


def _find_os_notes_pdf() -> Path | None:
    backend_dir = Path(__file__).resolve().parents[1]
    candidates = list((backend_dir / "storage" / "reference_materials").glob("*OSnotes.pdf")) + [
        Path(r"C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\CourseCraft\Downloads\courseinput\OSnotes.pdf"),
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _make_text_pdf(out_path: Path, num_pages: int = 100) -> Path:
    doc = pymupdf.open()
    for i in range(1, num_pages + 1):
        p = doc.new_page()
        mod_no = ((i - 1) // 20) + 1
        p.insert_text(
            (72, 72),
            (
                f"Module {mod_no}: Operating Systems Concepts Part {mod_no}\n"
                f"Topic {mod_no}.{(i % 5) + 1}: Process Scheduling and Virtual Memory Page {i}\n"
                + ("Round robin scheduling context switch semaphore deadlock paging segmentation. " * 6)
            ),
        )
    doc.save(str(out_path))
    doc.close()
    return out_path


def _make_mixed_pdf(out_path: Path, tmp_dir: Path) -> Path:
    """Page 1: text layer; Page 2: blank; Page 3: rasterized scanned text image; Page 4: pure dark photo."""
    from PIL import Image, ImageDraw
    import numpy as np

    doc = pymupdf.open()
    # Page 1: text layer
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "Module 1: Process Synchronization\nCritical section problem, Peterson solution, semaphores, and monitors.",
    )
    # Page 2: completely blank page
    doc.new_page()

    # Page 3: scanned text image
    img3 = Image.new("L", (1000, 1400), 255)
    draw = ImageDraw.Draw(img3)
    draw.text((80, 120), "Module 2: Deadlocks\nNecessary conditions: Mutual exclusion, Hold and wait.", fill=10)
    draw.text((80, 200), "Banker's algorithm resource allocation graph safety sequence.", fill=10)
    img3_path = tmp_dir / "scan_p3.png"
    img3.save(str(img3_path))
    p3 = doc.new_page()
    p3.insert_image(p3.rect, filename=str(img3_path))

    # Page 4: pure dark photographic noise (continuous tones, no white paper background)
    rng = np.random.default_rng(42)
    photo_arr = rng.integers(30, 110, size=(400, 400), dtype=np.uint8)
    img4_path = tmp_dir / "photo_p4.png"
    Image.fromarray(photo_arr).save(str(img4_path))
    p4 = doc.new_page()
    p4.insert_image(p4.rect, filename=str(img4_path))

    doc.save(str(out_path))
    doc.close()
    return out_path


def test_100_page_text_layer_pdf_under_10_seconds(tmp_path: Path) -> None:
    pdf_path = _make_text_pdf(tmp_path / "text_100p.pdf", num_pages=100)
    t0 = time.perf_counter()
    res = rms.process_material_file(
        pdf_path,
        "textbook",
        course_name="Operating Systems",
        allow_cache=False,
        force_refresh=True,
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 10.0, f"100-page text PDF took {elapsed:.2f}s (target < 10s)"
    assert res["total_items"] == 100
    assert res["analysis_details"]["text_layer_pages"] == 100
    assert res["analysis_details"]["ocr_pages"] == 0
    assert len(res["hierarchy"].get("modules") or []) >= 2


def test_mixed_pdf_and_cache_hit(tmp_path: Path) -> None:
    pdf_path = _make_mixed_pdf(tmp_path / "mixed.pdf", tmp_path)
    # Remove any prior cache for this generated file hash
    fhash = rms._compute_file_sha256(pdf_path)
    for p in (rms.get_ocr_cache_dir() / f"{fhash}.json", rms.get_extraction_cache_dir() / f"{fhash}_textbook.json"):
        if p.exists():
            p.unlink()

    res1 = rms.process_material_file(
        pdf_path,
        "textbook",
        course_name="Operating Systems",
        allow_cache=True,
        force_refresh=False,
    )
    det1 = res1["analysis_details"]
    assert res1["total_items"] == 4
    assert det1["text_layer_pages"] == 1  # Page 1 text layer reused without OCR
    assert det1["pages_read"] >= 3  # Page 1, blank p2, scanned p3 (or p4)
    assert res1["from_cache"] is False

    # Second run hits extraction cache instantaneously
    t0 = time.perf_counter()
    res2 = rms.process_material_file(
        pdf_path,
        "textbook",
        course_name="Operating Systems",
        allow_cache=True,
        force_refresh=False,
    )
    dt_cache = time.perf_counter() - t0
    assert res2["from_cache"] is True
    assert dt_cache < 1.0


def test_worker_failure_isolated_and_recovers(tmp_path: Path) -> None:
    """Simulates a crashing OCR worker future mid-run and verifies remaining pages still extract."""
    pdf_path = _make_mixed_pdf(tmp_path / "mixed_fail.pdf", tmp_path)
    fhash = rms._compute_file_sha256(pdf_path)
    ocr_cache = rms.get_ocr_cache_dir() / f"{fhash}.json"
    if ocr_cache.exists():
        ocr_cache.unlink()

    real_task = rms._ocr_page_worker_task
    calls = {"n": 0}

    def _flaky_task(args):
        # First call simulates worker crash? ProcessPoolExecutor pickles module functions,
        # so simulate via a FakeFuture or patch inside _run -> let's test BrokenProcessPool handling via FakeExecutor
        return real_task(args)

    class _FakeFuture:
        def __init__(self, page_num: int, fail_once: bool):
            self.page_num = page_num
            self.fail_once = fail_once

        def done(self):
            return True

        def result(self):
            if self.fail_once:
                raise BrokenProcessPool("simulated worker segfault")
            return (self.page_num, f"Recovered text on page {self.page_num} " * 4, 0.01, 0.02)

    class _FakeExecutor:
        def __init__(self, *args, **kwargs):
            pass

        def submit(self, fn, task_args):
            _, pnum, _ = task_args
            calls["n"] += 1
            return _FakeFuture(pnum, fail_once=(calls["n"] == 1))

        def shutdown(self, wait=False, cancel_futures=True):
            pass

    def _fake_wait(futs, timeout=0.5, return_when=None):
        futs_list = list(futs)
        return (set(futs_list[:1]), set(futs_list[1:]))

    with patch.object(rms, "ProcessPoolExecutor", _FakeExecutor), patch.object(rms, "wait", _fake_wait):
        res = rms.extract_pdf_detailed(pdf_path, file_hash=fhash)

    # Page 1 text layer preserved even when first OCR future crashed with BrokenProcessPool
    p1 = next(p for p in res["pages"] if p["page_num"] == 1)
    assert "Process Synchronization" in p1["text"]
    assert res["pages_read"] >= 2


def test_osnotes_scanned_pdf_speed_and_early_modules(tmp_path: Path) -> None:
    os_notes = _find_os_notes_pdf()
    if not os_notes:
        pytest.skip("OSnotes.pdf not present on workspace")

    fhash = rms._compute_file_sha256(os_notes)
    ocr_cache = rms.get_ocr_cache_dir() / f"{fhash}.json"
    ext_cache = rms.get_extraction_cache_dir() / f"{fhash}_textbook.json"
    # Ensure a true cold run (clear both caches if present)
    backup_ocr = ocr_cache.read_bytes() if ocr_cache.exists() else None
    backup_ext = ext_cache.read_bytes() if ext_cache.exists() else None
    try:
        if ocr_cache.exists():
            ocr_cache.unlink()
        if ext_cache.exists():
            ext_cache.unlink()

        early_mod_time = {"t": None, "modules": 0}
        t0 = time.perf_counter()

        def _on_evt(evt):
            if evt.get("partial_modules") and early_mod_time["t"] is None:
                early_mod_time["t"] = time.perf_counter() - t0
                early_mod_time["modules"] = len(evt["partial_modules"])

        res = rms.process_material_file(
            os_notes,
            "textbook",
            course_name="Operating Systems",
            on_event=_on_evt,
            allow_cache=True,
            force_refresh=True,
        )
        total_elapsed = time.perf_counter() - t0
        print(
            f"\n[OSnotes AFTER BENCHMARK] total={total_elapsed:.2f}s, "
            f"early_modules_at={early_mod_time['t']:.2f}s ({early_mod_time['modules']} mods), "
            f"ocr_pages={res['analysis_details']['ocr_pages']}, workers={rms.MAX_OCR_WORKERS}"
        )
        assert early_mod_time["t"] is not None and early_mod_time["t"] < 15.0, (
            f"Early module detection took {early_mod_time['t']}s (target < 15s)"
        )
        assert total_elapsed < 60.0, f"Full 43-page OSnotes.pdf took {total_elapsed:.2f}s (target < 60s)"
        assert res["analysis_details"]["ocr_pages"] >= 35
    finally:
        # Leave fresh fast cache intact (or restore)
        if not ocr_cache.exists() and backup_ocr is not None:
            ocr_cache.write_bytes(backup_ocr)
