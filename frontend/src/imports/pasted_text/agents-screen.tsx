agents
Design the agents screen for PPN. Master layout shell. Pipeline stepper: step 3 Agents active.

Page heading "AI Agent Pipeline" #F8FAFC 24px. Subtitle "17 specialized agents generating your AAP" #94A3B8. Right side: clock icon + "~4 min remaining" #94A3B8 13px.

STATS ROW — 5 compact dark glass cards, equal width:
Total: "17" #F8FAFC 24px weight 600, "Total Agents" #475569 11px, indigo tint bg icon
Completed: number #34D399 24px, "Completed" #475569, green icon
Running: number #818CF8 24px with pulse animation, "Running" #475569, indigo icon
Pending: number #475569 24px, "Pending" #475569
Failed: number #F87171 24px, "Failed" #475569, red tint icon. Shows 0 by default.

THREE CLUSTER SECTIONS:

Section label style: uppercase 11px #4F46E5 letter-spacing 0.1em + horizontal line #1E2050 extending right, margin-bottom 12px

LAYER 1 — PARSERS:
2 agent cards, 2 column grid:
Each agent card dark glass 12px radius:
Top row: "#A1" indigo pill 10px + agent name #F8FAFC 13px weight 500 + status badge right
Second row: model chip "llama-3.1-8b" #475569 bg #1E2050 rounded 10px 11px
Running card: thin indigo progress bar animated bottom, card border #4F46E5 subtle glow
Failed card: "Retry" button #EF4444 outline 11px bottom-right
A1: Syllabus Parser — llama-3.1-8b — Completed green
A2: Marking Scheme Parser — llama-3.1-8b — Completed green

LAYER 2 — CORE GENERATION:
3 column grid, agents A3-A10:
A3: Course Objective Agent — llama-3.3-70b — Completed
A4: CO Generator — llama-3.3-70b — Completed
A5: CO-PO-PSO Mapper — llama-3.3-70b — Running indigo pulse
A6: Lesson Planner — llama-3.3-70b — Pending
A7: Assignment Generator — llama-3.3-70b — Pending
A8: Assessment Planner — llama-3.3-70b — Pending
A9: Lab Activity Agent — llama-3.3-70b — Pending
A10: Rubric Builder — llama-3.3-70b — Pending

LAYER 3 — SEARCH AND QA:
3 column grid, agents A11-A17:
A11: Research Paper Agent — Tavily — Pending
A12: Industry Mapper — Tavily — Pending
A13: MOOC and VAC Agent — Tavily — Pending
A14: Guest Speaker Finder — Tavily — Pending
A15: Competition Finder — Tavily — Pending
A16: NBA Compliance Checker — mixtral-8x7b — Pending
A17: Document Assembler — python-docx — Pending

PROMPT 12 — /evaluator
Design the NBA Compliance Check screen for PPN. Master layout shell. Pipeline stepper: step 4 Evaluate active.

Page heading "NBA Compliance Check" #F8FAFC 24px. Subtitle "Validating all 14 sections against accreditation criteria" #94A3B8.

TWO COLUMN LAYOUT gap 24px:

LEFT COLUMN:

NBA Criteria Checklist card dark glass, padding 24px:
Heading "Accreditation Criteria" #F8FAFC 15px weight 500, margin-bottom 16px
Checklist rows 44px each divider #1E2050:
icon left 20px (check-circle green / alert-triangle amber / x-circle red) + criterion label #F8FAFC 13px + result chip right small
Items:
✓ Every CO has minimum one PO mapping — Pass green
✓ All 14 sections present and filled — Pass green
✓ Weightages sum to 100 percent — Pass green
✓ Lesson plan covers all module topics — Pass green
⚠ CO statements use correct Bloom's verbs — Warning amber
⚠ Assessment distribution matches marking scheme — Warning amber
✓ Lab practicals mapped to COs — Pass green
✓ CO-PO correlation scores between 1 and 3 — Pass green

CO Coverage row card dark glass below, padding 20px:
Heading "CO Coverage Status" #F8FAFC 14px weight 500
6 chips row with gap 8px:
CO1 green bg #052E16 text #34D399 border #065F46 ✓
CO2 green same
CO3 amber bg #431407 text #FCD34D border #92400E ⚠
CO4 green
CO5 green
CO6 amber ⚠

