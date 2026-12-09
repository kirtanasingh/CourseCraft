import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Globe2, ShieldAlert, ShieldCheck } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { usePrefersReducedMotion } from "../../lib/motion";

const FACT_COUNTERS = [
  { target: 5, label: "DOCX outputs from 1 syllabus upload", unit: "templates" },
  { target: 12, label: "Structured AAP curriculum sections", unit: "sections" },
  { target: 6, label: "Bloom taxonomy levels audited (L1–L6)", unit: "levels" },
];

const SAMPLE_VERIFICATION_CHECKS = [
  {
    source: "Open Library / Academic Catalogue",
    title: "Speech and Language Processing (Jurafsky & Martin)",
    status: "200 OK · Name matched",
    passed: true,
  },
  {
    source: "NPTEL Course Registry",
    title: "Natural Language Processing — IIT Kharagpur",
    status: "200 OK · Verified URL",
    passed: true,
  },
  {
    source: "Faculty-Only Schedule Field",
    title: "Course Coordinator Room / Date of Issue",
    status: "Preserved '--' (never fabricated)",
    passed: true,
  },
];

export function TrustQualitySection() {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const secRef = useRef<HTMLElement>(null);
  const [hasEntered, setHasEntered] = useState(false);
  const [progress, setProgress] = useState(1);
  const [checkIdx, setCheckIdx] = useState(2);

  useEffect(() => {
    const el = secRef.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setHasEntered(true);
      setProgress(1);
      return;
    }
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setHasEntered(true);
          obs.disconnect();
        }
      },
      { threshold: 0.15 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    if (!hasEntered) return;
    if (reducedMotion) {
      setProgress(1);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const step = (now: number) => {
      const p = Math.min(1, (now - start) / 700);
      setProgress(p);
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [hasEntered, reducedMotion]);

  useEffect(() => {
    if (!hasEntered || reducedMotion) return;
    const id = window.setInterval(() => {
      if (!document.hidden) setCheckIdx((i) => (i + 1) % SAMPLE_VERIFICATION_CHECKS.length);
    }, 1900);
    return () => window.clearInterval(id);
  }, [hasEntered, reducedMotion]);

  return (
    <section
      ref={secRef}
      id="trust"
      className="relative z-10 py-20 px-4 sm:px-6 lg:px-8 border-t"
      style={{ borderColor: T.border }}
    >
      <div className="max-w-6xl mx-auto space-y-10">
        <div className="max-w-2xl space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest" style={{ color: T.textAccent }}>
            <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Trust &amp; verification discipline</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-bold tracking-tight" style={{ color: T.text }}>
            Every mark, credit, and reference checked before export
          </h2>
          <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
            External citations are checked against academic registries, and unknown administrative fields stay marked as &ldquo;--&rdquo; instead of guessed.
          </p>
        </div>

        {/* Truthful Product Architecture Facts (no invented usage telemetry) */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {FACT_COUNTERS.map((f) => {
            const shownVal = Math.max(1, Math.round(f.target * progress));
            return (
              <div
                key={f.label}
                className="rounded-2xl border p-5 space-y-1"
                style={{ background: T.surface, borderColor: T.border }}
              >
                <div className="flex items-baseline gap-2">
                  <span className="text-3xl sm:text-4xl font-bold tabular-nums" style={{ color: T.accent }}>
                    {shownVal}
                  </span>
                  <span className="text-xs font-mono uppercase" style={{ color: T.textMuted }}>
                    {f.unit}
                  </span>
                </div>
                <p className="text-sm font-medium" style={{ color: T.textSecondary }}>
                  {f.label}
                </p>
              </div>
            );
          })}
        </div>

        {/* Sample Live Verification Ticker */}
        <div
          className="rounded-2xl border overflow-hidden"
          style={{ background: T.surface, borderColor: T.border, boxShadow: "var(--shadow-sm)" }}
        >
          <div
            className="px-5 py-3 border-b flex flex-wrap items-center justify-between gap-2 text-xs font-mono"
            style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
          >
            <span className="inline-flex items-center gap-2">
              <Globe2 className="w-3.5 h-3.5" style={{ color: T.accent }} aria-hidden="true" />
              Sample Verification Pipeline Log
            </span>
            <span
              className="px-2 py-0.5 rounded font-sans font-semibold"
              style={{ background: T.status.info.bg, color: T.status.info.text }}
            >
              Sample
            </span>
          </div>

          <div className="divide-y" style={{ borderColor: T.divider }}>
            {SAMPLE_VERIFICATION_CHECKS.map((chk, idx) => {
              const highlighted = !reducedMotion && idx === checkIdx;
              return (
                <div
                  key={chk.title}
                  className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 transition-colors"
                  style={{
                    borderColor: T.divider,
                    background: highlighted ? T.surfaceSunken : T.surface,
                  }}
                >
                  <div className="space-y-0.5 min-w-0 flex-1">
                    <div className="text-sm font-semibold truncate" style={{ color: T.text }}>
                      {chk.title}
                    </div>
                    <div className="text-xs" style={{ color: T.textMuted }}>
                      {chk.source}
                    </div>
                  </div>
                  <span
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-mono font-semibold border"
                    style={{
                      background: T.status.success.bg,
                      borderColor: T.status.success.border,
                      color: T.status.success.text,
                    }}
                  >
                    {chk.passed ? (
                      <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                    ) : (
                      <ShieldAlert className="w-3.5 h-3.5" aria-hidden="true" />
                    )}
                    <span>{chk.status}</span>
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
