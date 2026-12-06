import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  ArrowRight,
  BookOpen,
  BookOpenCheck,
  CheckCircle2,
  ClipboardCheck,
  FileCheck,
  FileQuestion,
  FileSpreadsheet,
  FileText,
  Layers,
  Lock,
  Mail,
  Menu,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  UploadCloud,
  X,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { usePrefersReducedMotion } from "../lib/motion";
import { RevealOnScroll } from "../components/ui/Motion";
import { Card } from "../components/ThemeComponents";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "../components/ui/accordion";

const NAV_LINKS = [
  { href: "#how-it-works", label: "How it works" },
  { href: "#features", label: "Features" },
  { href: "#documents", label: "Documents" },
  { href: "#faq", label: "FAQ" },
];

const HOW_IT_WORKS = [
  {
    step: "01",
    icon: UploadCloud,
    title: "Upload your syllabus or Programme Structure PDF",
    description:
      "Import official scheme tables or paste module topics. CourseCraft extracts L/T/P hours, credits, MSE/ESE marks, and CO structures.",
  },
  {
    step: "02",
    icon: Sparkles,
    title: "Run multi-agent drafting & academic verification",
    description:
      "Specialized agents draft your CO-PO mapping, lesson plan, research/industry linkages, and handbook while validating citations.",
  },
  {
    step: "03",
    icon: ClipboardCheck,
    title: "Edit sections, build question papers & approve",
    description:
      "Inspect every section side-by-side, approve the 5-document gate, and customize MSE/ESE question papers with real-time Bloom audits.",
  },
  {
    step: "04",
    icon: ShieldCheck,
    title: "Complete cluster mentor review & export DOCX",
    description:
      "Submit frozen snapshots to your subject cluster mentor, resolve comments, and download formatted submission-ready Word bundles.",
  },
];

const FEATURES = [
  {
    icon: FileText,
    title: "Official VIT Template Output",
    description:
      "Exports DOCX files structured directly into VIT reference templates across AAP, Detailed Syllabus, Handbook, Question Paper, and Audit.",
  },
  {
    icon: CheckCircle2,
    title: "Verified Marks & Hour Arithmetic",
    description:
      "Checks confirmed Programme Structure credits, L/T/P contact hours, and 30:40:30 Bloom difficulty splits deterministically.",
  },
  {
    icon: Layers,
    title: "Cross-Checked Course Sources",
    description:
      "Verifies recommended textbooks, papers, and MOOCs against open catalogues with fallbacks and transparent verification flags.",
  },
  {
    icon: FileQuestion,
    title: "Synchronized Paper + Audit",
    description:
      "Customize questions, marks, modules, and COs in Question Paper Studio — downloaded Audits always build from your latest saved version.",
  },
  {
    icon: Lock,
    title: "5-Document Faculty Approval Gate",
    description:
      "Track approval state per document and cascade-check linked sections when foundational COs or hours change.",
  },
  {
    icon: ShieldCheck,
    title: "Cluster Mentor Snapshot Reviews",
    description:
      "Freeze versioned submissions for Cluster Mentors with rubric ratings, per-section comments, and downloadable review reports.",
  },
];

const DOCUMENTS = [
  {
    number: "01",
    icon: FileSpreadsheet,
    name: "Academic Administration Plan (AAP)",
    file: "AAP.docx",
    description:
      "Full 12-section institutional course plan covering lesson planning, CO-PO-PSO attainment matrices, industry mapping, and assessment rubrics.",
  },
  {
    number: "02",
    icon: BookOpenCheck,
    name: "Detailed Autonomous Syllabus",
    file: "Detailed_Syllabus.docx",
    description:
      "Structured module outcomes, hour distribution, verified textbooks and references, practical lists, and CO-LO-PO mapping tables.",
  },
  {
    number: "03",
    icon: BookOpen,
    name: "Lecturer Guide / Course Handbook",
    file: "Lecturer_Handbook.docx",
    description:
      "Teaching facilitation manual with session pacing, pedagogical strategies, classroom activities, and private study assignments.",
  },
  {
    number: "04",
    icon: FileCheck,
    name: "Question Paper Audit",
    file: "Question_Paper_Audit.docx",
    description:
      "Question-by-question CO, module, and Bloom level breakdown alongside Parts A1/A2/B compliance totals built live from saved papers.",
  },
  {
    number: "05",
    icon: FileQuestion,
    name: "Finalized Question Paper",
    file: "Question_Paper.docx",
    description:
      "Formatted MSE/ESE examination paper with choice rules, marks columns, and CO tags — downloadable solo or zipped with its Audit.",
  },
];

