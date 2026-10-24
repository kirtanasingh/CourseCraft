# Reference Style Summary: SOP_KAVACH.docx

This document summarizes the structural, typographical, and layout conventions extracted directly from the reference copyright document `SOP_KAVACH.docx` (unzipped OpenXML inspection). These conventions serve as the strict presentation and formatting standard for the **CourseCraft** software copyright documentation.

---

## 1. Document Geometry & Margins

- **Page Size**: Standard A4 (`11906 dxa` wide × `16838 dxa` high = **8.27 in × 11.69 in** / 210 mm × 297 mm).
- **Page Margins**: Uniform **1.0 inch** (`1440 dxa`) on all four sides:
  - Top Margin: `1440 dxa` (1.0 in)
  - Bottom Margin: `1440 dxa` (1.0 in)
  - Left Margin: `1440 dxa` (1.0 in)
  - Right Margin: `1440 dxa` (1.0 in)
  - Header / Footer Margin: `708 dxa` (~0.49 in)
  - Gutter: `0 dxa`
- **Printable Body Width**: `9026 dxa` (~6.27 inches).

---

## 2. Typography & Fonts

- **Primary Body Font**: **Times New Roman** (specified in `word/styles.xml` under `<w:rFonts w:ascii="Times New Roman" .../>`).
- **Primary Body Size**: **12.0 pt** (`24 half-points`).
- **Code Font**: **Calibri** or Monospace (**Consolas** / **Courier**), formatted at **8.0 pt** (`16 half-points`) for dense, readable multi-line code presentation.
- **Line Spacing**: Single line spacing (`w:line="240" w:lineRule="auto"`).
- **Paragraph Spacing**: `space_before = 0 pt`, `space_after = 0 pt` (no inter-paragraph gap; clean density).

---

## 3. Title Block & Document Opening

The reference document does not use a standalone cover page or decorative banners. It opens directly with a clean, formal title block:

1. **Title Paragraph**:
   - Prefix `Title of Work: ` in **Bold**, 12 pt, Times New Roman.
   - Followed by the official project name and technical descriptive title in regular 12 pt text.
2. **Blank Paragraph separator**.
3. **Project Description Paragraph**:
   - Prefix `Description: ` in **Bold**, 12 pt, Times New Roman.
   - Followed by a comprehensive, formal academic description detailing the purpose, target user personas, technical methodology, and institutional role of the software.
4. **Blank Paragraph separator**.
5. **Table Introductory Sentence**:
   - Standard introductory line: `The description of the modules is given below:` (12 pt, Normal).
6. **Module Table**: Follows immediately.

---

## 4. Software Module Table Style

- **Table Style**: Standard `TableGrid` with subtle 0.5 pt solid borders (`#000000` or `#D3D3D3`).
- **Column Structure** (4 Columns):
  1. `Sr. No`: ~0.43 inches (`619 dxa`) - Centered numerical index.
  2. `Module Name`: ~1.35 inches (`1949 dxa`) - Descriptive module title (Bold or Semi-Bold).
  3. `Project Files`: ~2.05 inches (`2956 dxa`) - Comma-separated list of relevant source filenames.
  4. `Description`: ~2.43 inches (`3492 dxa`) - Exhaustive functional and technical description.
- **Total Table Width**: Matches the 6.27-inch printable margin.
- **Header Row (`Row 0`)**:
  - Cell text: `Sr. No`, `Module Name`, `Project Files`, `Description`.
  - Font: 12 pt, Bold, Times New Roman.
  - Repeated across pages via `<w:tblHeader/>` (`cantSplit` on rows to prevent orphaned rows).
- **Cell Padding / Margins**: Minimal standard margins (`top=100 dxa`, `bottom=100 dxa`, `left=120 dxa`, `right=120 dxa`).

---

## 5. Source Code Presentation Style

Following the module table, the document transitions to source code:

1. **Transition Paragraph**:
   - `The remaining document contains the source code for these modules.` (12 pt, Normal).
2. **Main Section Heading**:
   - `Source Codes:` formatted with style `Heading 1` (Bold, 12 pt / 20 pt, Times New Roman).
3. **Module Grouping**:
   - Each module begins with a clear bold header: `Module X : <Module Name>` (12 pt, Bold, Times New Roman).
4. **File Identification**:
   - Each individual file is introduced with its relative path followed by a hyphen:
     `<File_Path>-` (e.g., `backend/app/main.py-` or `main.py-`).
5. **Code Box (Single-Cell Table)**:
   - Every source file is encapsulated inside a single-cell, 1-row × 1-column table (`TableGrid`).
   - Table Width: `100%` of printable body width (`w:w="9016" w:type="dxa"` = ~6.26 in).
   - Cell Content: Exactly one paragraph per source line.
   - Formatting: Font size **8.0 pt**, single line spacing (`line=240`), zero space before/after (`space_before=0`, `space_after=0`), no line numbers.
   - Exact Fidelity: Tabs and leading spaces preserved; no reformatting or truncation.

---

## 6. Headers, Footers & Page Numbering

- In `SOP_KAVACH.docx`, no custom decorative header images or watermarks are present.
- Page numbering is simple, clean, and centered in the footer (`w:fldSimple w:instr="PAGE"`).

---

## 7. Document Properties & Metadata

- `docProps/core.xml`:
  - `dc:title`: Software Copyright Documentation for CourseCraft
  - `dc:creator`: Kirtana Singh, Pooja Divekar, [Name 3]
  - `cp:lastModifiedBy`: CourseCraft Project Team
  - `dc:description`: Comprehensive technical copyright documentation and source code inventory.
- `docProps/app.xml`:
  - `Application`: Microsoft Office Word
  - `Company`: Vidyalankar Institute of Technology (VIT), Mumbai
