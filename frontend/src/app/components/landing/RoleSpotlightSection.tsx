import { useEffect, useRef, useState } from "react";
import { CheckCircle2, MessageSquare, ShieldCheck, Sparkles, UserCheck, Users } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { usePrefersReducedMotion } from "../../lib/motion";

const LIFECYCLE_STATES = [
  { key: "ai", label: "AI generated", badgeTone: "info" as const, note: "Structured section drafted with scheme guardrails" },
  { key: "faculty", label: "Faculty approved", badgeTone: "running" as const, note: "Edited & signed off by course faculty owner" },
  { key: "mentor", label: "Mentor approved", badgeTone: "success" as const, note: "Frozen snapshot cleared by cluster mentor rubric" },
];

function SpotlightRoleCard({
  title,
  roleTag,
  description,
  bullets,
  icon: Icon,
  reduced,
}: {
  title: string;
  roleTag: string;
  description: string;
  bullets: string[];
  icon: typeof Users;
  reduced: boolean;
}) {
  const T = useTheme();
  const cardRef = useRef<HTMLDivElement>(null);
  const [spot, setSpot] = useState<{ x: number; y: number; active: boolean }>({ x: 50, y: 50, active: false });

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (reduced || !cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    setSpot({
      x: Math.round(e.clientX - rect.left),
      y: Math.round(e.clientY - rect.top),
      active: true,
    });
  };

  return (
    <div
      ref={cardRef}
      onPointerMove={onPointerMove}
      onPointerLeave={() => setSpot((s) => ({ ...s, active: false }))}
      className="relative rounded-2xl border p-6 sm:p-7 overflow-hidden space-y-4 transition-colors"
      style={{
        background: T.surface,
        borderColor: spot.active && !reduced ? T.accentBorder : T.border,
        boxShadow: "var(--shadow-sm)",
      }}
    >
      {/* Subtle theme-tokenized cursor spotlight */}
      {spot.active && !reduced && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background: `radial-gradient(280px circle at ${spot.x}px ${spot.y}px, color-mix(in srgb, ${T.accent} 14%, transparent), transparent 70%)`,
          }}
        />
      )}

      <div className="relative flex items-center justify-between gap-2">
        <span
          className="w-10 h-10 rounded-xl border flex items-center justify-center"
          style={{ background: T.navActiveBg, borderColor: T.accentBorder }}
        >
          <Icon className="w-5 h-5" style={{ color: T.textAccent }} aria-hidden="true" />
        </span>
        <span
          className="px-2.5 py-1 rounded-full text-xs font-semibold border"
          style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textSecondary }}
        >
          {roleTag}
        </span>
      </div>

      <div className="relative space-y-1.5">
        <h3 className="text-xl font-bold" style={{ color: T.text }}>
          {title}
        </h3>
        <p className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
          {description}
        </p>
      </div>

      <ul className="relative space-y-2 text-sm" style={{ color: T.text }}>
        {bullets.map((b) => (
          <li key={b} className="flex items-start gap-2">
            <CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0" style={{ color: T.accent }} aria-hidden="true" />
            <span>{b}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function RoleSpotlightSection() {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const secRef = useRef<HTMLElement>(null);
  const [inView, setInView] = useState(false);
  const [stateIdx, setStateIdx] = useState(2);

  useEffect(() => {
    const el = secRef.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const obs = new IntersectionObserver(
      (entries) => setInView(entries.some((e) => e.isIntersecting)),
      { threshold: 0.1 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    if (!inView || reducedMotion) return;
    const id = window.setInterval(() => {
      if (!document.hidden) setStateIdx((i) => (i + 1) % LIFECYCLE_STATES.length);
    }, 2000);
    return () => window.clearInterval(id);
  }, [inView, reducedMotion]);

  return (
    <section
      ref={secRef}
      id="roles"
      className="relative z-10 py-20 px-4 sm:px-6 lg:px-8 border-t"
      style={{ borderColor: T.border }}
    >
      <div className="max-w-6xl mx-auto space-y-10">
        <div className="max-w-2xl space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest" style={{ color: T.textAccent }}>
            <UserCheck className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Built for faculty and mentors</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-bold tracking-tight" style={{ color: T.text }}>
            Clear ownership from first draft to cluster sign-off
          </h2>
          <p className="text-sm sm:text-base" style={{ color: T.textSecondary }}>
            Role-isolated workspaces ensure faculty control authoring while subject cluster mentors audit immutable submission snapshots.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <SpotlightRoleCard
            title="Course Faculty Studio"
            roleTag="Faculty Role"
            icon={Users}
            reduced={reducedMotion}
            description="Generate drafts from approved schemes, refine any section inline, craft grounded Question Papers, and build cohort assignments."
            bullets={[
              "Section-level side-by-side editing and cascade updates across documents",
              "Interactive Question Paper Studio with Bloom & CO target audits",
              "One-click Send for Review freezing immutable version snapshots",
            ]}
          />
          <SpotlightRoleCard
            title="Cluster Mentor Review Hub"
            roleTag="Mentor Role"
            icon={ShieldCheck}
            reduced={reducedMotion}
            description="Inspect subject-cluster submissions, verify link and hours compliance, leave anchored feedback, and score 5-criterion rubrics."
            bullets={[
              "Pre-review compliance checks for module hours, '--' counts & matrices",
              "Section-anchored comment threads with resolve workflow",
              "Version history diffs and formal DOCX Mentor Review reports",
            ]}
          />
        </div>

        {/* 3-State Lifecycle Preview Banner */}
        <div
          className="rounded-2xl border p-5 sm:p-6 space-y-4"
          style={{ background: T.surface, borderColor: T.border }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold flex items-center gap-1.5" style={{ color: T.text }}>
              <MessageSquare className="w-4 h-4" style={{ color: T.accent }} aria-hidden="true" />
              Three-stage approval state lifecycle
            </span>
            <span className="font-mono" style={{ color: T.textMuted }}>
              Sample status progression · click any stage
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {LIFECYCLE_STATES.map((st, idx) => {
              const active = idx === stateIdx;
              const tone = T.status[st.badgeTone];
              return (
                <button
                  key={st.key}
                  type="button"
                  onClick={() => setStateIdx(idx)}
                  aria-pressed={active}
                  className="text-left rounded-xl border p-4 space-y-1.5 cursor-pointer transition-colors"
                  style={{
                    background: active ? tone.bg : T.surfaceSunken,
                    borderColor: active ? tone.border : T.border,
                    outline: active ? `1px solid ${tone.border}` : "none",
                  }}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold" style={{ color: active ? tone.text : T.text }}>
                      {idx + 1}. {st.label}
                    </span>
                    <Sparkles className="w-3.5 h-3.5" style={{ color: active ? tone.text : T.textMuted }} aria-hidden="true" />
                  </div>
                  <p className="text-xs" style={{ color: active ? tone.text : T.textSecondary }}>
                    {st.note}
                  </p>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
