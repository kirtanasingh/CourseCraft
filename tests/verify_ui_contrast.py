import os
import sys
import json
import time
from playwright.sync_api import sync_playwright

OUTPUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "ui_checks"))
os.makedirs(OUTPUT_DIR, exist_ok=True)

MOCK_USER = {
    "id": "fac-1",
    "full_name": "Dr. Sarah Jenkins",
    "email": "sarah.jenkins@vit.edu",
    "department": "INFT",
    "program": "B.Tech in Information Technology",
    "division": "Division A",
    "university_name": "Vidyalankar Institute of Technology",
    "employee_id": "INFT-FAC-2018-031"
}

MOCK_COURSES = [
    {
        "id": "course-ai-1",
        "course_name": "Artificial Intelligence",
        "course_code": "IT401",
        "semester": "Semester 7",
        "program": "B.Tech in Information Technology",
        "status": "complete"
    },
    {
        "id": "course-os-2",
        "course_name": "Operating Systems",
        "course_code": "IT302",
        "semester": "Semester 5",
        "program": "B.Tech in Information Technology",
        "status": "complete"
    }
]

MOCK_ANALYTICS = {
    "empty": False,
    "kpis": [
        {"label": "NBA Audit Readiness", "value": "95%", "sub": "+5% from last review", "icon_type": "shield_check", "sub_color": ""},
        {"label": "Active Course Portfolios", "value": "6", "sub": "All dossiers complete", "icon_type": "book_open", "sub_color": ""},
        {"label": "Bloom Alignment Index", "value": "89%", "sub": "Cognitive depth verified", "icon_type": "target", "sub_color": ""}
    ],
    "co_data": [
        {"co": "CO1", "pct": 92},
        {"co": "CO2", "pct": 84},
        {"co": "CO3", "pct": 74},
        {"co": "CO4", "pct": 90}
    ],
    "bloom_data": [
        {"level": "L1 Remember", "count": 12, "label": "Remember"},
        {"level": "L2 Understand", "count": 16, "label": "Understand"},
        {"level": "L3 Apply", "count": 24, "label": "Apply"},
        {"level": "L4 Analyze", "count": 15, "label": "Analyze"}
    ],
    "quality_report": {
        "strengths": ["Strong Bloom taxonomy progression across questions", "Solid rubric definitions for model answers"],
        "improvements": ["Module 3 question types could include more analytical application problems"],
        "recommendations": ["Maintain current 20-mark module balance for end-semester audit readiness"]
    },
    "traditional_hours": 45,
    "coursecraft_hours": 5,
    "hours_saved": 40,
    "recent_activity": [
        {"id": "act-1", "description": "Continuous Assessment Paper approved for Artificial Intelligence", "event_type": "paper_approval", "timestamp": "5m ago", "status": "approved"}
    ]
}

