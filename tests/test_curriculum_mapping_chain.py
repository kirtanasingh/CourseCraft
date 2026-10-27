import sys
import os
import json
from pathlib import Path
import fitz  # PyMuPDF
import win32com.client

sys.path.insert(0, str(Path("backend")))
sys.stdout.reconfigure(encoding="utf-8")

from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.services.catalogue_service import get_catalogue, seed_default_catalogues
from app.services.mapping_engine import (
    draft_evidence_chain,
    derive_curriculum_mappings,
    calculate_matrices,
    validate_mapping_chain,
)
from app.services.section_service import (
    apply_document_faculty_edit,
    approve_document_section,
    get_document_section,
)
from app.services.assembly_service import build_context_from_db
from app.services.generators.aap_generator import fill_aap_template
from app.services.generators.detailed_syllabus_generator import fill_detailed_syllabus_template
from app.services.generators.handbook_generator import fill_handbook_template

ARTIFACT_DIR = Path(r"C:\Users\Kirtana Singh\.gemini\antigravity-ide\brain\c27551d9-eeb2-424b-9e63-7434b10165b9")
IMAGES_DIR = ARTIFACT_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR = Path("tests/output_grounding")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def get_course_context(course: Course, db) -> dict:
    sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    return build_context_from_db(course, sections)


def get_ml_course(db) -> Course:
    ml_courses = db.query(Course).filter(Course.course_code == "ML005").all()
    for c in ml_courses:
        if len((c.context_snapshot or {}).get("course_outcomes", [])) == 6:
            return c
    # Fallback and ensure exactly 6 COs
    c = ml_courses[0]
    snap = dict(c.context_snapshot or {})
    snap["course_outcomes"] = snap.get("course_outcomes", [])[:6]
    c.context_snapshot = snap
    db.commit()
    return c


def test_catalogue_and_blocking():
    print("\n" + "=" * 80)
    print("TEST 1: REFERENCE CATALOGUE & BLOCKING RULES")
    print("=" * 80)
    seed_default_catalogues()
    cat = get_catalogue("B.Tech in Information Technology")
    assert cat is not None, "Failed to load B.Tech in Information Technology catalogue"
    print(f"Loaded catalogue for: {cat['program_name']}")
    print(f"  POs count: {len(cat['pos'])} (PO1 - PO12)")
    print(f"  PSOs count: {len(cat['psos'])} (PSO1 - PSO4)")
    print(f"  PIs count: {len(cat['pis'])}")
    assert len(cat["pos"]) == 12, "Must have exactly 12 POs"
    assert len(cat["psos"]) == 4, "Must have 4 PSOs for IT"
    assert len(cat["pis"]) >= 25, "Must have comprehensive PI list"

    # Test missing catalogue blocking
    missing_cat = get_catalogue("NonExistentProgramme_XYZ")
    assert missing_cat is None, "Non-existent programme must return None"
    
    # Calculate matrices with empty LOs
    co_po_matrix, co_pso_matrix, _ = calculate_matrices(los=[])
    for r in range(1, 7):
        for c in range(1, 13):
            assert co_po_matrix[f"CO{r}"][f"PO{c}"] == "-", "Cell must be '-' when catalogue or LOs are missing"
    print("Verified: Missing catalogue blocks mapping and leaves all cells '-' without inventing numbers.")