const FAQS = [
  {
    q: "What inputs do I need to start preparing a course?",
    a: "Start by uploading your Programme Structure PDF or course syllabus in PDF, DOCX, or plain text. For Question Paper Studio, you can also attach reference textbooks or lecture notes to generate grounded questions.",
  },
  {
    q: "Can I edit AI-drafted content before exporting DOCX files?",
    a: "Yes. Every section across Mapping, AAP, Detailed Syllabus, Lecturer Handbook, and Question Paper Audit is editable in the Review workspace, and Question Paper Studio lets you edit, regenerate, add, or reorder questions at any time.",
  },
  {
    q: "Does the Question Paper Audit update after I customize questions?",
    a: "Yes. Downloading an Audit or the combined Paper + Audit ZIP builds the Audit dynamically from your paper's latest saved questions, marks, modules, CO tags, Bloom levels, and version number.",
  },
  {
    q: "How does the Cluster Mentor review process work?",
    a: "Once your course documents are approved by faculty, Send for Review creates a frozen versioned snapshot for your assigned Cluster Mentor. Mentors review each section, score rubrics, and either approve or request changes.",
  },
  {
    q: "What happens if external web search quotas are reached during AAP generation?",
    a: "Core AAP generation never halts on search quota limits. CourseCraft switches seamlessly to open academic catalogues including Open Library, Google Books, OpenAlex, and Crossref while recording source status.",
  },
];

