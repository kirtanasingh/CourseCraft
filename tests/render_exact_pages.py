import fitz
from pathlib import Path

ARTIFACT_DIR = Path(r"C:\Users\Kirtana Singh\.gemini\antigravity-ide\brain\c27551d9-eeb2-424b-9e63-7434b10165b9")
IMAGES_DIR = ARTIFACT_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

OUT_DIR = Path("tests/output_grounding")

def render():
    # 1. AAP pages
    aap = fitz.open(str(OUT_DIR / "ML005_AAP.pdf"))
    mat = fitz.Matrix(2.0, 2.0)
    
    # P3: Shared matrices
    aap[2].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_matrices_p3.png"))
    # P7: Table 24 Modules
    aap[6].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_sec_2a_modules_p7.png"))
    # P9: Table 24 Total row (45 hrs & 100%)
    aap[8].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_sec_2a_total_p9.png"))
    # P11: Textbooks
    aap[10].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_sec_4a_textbooks_p11.png"))
    # P12: Research Papers
    aap[11].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_sec_4d_papers_p12.png"))
    # P17: Lesson Plan
    aap[16].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_sec_5_lesson_plan_p17.png"))
    # P21: Assignments
    aap[20].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_aap_sec_7_assignments_p21.png"))

    # 2. Detailed Syllabus pages
    ds = fitz.open(str(OUT_DIR / "ML005_Detailed_Syllabus.pdf"))
    # P2: Modules table
    ds[1].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_ds_table3_modules_p2.png"))
    # P3: Modules table end & 45 total hours
    ds[2].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_ds_table3_total_p3.png"))
    # P4: Matrices
    ds[3].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_ds_matrices_p4.png"))
    # P5: References
    ds[4].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_ds_references_p5.png"))

    # 3. Handbook pages
    hb = fitz.open(str(OUT_DIR / "ML005_Handbook.pdf"))
    # P1: Cover
    hb[0].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_hb_cover_p1.png"))
    # P2: TOC
    hb[1].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_hb_toc_p2.png"))
    # P6: Syllabus table
    hb[5].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_hb_syllabus_p6.png"))
    # P7: Suggested hours
    hb[6].get_pixmap(matrix=mat).save(str(IMAGES_DIR / "ml005_hb_hours_p7.png"))

    print("Rendered all changed section page images successfully!")

if __name__ == "__main__":
    render()
