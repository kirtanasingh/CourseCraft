Design a high-fidelity desktop web application UI for an academic AI platform called “Pedagogy Pathfinder Network (PPN)”.

The platform is a multi-agent AI system that generates a complete NBA-compliant Academic Administration Plan (AAP) and semester teaching materials from faculty-uploaded syllabus, marking scheme, and prerequisite details.

The UI must strictly follow a pipeline-based system and feel like a professional “AI Control Panel” for faculty — clean, minimal, structured, and premium.

-------------------------------------
DESIGN STYLE (VERY IMPORTANT)
-------------------------------------
Use a classy, minimal, pastel-based color palette. Avoid clutter and overly colorful design.

Base colors:
- Background: #F8FAFC (very light gray)
- Cards: #FFFFFF
- Borders: #E5E7EB

Primary color:
- Indigo: #4F46E5
- Dark heading: #1E1B4B
- Light accent: #EEF2FF

Pastel section colors (use sparingly):
- Soft Blue: background #EEF6FF, heading #1E3A8A
- Soft Green: background #ECFDF5, heading #065F46
- Soft Sand: background #FFFBEB, heading #92400E

Text:
- Primary: #111827
- Secondary: #6B7280

Status colors:
- Success: #16A34A
- Processing: #2563EB
- Warning: #D97706
- Error: #DC2626

Design rules:
- 80% neutral UI, 20% color accents
- Use pastel backgrounds only for grouped sections (not full screens)
- No neon colors or heavy gradients
- Clean spacing, soft shadows, minimal borders

-------------------------------------
LAYOUT
-------------------------------------
- Left sidebar navigation
- Top header
- Main content area
- Optional right-side info panel

-------------------------------------
CORE SYSTEM FLOW (MUST BE VISIBLE)
-------------------------------------
The UI must visually represent this pipeline:

S1 Upload → S2 RAG Index → S3 Orchestrator → S4 17 Agents → S5 Evaluator (critique loop) → S6 Teacher Review → S7 AAP Assembler → Final Output

Include a top horizontal progress stepper:
Upload → Processing → Agents → Evaluation → Review → Assembly → Output

-------------------------------------
SCREENS
-------------------------------------

1. Upload Screen (S1)
- Upload syllabus and marking scheme
- Input prerequisites/hours
- Subject, semester, year fields
- Clean academic form layout
- Primary button: “Start Generation”

-------------------------------------

2. Processing Screen (S2 + S3)
- Show pipeline stages:
  - Upload complete
  - RAG indexing (chunking + embeddings)
  - Orchestrator assigning tasks
- Use cards or nodes with status indicators
- Include a small system activity/log panel

-------------------------------------

3. Agents Execution Screen (S4) — MAIN FOCUS
- Divide into 3 pastel sections:

Cluster A — Academic Core (Soft Blue)
- A1 Academic Core
- A2 Scheme
- A3 Syllabus
- A4 Past Results

Cluster B — Resource Intelligence (Soft Green)
- A5 References
- A6 Research Papers
- A7 Industry
- A8 Benchmarking
- A9 Certifications
- A10 Online Content
- A14 Practicals
- A15 Activities
- A16 Annexure
- A17 ISA/OBT

Cluster C — Teaching Plan (Soft Sand)
- A11 Lesson Plan
- A12 Assessments
- A13 Assignments

Each agent should be a card with:
- Agent ID and name
- Section handled
- Status badge (Running, Completed, Retrying, Failed)
- Subtle progress indicator

Show parallel processing visually.

-------------------------------------

4. Evaluator Screen (S5)
- Show validation:
  - CO coverage
  - Bloom level distribution
  - Sequence validation
- Display critique loop:
  - Round 1 / 3
  - Round 2 / 3
  - Round 3 / 3
- Show error routing (e.g., sent back to A3)

-------------------------------------

5. AAP Review Screen (S6) — CORE WORKSPACE
- Left panel: list of AAP sections
- Center: document-style editable content
- Right panel: CO tags, Bloom levels, validation status

Actions:
- Approve
- Reject
- Edit inline
- Regenerate section

-------------------------------------

6. AAP Assembly Screen (S7)
- Show assembling progress
- “Compiling final AAP”
- Preview of compiled document

-------------------------------------

7. Final Output Dashboard
- Download AAP (.docx)
- Download teaching materials
- Export full package (ZIP)

Include summary cards:
- Sections generated
- CO coverage %
- Quality score

-------------------------------------

8. Analytics Dashboard
- CO heatmap
- Bloom’s timeline
- Quality report
- Hours saved

-------------------------------------

9. Live Class Mode
- Input prompt box
- Generate MCQs, polls, coding questions
- Fast response UI

-------------------------------------

COMPONENT SYSTEM
-------------------------------------
- Buttons (primary, secondary, danger)
- Cards
- Status badges
- Progress bars
- Stepper (pipeline)
- Upload components
- Tabs
- Tables
- Side panels
- Toast notifications

-------------------------------------

UX GOALS
-------------------------------------
- Make the AI pipeline transparent
- Keep UI calm, readable, and structured
- Highlight system intelligence (agents + evaluation)
- Ensure faculty control (approve/reject everything)

-------------------------------------

FINAL OUTPUT
-------------------------------------
Generate a complete set of high-fidelity desktop UI screens with consistent styling, clean layout, and a clear pipeline-based workflow reflecting the 17-agent system.