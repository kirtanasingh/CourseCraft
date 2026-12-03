# Phase 1 — Mapping Engine Fix & Integration Report (Updated: Fixed CO-PO Denominator `/36`)

**Date:** 2026-12-01  
**Course Demonstrated:** Machine Learning (`ML005`, Course ID `d3e8ae3a-7f50-42fa-bb29-e7206a8f0ab7`, B.Tech in Information Technology)  
**Baseline Inspected:** `ML005_VIT_Course_Documents (2).zip` (`ML005_1_AAP.docx`, `ML005_3_Detailed_Syllabus.docx`)  
**Reference Material Inspected:** `AAP_and_Detailed_Syllabus.zip` (`Latest_AAP _Odd Sem 2026-2027.docx`, `CG AAP odd 26-27_Final.docx`, `R23_IT34T_ BDA_Data Analytics_ST.docx`, `R24NEP_PCIT03T_Computer Graphics_ST.docx`)

---

## 1. Files Modified & Added

### Modified Backend & Test Files
1. `backend/app/services/mapping_engine.py`
   - Defined institutional constant `CO_PO_FIXED_DENOMINATOR = 36` as confirmed by faculty so **CO-PO mapping ALWAYS uses denominator `/36`** for every course regardless of the number of extracted LOs.
   - Decoupled CO-PSO denominator calculation from CO-PO in `calculate_matrices()` so CO-PSO uses its own LO/PSO evidence denominator (`co_pso_denominator`) and is NOT assumed to use `/36`.
   - Added `NON_CORE_PI_KEYWORDS`, `is_non_core_pi_text()`, `build_catalogue_pi_index()`, `chain_has_legacy_pollution()`, `get_catalogue_pso_nums()`, and `select_pso_for_lo()`.
   - Fixed `resolve_primary_po_for_lo()`, `suggest_two_pass_mapping_for_lo()`, and `draft_evidence_chain()` to deduplicate PIs, exclude soft-skills/campus-placement/CAD duplicate PIs, support arbitrary CO vs. module counts with verified CO-coverage rebalancing, and never fabricate COs/LOs/PIs/PSOs when source data is missing.
   - Fixed `derive_curriculum_mappings()` to honor `aggregation_mode` (defaulting to `"n_over_N"` instead of bypassing `calculate_matrices()` with hardcoded `compute_hours_based_matrices()`), emit separate `co_po_denominator` (`36` when mapped, `0` when empty) and `co_pso_denominator`, dynamic `co_keys`, `pso_nums`, explicit `lo_po_mapping`, `lo_pso_mapping`, `active_pis`, `invalid_pis`, `missing_pos`/`missing_pis_note`, and `missing_data_warnings`.
   - Fixed `validate_mapping_chain()` and `validate_matrix_consistency()` to validate per-CO numerator conservation (Rule B1: `PO row sum == mapped LOs count`), PSO row parity (Rule B2: `PSO row sum == PO row sum` when PSOs exist), and fixed CO-PO denominator enforcement (Rule B3: every non-zero CO-PO cell denominator equals `CO_PO_FIXED_DENOMINATOR == 36`).
2. `backend/app/services/generators/base_generator.py`
   - Added `insert_paragraph_after()` and `get_shared_mapping_data(context)` as the single canonical mapping resolver shared across AAP and Detailed Syllabus; updated `get_shared_co_matrices(context)` to delegate without fallback fabrication.
3. `backend/app/services/generators/aap_generator.py`
   - Switched all CO/LO/PI/PO/PSO tables to `get_shared_mapping_data(context)`, removed `[:6]` CO truncation, dynamically resized Tables 5, 7, 9, and 11, fixed the off-by-one row indexing bug in Table 11 (`1.e CO-PSO`), and dynamically inserted/removed LO rows in Table 24 so all extracted LOs appear cleanly.
4. `backend/app/services/generators/detailed_syllabus_generator.py`
   - Switched all mapping tables and PI rendering to `get_shared_mapping_data(context)` for exact 100% parity with AAP, enriched Table 3 module Content cells with inline `Learning Outcomes:`, removed hardcoded `default_ml_pis`, dynamically rendered all valid catalogue `active_pis`, and dynamically resized Tables 2, 5, 6, and 7.
5. `backend/app/services/assembly_service.py`
   - Updated `build_context_from_db()` to derive mappings cleanly through `derive_curriculum_mappings(chain, ctx, cat)`, heal unedited legacy polluted auto-drafts (`chain_has_legacy_pollution()`), and attach `ctx["catalogue"]`.
