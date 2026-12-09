import { useEffect, useState, type KeyboardEvent } from "react";
import {
  BookOpen,
  BookOpenCheck,
  CheckCircle2,
  ClipboardList,
  FileCheck,
  FileQuestion,
  FileSpreadsheet,
  FolderOpen,
  SlidersHorizontal,
} from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { MOTION_DURATION, usePrefersReducedMotion } from "../../lib/motion";

const DOC_TABS = [
  {
    id: "aap",
    tabLabel: "AAP",
    filename: "AAP.docx",
    title: "Academic Administration Plan (AAP)",
    icon: FileSpreadsheet,
    badge: "12 Sections",
    summary:
      "Complete 12-section institutional course plan formatted into VIT templates with verified academic references.",
    includes: [
      "1.a–1.e Course Outcomes, CO–LO–PI chain, and exact n/N CO–PO–PSO matrix",
      "2.a–2.e Topic pacing plan, teaching methodologies & classroom engagement",
      "4.a–4.p Verified textbooks, papers, competitions & MOOC links with audit flags",
      "5–12 Assessment rubrics, prerequisite gaps & course closure deliverables",
    ],
    previewKind: "rows" as const,
    sampleTitle: "Sample · Section 1.d & 4.a Excerpt",
    sampleRows: [
      { k: "CO1 → PO1 / PO5", v: "4/36 · 1/36" },
      { k: "Textbook Link", v: "Verified · HTTP 200" },
      { k: "Theory MSE : ESE", v: "30 : 50 marks" },
    ],
  },
  {
    id: "handbook",
    tabLabel: "Lecturer Handbook",
    filename: "Lecturer_Handbook.docx",
    title: "Lecturer Handbook / Course Guide",
    icon: BookOpen,
    badge: "Session Guide",
    summary:
      "Classroom facilitation manual aligning session pacing, guided exercises, and private study tasks with module hours.",
    includes: [
      "Session-wise instructional sequence synced to canonical module hours",
      "Active learning prompts & problem-solving walkthroughs per module",
      "Private study assignments aligned to target Bloom cognitive levels",
      "Unified CO–PO reference tables shared identically with AAP",
    ],
    previewKind: "rows" as const,
    sampleTitle: "Sample · Week 4 Facilitation Block",
    sampleRows: [
      { k: "Activity Mode", v: "Think–Pair–Share (20m)" },
      { k: "Mapped Outcomes", v: "LO 2.2 · CO2 · PO2" },
      { k: "Self-Study Tasks", v: "Problem set sheet" },
    ],
  },
  {
    id: "syllabus",
    tabLabel: "Detailed Syllabus",
    filename: "Detailed_Syllabus.docx",
    title: "Detailed Autonomous Syllabus",
    icon: BookOpenCheck,
    badge: "Matched Scheme",
    summary:
      "Institutional syllabus matching confirmed Programme Structure L/T/P hours, credits, topics, and LO–PI outcome tables.",
    includes: [
      "Automatic matching against Programme Structure facts for L/T/P & credits",
      "Module-by-module topic breakdown synchronized to contact hours",
      "Single-source CO–PO & CO–PSO mapping tables built from approved LOs",
      "Practical schedule, evaluation breakdown, and textbook list",
    ],
    previewKind: "rows" as const,
    sampleTitle: "Sample · Programme Structure Sync",
    sampleRows: [
      { k: "Credits & Contact", v: "4 Credits (L3 + P2)" },
      { k: "Module 2 Hours", v: "8 hrs · 6 topics" },
      { k: "Outcome Matrix", v: "CO1–CO6 linked" },
    ],
  },
  {
    id: "qp-studio",
    tabLabel: "Question Paper Studio",
    filename: "Paper + Audit ZIP",
    title: "Question Paper Studio (Custom Paper + Audit)",
    icon: SlidersHorizontal,
    badge: "6 Question Styles",
    summary:
      "Configure MSE/ESE blueprints across 6 question styles, balance Bloom levels and marks per module, and export your Question Paper paired with its synchronized Audit.",
    includes: [
      "Mix styles cleanly: theory, numerical, derivation, real-world, application, thought-provoking",
      "Real-time marks balance check and Bloom level spread (L1–L6)",
      "Edit, regenerate, reorder, or ground questions in your course materials",
      "Synchronized Question Paper Audit (Parts A1/A2/B) rebuilt from your paper",
    ],
    previewKind: "studio" as const,
    sampleTitle: "Sample · Question Paper Studio Blueprint",
    sampleRows: [],
  },
  {
    id: "assignments",
    tabLabel: "Personalised Assignments",
    filename: "Sheet + ZIP + Excel",
    title: "Personalised Assignment Generator",
    icon: ClipboardList,
    badge: "Unique Per Student",
    summary:
      "Generate one coherent assignment batch where every student receives a distinct combination of topic, application domain, and constraint — with zero accidental repeats.",
    includes: [
      "Assigns each student a distinct combination across chosen modules & topics",
      "Design-time & coherence validators verify compatible, non-contradictory bundles",
      "Shared DAV-style Master Assignment Sheet with full Personalisation Bank table",
      "3 ready exports: Assignment Sheet (Word), Individual Student Sheets (ZIP), Student Table (Excel)",
    ],
    previewKind: "assignments" as const,
    sampleTitle: "Sample · Cohort Allocation Preview",
    sampleRows: [],
  },
];