function HeroFlowDiagram({ reduced }: { reduced: boolean }) {
  const T = useTheme();
  const outputs = [
    "AAP",
    "Lecturer Handbook",
    "Question Paper Audit",
    "Question Paper",
  ];

  return (
    <div
      role="region"
      aria-label="CourseCraft document generation flow from Programme Structure PDF to final VIT documents"
      className="w-full max-w-4xl mx-auto rounded-2xl border p-5 sm:p-7 text-left"
      style={{
        background: T.surface,
        borderColor: T.border,
        boxShadow: "var(--shadow-lg)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-4 mb-5 border-b" style={{ borderColor: T.border }}>
        <div className="flex items-center gap-2">
          <span
            className="w-2.5 h-2.5 rounded-full"
            style={{ background: T.accent }}
            aria-hidden="true"
          />
          <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textMuted }}>
            End-to-End Academic Document Flow
          </span>
        </div>
        <span
          className="text-xs font-medium px-2.5 py-0.5 rounded-full border"
          style={{
            background: T.status.info.bg,
            borderColor: T.status.info.border,
            color: T.status.info.text,
          }}
        >
          5 Submission-Ready Outputs
        </span>
      </div>

      {/* Responsive Desktop/Mobile Flow Diagram */}
      <div className="grid grid-cols-1 md:grid-cols-[1fr_auto_1fr_auto_1.2fr] items-center gap-3 sm:gap-4">
        {/* Stage 1 */}
        <div
          className="rounded-xl border p-4 space-y-1.5"
          style={{ background: T.surfaceSunken, borderColor: T.border }}
        >
          <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: T.textAccent }}>
            Step 1 · Input
          </span>
          <div className="flex items-center gap-2">
            <UploadCloud className="w-4 h-4 flex-shrink-0" style={{ color: T.accent }} aria-hidden="true" />
            <p className="text-sm font-semibold" style={{ color: T.text }}>
              Programme Structure PDF
            </p>
          </div>
          <p className="text-xs leading-relaxed" style={{ color: T.textSecondary }}>
            Confirmed scheme marks, credits, L/T/P hours &amp; course notes
          </p>
        </div>

        {/* Connector 1 */}
        <div className="flex items-center justify-center" aria-hidden="true">
          <svg className="hidden md:block w-10 h-6" viewBox="0 0 40 24" fill="none">
            <line
              x1="2"
              y1="12"
              x2="32"
              y2="12"
              stroke={T.accent}
              strokeWidth="2"
              className={reduced ? "" : "cc-svg-flow"}
            />
            <polygon points="31,7 39,12 31,17" fill={T.accent} />
          </svg>
          <ArrowRight className="md:hidden w-4 h-4 rotate-90" style={{ color: T.accent }} />
        </div>

        {/* Stage 2 */}
        <div
          className="rounded-xl border p-4 space-y-1.5"
          style={{
            background: T.isDark ? "rgba(79, 70, 229, 0.1)" : "rgba(79, 70, 229, 0.05)",
            borderColor: "var(--cc-brand-border)",
          }}
        >
          <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: T.textAccent }}>
            Step 2 · Structure
          </span>
          <div className="flex items-center gap-2">
            <BookOpenCheck className="w-4 h-4 flex-shrink-0" style={{ color: T.textAccent }} aria-hidden="true" />
            <p className="text-sm font-semibold" style={{ color: T.text }}>
              Detailed Syllabus
            </p>
          </div>
          <p className="text-xs leading-relaxed" style={{ color: T.textSecondary }}>
            Validated modules, topics, textbooks &amp; CO-PO alignment
          </p>
        </div>

        {/* Connector 2 */}
        <div className="flex items-center justify-center" aria-hidden="true">
          <svg className="hidden md:block w-10 h-6" viewBox="0 0 40 24" fill="none">
            <line
              x1="2"
              y1="12"
              x2="32"
              y2="12"
              stroke={T.accent}
              strokeWidth="2"
              className={reduced ? "" : "cc-svg-flow"}
            />
            <polygon points="31,7 39,12 31,17" fill={T.accent} />
          </svg>
          <ArrowRight className="md:hidden w-4 h-4 rotate-90" style={{ color: T.accent }} />
        </div>

        {/* Stage 3: 4 downstream + Detailed Syllabus outputs */}
        <div
          className="rounded-xl border p-3.5 space-y-2"
          style={{ background: T.surfaceSunken, borderColor: T.border }}
        >
          <span className="text-[11px] font-semibold uppercase tracking-wider block" style={{ color: T.status.success.text }}>
            Step 3 · Approved DOCX Outputs
          </span>
          <ul className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-1 gap-1.5">
            {outputs.map((doc) => (
              <li
                key={doc}
                className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border text-xs font-medium"
                style={{
                  background: T.surface,
                  borderColor: T.border,
                  color: T.text,
                }}
              >
                <span className="truncate">{doc}</span>
                <CheckCircle2
                  className="w-3.5 h-3.5 flex-shrink-0"
                  style={{ color: T.status.success.text }}
                  aria-hidden="true"
                />
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export function HomeScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const { user, loading, isMentorOnly } = useAuth();
  const reducedMotion = usePrefersReducedMotion();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // Redirect already authenticated users cleanly to their home
  useEffect(() => {
    if (!loading && user) {
      navigate(isMentorOnly ? "/mentor/overview" : "/dashboard", { replace: true });
    }
  }, [loading, user, isMentorOnly, navigate]);

  return (
    <div
      className="min-h-screen flex flex-col transition-colors"
      style={{ background: T.pageBg, color: T.text }}
    >
      {/* Sticky Navbar */}
      <header
        className="sticky top-0 z-40 border-b backdrop-blur-md"
        style={{
          background: T.isDark ? "rgba(12, 13, 36, 0.88)" : "rgba(255, 255, 255, 0.9)",
          borderColor: T.border,
        }}
      >
        <div className="max-w-6xl mx-auto h-16 px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-3">
          {/* Logo */}
          <Link
            to="/"
            className="flex items-center gap-2.5 rounded-lg focus-visible:outline-2 focus-visible:outline-indigo-500"
          >
            <div
              className="w-8 h-8 flex items-center justify-center flex-shrink-0"
              style={{
                background: T.accent,
                clipPath: "polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%)",
              }}
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24" className="w-3.5 h-3.5" fill="#FFFFFF">
                <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
              </svg>
            </div>
            <span className="text-base font-bold tracking-tight" style={{ color: T.text }}>
              CourseCraft
            </span>
          </Link>

          {/* Desktop Navigation Links */}
          <nav className="hidden md:flex items-center gap-6" aria-label="Landing page sections">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                className="text-sm font-medium transition-colors hover:opacity-80 rounded px-1 py-0.5 focus-visible:outline-2 focus-visible:outline-indigo-500"
                style={{ color: T.textSecondary }}
              >
                {item.label}
              </a>
            ))}
          </nav>

          {/* Actions */}
          <div className="flex items-center gap-2 sm:gap-2.5">
            <button
              type="button"
              onClick={T.toggleTheme}
              aria-label={`Switch to ${T.isDark ? "light" : "dark"} mode`}
              className="cc-pressable p-2 rounded-lg border cursor-pointer"
              style={{
                background: T.surfaceSunken,
                borderColor: T.border,
                color: T.textSecondary,
              }}
            >
              {T.isDark ? (
                <Moon className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
              ) : (
                <Sun className="w-4 h-4" style={{ color: T.status.warning.text }} aria-hidden="true" />
              )}
            </button>

            <Link
              to="/login"
              className="cc-pressable hidden sm:inline-flex items-center px-3.5 py-2 rounded-lg text-sm font-medium border"
              style={{
                background: T.surface,
                borderColor: T.border,
                color: T.text,
              }}
            >
              Log in
            </Link>

            <Link
              to="/signup"
              className="cc-pressable inline-flex items-center gap-1.5 px-3.5 sm:px-4 py-2 rounded-lg text-sm font-semibold shadow-sm"
              style={{
                background: T.accent,
                color: T.textOnAccent,
              }}
            >
              Sign up
            </Link>

            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
              aria-expanded={mobileMenuOpen}
              className="md:hidden cc-pressable p-2 rounded-lg border cursor-pointer"
              style={{
                background: T.surfaceSunken,
                borderColor: T.border,
                color: T.textSecondary,
              }}
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Mobile dropdown nav */}
        {mobileMenuOpen && (
          <nav
            aria-label="Mobile navigation"
            className="md:hidden border-t px-4 py-3 space-y-2 cc-scale-in"
            style={{ background: T.surface, borderColor: T.border }}
          >
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                onClick={() => setMobileMenuOpen(false)}
                className="block px-3 py-2 rounded-lg text-sm font-medium"
                style={{ color: T.textSecondary }}
              >
                {item.label}
              </a>
            ))}
            <div className="pt-2 border-t flex items-center gap-2" style={{ borderColor: T.border }}>
              <Link
                to="/login"
                onClick={() => setMobileMenuOpen(false)}
                className="flex-1 text-center px-3 py-2 rounded-lg text-sm font-medium border"
                style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
              >
                Log in
              </Link>
              <Link
                to="/signup"
                onClick={() => setMobileMenuOpen(false)}
                className="flex-1 text-center px-3 py-2 rounded-lg text-sm font-semibold"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Sign up
              </Link>
            </div>
          </nav>
        )}
      </header>

      <main className="flex-1">
        {/* Hero */}
        <section className="relative overflow-hidden py-14 sm:py-20 lg:py-24 px-4 sm:px-6 lg:px-8">
          <div
            className="absolute inset-0 pointer-events-none"
            style={{
              background: T.isDark
                ? "radial-gradient(ellipse 900px 520px at 50% 18%, rgba(99, 102, 241, 0.16) 0%, transparent 72%)"
                : "radial-gradient(ellipse 900px 520px at 50% 18%, rgba(79, 70, 229, 0.09) 0%, transparent 72%)",
            }}
            aria-hidden="true"
          />

          <div className="relative max-w-5xl mx-auto text-center space-y-6">
            <div
              className="cc-fade-in inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-medium border"
              style={{
                background: T.status.info.bg,
                borderColor: T.status.info.border,
                color: T.status.info.text,
              }}
            >
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              Academic Document Workspace · Vidyalankar Institute of Technology
            </div>

            <h1
              className="cc-slide-up text-3xl sm:text-5xl lg:text-[54px] font-bold tracking-tight leading-[1.12] max-w-4xl mx-auto"
              style={{ color: T.text }}
            >
              From syllabus to submission-ready VIT documents
            </h1>

            <p
              className="cc-slide-up text-base sm:text-lg max-w-2xl mx-auto leading-relaxed"
              style={{ color: T.textSecondary, animationDelay: "60ms" }}
            >
              Convert programme structures and course notes into verified Detailed Syllabi,
              12-section AAPs, Lecturer Handbooks, Question Papers, and Audits — ready for
              Cluster Mentor review and Word export.
            </p>

            <div
              className="cc-slide-up flex flex-wrap items-center justify-center gap-3 pt-1"
              style={{ animationDelay: "120ms" }}
            >
              <Link
                to="/signup"
                className="cc-pressable inline-flex items-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold shadow-sm"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Create faculty account
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
              <a
                href="#how-it-works"
                className="cc-pressable inline-flex items-center gap-2 px-6 py-3 rounded-xl text-sm font-medium border"
                style={{
                  background: T.surface,
                  borderColor: T.border,
                  color: T.text,
                }}
              >
                How it works
              </a>
            </div>

            <div className="pt-6 sm:pt-8 cc-slide-up" style={{ animationDelay: "160ms" }}>
              <HeroFlowDiagram reduced={reducedMotion} />
            </div>
          </div>
        </section>

        {/* How it works (4 steps) */}
        <section
          id="how-it-works"
          className="py-16 sm:py-20 px-4 sm:px-6 lg:px-8 border-t"
          style={{ borderColor: T.border, background: T.surface }}
        >
          <div className="max-w-6xl mx-auto space-y-10">
            <RevealOnScroll className="max-w-2xl space-y-2">
              <p className="text-xs font-semibold uppercase tracking-widest" style={{ color: T.textAccent }}>
                How it works
              </p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight" style={{ color: T.text }}>
                Four clear steps from scheme PDF to signed-off Word bundle
              </h2>
              <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
                Keep full faculty editorial control at every stage while eliminating repetitive document formatting.
              </p>
            </RevealOnScroll>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {HOW_IT_WORKS.map((item, idx) => {
                const Icon = item.icon;
                return (
                  <RevealOnScroll key={item.step} delayMs={idx * 45}>
                    <Card hoverLift className="h-full p-5 flex flex-col gap-3">
                      <div className="flex items-center justify-between">
                        <span
                          className="w-9 h-9 rounded-xl flex items-center justify-center border"
                          style={{
                            background: "var(--cc-brand-soft)",
                            borderColor: "var(--cc-brand-border)",
                          }}
                        >
                          <Icon className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
                        </span>
                        <span className="text-xs font-mono font-semibold" style={{ color: T.textMuted }}>
                          STEP {item.step}
                        </span>
                      </div>
                      <h3 className="text-base font-semibold leading-snug" style={{ color: T.text }}>
                        {item.title}
                      </h3>
                      <p className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
                        {item.description}
                      </p>
                    </Card>
                  </RevealOnScroll>
                );
              })}
            </div>
          </div>
        </section>

        {/* Feature Grid (6 cards) */}
        <section id="features" className="py-16 sm:py-20 px-4 sm:px-6 lg:px-8 border-t" style={{ borderColor: T.border }}>
          <div className="max-w-6xl mx-auto space-y-10">
            <RevealOnScroll className="max-w-2xl space-y-2">
              <p className="text-xs font-semibold uppercase tracking-widest" style={{ color: T.textAccent }}>
                Features
              </p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight" style={{ color: T.text }}>
                Built around real faculty and Cluster Mentor workflows
              </h2>
              <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
                Deterministic scheme validation, live paper-audit synchronization, and versioned mentor approvals.
              </p>
            </RevealOnScroll>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
              {FEATURES.map((feat, idx) => {
                const Icon = feat.icon;
                return (
                  <RevealOnScroll key={feat.title} delayMs={idx * 35}>
                    <Card hoverLift className="h-full p-6 flex flex-col gap-3">
                      <div
                        className="w-10 h-10 rounded-xl flex items-center justify-center border"
                        style={{
                          background: T.surfaceSunken,
                          borderColor: T.border,
                        }}
                      >
                        <Icon className="w-5 h-5" style={{ color: T.textAccent }} aria-hidden="true" />
                      </div>
                      <h3 className="text-base font-semibold" style={{ color: T.text }}>
                        {feat.title}
                      </h3>
                      <p className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
                        {feat.description}
                      </p>
                    </Card>
                  </RevealOnScroll>
                );
              })}
            </div>
          </div>
        </section>

        {/* Documents you get (5 preview cards) */}
        <section
          id="documents"
          className="py-16 sm:py-20 px-4 sm:px-6 lg:px-8 border-t"
          style={{ borderColor: T.border, background: T.surface }}
        >
          <div className="max-w-6xl mx-auto space-y-10">
            <RevealOnScroll className="max-w-2xl space-y-2">
              <p className="text-xs font-semibold uppercase tracking-widest" style={{ color: T.textAccent }}>
                Documents You Get
              </p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight" style={{ color: T.text }}>
                Five structured `.docx` deliverables per course
              </h2>
              <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
                Download individual files or export a complete course ZIP archive once sections are approved.
              </p>
            </RevealOnScroll>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {DOCUMENTS.map((doc, idx) => {
                const Icon = doc.icon;
                return (
                  <RevealOnScroll key={doc.number} delayMs={idx * 35}>
                    <Card hoverLift sunken className="h-full p-5 flex flex-col gap-3">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <div
                            className="w-9 h-9 rounded-xl flex items-center justify-center border"
                            style={{ background: T.surface, borderColor: T.border }}
                          >
                            <Icon className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
                          </div>
                          <span className="text-xs font-mono font-semibold" style={{ color: T.textMuted }}>
                            DOC {doc.number}
                          </span>
                        </div>
                        <span
                          className="text-[11px] font-mono px-2 py-0.5 rounded border"
                          style={{
                            background: T.surface,
                            borderColor: T.border,
                            color: T.textSecondary,
                          }}
                        >
                          {doc.file}
                        </span>
                      </div>
                      <h3 className="text-base font-semibold" style={{ color: T.text }}>
                        {doc.name}
                      </h3>
                      <p className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
                        {doc.description}
                      </p>
                    </Card>
                  </RevealOnScroll>
                );
              })}
            </div>
          </div>
        </section>

        {/* FAQ (5 questions) */}
        <section id="faq" className="py-16 sm:py-20 px-4 sm:px-6 lg:px-8 border-t" style={{ borderColor: T.border }}>
          <div className="max-w-3xl mx-auto space-y-8">
            <RevealOnScroll className="text-center space-y-2">
              <p className="text-xs font-semibold uppercase tracking-widest" style={{ color: T.textAccent }}>
                FAQ
              </p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight" style={{ color: T.text }}>
                Frequently asked questions
              </h2>
            </RevealOnScroll>

            <RevealOnScroll>
              <div
                className="rounded-2xl border px-5 sm:px-6 divide-y"
                style={{
                  background: T.surface,
                  borderColor: T.border,
                }}
              >
                <Accordion type="single" collapsible defaultValue="faq-0">
                  {FAQS.map((item, idx) => (
                    <AccordionItem
                      key={item.q}
                      value={`faq-${idx}`}
                      style={{ borderColor: T.border }}
                    >
                      <AccordionTrigger
                        className="text-sm sm:text-base font-medium hover:no-underline py-4"
                        style={{ color: T.text }}
                      >
                        {item.q}
                      </AccordionTrigger>
                      <AccordionContent
                        className="text-sm leading-relaxed"
                        style={{ color: T.textSecondary }}
                      >
                        {item.a}
                      </AccordionContent>
                    </AccordionItem>
                  ))}
                </Accordion>
              </div>
            </RevealOnScroll>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer
        className="border-t py-10 px-4 sm:px-6 lg:px-8"
        style={{ background: T.surface, borderColor: T.border }}
      >
        <div className="max-w-6xl mx-auto flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
          <div className="flex items-center gap-3">
            <div
              className="w-8 h-8 flex items-center justify-center flex-shrink-0"
              style={{
                background: T.accent,
                clipPath: "polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%)",
              }}
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24" className="w-3.5 h-3.5" fill="#FFFFFF">
                <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-bold" style={{ color: T.text }}>
                CourseCraft
              </p>
              <p className="text-xs" style={{ color: T.textMuted }}>
                Vidyalankar Institute of Technology · Academic Course Preparation Suite
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-5 text-sm">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                className="transition-opacity hover:opacity-80"
                style={{ color: T.textSecondary }}
              >
                {item.label}
              </a>
            ))}
            <a
              href="mailto:support@coursecraft.edu"
              className="inline-flex items-center gap-1.5 font-medium transition-opacity hover:opacity-80"
              style={{ color: T.textAccent }}
            >
              <Mail className="w-3.5 h-3.5" aria-hidden="true" />
              Contact support
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
