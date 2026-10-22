/settings
Design the settings page for PPN. Master layout shell. Page title: "Settings".

Single wide dark glass card, padding 32px:

Top: avatar circle 72px indigo background white initials large, below: "Prof. Shashikant Mahajan" #F8FAFC 18px, "Change Photo" link #4F46E5 13px below avatar. All centered or left aligned.

FORM — 2 column grid gap 20px, margin-top 32px:
All dark input style from design system.

Left column:
Full Name — label "FULL NAME" muted uppercase 11px, input pre-filled
Employee ID — input pre-filled
Department — dropdown
Program — dropdown
Division — dropdown 1, 2, A, B etc

Right column:
University Name — input pre-filled "Vidyalankar Institute of Technology"
Email — input read-only, lock icon right, slightly dimmed
Office Hours — two time pickers side by side "From" and "To" with clock icon
Cluster Mentor Name — input

CHANGE PASSWORD SECTION — below form, divider #1E2050 above, padding-top 24px:
"Change Password" heading #F8FAFC 15px weight 500 + chevron-down to expand, collapsed by default
Expanded: Current Password / New Password / Confirm New Password — dark input fields, Update Password button outline indigo

"Save Changes" button solid indigo full width height 48px at bottom, margin-top 32px
Below button: "Last saved: 23 Jan 2026 at 2:34 PM" #475569 12px centered

PROMPT 9 — /upload
Design the upload screen for PPN. Master layout shell. Pipeline stepper shown below header: step 1 Upload active (lavender pulse), steps 2-7 pending gray.

Page heading "Start New Course" #F8FAFC 24px weight 600. Subtitle "Upload your documents to begin AAP generation" #94A3B8.

CLONE OPTION — full width card dark glass subtle, padding 16px, margin-bottom 24px:
copy icon indigo left + "Clone from a previous course" #F8FAFC 14px weight 500 + "Skip uploading and update an existing AAP" #94A3B8 12px + "Browse Courses →" indigo link right

UPLOAD ZONES ROW — two zones side by side, equal width, gap 20px, margin-bottom 32px:
Each zone: dark glass card, dashed border 1.5px #4F46E5, border-radius 14px, height 200px, centered content:
upload-cloud icon indigo 40px
Zone title #F8FAFC 16px weight 500 — "Course Syllabus" left, "Marking Scheme" right
"Drop PDF here or click to browse" #94A3B8 14px
"PDF, DOC, DOCX · Max 10MB" #475569 12px
Uploaded state: file icon indigo, filename #F8FAFC, filesize muted, X remove button top-right of card, border becomes solid #4F46E5, subtle green tint

COURSE INFO FORM — dark glass card, padding 28px:
Heading "Course Information" #F8FAFC 16px weight 500, margin-bottom 20px
2 column grid dark inputs:
Full width: Course Name
Col 1: Course Code / Semester dropdown / Teaching Hours per Week / Program dropdown (INFT/COMPS/IT/EXTC/ETRX)
Col 2: Academic Year / Credits / Prerequisites textarea
Auto-filled read-only row below with lock icon and dimmed style: Faculty Name + Department

GENERATE BUTTON — full width, height 52px, solid indigo, margin-top 24px:
Sparkle icon + "Generate AAP with 17 AI Agents"
Disabled state: background #1E2050, text #475569, cursor not-allowed
Active state: indigo with hover glow

PROMPT 10 — /processing
Design the processing screen for PPN. Master layout shell. Pipeline stepper: step 2 Process active lavender pulse.

Page heading "Processing Your Documents" #F8FAFC 24px. Subtitle "Preparing knowledge base for AI agents" #94A3B8.

TWO COLUMN LAYOUT:

LEFT COLUMN — 55% width:
Pipeline stages card dark glass, padding 24px:
Heading "Pipeline Stages" #F8FAFC 15px weight 500, margin-bottom 20px
4 stage rows, 64px each, separated by #1E2050 dividers:
Row layout: icon circle 40px left + title and subtitle center + status right
Stage 1 Document Upload: green checkmark circle, "Document Upload" #F8FAFC 14px weight 500, "Syllabus and marking scheme received" #94A3B8 12px, "Completed" green badge
Stage 2 PDF Extraction: indigo left accent bar 3px, spinning loader indigo 20px, "PDF Extraction and NLP Cleaning" #F8FAFC active, "Extracting text using PyMuPDF and spaCy" #94A3B8, "Processing..." indigo badge with pulse
Stage 3 RAG Indexing: gray pending circle, "RAG Indexing and Vector Embedding" #475569, "Building knowledge base in pgvector" #475569 12px, "Pending" gray badge
Stage 4 Agent Preparation: same gray pending style, "Agent Preparation and Context Loading" #475569

Progress bar below stages: thin 4px height, indigo fill animated, full card width, percentage label right #94A3B8 12px

RIGHT COLUMN — 45% width:
System log card dark glass full height, padding 0:
Header: "System Log" #94A3B8 12px uppercase padding 16px border-bottom #1E2050, "Clear" ghost tiny right
Log body: background #050614, padding 16px, font JetBrains Mono 12px, scrollable, line-height 1.8:
Each line: timestamp #475569 + space + tag + space + message
Tag colors: [INFO] #60A5FA / [SUCCESS] #34D399 / [PROCESS] #818CF8 / [ERROR] #F87171
Example entries visible:
[14:32:01] [INFO] Document upload received — 2 files
[14:32:03] [SUCCESS] Syllabus PDF validated — 8 pages
[14:32:05] [PROCESS] Starting NLP text extraction...
[14:32:08] [INFO] Chunking syllabus into 47 segments
[14:32:11] [PROCESS] Generating embeddings via pgvector...
New entries fade in from bottom.

Bottom bar: "Auto-navigating to Agent Processing in 9 seconds..." #475569 12px centered, countdown number indigo weight 600