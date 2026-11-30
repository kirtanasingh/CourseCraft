import os
import sys
import time
import json
from playwright.sync_api import sync_playwright

# Setup database and token
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'backend'))
sys.path.insert(0, backend_dir)
from app.core.database import SessionLocal
from app.models.user import User
from app.core.security import create_access_token

db = SessionLocal()
u = db.query(User).filter(User.email == 'singhkirtana17@gmail.com').first()
token_kirtana = create_access_token({'sub': str(u.id)}) if u else None
u_prapti = db.query(User).filter(User.email == 'prapti@gmail.com').first()
token_prapti = create_access_token({'sub': str(u_prapti.id)}) if u_prapti else token_kirtana
db.close()

SCREENSHOT_DIR = os.path.abspath('CourseCraft/qa/screenshots')
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

console_messages = []
failed_requests = []

print("Launching Playwright Chromium...")
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    page = context.new_page()

    page.on('console', lambda msg: console_messages.append(f"[{msg.type}] {msg.text}"))
    page.on('requestfailed', lambda req: failed_requests.append(f"{req.method} {req.url}: {req.failure}"))

    # 1. Login Screen
    print("Visiting /login...")
    page.goto('http://127.0.0.1:5173/login')
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '01_login.png'))
    print("-> Captured 01_login.png")

    # Inject token for Prapti (owner of ML005)
    page.evaluate(f"() => {{ localStorage.setItem('coursecraft_token', '{token_prapti}'); }}")

    # 2. Dashboard Screen
    print("Visiting /dashboard...")
    page.goto('http://127.0.0.1:5173/dashboard')
    page.wait_for_timeout(2000)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '02_dashboard.png'))
    print("-> Captured 02_dashboard.png")

    # 3. Mobile Viewport Check (375px)
    print("Testing Mobile Viewport (375x667)...")
    page.set_viewport_size({'width': 375, 'height': 667})
    page.wait_for_timeout(1000)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '03_dashboard_mobile.png'))
    print("-> Captured 03_dashboard_mobile.png")
    page.set_viewport_size({'width': 1280, 'height': 800})

    # 4. ML005 Agents Screen
    ml005_id = '75640f41-e1a1-4791-a244-a42a94c998fb'
    print(f"Visiting /agents for ML005 ({ml005_id})...")
    page.goto(f'http://127.0.0.1:5173/agents?courseId={ml005_id}')
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '05_ml005_agents.png'))
    print("-> Captured 05_ml005_agents.png")

    # Check for agent counter text on screen
    body_text = page.inner_text('body')
    if 'of 17' in body_text:
        print("AGENT COUNTER VERIFIED: Found 'of 17' in UI text!")
    elif 'of 16' in body_text:
        print("AGENT COUNTER VERIFIED: Found 'of 16' in UI text!")
    else:
        print("AGENT COUNTER: Neither 'of 17' nor 'of 16' found in raw text.")

    # 5. Review Hub (5 tabs)
    print("Visiting /review for ML005...")
    page.goto(f'http://127.0.0.1:5173/review?courseId={ml005_id}')
    page.wait_for_timeout(3000)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '06_review_hub_default.png'))
    print("-> Captured 06_review_hub_default.png")

    # Click each tab if available
    for tab_name in ['Mapping', 'AAP', 'Detailed Syllabus', 'Handbook', 'Audit']:
        try:
            tab_btn = page.get_by_role('tab', name=tab_name)
            if tab_btn.is_visible():
                tab_btn.click()
                page.wait_for_timeout(1500)
                safe_name = tab_name.lower().replace(' ', '_')
                page.screenshot(path=os.path.join(SCREENSHOT_DIR, f'07_review_{safe_name}.png'))
                print(f"-> Captured 07_review_{safe_name}.png")
        except Exception as e:
            print(f"Tab click failed for {tab_name}: {e}")

    # 6. Question Paper Studio (ML005)
    print("Visiting /question-paper for ML005...")
    page.goto(f'http://127.0.0.1:5173/question-paper?courseId={ml005_id}')
    page.wait_for_timeout(3500)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '13_qp_studio_ml005.png'))
    print("-> Captured 13_qp_studio_ml005.png")

    # 7. Switch to Kirtana token for OS003
    page.evaluate(f"() => {{ localStorage.setItem('coursecraft_token', '{token_kirtana}'); }}")
    os003_id = 'dccc2081-6861-4cb1-bbd3-ef3dcadcb658'
    print(f"Visiting /question-paper for OS003 ({os003_id})...")
    page.goto(f'http://127.0.0.1:5173/question-paper?courseId={os003_id}')
    page.wait_for_timeout(3500)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '14_qp_studio_os003.png'))
    print("-> Captured 14_qp_studio_os003.png")

    # 8. Dark Theme Test
    print("Testing dark theme...")
    page.evaluate("() => { document.documentElement.classList.add('dark'); }")
    page.wait_for_timeout(500)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '15_dark_theme.png'))
    print("-> Captured 15_dark_theme.png")
    page.evaluate("() => { document.documentElement.classList.remove('dark'); }")

    # 9. Second course: CE3041 Review Hub
    ce3041_id = '92e88566-1ff3-4ebf-96da-45dda4f86acf'
    print(f"Visiting /review for CE3041 ({ce3041_id})...")
    page.goto(f'http://127.0.0.1:5173/review?courseId={ce3041_id}')
    page.wait_for_timeout(3000)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '16_ce3041_review.png'))
    print("-> Captured 16_ce3041_review.png")

    # 10. Assembly / Output screen for CE3041
    print(f"Visiting /output for CE3041 ({ce3041_id})...")
    page.goto(f'http://127.0.0.1:5173/output?courseId={ce3041_id}')
    page.wait_for_timeout(2500)
    page.screenshot(path=os.path.join(SCREENSHOT_DIR, '17_ce3041_output.png'))
    print("-> Captured 17_ce3041_output.png")

    browser.close()

print(f"\n--- BROWSER JOURNEY COMPLETE ---")
print(f"Total console warnings/errors: {len(console_messages)}")
for cm in console_messages[:15]:
    print("  Console:", cm)
print(f"Total failed network requests: {len(failed_requests)}")
for fr in failed_requests[:15]:
    print("  Failed req:", fr)