Bloom's Verb Check card dark glass, padding 20px:
Heading "Bloom's Taxonomy Verb Check" #F8FAFC 14px weight 500
Table rows: CO / Level / Verb Found / Status — 3 column, 11px muted headers
Show CO3 and CO6 as warning rows

Re-run Compliance Check button — outline indigo full width height 44px below left column

RIGHT COLUMN:

Quality Score card dark glass padding 32px:
Circular SVG progress ring 140px, indigo stroke on dark circle, score number center #F8FAFC 40px weight 700, "Quality Score" muted 12px below number
3 metric rows below ring with gap 16px:
Label #94A3B8 13px + horizontal progress bar indigo + percentage #F8FAFC 13px right:
Accuracy — bar 96% width — 96%
Completeness — bar 92% — 92%
Coherence — bar 94% — 94%
All values dynamic not hardcoded.

Issues card dark glass below, padding 20px:
Heading "Issues Found" #F8FAFC 14px + count badge amber
Issue rows: alert-triangle amber icon + issue text #FCD34D 13px + "Fix suggestion:" #94A3B8 12px below each

PROMPT 13 — /review
Design the review screen for PPN. Master layout shell. Pipeline stepper: step 5 Review active.

CASCADE WARNING BANNER — full width between stepper and panels when CO edited:
background #431407, border-bottom 1px solid #92400E, padding 12px 32px:
Left: "⚠ You edited CO3 — 6 sections flagged for re-review" #FCD34D 13px weight 500
Right: "Re-run all affected" indigo solid button small + "Review manually" ghost button small
Hidden by default, shown when CO section saved.

THREE PANEL LAYOUT — full height below stepper and banner:

LEFT PANEL — 240px, background #0C0D24, border-right 1px solid #1E2050, padding 0:
Header: "AAP Sections" #F8FAFC 14px weight 500 padding 16px 20px border-bottom #1E2050 + "9 of 14" #818CF8 12px right
Section rows 44px each, padding 0 20px:
Status dot left 8px circle colored + section name #94A3B8 13px + badge right small
Active: background rgba(79,70,229,0.12), left border 3px #4F46E5, name #F8FAFC
Approved: lock icon right, name #475569
14 sections listed: Course Objectives / Course Outcomes / CO-PO Mapping / CO-PSO Mapping / Learning Outcomes / Lesson Plan / Assignments / Assessment Plan / Lab Practicals / References and Resources / Research Papers / Industry and Internship Map / MOOC VAC Recommendations / NBA Annexure

CENTER PANEL — flex 1, padding 24px, background #080920, scrollable:
Top row: section name #F8FAFC 18px weight 500 left + version dropdown right "V2 — Faculty Edit ▾" ghost button + "Show diff" toggle button outline 12px
Content card dark glass:
If approved: semi-transparent overlay dark rgba(8,9,32,0.7), centered: lock icon 24px + "Section approved" #94A3B8 + "Click to unlock" #4F46E5 link
If editing: rich text editor — toolbar row: Bold, Italic, Underline, Bullet, Numbered, Heading — icon buttons #475569 hover #818CF8, background #0C0D24, border-bottom #1E2050, padding 10px 16px. Editor body: padding 20px, #F8FAFC 14px line-height 1.7, min-height 300px.
Diff view (when toggled): old text red #FCA5A5 with line-through + new text green #6EE7B7, side by side or inline

Below content card:
Instruction textarea: dark glass, placeholder "Tell the agent what to change in plain English..." focus border indigo, 3 rows, full width
Button row gap 10px: "Save as-is" ghost + "Regenerate with my input" solid indigo sparkle icon + "Approve ✓" solid green

RIGHT PANEL — 280px, background #0C0D24, border-left 1px solid #1E2050, padding 20px, scrollable:
Section "METADATA" #475569 uppercase 11px, margin-bottom 16px
CO Tags: "CO Tags" #475569 12px + chips below CO3 CO5 indigo pills
Bloom's Level: chip "L3 — Apply" amber pill
Module: "Module 3 — Fuzzy Inference" #94A3B8 13px
Divider #1E2050 margin 20px 0
Section "HOD COMMENTS" #475569 uppercase 11px
Comment textarea dark glass 4 rows placeholder "Leave a comment for cluster mentor..." focus indigo
"Add Comment" ghost button indigo small below textarea
Comment bubble if exists: avatar initials circle indigo 28px + name #F8FAFC 12px weight 500 + comment text #94A3B8 12px + timestamp #475569 11px