import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ClipboardCheck,
  Download,
  FileSpreadsheet,
  GitBranch,
  MessageSquareText,
  ScanSearch,
  SlidersHorizontal,
  Sparkles,
  UploadCloud,
  Users,
} from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { MOTION_DURATION, usePrefersReducedMotion } from "../../lib/motion";

const STEPS = [
  {
    num: "01",
    title: "Upload syllabus",
    desc: "Drop your course syllabus or Programme Structure PDF. Modules, topics, and credits are parsed deterministically.",
    icon: UploadCloud,
    kind: "upload" as const,
  },
  {
    num: "02",
    title: "Scan the programme structure",
    desc: "Confirm L/T/P hours, credits, and ISA/MSE/ESE weightage directly from institutional structure facts before drafting.",
    icon: ScanSearch,
    kind: "scan" as const,
  },
  {
    num: "03",
    title: "Agents write each section",
    desc: "Specialized agents draft lesson plans, teaching methods, industry mapping, and lab activities cleanly per template schema.",
    icon: Sparkles,
    kind: "write" as const,
  },
  {
    num: "04",
    title: "Compute CO → LO → PO/PSO matrix",
    desc: "One auditable mapping engine derives exact n/N tables across AAP, Detailed Syllabus, and Lecturer Handbook.",
    icon: GitBranch,
    kind: "heatmap" as const,
  },
  {
    num: "05",
    title: "Links verified",
    desc: "Recommended textbooks, papers, competitions, and web links are checked against live HTTP & academic catalogues.",
    icon: CheckCircle2,
    kind: "verify" as const,
  },
  {
    num: "06",
    title: "Review with your cluster mentor",
    desc: "Submit frozen snapshots to your subject cluster mentor, resolve section comments, and lock rubric ratings.",
    icon: MessageSquareText,
    kind: "mentor" as const,
  },
  {
    num: "07",
    title: "Set the question paper",
    desc: "Configure style counts across theory, numerical, derivation, real-world, application, and thought-provoking questions paired with a synchronized Audit.",
    icon: SlidersHorizontal,
    kind: "studio" as const,
  },
  {
    num: "08",
    title: "Create assignments for every student",
    desc: "Generate a distinct, coherent version for every student across divisions — exported as one master sheet, individual student files (ZIP), and an Excel table.",
    icon: Users,
    kind: "assignments" as const,
  },
  {
    num: "09",
    title: "Assemble & download",
    desc: "Export formatted VIT DOCX templates individually or as one complete institutional submission ZIP.",
    icon: Download,
    kind: "download" as const,
  },
];

