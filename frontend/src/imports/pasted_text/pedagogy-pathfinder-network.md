Design a complete high-fidelity interactive desktop web application for an academic AI system called “Pedagogy Pathfinder Network (PPN)”.

The system generates an NBA-compliant Academic Administration Plan (AAP) using a multi-agent AI pipeline. The UI must simulate a real working system using states, transitions, and interactive components.

-------------------------------------
STYLE (CLASSY + MINIMAL)
-------------------------------------
- Pastel-based elegant palette (soft lavender, muted blue, sage green, warm sand)
- Background: #F8FAFC
- Cards: white with soft shadows
- Section backgrounds: subtle pastel tints
- Headings: darker shade of same color
- Rounded corners (12–16px)
- Spacious layout, premium SaaS feel

-------------------------------------
APP FLOW
-------------------------------------
Login → Upload → Processing → Agents → Evaluation → Review → Assembly → Output

Top stepper:
Upload ✓ → Processing ✓ → Agents ✓ → Evaluation ✓ → Review (active) → Assembly → Output

-------------------------------------
SCREEN 1: LOGIN
-------------------------------------
Centered login card:
- Title: Welcome Back
- Subtitle: Faculty Login
- Email field
- Password field
- Login button
- Forgot Password link

Top right (after login):
- Profile: “Prof. Dr. Faculty”
- Dropdown: Logout

INTERACTION:
Login → Upload screen

-------------------------------------
SCREEN 2: UPLOAD
-------------------------------------
Upload:
- Syllabus (PDF/DOCX)
- Marking Scheme

Form:
- Course Name
- Course Code
- Semester
- Academic Year
- Teaching Hours
- Credits
- Prerequisites

States:
- Empty state: “Upload files to begin”
- Error state: “Unsupported format”
- Success: file uploaded with check icon

Button:
Generate AAP & Materials

INTERACTION:
Click → Processing

-------------------------------------
SCREEN 3: PROCESSING
-------------------------------------
Show pipeline:
- Upload ✔
- RAG Indexing (loading)
- Orchestrator assigning tasks

Include:
- spinner
- system logs panel

Auto → Agents

-------------------------------------
SCREEN 4: AGENTS
-------------------------------------
3 clusters:

Cluster A (soft blue)
Cluster B (soft green)
Cluster C (soft sand)

Each agent:
- card
- status (Running → Completed)
- progress indicator

Auto → Evaluation

-------------------------------------
SCREEN 5: EVALUATION
-------------------------------------
Show:
- CO Coverage ✔
- Bloom Alignment ✔
- Sequence ✔

Show rounds:
Round 1 → Round 2 → Round 3

Auto → Review

-------------------------------------
SCREEN 6: REVIEW (MAIN)
-------------------------------------
Layout:

LEFT PANEL:
Section list with status:
- Approved (green)
- Pending (yellow)
- Rejected (red)

CENTER PANEL:
Show real generated content (no placeholder)

ADD THIS LINE (IMPORTANT):
“System-generated content from Agents A1–A17 is displayed here for faculty validation.”

RIGHT PANEL:
- CO tags
- Bloom levels
- Validation status (green box)

TOP MESSAGE:
“All sections must be reviewed and approved before final AAP assembly.”

-------------------------------------
BUTTONS (IMPORTANT)
-------------------------------------
Each section has:

✔ Approve  
✏️ Edit  
🔄 Regenerate  
❌ Reject  

-------------------------------------
INTERACTIONS
-------------------------------------

APPROVE:
- On click → mark section as Approved (green)
- lock section unless edited again
- update left panel count

EDIT:
- Open modal
- Editable fields
- Save → update content

REGENERATE:
- Show loading overlay: “Regenerating…”
- Then success: “New content generated”
- Update content

REJECT:
- Confirmation modal:
  “Reject this section?”
- Confirm → mark red

-------------------------------------
SECTION SWITCHING
-------------------------------------
Click section → update center content dynamically

-------------------------------------
PROGRESS LOGIC
-------------------------------------
Top of review:
Show:
Approved: X / Total

-------------------------------------
PROCEED BUTTON
-------------------------------------
“Proceed to Assembly”

Initial:
Disabled (grey)

Condition:
Enable ONLY when all sections approved

Tooltip:
“Complete all reviews to continue”

-------------------------------------
SCREEN 7: CONFIRMATION
-------------------------------------
Popup before assembly:
“All sections approved. Proceed to final AAP assembly?”

Buttons:
Cancel / Proceed

-------------------------------------
SCREEN 8: ASSEMBLY
-------------------------------------
Show:
“Compiling Academic Administration Plan...”

ADD THIS LINE:
“AAP Assembler Agent compiles all approved sections into final document”

Progress animation

-------------------------------------
SCREEN 9: OUTPUT
-------------------------------------
Show:
- Download AAP (DOCX)
- Download Materials
- Export ZIP

Cards:
- CO Coverage %
- Quality Score
- Sections Generated

Toast:
“Download successful”

-------------------------------------
EXTRA STATES (IMPORTANT)
-------------------------------------

LOADING:
- skeleton screens
- spinners

ERROR:
- “Regeneration failed”
- “File upload error”

EMPTY:
- “No content available”

SUCCESS:
- green check feedback

-------------------------------------
MICRO-INTERACTIONS
-------------------------------------
- hover effects
- smooth transitions
- button feedback
- toast notifications

-------------------------------------
GOAL
-------------------------------------
Make UI feel like:
- real working AI system
- faculty-controlled workflow
- clean, structured, professional

Simulate all functionality using UI states and transitions so buttons appear functional without backend.