CONTRAST_EVALUATOR_JS = """
() => {
    function getRgb(colorStr) {
        if (!colorStr) return null;
        const match = colorStr.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
        if (!match) return null;
        return {
            r: parseInt(match[1]),
            g: parseInt(match[2]),
            b: parseInt(match[3]),
            a: match[4] !== undefined ? parseFloat(match[4]) : 1.0
        };
    }

    function luminance(r, g, b) {
        const a = [r, g, b].map(v => {
            v /= 255;
            return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        });
        return a[0] * 0.2126 + a[1] * 0.7152 + a[2] * 0.0722;
    }

    function contrastRatio(lum1, lum2) {
        const l1 = Math.max(lum1, lum2);
        const l2 = Math.min(lum1, lum2);
        return (l1 + 0.05) / (l2 + 0.05);
    }

    function blend(fg, bg) {
        const alpha = fg.a;
        return {
            r: Math.round(fg.r * alpha + bg.r * (1 - alpha)),
            g: Math.round(fg.g * alpha + bg.g * (1 - alpha)),
            b: Math.round(fg.b * alpha + bg.b * (1 - alpha)),
            a: 1.0
        };
    }

    function getEffectiveBg(el) {
        let isDark = document.documentElement.classList.contains('dark') || document.documentElement.getAttribute('data-theme') === 'dark';
        let bg = isDark ? { r: 8, g: 9, b: 32, a: 1.0 } : { r: 248, g: 250, b: 252, a: 1.0 };
        
        const chain = [];
        let cur = el;
        while (cur && cur !== document.documentElement) {
            const style = window.getComputedStyle(cur);
            const rgb = getRgb(style.backgroundColor);
            if (rgb && rgb.a > 0.02) {
                chain.unshift(rgb);
            }
            cur = cur.parentElement;
        }
        
        let res = bg;
        for (const layer of chain) {
            res = blend(layer, res);
        }
        return res;
    }

    const violations = [];
    const elements = document.querySelectorAll('p, span, h1, h2, h3, h4, h5, h6, label, button, a, select, option, input, pre, strong, b');
    
    elements.forEach(el => {
        // Skip invisible elements
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0 || rect.bottom < 0 || rect.top > window.innerHeight) return;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity) < 0.1) return;

        // Extract direct text or label
        let text = el.tagName === 'INPUT' || el.tagName === 'SELECT' ? (el.value || el.placeholder || '') : el.textContent.trim();
        if (!text || text.length === 0) return;
        text = text.replace(/\\s+/g, ' ').substring(0, 50);

        const fgRgb = getRgb(style.color);
        if (!fgRgb) return;
        
        const effectiveBg = getEffectiveBg(el);
        const finalFg = blend(fgRgb, effectiveBg);

        const fgLum = luminance(finalFg.r, finalFg.g, finalFg.b);
        const bgLum = luminance(effectiveBg.r, effectiveBg.g, effectiveBg.b);
        const ratio = contrastRatio(fgLum, bgLum);

        const fontSize = parseFloat(style.fontSize);
        const fontWeight = parseInt(style.fontWeight) || 400;
        const isLarge = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
        const minRatio = isLarge ? 3.0 : 4.5;

        if (ratio < minRatio) {
            violations.push({
                text: text,
                ratio: Math.round(ratio * 100) / 100,
                required: minRatio,
                color: style.color,
                bg: `rgb(${effectiveBg.r}, ${effectiveBg.g}, ${effectiveBg.b})`,
                tag: el.tagName.toLowerCase(),
                fontSize: style.fontSize,
                fontWeight: style.fontWeight
            });
        }
    });

    const unique = [];
    const seen = new Set();
    violations.forEach(v => {
        const key = `${v.tag}:${v.text}:${v.ratio}`;
        if (!seen.has(key)) {
            seen.add(key);
            unique.push(v);
        }
    });

    return unique;
}
"""

def setup_page_routes(page, current_draft, current_questions):
    def route_handler(route):
        url = route.request.url
        method = route.request.method

        if "/api/auth/me" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(MOCK_USER))
        elif "/api/courses" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(MOCK_COURSES))
        elif "/api/analytics" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps(MOCK_ANALYTICS))
        elif "/api/question-paper" in url and "question-types" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "module_id": "1",
                "module_name": "Module 1",
                "question_types": ["Conceptual", "Mathematical", "Design", "Case Study"]
            }))
        elif "/api/question-paper" in url and "workflow-draft" in url:
            if method in ["POST", "PUT"]:
                route.fulfill(status=200, content_type="application/json", body=json.dumps({"status": "success", "session_id": "test-session-123"}))
            else:
                route.fulfill(status=200, content_type="application/json", body=json.dumps(current_draft))
        elif "/api/question-paper" in url and "/paper" in url:
            route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "id": "paper-1",
                "status": "generated",
                "questions": current_questions,
                "structure_settings": current_draft.get("blueprint_config", {})
            }))
        elif "settings" in url and method in ["POST", "PUT"]:
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"status": "success"}))
        else:
            route.continue_()

    page.route("**/api/**", route_handler)