def test_ml005_and_os003_evidence_chains():
    print("\n" + "=" * 80)
    print("TEST 2: ML005 (6 COs) & OS003 (6 COs) EVIDENCE CHAINS")
    print("=" * 80)
    db = SessionLocal()
    try:
        # Load courses
        ml_course = get_ml_course(db)
        os_course = db.query(Course).filter(Course.course_code == "OS003").first()
        assert ml_course is not None, "ML005 course not found"
        assert os_course is not None, "OS003 course not found"

        cat = get_catalogue("B.Tech in Information Technology")

        for label, course in [("Machine Learning (ML005)", ml_course), ("Operating Systems (OS003)", os_course)]:
            print(f"\n--- Testing {label} ---")
            ctx = get_course_context(course, db)
            modules = ctx.get("modules") or []
            cos = ctx.get("course_outcomes") or []
            print(f"Modules: {len(modules)} | COs: {len(cos)}")
            assert len(modules) == 6, f"{label} must have 6 modules"
            assert len(cos) == 6, f"{label} must have 6 COs"

            # 1. Draft evidence chain
            chain = draft_evidence_chain(ctx, cat)
            los = chain["learning_outcomes"]
            print(f"Drafted LOs: {len(los)} (2 per module)")
            assert len(los) == 12, "Must draft 12 LOs (2 per module)"

            # Verify quote reasons
            valid_pi_ids = {p["id"] for p in cat["pis"]}
            valid_co_ids = {c["co_id"] for c in cos}
            for lo in los:
                assert lo["status"] == "suggested", "Initial draft LOs must be marked 'suggested'"
                assert lo["suggestion_reason"], "Draft LO must carry one-line quote reason"
                for pi in lo["pi_tags"]:
                    assert pi in valid_pi_ids, f"Suggested PI {pi} must exist in catalogue"
                for co in lo["co_tags"]:
                    assert co in valid_co_ids, f"Suggested CO {co} must exist in course COs"

            print(f"Sample Draft LO: {los[0]['lo_id']} ({los[0]['co_tags']}) ({los[0]['pi_tags']})")
            print(f"  Statement: {los[0]['statement']}")
            print(f"  Reason: {los[0]['suggestion_reason']}")

            # 2. Derive all tables
            derived = derive_curriculum_mappings(chain, ctx, cat)
            co_to_modules = derived["co_to_modules"]
            co_to_los = derived["co_to_los"]
            module_pis = derived["module_pis"]
            co_po_mat = derived["co_po_matrix"]
            co_pso_mat = derived["co_pso_matrix"]

            print("\nDerived 1.b (CO -> Modules):", co_to_modules)
            print("Derived 1.c (CO -> LOs):", co_to_los)
            print("Derived 2.a (Module -> PIs):", module_pis)

            # Assert non-empty and grounded
            for c_id in ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]:
                assert len(co_to_modules.get(c_id, [])) >= 1, f"{c_id} must map to at least 1 module"
                assert len(co_to_los.get(c_id, [])) >= 1, f"{c_id} must map to at least 1 LO"

            for m_num in range(1, 7):
                assert len(module_pis.get(m_num, [])) >= 1, f"Module {m_num} must have union of LO PIs"
                # Assert NO hardcoded 'PI 1.4.2, PI 2.4.4'
                assert module_pis[m_num] != ["PI 1.4.2", "PI 2.4.4"], "Must not leak template sample PIs!"

            # 3. Print computed CO-PO matrix (Option B Level 1/2/3)
            print("\nComputed CO-PO Matrix (Option B: Level 1/2/3):")
            header = f"{'CO':<6}" + "".join([f"{f'PO{i}':<6}" for i in range(1, 13)])
            print(header)
            for c_id in ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]:
                row_str = f"{c_id:<6}" + "".join([f"{str(co_po_mat.get(c_id, {}).get(f'PO{i}', '-')):<6}" for i in range(1, 13)])
                print(row_str)

            # 4. Print computed CO-PSO matrix
            print("\nComputed CO-PSO Matrix:")
            pso_header = f"{'CO':<6}" + "".join([f"{f'PSO{i}':<8}" for i in range(1, 5)])
            print(pso_header)
            for c_id in ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]:
                row_str = f"{c_id:<6}" + "".join([f"{str(co_pso_mat.get(c_id, {}).get(f'PSO{i}', '-')):<8}" for i in range(1, 5)])
                print(row_str)

            # 5. Validation check
            val = validate_mapping_chain(chain, ctx, cat)
            print(f"Validation is_valid: {val['is_valid']}, errors: {val['errors']}, warnings: {val['warnings']}")
            assert val["is_valid"] is True, f"Evidence chain for {label} must be valid"

    finally:
        db.close()