6. `backend/app/services/document_prefill_service.py`
   - Added `_mapping_section_needs_refresh()` to automatically refresh persisted mapping sections whose `aggregation_mode` is stale (`hours_based`), whose CO-PO denominator is not `36`, or whose unedited auto-draft has legacy duplicate/CAD PIs; exposed `co_po_denominator` and `co_pso_denominator` in `detailed_syllabus.mappings`.
7. `backend/app/services/section_service.py`
   - Marked faculty edits cleanly (`faculty_edited = True`) and synced `co_po_denominator`, `co_pso_denominator`, `lo_po_mapping`, and `lo_pso_mapping` into dependent document sections.
8. `backend/app/services/document_schemas.py`
   - Updated `MAPPING_SECTIONS` description from assumed hours-based rule to single-source CO-LO-PI-PO/PSO fractional mapping.
9. `backend/tests/test_auto_mapping_and_qp.py`
   - Updated assertions to verify `n_over_N` with fixed CO-PO denominator `36` (`total_po_points == 27`) and separate CO-PSO denominator `27` for ML005.

### Added Test & Report Files
10. `backend/tests/test_mapping_engine_comprehensive.py` — 7 comprehensive real-course tests verifying ML005 (27 LOs), Computer Graphics (36 LOs), Big Data Analytics (24 LOs), 4-CO/5-module DB course (20 LOs), incomplete PIs, missing evidence, and aggregation mode dispatch.
11. `qa/MAPPING_ENGINE_IMPLEMENTATION_REPORT.md` — this implementation report.

---

## 2. Root Causes of Previous Mapping Errors

1. **`derive_curriculum_mappings()` bypassed `calculate_matrices()`:** Even though ML005 specified `aggregation_mode: "n_over_N"`, `derive_curriculum_mappings()` unconditionally ran `compute_hours_based_matrices()`, producing column-uniform `3 / 2 / 1` integers instead of fractional CO-PO mappings.
2. **Incorrect dynamic CO-PO denominator (`/27` instead of fixed `/36`):** The initial fractional fix derived the CO-PO denominator from the course's extracted LO count (`len(los) == 27` for ML005), outputting `/27` instead of the faculty-confirmed institutional fixed denominator **`/36`**.
3. **Off-by-one bug in AAP Table 11 (`1.e CO-PSO`):** `aap_generator.py` looped `range(2, 8)` on 7-row Table 11, wiping `CO1` to `"-"` and shifting `CO1->CO2..CO5->CO6` (dropping `CO6`), contradicting Detailed Syllabus Table 7 on every row.
4. **Duplicate PI overwrite and non-core PI pollution:** Trailing First-Year Soft Skills / Campus Placement and Engineering Graphics / CAD entries in `b_tech_in_information_technology.json` overwrote core engineering PIs, leaking `"communicating effectively during campus placements"` (PI 2.1.4) and CAD PIs (`1.7.1`, `3.1.6`, `4.1.1`, `4.1.2`) into ML005.
5. **Dropped LOs in AAP Table 24 & hardcoded `default_ml_pis`:** 5 ML005 LOs (`1.4, 1.5, 3.5, 4.5, 6.4`) were silently dropped from static template rows in AAP Table 24, and `detailed_syllabus_generator.py` had a hardcoded `default_ml_pis` fallback.

---

## 3. Mapping Methodology Implemented

All mapping tables are computed once at the engine level (`mapping_engine.py` -> `calculate_matrices()` -> `derive_curriculum_mappings()`) and consumed identically by both AAP and Detailed Syllabus through `get_shared_mapping_data(context)`:

```
Uploaded Syllabus & Marking Scheme
  -> Extracted COs & Modules (preserved verbatim; never fabricated)
  -> Programme Catalogue (deduplicated clean PI index via build_catalogue_pi_index(), actual PSOs)
  -> Learning Outcomes (actual LO count preserved: e.g., 27 for ML005, 36 for CG, 24 for BDA, 20 for DB401)
  -> Verified LO -> PI -> PO and LO -> PSO links (strictly validated against programme catalogue)
  -> Engine-Level Matrix Calculation (calculate_matrices()):
       ├── CO-PO Matrix: numerator = verified (CO, PO) LO-PI count; denominator = FIXED 36 (CO_PO_FIXED_DENOMINATOR)
       └── CO-PSO Matrix: calculated SEPARATELY using its own PSO/LO evidence denominator (NOT assumed /36)
  -> Shared Derived Object (get_shared_mapping_data(context))
       ├── AAP DOCX (Tables 5, 7, 9, 11, 24)
       ├── Detailed Syllabus DOCX (Tables 2, 3, 5, 6, 7 + Dynamic PI section)
       └── DB Prefill / Review Hub Sync (mapping, aap.mapping_matrix, detailed_syllabus.mappings)
```