const STUDIO_STYLES = [
  { name: "Theory", bloom: "Understand", marks: 6 },
  { name: "Numerical", bloom: "Apply", marks: 8 },
  { name: "Derivation", bloom: "Analyze", marks: 6 },
  { name: "Real-world", bloom: "Apply", marks: 5 },
  { name: "Application", bloom: "Apply", marks: 3 },
  { name: "Thought-provoking", bloom: "Evaluate", marks: 2 },
];

const ASSIGNMENT_ROWS = [
  { id: "Div1-01", topic: "Tokenisation", domain: "Medical Abstracts", constraint: "Max 2 passes" },
  { id: "Div1-02", topic: "N-gram Smoothing", domain: "Legal Contracts", constraint: "Zero external corpus" },
  { id: "Div1-03", topic: "POS Tagging", domain: "News Archives", constraint: "Fixed Viterbi beam" },
];

function StudioAnimatedPreview({ tick, reduced }: { tick: number; reduced: boolean }) {
  const T = useTheme();
  const activeCount = reduced ? STUDIO_STYLES.length : Math.min(STUDIO_STYLES.length, (tick % (STUDIO_STYLES.length + 1)) + 1);
  const currentMarks = STUDIO_STYLES.slice(0, activeCount).reduce((s, r) => s + r.marks, 0);
  const pct = Math.round((currentMarks / 30) * 100);
  const showSideBySide = reduced || tick % 6 >= 3;

  return (
    <div
      className="rounded-xl border overflow-hidden space-y-0"
      style={{ background: T.surfaceSunken, borderColor: T.border }}
    >
      <div
        className="px-4 py-2.5 border-b flex items-center justify-between text-xs font-mono"
        style={{ borderColor: T.border, color: T.textMuted }}
      >
        <span>Sample · Blueprint &amp; Audit Sync</span>
        <span
          className="px-2 py-0.5 rounded font-sans text-[11px] font-semibold"
          style={{ background: T.status.info.bg, color: T.status.info.text }}
        >
          Sample
        </span>
      </div>

      <div className="p-4 space-y-3">
        {/* Question-style chips */}
        <div className="flex flex-wrap gap-1.5">
          {STUDIO_STYLES.map((st, i) => {
            const lit = i < activeCount;
            return (
              <span
                key={st.name}
                className="px-2 py-1 rounded-md border text-[11px] font-medium transition-colors"
                style={{
                  background: lit ? T.navActiveBg : T.surface,
                  borderColor: lit ? T.accentBorder : T.border,
                  color: lit ? T.textAccent : T.textMuted,
                }}
              >
                {st.name} ({st.marks}m)
              </span>
            );
          })}
        </div>

        {/* Bloom + Marks balance bar */}
        <div className="space-y-1 text-xs">
          <div className="flex items-center justify-between font-mono text-[11px]">
            <span style={{ color: T.textSecondary }}>Bloom &amp; Marks Balance</span>
            <span className="font-bold tabular-nums" style={{ color: T.text }}>
              {currentMarks} / 30 marks ({pct}%)
            </span>
          </div>
          <div className="h-2 rounded-full overflow-hidden border" style={{ background: T.surface, borderColor: T.border }}>
            <div
              className="h-full rounded-full"
              style={{
                width: `${pct}%`,
                background: T.accent,
                transition: reduced ? "none" : "width 280ms ease",
              }}
            />
          </div>
        </div>

        {/* Paper + Audit side-by-side */}
        <div className="grid grid-cols-2 gap-2 pt-1">
          {[
            { icon: FileQuestion, title: "Question Paper", sub: "MSE · Styled Qs" },
            { icon: FileCheck, title: "QP Audit", sub: "Parts A1 / A2 / B" },
          ].map((box) => {
            const BIcon = box.icon;
            return (
              <div
                key={box.title}
                className="p-2.5 rounded-lg border flex items-center gap-2 transition-opacity"
                style={{
                  background: T.surface,
                  borderColor: showSideBySide ? T.status.success.border : T.border,
                  opacity: showSideBySide ? 1 : 0.45,
                }}
              >
                <BIcon className="w-4 h-4 shrink-0" style={{ color: T.status.success.text }} aria-hidden="true" />
                <div className="min-w-0">
                  <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                    {box.title}
                  </div>
                  <div className="text-[10px] truncate" style={{ color: T.textMuted }}>
                    {box.sub}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function AssignmentAnimatedPreview({ tick, reduced }: { tick: number; reduced: boolean }) {
  const T = useTheme();
  const visibleRows = reduced ? ASSIGNMENT_ROWS.length : (tick % (ASSIGNMENT_ROWS.length + 1)) + 1;

  return (
    <div
      className="rounded-xl border overflow-hidden"
      style={{ background: T.surfaceSunken, borderColor: T.border }}
    >
      <div
        className="px-4 py-2.5 border-b flex items-center justify-between text-xs font-mono"
        style={{ borderColor: T.border, color: T.textMuted }}
      >
        <span>Sample · Per-Student Bundles</span>
        <div className="flex items-center gap-1.5">
          <span
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded font-sans text-[11px] font-semibold"
            style={{ background: T.status.success.bg, color: T.status.success.text }}
          >
            <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
            No repeats
          </span>
          <span
            className="px-2 py-0.5 rounded font-sans text-[11px] font-semibold"
            style={{ background: T.status.info.bg, color: T.status.info.text }}
          >
            Sample
          </span>
        </div>
      </div>

      <div className="p-3.5 space-y-3">
        <div className="overflow-x-auto rounded-lg border" style={{ borderColor: T.border, background: T.surface }}>
          <table className="w-full text-left border-collapse text-[11px]">
            <thead>
              <tr style={{ background: T.surfaceSunken, borderBottom: `1px solid ${T.border}`, color: T.textSecondary }}>
                <th className="px-2.5 py-1.5 font-semibold">Student</th>
                <th className="px-2.5 py-1.5 font-semibold">Topic</th>
                <th className="px-2.5 py-1.5 font-semibold">Domain</th>
                <th className="px-2.5 py-1.5 font-semibold">Constraint</th>
              </tr>
            </thead>
            <tbody>
              {ASSIGNMENT_ROWS.map((r, i) => {
                const shown = i < visibleRows;
                return (
                  <tr
                    key={r.id}
                    style={{
                      borderBottom: i < ASSIGNMENT_ROWS.length - 1 ? `1px solid ${T.divider}` : "none",
                      opacity: shown ? 1 : 0.35,
                    }}
                  >
                    <td className="px-2.5 py-1.5 font-mono font-semibold" style={{ color: T.textAccent }}>
                      {r.id}
                    </td>
                    <td className="px-2.5 py-1.5" style={{ color: T.text }}>{r.topic}</td>
                    <td className="px-2.5 py-1.5" style={{ color: T.textSecondary }}>{r.domain}</td>
                    <td className="px-2.5 py-1.5 font-mono" style={{ color: T.textMuted }}>{r.constraint}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Three output cards */}
        <div className="grid grid-cols-3 gap-2 text-center text-[11px]">
          {[
            "Assignment Sheet (Word)",
            "Student Files (ZIP)",
            "Student Table (Excel)",
          ].map((out) => (
            <div
              key={out}
              className="px-2 py-2 rounded-lg border font-medium"
              style={{
                background: T.surface,
                borderColor: T.accentBorder,
                color: T.text,
              }}
            >
              {out}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function DocumentTabsSection() {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const [activeId, setActiveId] = useState(DOC_TABS[0].id);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (reducedMotion || (activeId !== "qp-studio" && activeId !== "assignments")) return;
    const id = window.setInterval(() => {
      if (!document.hidden) setTick((t) => t + 1);
    }, 950);
    return () => window.clearInterval(id);
  }, [activeId, reducedMotion]);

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
            <span>Documents &amp; interactive studios</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-bold tracking-tight" style={{ color: T.text }}>
            From one syllabus to everything you teach
          </h2>
          <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
            Explore institutional documents alongside Question Paper Studio and Personalised Assignments built from the same syllabus core.
          </p>
        </div>

        {/* Folder-style Tab Bar */}
        <div
          role="tablist"
          aria-label="CourseCraft deliverables and studios"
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
                <span>{tab.tabLabel}</span>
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
          className="rounded-2xl border p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-[1.1fr_0.9fr] gap-8 items-start"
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

          {active.previewKind === "studio" ? (
            <StudioAnimatedPreview tick={tick} reduced={reducedMotion} />
          ) : active.previewKind === "assignments" ? (
            <AssignmentAnimatedPreview tick={tick} reduced={reducedMotion} />
          ) : (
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
          )}
        </div>
      </div>
    </section>
  );
}