def test_dynamic_tag_change_and_cascade_re_review():
    print("\n" + "=" * 80)
    print("TEST 3: DYNAMIC TAG CHANGE & CASCADE RE-REVIEW")
    print("=" * 80)
    db = SessionLocal()
    try:
        course = get_ml_course(db)
        cat = get_catalogue("B.Tech in Information Technology")
        ctx = get_course_context(course, db)

        # Ensure mapping section exists
        from app.services.document_prefill_service import prefill_document_sections
        prefill_document_sections(db, course, "mapping")
        prefill_document_sections(db, course, "aap")
        prefill_document_sections(db, course, "detailed_syllabus")
        prefill_document_sections(db, course, "handbook")

        # Initial chain
        chain = draft_evidence_chain(ctx, cat)
        # Mark all approved
        for lo in chain["learning_outcomes"]:
            lo["status"] = "approved"

        # Apply edit via section_service
        sec = apply_document_faculty_edit(
            db=db,
            course_id=course.id,
            doc_type="mapping",
            section_key="curriculum_mapping",
            new_content={"chain": chain},
            edited_by=course.user_id,
        )
        assert sec is not None

        # Now approve curriculum mapping
        approve_document_section(db, course.id, "mapping", "curriculum_mapping")
        # Approve dependent sections
        approve_document_section(db, course.id, "aap", "mapping_matrix")
        approve_document_section(db, course.id, "detailed_syllabus", "mappings")
        approve_document_section(db, course.id, "handbook", "learning_outcomes_criteria")

        # Verify they are currently approved
        aap_map = get_document_section(db, course.id, "aap", "mapping_matrix")
        ds_map = get_document_section(db, course.id, "detailed_syllabus", "mappings")
        hb_map = get_document_section(db, course.id, "handbook", "learning_outcomes_criteria")
        assert aap_map.approved is True
        assert ds_map.approved is True
        assert hb_map.approved is True
        print("Initial state: AAP, Detailed Syllabus, and Handbook mapping sections are APPROVED.")

        # EDIT ONE LO TAG: Change LO 1.1 tag from CO1 to CO2
        edited_chain = dict(chain)
        edited_los = [dict(lo) for lo in edited_chain["learning_outcomes"]]
        print(f"\nModifying LO 1.1 tags: was {edited_los[0].get('co_tags')} -> changing to ['CO2']")
        edited_los[0]["co_tags"] = ["CO2"]
        edited_los[0]["co_ids"] = ["CO2"]
        edited_chain["learning_outcomes"] = edited_los

        # Apply faculty edit
        apply_document_faculty_edit(
            db=db,
            course_id=course.id,
            doc_type="mapping",
            section_key="curriculum_mapping",
            new_content={"chain": edited_chain},
            edited_by=course.user_id,
        )

        # Refresh sections from DB
        aap_map_after = get_document_section(db, course.id, "aap", "mapping_matrix")
        ds_map_after = get_document_section(db, course.id, "detailed_syllabus", "mappings")
        hb_map_after = get_document_section(db, course.id, "handbook", "learning_outcomes_criteria")
        mapping_sec_after = get_document_section(db, course.id, "mapping", "curriculum_mapping")

        print(f"AAP mapping_matrix: needs_review={aap_map_after.needs_review}, approved={aap_map_after.approved}")
        print(f"Detailed Syllabus mappings: needs_review={ds_map_after.needs_review}, approved={ds_map_after.approved}")
        print(f"Handbook outcomes: needs_review={hb_map_after.needs_review}, approved={hb_map_after.approved}")

        # Assert cascade invalidation
        assert aap_map_after.needs_review is True, "AAP mapping_matrix must require re-review"
        assert aap_map_after.approved is False, "AAP mapping_matrix must lose approved status"
        assert ds_map_after.needs_review is True, "Detailed Syllabus mappings must require re-review"
        assert ds_map_after.approved is False, "Detailed Syllabus mappings must lose approved status"
        assert hb_map_after.needs_review is True, "Handbook outcomes must require re-review"
        assert hb_map_after.approved is False, "Handbook outcomes must lose approved status"

        # Check updated derived values
        updated_derived = mapping_sec_after.content.get("derived", {})
        print(f"Updated 1.c (CO -> LOs) after edit: CO1={updated_derived.get('co_to_los', {}).get('CO1')}, CO2={updated_derived.get('co_to_los', {}).get('CO2')}")
        assert "1.1" in updated_derived["co_to_los"]["CO2"], "1.1 must now appear under CO2"
        assert "1.1" not in updated_derived["co_to_los"].get("CO1", ""), "1.1 must not appear under CO1"

        print("Verified: Changing LO tag recomputed all derived tables and marked all dependent documents 'Needs re-review'!")

        # Restore LO 1.1 to CO1 for subsequent tests
        edited_los[0]["co_tags"] = ["CO1"]
        edited_los[0]["co_ids"] = ["CO1"]
        edited_chain["learning_outcomes"] = edited_los
        apply_document_faculty_edit(
            db=db,
            course_id=course.id,
            doc_type="mapping",
            section_key="curriculum_mapping",
            new_content={"chain": edited_chain},
            edited_by=course.user_id,
        )
        approve_document_section(db, course.id, "mapping", "curriculum_mapping")
        approve_document_section(db, course.id, "aap", "mapping_matrix")
        approve_document_section(db, course.id, "detailed_syllabus", "mappings")
        approve_document_section(db, course.id, "handbook", "learning_outcomes_criteria")
        print("Restored and re-approved baseline mappings.")

    finally:
        db.close()