---

## 4. Fixed `/36` CO-PO Rule & Separate CO-PSO Formula

### CO-PO Mapping Rule (Faculty-Confirmed Institutional Standard)
- **Formula:** For every mapped `(CO_i, PO_j)` cell in `n_over_N` mode:
  $$\text{CO-PO}(i, j) = \frac{n_{i,j}}{36}$$
  where:
  - **Denominator:** Always fixed at **`CO_PO_FIXED_DENOMINATOR = 36`** for every course, regardless of whether the course has 20, 24, 27, or 36 LOs. It is **never** derived from `len(learning_outcomes)`.
  - **Numerator `n_{i,j}`:** Calculated directly from the verified `CO -> LO -> PI -> PO` evidence chain (`counting_rule = "primary_po"` default: each LO mapped to `CO_i` with a catalogue-verified primary PI under `PO_j` contributes `1` point; `all_tagged_pis` remains configurable). Numerators are never arbitrarily scaled or altered.
  - **Unmapped cells (`n_{i,j} == 0` or zero evidence):** Strictly `"-"`.
- **Conservation & Integrity Checks (`validate_mapping_chain`):**
  - **Rule B1:** For every `CO_i`, `sum_j n_{i,j} == mapped_LO_count(CO_i)`. For ML005, row sums are `5, 4, 5, 5, 4, 4` totaling **27** (the exact number of ML005 LOs).
  - **Rule B2:** For every `CO_i`, `sum_k pso_{i,k} == sum_j n_{i,j}` when the programme catalogue defines PSOs.
  - **Rule B3:** Every non-zero CO-PO fractional cell MUST carry denominator **`36`**.

### CO-PSO Mapping Rule (Kept Separate)
- Per faculty guidance, **CO-PSO is NOT assumed to use `/36`**.
- `calculate_matrices()` computes `co_pso_denominator` independently from `total_pso_points` (or `len(los)` when `denominator_basis = "total_los"`).
- For ML005 (27 LOs, 27 valid PSO points), CO-PSO uses `/27` while CO-PO uses `/36`. Once the institution confirms an official CO-PSO denominator rule, it can be updated independently via its own constant without touching CO-PO.

---

## 5. Before / After ML005 Mapping Comparison

All "After" values below were extracted directly from the freshly regenerated `ML005_1_AAP.docx` and `ML005_3_Detailed_Syllabus.docx`.

### 5.1 CO-LO Mapping (AAP Table 7 vs. Detailed Syllabus Table 5 — 27 Actual LOs Preserved)

| CO | Extracted LOs (Identical in AAP T7 & DS T5) | LO Count | AAP Table 24 LO Rows (Baseline -> After) |
|---|---|---|---|
| CO1 | `1.1, 1.2, 1.3, 1.4, 1.5` | 5 | 3/5 (1.4, 1.5 dropped) -> **5/5** |
| CO2 | `2.1, 2.2, 2.3, 2.4` | 4 | 4/4 -> **4/4** |
| CO3 | `3.1, 3.2, 3.3, 3.4, 3.5` | 5 | 4/5 (3.5 dropped) -> **5/5** |
| CO4 | `4.1, 4.2, 4.3, 4.4, 4.5` | 5 | 4/5 (4.5 dropped) -> **5/5** |
| CO5 | `5.1, 5.2, 5.3, 5.4` | 4 | 4/4 -> **4/4** |
| CO6 | `6.1, 6.2, 6.3, 6.4` | 4 | 3/4 (6.4 dropped) -> **4/4** |
| **Total** | **27 Actual LOs** | **27** | **22/27 -> 27/27 (0 dropped)** |

### 5.2 CO-PO Mapping Progression (Baseline -> Previous `/27` -> Corrected Fixed `/36`)

**Original Baseline (`ML005_VIT_Course_Documents (2).zip` — hours-based integers):**
- `CO1`: `PO1=3, PO2=3, PO5=2, PO12=2` | `CO2`: `PO1=3, PO2=3, PO10=2` | `CO3`: `PO1=3, PO2=3, PO3=3, PO5=2, PO9=1, PO10=2` | `CO4`: `PO1=3, PO2=3, PO3=3` | `CO5`: `PO1=3, PO2=3, PO3=3` | `CO6`: `PO1=3, PO2=3, PO3=3, PO12=2`

