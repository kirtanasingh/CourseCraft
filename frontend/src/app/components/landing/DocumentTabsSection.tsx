import { useState, type KeyboardEvent } from "react";
import { BookOpen, BookOpenCheck, CheckCircle2, FileCheck, FileQuestion, FileSpreadsheet, FolderOpen } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { MOTION_DURATION, usePrefersReducedMotion } from "../../lib/motion";

const DOC_TABS = [
  {
    id: "aap",
    filename: "AAP.docx",
    title: "Academic Administration Plan",
    icon: FileSpreadsheet,
    badge: "12 Sections",
    summary:
      "Complete 12-section course administration manual structured into institutional templates with verified external references.",
    includes: [
      "1.a–1.e Course Outcomes, CO–LO–PI chain, and exact n/N CO–PO–PSO matrix",
      "2.a–2.e Topic pacing plan, teaching methodologies & active classroom engagement",
      "4.a–4.p Verified textbooks, MOOCs, papers & industry links with audit flags",
      "5–12 Assessment rubrics, prerequisite gaps, & course closure deliverables",
    ],
    sampleTitle: "Sample · Section 1.d & 4.a Excerpt",
    sampleRows: [
      { k: "CO1 → PO1 / PO5", v: "4/36 · 1/36" },
      { k: "Textbook Link", v: "Verified · HTTP 200" },
      { k: "Theory MSE : ESE", v: "30 : 50 marks" },
    ],
  },
  {
    id: "syllabus",
    filename: "Detailed_Syllabus.docx",
    title: "Detailed Autonomous Syllabus",
    icon: BookOpenCheck,
    badge: "Matched Scheme",
    summary:
      "Authoritative syllabus document matching credits, lecture/practical hours, module topics, and LO-PI outcome tables.",
    includes: [
      "Automatic matching against Programme Structure facts for L/T/P & credits",
      "Module-by-module topic breakdown synced to canonical module hours",
      "Shared single-source-of-truth CO–PO & CO–PSO mapping tables",
      "Practical list, self-study expectations, and reference bibliography",
    ],
    sampleTitle: "Sample · Module Structure Sync",
    sampleRows: [
      { k: "Credits & Contact", v: "4 Credits (L3 + P2)" },
      { k: "Module 2 Hours", v: "8 hrs · 6 topics" },
      { k: "Derived Mapping", v: "36 LOs mapped 100%" },
    ],
  },
  {
    id: "handbook",
    filename: "Lecturer_Handbook.docx",
    title: "Lecturer Handbook / Guide",
    icon: BookOpen,
    badge: "Session Guide",
    summary:
      "Practical classroom facilitation handbook aligning session pacing, discussion prompts, and tutorial exercises to every CO.",
    includes: [
      "Session-wise instructional sequence mapped to module hours",
      "Guided classroom activities & problem-solving walkthroughs",
      "Private study assignments aligned to Bloom progression",
      "Unified CO–PO reference tables shared identically with AAP",
    ],
    sampleTitle: "Sample · Week 4 Facilitation Block",
    sampleRows: [
      { k: "Activity Mode", v: "Think–Pair–Share (20m)" },
      { k: "Mapped Outcomes", v: "LO 2.2 · CO2 · PO2" },
      { k: "Self-Study Hours", v: "2 hrs problem sheet" },
    ],
  },
  {
    id: "audit",
    filename: "Question_Paper_Audit.docx",
    title: "Question Paper Audit",
    icon: FileCheck,
    badge: "Compliance Check",
    summary:
      "Automated Parts A1, A2, and B compliance workbook rebuilt cleanly from the latest saved Question Paper version.",
    includes: [
      "Part A1: Module-wise marks split vs teaching hours target check",
      "Part A2: Bloom taxonomy level distribution across L1–L6",
      "Part B: Question-by-question CO, module, marks & rigor trace",
      "Always synced dynamically when questions are edited or re-ordered",
    ],
    sampleTitle: "Sample · Part A2 Bloom Summary",
    sampleRows: [
      { k: "Remember + Understand", v: "35% (Target ~30%)" },
      { k: "Apply + Analyze", v: "45% (Target ~40%)" },
      { k: "Evaluate / Create", v: "20% (Checked OK)" },
    ],
  },
  {
    id: "qp",
    filename: "Question_Paper.docx",
    title: "Finalized Question Paper",
    icon: FileQuestion,
    badge: "MSE / ESE Ready",
    summary:
      "Institutional MSE/ESE paper with structured choices, CO tags, Bloom labels, and optional bundled Paper + Audit ZIP.",
    includes: [
      "Configurable styles: Theory, Numerical, Derivation, Application, Case",
      "Grounded directly in uploaded reference books & approved module syllabus",
      "Inline editing, regeneration, and marks reconciliation in Question Paper Studio",
      "Export solo DOCX or combined Question Paper + Audit ZIP bundle",
    ],
    sampleTitle: "Sample · Section B Question Trace",
    sampleRows: [
      { k: "Q3 (a) [CO3 · Apply]", v: "6 Marks · Numerical" },
      { k: "Q3 (b) [CO4 · Analyze]", v: "4 Marks · Real-world" },
      { k: "Total MSE Weight", v: "30 Marks Verified" },
    ],
  },
];