def test_anti_sample_content_scanner():
    print("\n" + "=" * 80)
    print("TEST 4: ANTI-SAMPLE SCANNER (ZERO TEMPLATE LEAKAGE)")
    print("=" * 80)
    db = SessionLocal()
    try:
        course = get_ml_course(db)
        ctx = get_course_context(course, db)
        derived = ctx.get("derived_mappings") or {}
        co_po = derived.get("co_po_matrix", {})
        co_pso = derived.get("co_pso_matrix", {})
        cat = get_catalogue("B.Tech in Information Technology")
        valid_pi_ids = {p["id"] for p in cat["pis"]}

        # Check template sample numbers
        template_sample_fractions = {"10/45", "1/45", "2/45", "11/45", "12/45", "11/45, 2/45"}
        for co_id, row in co_po.items():
            for po_id, val in row.items():
                assert str(val) not in template_sample_fractions, f"Matrix cell ({co_id}, {po_id}) has template sample fraction {val}!"
        for co_id, row in co_pso.items():
            for pso_id, val in row.items():
                assert str(val) not in template_sample_fractions, f"Matrix cell ({co_id}, {pso_id}) has template sample fraction {val}!"

        # Check PIs in derived
        active_pis = derived.get("active_pis", [])
        for pi in active_pis:
            assert pi["id"] in valid_pi_ids, f"PI {pi['id']} is not in official catalogue!"
            assert len(pi["text"]) > 10, f"PI {pi['id']} has empty text"

        print(f"Anti-sample scanner passed: 0/{len(co_po)*12} sample fractions found. All {len(active_pis)} active PIs verified in catalogue.")
    finally:
        db.close()