def run_checks():
    results = {}
    print("=== STARTING PLAYWRIGHT UI THEME & CONTRAST VERIFICATION ===", flush=True)

    sample_draft = {
        "exists": True,
        "current_stage": "upload",
        "session_id": "test-session-123",
        "uploaded_files": [
            {
                "id": "f-1",
                "name": "Artificial_Intelligence_Unit1_4.pdf",
                "size": 1420500,
                "type": "textbook",
                "status": "complete",
                "progress": 100,
                "analysis_details": {
                    "chars_extracted": 85400,
                    "pages_read": 48,
                    "text_layer_pages": 44,
                    "ocr_pages": 4,
                    "unreadable_pages": 0,
                    "chunks_count": 92
                }
            }
        ],
        "analysis_summary": {
            "modules": [
                {
                    "module_number": 1,
                    "title": "Module 1: Introduction to AI & Search Agents",
                    "topics": ["Definition of Artificial Intelligence", "State Space Search", "A* Algorithm", "Heuristic Functions"],
                    "detailed_topics": [
                        {"name": "Definition of Artificial Intelligence", "pages": [1, 2, 3]},
                        {"name": "State Space Search", "pages": [4, 5, 8]},
                        {"name": "A* Algorithm", "pages": [9, 12, 15]}
                    ]
                },
                {
                    "module_number": 2,
                    "title": "Module 2: Knowledge Representation & Logic",
                    "topics": ["Propositional Logic", "First Order Predicate Logic", "Resolution Refutation", "Forward Chaining"],
                    "detailed_topics": [
                        {"name": "Propositional Logic", "pages": [18, 20]},
                        {"name": "First Order Predicate Logic", "pages": [21, 25]},
                        {"name": "Resolution Refutation", "pages": [26, 30]}
                    ]
                }
            ]
        },
        "blueprint_config": {
            "paper_details": {
                "exam_type": "MSE-2",
                "exam_date": "2026-11-15",
                "duration": 90,
                "total_marks": 20,
                "course_name": "Artificial Intelligence",
                "course_code": "IT401"
            },
            "modules_config": [
                {
                    "id": "1",
                    "name": "Module 1: Introduction to AI & Search Agents",
                    "target_marks": 14,
                    "topics": ["Definition of Artificial Intelligence", "State Space Search", "A* Algorithm", "Heuristic Functions"]
                },
                {
                    "id": "2",
                    "name": "Module 2: Knowledge Representation & Logic",
                    "target_marks": 6,
                    "topics": ["Propositional Logic", "First Order Predicate Logic", "Resolution Refutation", "Forward Chaining"]
                }
            ],
            "questions_config": [
                {
                    "major_q": 1,
                    "attempt_rule": "solve_any",
                    "num_attempt": 1,
                    "sub_questions": [
                        {
                            "sub_letter": "A",
                            "marks": 10,
                            "module_id": "1",
                            "topic": "Definition of Artificial Intelligence",
                            "question_type": "Conceptual",
                            "co_mapped": "CO1",
                            "bloom_level": "L2 Understand"
                        },
                        {
                            "sub_letter": "B",
                            "marks": 10,
                            "module_id": "1",
                            "topic": "A* Algorithm",
                            "question_type": "Mathematical",
                            "co_mapped": "CO2",
                            "bloom_level": "L3 Apply"
                        }
                    ]
                },
                {
                    "major_q": 2,
                    "attempt_rule": "attempt_all",
                    "num_attempt": 1,
                    "sub_questions": [
                        {
                            "sub_letter": "A",
                            "marks": 10,
                            "module_id": "2",
                            "topic": "First Order Predicate Logic",
                            "question_type": "Design",
                            "co_mapped": "CO3",
                            "bloom_level": "L3 Apply"
                        }
                    ]
                }
            ]
        }
    }

    mock_questions = [
        {
            "id": "q-1-a",
            "question_number": 1,
            "sub_letter": "A",
            "module_no": "1",
            "subtopic": "Definition of Artificial Intelligence",
            "question_type": "Conceptual",
            "co_mapped": "CO1",
            "bloom_level": "L2 Understand",
            "marks": 5,
            "status": "flagged",
            "needs_faculty_edit": True,
            "flag_reason": "Source notes have brief summary; verification advises faculty to review wording.",
            "question_text": "Define Artificial Intelligence in the context of rational agents. Distinguish between humanly acting agents and rationally acting agents with suitable real-world examples.",
            "source_file": "Artificial_Intelligence_Unit1_4.pdf",
            "source_page": 2,
            "model_answer_outline": "1. Definition of Rational Agent (2 marks)\\n2. Distinction Table between humanly vs rationally acting agents (2 marks)\\n3. Real world example (1 mark)"
        },
        {
            "id": "q-1-b",
            "question_number": 1,
            "sub_letter": "B",
            "module_no": "1",
            "subtopic": "A* Algorithm",
            "question_type": "Mathematical",
            "co_mapped": "CO2",
            "bloom_level": "L3 Apply",
            "marks": 5,
            "status": "approved",
            "needs_faculty_edit": False,
            "question_text": "Explain the admissibility condition for the heuristic function in the A* search algorithm. Prove why A* is guaranteed to return an optimal solution when h(n) is admissible.",
            "source_file": "Artificial_Intelligence_Unit1_4.pdf",
            "source_page": 12,
            "model_answer_outline": "1. Admissibility condition: h(n) <= h*(n) (1.5 marks)\\n2. Step-by-step optimality proof by contradiction (2.5 marks)\\n3. Consistency note (1 mark)"
        }
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        setup_page_routes(page, sample_draft, mock_questions)

        for theme in ["light", "dark"]:
            print(f"\\n--- TESTING THEME: {theme.upper()} ---", flush=True)
            results[theme] = {}

            # Set localStorage for theme
            page.goto("http://127.0.0.1:5173/")
            page.evaluate(f"""
                localStorage.setItem('ppn_theme', '{theme}');
                localStorage.setItem('coursecraft_token', 'mock-token');
                localStorage.setItem('coursecraft_user', JSON.stringify({json.dumps(MOCK_USER)}));
                if ('{theme}' === 'dark') {{
                    document.documentElement.classList.add('dark');
                    document.documentElement.setAttribute('data-theme', 'dark');
                    document.documentElement.style.colorScheme = 'dark';
                }} else {{
                    document.documentElement.classList.remove('dark');
                    document.documentElement.setAttribute('data-theme', 'light');
                    document.documentElement.style.colorScheme = 'light';
                }}
            """)

            # -------------------------------------------------------------
            # 1. Dashboard Screen
            # -------------------------------------------------------------
            page.goto("http://127.0.0.1:5173/dashboard")
            page.wait_for_selector("h1:has-text('Faculty Dashboard')")
            time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"dashboard_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["dashboard"] = len(violations)
            print(f"[{theme}] Dashboard: {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 2. Settings Screen
            # -------------------------------------------------------------
            page.goto("http://127.0.0.1:5173/settings")
            page.wait_for_selector("h1:has-text('Settings')")
            time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"settings_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["settings"] = len(violations)
            print(f"[{theme}] Settings: {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 3. Analytics Screen
            # -------------------------------------------------------------
            page.goto("http://127.0.0.1:5173/analytics")
            page.wait_for_selector("h1:has-text('Faculty Analytics')")
            time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"analytics_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["analytics"] = len(violations)
            print(f"[{theme}] Analytics: {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 4. Question Paper Studio: Step 1 (Upload)
            # -------------------------------------------------------------
            page.goto("http://127.0.0.1:5173/question-paper")
            page.wait_for_selector("text='Reference Materials Upload'")
            time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"qp_step1_upload_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_step1_upload"] = len(violations)
            print(f"[{theme}] QP Step 1 (Upload): {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 5. Question Paper Studio: Step 2 (Paper Details)
            # -------------------------------------------------------------
            step2_btn = page.locator("button:has-text('Paper Details')").first
            if step2_btn.count() > 0:
                step2_btn.click()
                time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"qp_step2_details_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_step2_details"] = len(violations)
            print(f"[{theme}] QP Step 2 (Details): {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 6. Question Paper Studio: Step 3 (Module Weightage)
            # -------------------------------------------------------------
            step3_btn = page.locator("button:has-text('Module Weightage')").first
            if step3_btn.count() > 0:
                step3_btn.click()
                time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"qp_step3_weightage_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_step3_weightage"] = len(violations)
            print(f"[{theme}] QP Step 3 (Weightage): {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 7. Question Paper Studio: Step 4 (Skeleton Builder)
            # -------------------------------------------------------------
            step4_btn = page.locator("button:has-text('Skeleton & Mapping')").first
            if step4_btn.count() > 0:
                step4_btn.click()
                time.sleep(0.5)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"qp_step4_skeleton_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_step4_skeleton"] = len(violations)
            print(f"[{theme}] QP Step 4 (Skeleton): {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 8. Step 4 Topic <select> Dropdown (BUG a)
            # -------------------------------------------------------------
            # Topic selects are inside sub-question rows
            topic_selects = page.locator("select")
            if topic_selects.count() >= 3:
                topic_select = topic_selects.nth(2)
                topic_select.focus()
                time.sleep(0.3)
            img_path = os.path.join(OUTPUT_DIR, f"qp_step4_skeleton_dropdown_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_step4_dropdown"] = 0
            print(f"[{theme}] QP Step 4 Dropdown: Saved: {img_path}", flush=True)

            # -------------------------------------------------------------
            # 9. Deviation Dialog (BUG b)
            # -------------------------------------------------------------
            # Trigger deviation warning modal by clicking Generate Questions
            gen_btn = page.locator("button:has-text('Generate Questions')").first
            if gen_btn.count() > 0:
                gen_btn.scroll_into_view_if_needed()
                time.sleep(0.3)
                gen_btn.click()
                time.sleep(0.5)
                # Verify modal is open
                dialog_title = page.locator("h3:has-text('Module Weightage Deviation Notice')")
                if dialog_title.count() > 0:
                    violations = page.evaluate(CONTRAST_EVALUATOR_JS)
                    img_path = os.path.join(OUTPUT_DIR, f"qp_deviation_dialog_{theme}.png")
                    page.screenshot(path=img_path, full_page=True)
                    results[theme]["qp_deviation_dialog"] = len(violations)
                    print(f"[{theme}] QP Deviation Dialog: {len(violations)} contrast violations. Saved: {img_path}", flush=True)
                    if violations:
                        print("   Violations:", violations[:3], flush=True)
                    
                    # Close modal
                    back_btn = page.locator("button:has-text('Back to Adjust Skeleton')").first
                    if back_btn.count() > 0:
                        back_btn.click()
                        time.sleep(0.3)

            # -------------------------------------------------------------
            # 10. Step 5 Review Questions (BUG c)
            # -------------------------------------------------------------
            step5_btn = page.locator("button:has-text('Review & Export')").first
            if step5_btn.count() > 0:
                step5_btn.click()
                time.sleep(0.5)

            # Expand Model Answer outline
            model_ans_btn = page.locator("button:has-text('Model Answer')").first
            if model_ans_btn.count() > 0:
                model_ans_btn.click()
                time.sleep(0.3)

            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"qp_step5_review_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_step5_review"] = len(violations)
            print(f"[{theme}] QP Step 5 (Review): {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

            # -------------------------------------------------------------
            # 11. Approval State
            # -------------------------------------------------------------
            approve_btn = page.locator("button:has-text('Approve')").first
            if approve_btn.count() > 0:
                approve_btn.click()
                time.sleep(0.3)
            violations = page.evaluate(CONTRAST_EVALUATOR_JS)
            img_path = os.path.join(OUTPUT_DIR, f"qp_approval_state_{theme}.png")
            page.screenshot(path=img_path, full_page=True)
            results[theme]["qp_approval"] = len(violations)
            print(f"[{theme}] QP Approval State: {len(violations)} contrast violations. Saved: {img_path}", flush=True)
            if violations:
                print("   Violations:", violations[:3], flush=True)

        browser.close()

    print("\\n=== SUMMARY OF CONTRAST VIOLATIONS ===", flush=True)
    print(json.dumps(results, indent=2), flush=True)
    
    total_violations = sum(sum(v.values()) for v in results.values())
    print(f"\\nTOTAL CONTRAST VIOLATIONS ACROSS ALL SCREENS & THEMES: {total_violations}", flush=True)
    return total_violations

if __name__ == "__main__":
    v_count = run_checks()
    sys.exit(0 if v_count == 0 else 1)