**Previous Iteration (Dynamic `/27` — incorrect denominator derived from LO count):**
- `CO1`: `PO1=3/27, PO2=1/27, PO8=1/27` | `CO2`: `PO1=2/27, PO2=2/27` | `CO3`: `PO1=2/27, PO2=3/27` | `CO4`: `PO2=4/27, PO3=1/27` | `CO5`: `PO1=2/27, PO2=1/27, PO3=1/27` | `CO6`: `PO2=3/27, PO3=1/27`

**Corrected Output (Fixed `/36` at Engine Level — 100% Identical in Fresh AAP Table 9 & Detailed Syllabus Table 6):**

| CO | PO1 | PO2 | PO3 | PO4 | PO5 | PO6 | PO7 | PO8 | PO9 | PO10 | PO11 | PO12 | Numerator Sum (= Mapped LOs) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CO1 | **3/36** | **1/36** | - | - | - | - | - | **1/36** | - | - | - | - | **5** (5 LOs) |
| CO2 | **2/36** | **2/36** | - | - | - | - | - | - | - | - | - | - | **4** (4 LOs) |
| CO3 | **2/36** | **3/36** | - | - | - | - | - | - | - | - | - | - | **5** (5 LOs) |
| CO4 | - | **4/36** | **1/36** | - | - | - | - | - | - | - | - | - | **5** (5 LOs) |
| CO5 | **2/36** | **1/36** | **1/36** | - | - | - | - | - | - | - | - | - | **4** (4 LOs) |
| CO6 | - | **3/36** | **1/36** | - | - | - | - | - | - | - | - | - | **4** (4 LOs) |
| **Total** | **9** | **14** | **3** | **-** | **-** | **-** | **-** | **1** | **-** | **-** | **-** | **-** | **27** (= 27 actual LOs) |

*(Note: PO6, PO7, and PO11 have 0 PIs in the official R-2025 IT catalogue and remain `"-"` with `missing_pis_note = "No PIs available for PO6, PO7, PO11; not mapped"`.)*

### 5.3 CO-PSO Mapping (Kept Separate from `/36` — 100% Identical in Fresh AAP Table 11 & DS Table 7)

| CO | PSO1 | PSO2 | PSO3 | PSO4 | Numerator Sum |
|---|---|---|---|---|---|
| CO1 | 3/27 | 2/27 | - | - | 5 |
| CO2 | - | 3/27 | - | 1/27 | 4 |
| CO3 | 3/27 | 2/27 | - | - | 5 |
| CO4 | 5/27 | - | - | - | 5 |
| CO5 | 1/27 | 3/27 | - | - | 4 |
| CO6 | 3/27 | 1/27 | - | - | 4 |
| **Total** | **15/27** | **11/27** | **-** | **1/27** | **27/27** |

*(Baseline AAP Table 11 had wiped CO1 to `- | - | - | -` and shifted CO1->CO2..CO5->CO6 due to the off-by-one bug; both AAP Table 11 and Detailed Syllabus Table 7 now match identically.)*

---

## 6. Reference & Multi-LO-Count Comparison

| Course | Extracted COs | Extracted / Drafted LOs | CO-PO Denominator | CO-PO Numerator Sum | CO-PSO Denominator (Separate) | AAP vs. DS Parity |
|---|---|---|---|---|---|---|
| **Machine Learning (`ML005`)** | 6 | **27** | **`/36`** (fixed) | 27 | `/27` | 100% Identical |
| **Computer Graphics (`PCIT03T`, Reference ZIP)** | 6 | **36** | **`/36`** (fixed) | 36 | `/36` (3 PSOs, PSO4=`-`) | 100% Identical |
| **Big Data Analytics (`PEIT34T`, Reference ZIP)** | 6 | **24** | **`/36`** (fixed) | 24 | `/24` | 100% Identical |
| **Database Systems (`DB401`, 4 COs / 5 Modules)** | 4 | **20** | **`/36`** (fixed) | 20 | `/20` | 100% Identical |
| **Ethics & Math (`EM101`, Incomplete PI test)** | 2 | **2** (1 valid PI, 1 invalid) | **`/36`** (fixed) | 1 (`CO1 PO1 = 1/36`, `CO2 PO6 = -`) | `/1` | 100% Identical |
| **Empty / Missing Evidence (`ST999`, `UP101`)** | 0 / 1 | **0** / no catalogue | `0` (all cells `"-"`) | 0 | `0` (all cells `"-"`) | 100% Identical |

---

## 7. Automated Regression Test Results