export function DocumentTabsSection() {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const [activeId, setActiveId] = useState(DOC_TABS[0].id);

  const activeIndex = Math.max(0, DOC_TABS.findIndex((d) => d.id === activeId));
  const active = DOC_TABS[activeIndex];
  const Icon = active.icon;

  const onTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      setActiveId(DOC_TABS[(idx + 1) % DOC_TABS.length].id);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setActiveId(DOC_TABS[(idx - 1 + DOC_TABS.length) % DOC_TABS.length].id);
    }
  };

  return (
    <section
      id="documents"
      className="relative z-10 py-20 px-4 sm:px-6 lg:px-8 border-t"
      style={{ borderColor: T.border }}
    >
      <div className="max-w-6xl mx-auto space-y-8">
        <div className="max-w-2xl space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest" style={{ color: T.textAccent }}>
            <FolderOpen className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Five documents, one upload</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-bold tracking-tight" style={{ color: T.text }}>
            Every institutional deliverable, synchronized from the same core
          </h2>
          <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
            Switch tabs below to inspect each DOCX artifact, its structured sections, and representative sample checks.
          </p>
        </div>

        {/* Folder-style Tab Bar */}
        <div
          role="tablist"
          aria-label="CourseCraft generated documents"
          className="flex flex-wrap gap-2 border-b pb-3"
          style={{ borderColor: T.border }}
        >
          {DOC_TABS.map((tab, idx) => {
            const TabIcon = tab.icon;
            const isSelected = tab.id === active.id;
            return (
              <button
                key={tab.id}
                role="tab"
                id={`doc-tab-${tab.id}`}
                aria-selected={isSelected}
                aria-controls={`doc-panel-${tab.id}`}
                tabIndex={isSelected ? 0 : -1}
                onClick={() => setActiveId(tab.id)}
                onKeyDown={(e) => onTabKeyDown(e, idx)}
                className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl border text-xs sm:text-sm font-medium cursor-pointer transition-colors"
                style={{
                  background: isSelected ? T.navActiveBg : T.surface,
                  borderColor: isSelected ? T.accent : T.border,
                  color: isSelected ? T.textAccent : T.textSecondary,
                  boxShadow: isSelected ? "var(--shadow-sm)" : "none",
                }}
              >
                <TabIcon className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span className="font-mono">{tab.filename}</span>
              </button>
            );
          })}
        </div>

        {/* Cross-fading Folder Tab Panel */}
        <div
          key={active.id}
          role="tabpanel"
          id={`doc-panel-${active.id}`}
          aria-labelledby={`doc-tab-${active.id}`}
          className="rounded-2xl border p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-[1.2fr_0.8fr] gap-8 items-start"
          style={{
            background: T.surface,
            borderColor: T.border,
            boxShadow: "var(--shadow-md)",
            animation: reducedMotion ? "none" : `cc-fade-in ${MOTION_DURATION.normal}ms cubic-bezier(0.22, 1, 0.36, 1)`,
          }}
        >
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <span
                className="w-10 h-10 rounded-xl border flex items-center justify-center"
                style={{ background: T.navActiveBg, borderColor: T.accentBorder }}
              >
                <Icon className="w-5 h-5" style={{ color: T.accent }} aria-hidden="true" />
              </span>
              <div>
                <h3 className="text-xl font-bold" style={{ color: T.text }}>
                  {active.title}
                </h3>
                <span className="font-mono text-xs" style={{ color: T.textMuted }}>
                  {active.filename} · {active.badge}
                </span>
              </div>
            </div>

            <p className="text-sm sm:text-base leading-relaxed" style={{ color: T.textSecondary }}>
              {active.summary}
            </p>

            <ul className="space-y-2.5 pt-1">
              {active.includes.map((item) => (
                <li key={item} className="flex items-start gap-2.5 text-sm" style={{ color: T.text }}>
                  <CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0" style={{ color: T.status.success.text }} aria-hidden="true" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>

          {/* Annotated Sample Preview Card */}
          <div
            className="rounded-xl border overflow-hidden"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
          >
            <div
              className="px-4 py-2.5 border-b flex items-center justify-between text-xs font-mono"
              style={{ borderColor: T.border, color: T.textMuted }}
            >
              <span>{active.sampleTitle}</span>
              <span
                className="px-2 py-0.5 rounded font-sans text-[11px] font-semibold"
                style={{ background: T.status.info.bg, color: T.status.info.text }}
              >
                Sample
              </span>
            </div>
            <div className="divide-y" style={{ borderColor: T.divider }}>
              {active.sampleRows.map((r) => (
                <div
                  key={r.k}
                  className="px-4 py-3 flex items-center justify-between gap-3 text-xs sm:text-sm"
                  style={{ borderColor: T.divider }}
                >
                  <span style={{ color: T.textSecondary }}>{r.k}</span>
                  <span className="font-mono font-semibold" style={{ color: T.text }}>
                    {r.v}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
