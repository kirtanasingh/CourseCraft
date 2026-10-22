 /assembly
Design the assembly screen for PPN. Master layout shell. Pipeline stepper: step 6 Assembly active.

Page heading "Assembling Your Documents" #F8FAFC 24px. Subtitle "Compiling all 14 approved sections into final files" #94A3B8.

TWO COLUMN LAYOUT gap 24px:

LEFT COLUMN — 60%:
Assembly steps card dark glass padding 24px:
Heading "Assembly Progress" #F8FAFC 15px weight 500 margin-bottom 20px
6 step rows 56px each divider #1E2050:
Row: step number circle 28px left (indigo filled checkmark / indigo spinner / gray outline) + title #F8FAFC 14px weight 500 + subtitle #94A3B8 12px + status right

Step 1: Merging all 14 approved sections — Completed green
Step 2: Generating CO-PO mapping tables — Completed green
Step 3: Building lesson plan Excel workbook — Active indigo spinner
Step 4: Creating NBA annexure document — Pending gray
Step 5: Compiling full AAP DOCX with formatting — Pending gray
Step 6: Creating final ZIP bundle — Pending gray

Progress bar 4px indigo fill animated full width below steps
"Estimated 45 seconds remaining" #475569 12px right aligned below bar

RIGHT COLUMN — 40%:
Output preview card dark glass padding 24px:
Heading "Output Files" #F8FAFC 15px weight 500 margin-bottom 16px
3 file rows 64px each divider #1E2050:
File icon colored circle 40px + file name #F8FAFC 14px weight 500 + details #94A3B8 12px + size chip gray + status chip right

File 1: document icon indigo circle, "AAP_SoftComputing_2026.docx", "Full Academic Administration Plan", "1.2 MB", "Generating..." indigo
File 2: table icon green circle, "LessonPlan_SoftComputing.xlsx", "30-lecture weekly plan with CO mapping", "340 KB", "Queued" gray
File 3: archive icon gray circle, "PPN_Complete_Bundle.zip", "All documents in one bundle", "—", "Queued" gray

Auto-navigates to output after completion. Brief full-screen indigo flash transition.

PROMPT 15 — /output
Design the output success screen for PPN. Master layout shell. Pipeline stepper: all 7 steps filled indigo checkmarks completed.

SUCCESS HEADER — dark glass card centered padding 40px margin-bottom 24px:
Large checkmark circle: 80px, border 2px solid #10B981, background rgba(16,185,129,0.1), checkmark icon #10B981 40px inside. Subtle green glow box-shadow.
"AAP Generated Successfully" #F8FAFC 28px weight 600 centered margin-top 20px
"Your complete NBA-compliant Academic Administration Plan is ready to download" #94A3B8 16px centered

NBA COMPLIANCE BADGE — prominent, full width below or inside header card:
Large badge centered: shield-check icon #34D399 32px + "NBA COMPLIANT" #34D399 20px weight 600 + "PASS" inside green pill. Background rgba(5,46,22,0.6) border #065F46. OR red version for fail. This is the most eye-catching element.

METRIC CARDS ROW — 4 dark glass equal width:
14/14 Sections indigo / 98% CO Coverage indigo / Quality Score dynamic indigo / Time Saved Xh vs 40h green
Same icon style as dashboard cards.

DOWNLOAD SECTION — 3 cards row dark glass each padding 24px:
Card 1: file-text icon indigo 32px, "Full AAP Document" #F8FAFC 15px weight 500, "DOCX · 24 pages · 1.2 MB" #94A3B8 12px, "Download" solid indigo button full width margin-top 16px
Card 2: table icon green 32px, "Lesson Plan" #F8FAFC 15px weight 500, "XLSX · 8 sheets · 340 KB" #94A3B8, "Download" solid green outline button
Card 3: archive icon #818CF8 32px, "Complete Bundle" #F8FAFC 15px weight 500, "ZIP · All files · 2.1 MB" #94A3B8, "Download" ghost button

SHARE CARD — dark glass full width padding 20px:
Left: share-2 icon indigo + "Share with Cluster Mentor" #F8FAFC 14px weight 500 + "Prof. Suja Jaychandran" #94A3B8 12px auto-filled
Right: "Send Notification" outline indigo button
"Usage details omitted" #475569 12px centered below

GENERATION SUMMARY CARD — dark glass padding 24px:
Heading "Generation Summary" #F8FAFC 14px weight 500
2 column grid muted labels and white values:
Started: timestamp / Completed: timestamp / Duration: X minutes / Agents Used: 17 / Model: llama-3.3-70b / Faculty Edits: 2 sections / Sections: 14 of 14

NBA CHECKLIST CARD — dark glass padding 24px:
Heading "NBA Compliance Checklist" #F8FAFC 14px weight 500
5 rows: check-circle green icon + criterion label #F8FAFC 13px, all green

PROMPT 16 — /analytics
Design the analytics screen for PPN. Master layout shell. Page title: "Faculty Analytics".

Top row: page heading left + date range selector ghost button right "This Semester ▾"

KPI CARDS — 6 cards in 2 rows of 3, dark glass:
Row 1:
Total AAPs Generated — chart-bar indigo, number large white, small "+2 this month" green trend chip
NBA Pass Rate — shield indigo, percentage green, trend chip
Average CO Coverage — target indigo, percentage indigo, trend chip
Row 2:
Average Quality Score — star indigo, score /100 indigo
Course efficiency summary — indigo score, concise trend text
Courses This Semester — book indigo, count indigo

CHARTS ROW — 2 dark glass cards side by side:
Left: "CO Coverage by Course Outcome" heading
Recharts BarChart dark themed: bars CO1-CO6 in #4F46E5 indigo, dark grid lines #1E2050, white axis labels 12px, tooltip dark glass on hover, chart background transparent
Right: "Bloom's Taxonomy Distribution" heading
Recharts BarChart: bars L1-L6 gradient from #4F46E5 to #818CF8, same dark styling
Both charts height 240px.

CO DISTRIBUTION CARD — dark glass padding 24px below left chart:
Heading "CO Attainment Distribution" #F8FAFC 14px weight 500
6 rows each CO:
CO label muted 12px left + horizontal progress bar center indigo fill + percentage #F8FAFC 12px right
CO3 and CO6 bars amber color with warning icon if below 75%

QUALITY REPORT CARD — dark glass padding 24px below right chart:
Heading "Quality Report" #F8FAFC 14px weight 500
3 sections with 3px left accent border, padding-left 12px, margin-bottom 16px:
Strengths: #065F46 left border, "Strengths" #34D399 12px uppercase, bullet points #94A3B8 13px
Improvements: #92400E left border, "Areas for Improvement" #FCD34D, bullet points
Recommendations: #3730A3 left border, "Recommendations" #818CF8, bullet points

TIME ANALYSIS CARD — dark glass full width padding 28px:
Heading "Time Saved Analysis" #F8FAFC 15px weight 500
Three columns centered with dividers:
"Traditional Method" #94A3B8 12px + "40h" #F87171 48px weight 700 + "per course manual" muted
"VS" muted 16px center
"PPN Generated" #94A3B8 12px + dynamic hours #4F46E5 48px weight 700 + "per course with AI" muted
Right: large green "Xh Saved" #34D399 36px weight 600 + "per course on average" muted below
Note: all values dynamic based on actual usage data.