function StepMiniVisual({
  kind,
  tick,
  reduced,
}: {
  kind: (typeof STEPS)[number]["kind"];
  tick: number;
  reduced: boolean;
}) {
  const T = useTheme();
  const phase = reduced ? 3 : tick % 4;

  if (kind === "upload") {
    return (
      <div
        className="rounded-lg border p-3 font-mono text-xs flex items-center justify-between gap-2"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        <span className="truncate" style={{ color: T.text }}>
          PEIT41T_Syllabus.pdf
        </span>
        <span
          className="px-2 py-0.5 rounded font-semibold shrink-0"
          style={{
            background: phase >= 1 ? T.status.success.bg : T.status.info.bg,
            color: phase >= 1 ? T.status.success.text : T.status.info.text,
          }}
        >
          {phase >= 1 ? "Parsed · 6 modules" : "Reading PDF..."}
        </span>
      </div>
    );
  }

  if (kind === "scan") {
    return (
      <div
        className="rounded-lg border p-3 text-xs space-y-1.5"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        <div className="flex items-center justify-between font-mono text-[11px]" style={{ color: T.textMuted }}>
          <span>Sample Structure Scan</span>
          <span style={{ color: T.status.success.text }}>Confirmed</span>
        </div>
        <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
          {[
            { label: "L:T:P", val: "3 : 0 : 2" },
            { label: "Credits", val: "4" },
            { label: "MSE / ESE", val: "30 / 50" },
          ].map((c, idx) => (
            <div
              key={c.label}
              className="p-1.5 rounded border text-center"
              style={{
                background: phase >= idx ? T.surface : T.surfaceSunken,
                borderColor: phase >= idx ? T.accentBorder : T.border,
              }}
            >
              <div style={{ color: T.textMuted }}>{c.label}</div>
              <div className="font-bold" style={{ color: T.text }}>
                {c.val}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (kind === "write") {
    const lines = [
      "1.a Course Outcomes (Bloom L2–L5)",
      "2.b Weekly Pacing Plan (30 hrs)",
      "4.a Textbooks & NPTEL Links",
    ];
    return (
      <div
        className="rounded-lg border p-3 font-mono text-[11px] space-y-1"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        {lines.map((ln, idx) => {
          const done = reduced || phase >= idx + 1;
          return (
            <div key={ln} className="flex items-center justify-between gap-2">
              <span className="truncate" style={{ color: done ? T.text : T.textMuted }}>
                {ln}
              </span>
              <span style={{ color: done ? T.status.success.text : T.textAccent }}>
                {done ? "ready" : "drafting"}
              </span>
            </div>
          );
        })}
      </div>
    );
  }

  if (kind === "heatmap") {
    const cells = ["4/36", "1/36", "—", "2/36", "3/36", "—", "4/36", "1/36", "2/36", "—"];
    return (
      <div
        className="rounded-lg border p-3 space-y-1.5"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        <div className="flex items-center justify-between text-[11px] font-mono" style={{ color: T.textMuted }}>
          <span>Sample CO–PO Matrix</span>
          <span>N = 36 LOs</span>
        </div>
        <div className="grid grid-cols-5 gap-1">
          {cells.map((val, idx) => {
            const lit = val !== "—" && (reduced || idx <= phase * 3 + 2);
            return (
              <div
                key={idx}
                className="h-6 rounded border text-[10px] font-mono font-semibold flex items-center justify-center tabular-nums"
                style={{
                  background: lit ? T.navActiveBg : T.surface,
                  borderColor: lit ? T.accentBorder : T.border,
                  color: lit ? T.textAccent : T.textMuted,
                  transition: `all ${MOTION_DURATION.normal}ms ease`,
                }}
              >
                {lit || val === "—" ? val : "…"}
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  if (kind === "verify") {
    const items = [
      { name: "Stanford SLP3", st: "200 OK" },
      { name: "NPTEL Course Link", st: "Title Match" },
    ];
    return (
      <div
        className="rounded-lg border p-3 space-y-1.5 text-xs"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        {items.map((it, idx) => {
          const checked = reduced || phase >= idx + 1;
          return (
            <div key={it.name} className="flex items-center justify-between gap-2">
              <span className="font-medium truncate" style={{ color: T.text }}>
                {it.name}
              </span>
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded font-mono text-[11px]"
                style={{
                  background: checked ? T.status.success.bg : T.status.running.bg,
                  color: checked ? T.status.success.text : T.status.running.text,
                }}
              >
                <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
                {checked ? it.st : "Checking"}
              </span>
            </div>
          );
        })}
      </div>
    );
  }

  if (kind === "mentor") {
    const approved = reduced || phase >= 2;
    return (
      <div
        className="rounded-lg border p-3 text-xs space-y-1.5"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold" style={{ color: T.text }}>
            Sample Mentor Comment · Section 1.d
          </span>
          <span
            className="px-2 py-0.5 rounded-full text-[11px] font-semibold"
            style={{
              background: approved ? T.status.success.bg : T.status.info.bg,
              color: approved ? T.status.success.text : T.status.info.text,
            }}
          >
            {approved ? "Mentor approved" : "In review"}
          </span>
        </div>
        <p className="text-[11px]" style={{ color: T.textSecondary }}>
          &ldquo;PO5 lab mapping verified against practical hours.&rdquo;
        </p>
      </div>
    );
  }

  if (kind === "studio") {
    const styles = ["Theory", "Numerical", "Derivation"];
    return (
      <div
        className="rounded-lg border p-3 text-xs space-y-1.5"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        <div className="flex items-center justify-between font-mono text-[11px]" style={{ color: T.textMuted }}>
          <span>Sample Paper + Audit</span>
          <span style={{ color: T.status.success.text }}>Bloom Balanced</span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {styles.map((s, idx) => (
            <span
              key={s}
              className="px-2 py-0.5 rounded border text-[11px] font-medium"
              style={{
                background: phase >= idx ? T.navActiveBg : T.surface,
                borderColor: phase >= idx ? T.accentBorder : T.border,
                color: phase >= idx ? T.textAccent : T.textMuted,
              }}
            >
              {s}
            </span>
          ))}
        </div>
      </div>
    );
  }

  if (kind === "assignments") {
    const rows = [
      { id: "Div1-01", pair: "Medical · Max 2 layers" },
      { id: "Div1-02", pair: "Legal · Zero external corpus" },
    ];
    return (
      <div
        className="rounded-lg border p-3 text-xs space-y-1.5 font-mono"
        style={{ background: T.surfaceSunken, borderColor: T.border }}
      >
        <div className="flex items-center justify-between text-[11px]" style={{ color: T.textMuted }}>
          <span>Sample Cohort Rows</span>
          <span style={{ color: T.status.success.text }}>No repeats</span>
        </div>
        {rows.map((r, idx) => (
          <div key={r.id} className="flex items-center justify-between text-[11px]">
            <span style={{ color: T.textAccent }}>{r.id}</span>
            <span style={{ color: phase >= idx ? T.text : T.textMuted }}>{r.pair}</span>
          </div>
        ))}
      </div>
    );
  }

  return (
    <div
      className="rounded-lg border p-3 font-mono text-xs flex items-center justify-between gap-2"
      style={{ background: T.surfaceSunken, borderColor: T.border }}
    >
      <span className="flex items-center gap-1.5 truncate" style={{ color: T.text }}>
        <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" style={{ color: T.accent }} aria-hidden="true" />
        Course_Submission_Bundle.zip
      </span>
      <span
        className="px-2 py-0.5 rounded font-sans font-semibold shrink-0"
        style={{ background: T.status.success.bg, color: T.status.success.text }}
      >
        Submission Ready
      </span>
    </div>
  );
}

export function ScrollStorySection() {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const sectionRef = useRef<HTMLElement>(null);
  const progressLineRef = useRef<SVGLineElement>(null);
  const [activeCount, setActiveCount] = useState(2);
  const [inView, setInView] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const el = sectionRef.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const obs = new IntersectionObserver(
      (entries) => setInView(entries.some((e) => e.isIntersecting)),
      { threshold: 0.05 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    if (!inView || reducedMotion) return;
    const id = window.setInterval(() => {
      if (!document.hidden) setTick((t) => t + 1);
    }, 1100);
    return () => window.clearInterval(id);
  }, [inView, reducedMotion]);

  useEffect(() => {
    if (reducedMotion) {
      progressLineRef.current?.setAttribute("stroke-dashoffset", "0");
      setActiveCount(STEPS.length);
      return;
    }
    let rafScroll = 0;
    const updateProgress = () => {
      rafScroll = 0;
      const el = sectionRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const total = Math.max(1, rect.height - window.innerHeight * 0.45);
      const passed = window.innerHeight * 0.68 - rect.top;
      const pct = Math.max(0.08, Math.min(1, passed / total));
      if (progressLineRef.current) {
        progressLineRef.current.setAttribute("stroke-dashoffset", String(Math.round(1000 * (1 - pct))));
      }
      const nextActive = Math.max(1, Math.min(STEPS.length, Math.ceil(pct * STEPS.length)));
      setActiveCount((prev) => (prev === nextActive ? prev : nextActive));
    };
    const onScroll = () => {
      if (!rafScroll) rafScroll = requestAnimationFrame(updateProgress);
    };
    updateProgress();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      if (rafScroll) cancelAnimationFrame(rafScroll);
      window.removeEventListener("scroll", onScroll);
    };
  }, [reducedMotion]);

  return (
    <section
      ref={sectionRef}
      id="how-it-works"
      className="relative z-10 py-20 px-4 sm:px-6 lg:px-8 border-t"
      style={{ borderColor: T.border }}
    >
      <div className="max-w-5xl mx-auto space-y-12">
        <div className="max-w-2xl space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest" style={{ color: T.textAccent }}>
            <ClipboardCheck className="w-3.5 h-3.5" aria-hidden="true" />
            <span>How it works · {STEPS.length}-step workflow</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-bold tracking-tight" style={{ color: T.text }}>
            From scheme PDF to signed-off academic bundle
          </h2>
          <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
            Follow every stage cleanly as structural facts, outcome mappings, live link checks, exam blueprints, cohort assignments, and mentor feedback snap together.
          </p>
        </div>

        {/* Scroll-drawn vertical SVG timeline + 9 steps */}
        <div className="relative pl-8 sm:pl-12">
          <svg
            aria-hidden="true"
            className="absolute left-3 sm:left-5 top-2 bottom-4 w-2 h-[calc(100%-24px)]"
            viewBox="0 0 8 1000"
            preserveAspectRatio="none"
          >
            <line x1="4" y1="0" x2="4" y2="1000" stroke={T.border} strokeWidth="2" />
            <line
              ref={progressLineRef}
              x1="4"
              y1="0"
              x2="4"
              y2="1000"
              stroke={T.accent}
              strokeWidth="2.5"
              strokeDasharray="1000"
              strokeDashoffset={reducedMotion ? 0 : 800}
            />
          </svg>

          <ol className="space-y-5">
            {STEPS.map((st, idx) => {
              const Icon = st.icon;
              const active = reducedMotion || idx < activeCount;
              return (
                <li
                  key={st.num}
                  className="relative rounded-2xl border p-4 sm:p-5 grid grid-cols-1 md:grid-cols-[1.15fr_0.85fr] gap-4 items-center transition-colors"
                  style={{
                    background: T.surface,
                    borderColor: active ? T.accentBorder : T.border,
                    boxShadow: "var(--shadow-sm)",
                  }}
                >
                  <span
                    aria-hidden="true"
                    className="absolute -left-[27px] sm:-left-[35px] top-6 w-3.5 h-3.5 rounded-full border-2"
                    style={{
                      background: active ? T.accent : T.surface,
                      borderColor: active ? T.accent : T.border,
                    }}
                  />

                  <div className="space-y-1.5">
                    <div className="flex items-center gap-2.5">
                      <span
                        className="w-8 h-8 rounded-lg border flex items-center justify-center shrink-0"
                        style={{
                          background: T.navActiveBg,
                          borderColor: T.accentBorder,
                        }}
                      >
                        <Icon className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
                      </span>
                      <span className="font-mono text-xs font-semibold" style={{ color: T.textMuted }}>
                        STEP {st.num}
                      </span>
                      <h3 className="text-base font-semibold" style={{ color: T.text }}>
                        {st.title}
                      </h3>
                    </div>
                    <p className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
                      {st.desc}
                    </p>
                  </div>

                  <StepMiniVisual kind={st.kind} tick={tick} reduced={reducedMotion} />
                </li>
              );
            })}
          </ol>
        </div>
      </div>
    </section>
  );
}