Command executed:
```powershell
.\venv\Scripts\python.exe -m pytest tests/test_mapping_engine_comprehensive.py tests/test_auto_mapping_and_qp.py -v
```

**Result: 13 passed, 0 failed (32.43s)**

| Test | What It Verifies | Status |
|---|---|---|
| `test_ml005_actual_course_mapping_and_docx_parity` | Real DB ML005 (27 LOs): every CO-PO cell ends in `/36`, numerator sum == 27, CO-PSO uses separate `/27`, all 27 LOs in AAP Table 24 & CO-LO, zero polluted PIs, 100% AAP vs. DS DOCX parity | PASSED |
| `test_computer_graphics_from_reference_zip` | Real `PCIT03T` (36 LOs): CO-PO `/36` with exact Table 4 PI numerators (`CO1 PO1=5/36, PO2=1/36`; `CO2 PO5=5/36, PO2=1/36`), 3-PSO sizing, 100% AAP vs. DS parity | PASSED |
| `test_big_data_analytics_from_reference_zip` | Real `PEIT34T` (24 drafted LOs): CO-PO uses fixed `/36` (NOT `/24`), numerator sum == 24, separate CO-PSO `/24`, zero sample leakage, 100% AAP vs. DS parity | PASSED |
| `test_non_standard_co_and_lo_counts` | 4 COs / 5 Modules (20 LOs): CO-PO uses fixed `/36` (NOT `/20`), numerator sum == 20, separate CO-PSO `/20`, 4-row DOCX tables, 100% AAP vs. DS parity | PASSED |
| `test_incomplete_pi_catalogue_no_silent_substitution` | Invalid PI `6.1.1` rejected, `CO1 PO1 = 1/36`, `CO2 PO6 = -`, separate `CO1 PSO1 = 1/1`, zero `default_ml_pis` leakage | PASSED |
| `test_missing_mapping_evidence_produces_clean_blanks_and_warnings` | Missing COs / modules / catalogue -> zero fabrication, all cells `"-"`, explicit warnings | PASSED |
| `test_aggregation_mode_and_counting_rule_dispatch` | Fixed `/36` across `primary_po` & `all_tagged_pis` in `n_over_N`, separate CO-PSO, plus `binary`, `option_b`, and `hours_based` dispatch | PASSED |
| `test_hours_based_rule_config_thresholds` | Configurable hours-based thresholds (`40% / 25% / 5%`) | PASSED |
| `test_mapping_auto_approves_and_criteria_filled` | ML005 DB prefill refreshes stale `/27` -> `co_po_denominator == 36`, `co_pso_denominator == 27`, auto-approves | PASSED |
| `test_approve_all_returns_200_all_documents` | Approve-all succeeds for all 6 document types on ML005 | PASSED |
| `test_gate_state_reaches_5_of_5` | 5/5 export approval gate passes for ML005 | PASSED |
| `test_question_paper_sample_questions_populated_and_na_free` | Question Paper grounding unaffected | PASSED |
| `test_single_source_matrix_consistency` | Single-source consistency: CO-PO denominators `{36}`, total PO points `27`, CO-PSO denominators `{27}` | PASSED |

---

## 8. Freshly Generated ML005 Document Paths

Generated through CourseCraft's actual export pipeline (`build_bundle_inputs` -> `generate_aap_docx` & `generate_detailed_syllabus_docx`) and verified with `validate_docx_file()`:

- **Fresh AAP:** `C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\CourseCraft\runtime_data\exports\ML005_1_AAP.docx`
- **Fresh Detailed Syllabus:** `C:\Users\Kirtana Singh\OneDrive\Desktop\CourseCraft\CourseCraft\runtime_data\exports\ML005_3_Detailed_Syllabus.docx`

---

## 9. Remaining Unverified Academic Rules

1. **Official CO-PSO Denominator Rule:** Per faculty instructions, CO-PSO is **not** assumed to use `/36` and currently uses its own PSO/LO evidence denominator (`total_pso_points`, e.g., `/27` for ML005). Once faculty confirms the official CO-PSO denominator rule, it can be updated independently in `mapping_engine.py`.
2. **Multi-PO / Secondary-PO Numerator Rule:** Default `counting_rule = "primary_po"` ensures each LO contributes 1 primary PO point (`sum(numerators) == LO count`). `all_tagged_pis` remains available if faculty opts to count secondary tagged PIs across multiple POs.
3. **Missing Official PIs for PO6, PO7, and PO11 in R-2025 IT Catalogue:** Those columns remain `"-"` with an explicit `missing_pis_note` until official PIs are added to the programme catalogue.