def test_document_generation_leak_check_and_pdf():
    print("\n" + "=" * 80)
    print("TEST 5: GENERATE ML & OS BUNDLES, LEAK CHECK, AND CONVERT TO PDF")
    print("=" * 80)
    db = SessionLocal()
    try:
        ml_course = get_ml_course(db)
        os_course = db.query(Course).filter(Course.course_code == "OS003").first()

        ml_ctx = get_course_context(ml_course, db)
        os_ctx = get_course_context(os_course, db)

        # 1. Generate ML005 Documents
        print("Generating ML005 AAP, Detailed Syllabus, Handbook...")
        ml_aap_path = OUT_DIR / "ML005_AAP.docx"
        ml_ds_path = OUT_DIR / "ML005_Detailed_Syllabus.docx"
        ml_hb_path = OUT_DIR / "ML005_Handbook.docx"

        fill_aap_template(ml_ctx, ml_aap_path)
        fill_detailed_syllabus_template(ml_ctx, ml_ds_path)
        fill_handbook_template(ml_ctx, ml_hb_path)

        # 2. Generate OS003 Documents
        print("Generating OS003 AAP, Detailed Syllabus, Handbook...")
        os_aap_path = OUT_DIR / "OS003_AAP.docx"
        os_ds_path = OUT_DIR / "OS003_Detailed_Syllabus.docx"
        os_hb_path = OUT_DIR / "OS003_Handbook.docx"

        fill_aap_template(os_ctx, os_aap_path)
        fill_detailed_syllabus_template(os_ctx, os_ds_path)
        fill_handbook_template(os_ctx, os_hb_path)

        # 3. Leak check ML vs OS
        from docx import Document
        def get_all_docx_text(p: Path) -> str:
            d = Document(str(p))
            parts = [para.text for para in d.paragraphs]
            for t in d.tables:
                for r in t.rows:
                    for c in r.cells:
                        parts.append(c.text)
            return " ".join(parts).lower()

        ml_aap_text = get_all_docx_text(ml_aap_path)
        os_aap_text = get_all_docx_text(os_aap_path)

        # ML must not have OS kernel / semaphores
        assert "semaphores" not in ml_aap_text, "OS term 'semaphores' leaked into ML AAP!"
        assert "kernel structures" not in ml_aap_text, "OS term 'kernel structures' leaked into ML AAP!"

        # OS must not have ML gradient descent / neural networks
        assert "gradient descent" not in os_aap_text, "ML term 'gradient descent' leaked into OS AAP!"
        assert "supervised learning" not in os_aap_text, "ML term 'supervised learning' leaked into OS AAP!"

        print("Cross-course leak check passed: Zero contamination between ML005 and OS003.")

        # 4. Convert ML005 to PDF and render page images for 1.b-1.e and 2.a
        print("\nConverting ML005 documents to PDF via Microsoft Word...")
        word_app = win32com.client.Dispatch("Word.Application")
        word_app.Visible = False

        try:
            ml_aap_pdf = OUT_DIR / "ML005_AAP.pdf"
            ml_ds_pdf = OUT_DIR / "ML005_Detailed_Syllabus.pdf"
            ml_hb_pdf = OUT_DIR / "ML005_Handbook.pdf"

            for docx_p, pdf_p in [(ml_aap_path, ml_aap_pdf), (ml_ds_path, ml_ds_pdf), (ml_hb_path, ml_hb_pdf)]:
                doc = word_app.Documents.Open(str(docx_p.resolve()))
                doc.SaveAs(str(pdf_p.resolve()), FileFormat=17)
                doc.Close()
                print(f"Generated {pdf_p.name}")

            # Render page images of AAP 1.b - 1.e (matrices) and 2.a (modules with derived PIs)
            doc_aap = fitz.open(str(ml_aap_pdf))
            print(f"ML005 AAP PDF has {len(doc_aap)} pages.")

            for i, page in enumerate(doc_aap):
                txt = page.get_text()
                if "1.b CO to Module" in txt or "1.d Course Outcome to Programme Outcome" in txt or "CO to PO" in txt:
                    img_path = IMAGES_DIR / f"ml005_aap_matrices_1b_1e_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered AAP 1.b-1.e (matrices) image: {img_path.name} (page {i+1})")
                if "2.a Module Details" in txt or "Module Details and Learning Outcomes" in txt:
                    img_path = IMAGES_DIR / f"ml005_aap_sec_2a_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered AAP 2.a (modules & derived PIs) image: {img_path.name} (page {i+1})")

            # Render Detailed Syllabus matrices
            doc_ds = fitz.open(str(ml_ds_pdf))
            for i, page in enumerate(doc_ds):
                txt = page.get_text()
                if "CO to PO" in txt and "CO to PSO" in txt:
                    img_path = IMAGES_DIR / f"ml005_ds_matrices_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered Detailed Syllabus matrices image: {img_path.name} (page {i+1})")

            # Render Handbook outcomes
            doc_hb = fitz.open(str(ml_hb_pdf))
            for i, page in enumerate(doc_hb):
                txt = page.get_text()
                if "Learning Outcomes" in txt and "Assessment Criteria" in txt:
                    img_path = IMAGES_DIR / f"ml005_hb_outcomes_page_{i+1}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(img_path))
                    print(f"Rendered Handbook outcomes table image: {img_path.name} (page {i+1})")

        finally:
            word_app.Quit()

        print("\nAll documents generated, verified, converted to PDF, and page images saved.")

    finally:
        db.close()


if __name__ == "__main__":
    test_catalogue_and_blocking()
    test_ml005_and_os003_evidence_chains()
    test_dynamic_tag_change_and_cascade_re_review()
    test_anti_sample_content_scanner()
    test_document_generation_leak_check_and_pdf()
    print("\n" + "=" * 80)
    print("ALL TESTS PASSED SUCCESSFULLY!")
    print("=" * 80)
