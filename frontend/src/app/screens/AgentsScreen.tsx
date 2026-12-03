import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { AlertCircle, ArrowRight, Bot, CheckCircle2, Clock, Loader2, RefreshCw } from "lucide-react";
import { PipelineStepper } from "../components/PipelineStepper";
import { useTheme } from "../context/ThemeContext";
import { StatusBadge, StepChip } from "../components/ThemeComponents";
import { courseApi, generateApi, getActiveGenerationJob, type CourseDetailResponse, type GenerationJobStatus } from "../lib/api";

type AgentStatus = "completed" | "running" | "pending" | "failed";
type AgentDefinition = { id: string; key: string; label: string; model: string };
type AgentCardData = AgentDefinition & { status: AgentStatus; detail: string };

const AGENT_LAYERS: Array<{ title: string; agents: AgentDefinition[] }> = [
  { title: "Layer 1 — Parsing & Core Generation", agents: [
    { id: "A1", key: "A1_SyllabusParser", label: "Syllabus Parser", model: "Groq" },
    { id: "A2", key: "A2_MarkingSchemeParser", label: "Marking Scheme Parser", model: "Groq" },
    { id: "A3", key: "A3_CourseObjective", label: "Course Objectives", model: "Groq" },
    { id: "A4", key: "A4_COGenerator", label: "Course Outcomes", model: "Groq" },
    { id: "A5", key: "A5_COPOMapper", label: "CO–PO / PSO Mapper", model: "Groq" },
  ]},
  { title: "Layer 2 — Teaching & Assessment Design", agents: [
    { id: "A6", key: "A6_LessonPlanner", label: "Lesson Planner", model: "Groq" },
    { id: "A7", key: "A7_AssignmentGenerator", label: "Assignment Generator", model: "Groq" },
    { id: "A8", key: "A8_AssessmentPlanner", label: "Assessment Planner", model: "Groq" },
    { id: "A9", key: "A9_LabActivity", label: "Lab Activity Designer", model: "Groq" },
    { id: "A10", key: "A10_RubricBuilder", label: "Rubric Builder", model: "Groq" },
  ]},
  { title: "Layer 3 — Research & Enrichment", agents: [
    { id: "A11", key: "A11_ResearchPaper", label: "Research Paper Finder", model: "Tavily + Groq" },
    { id: "A12", key: "A12_IndustryMapper", label: "Industry Mapper", model: "Tavily + Groq" },
    { id: "A13", key: "A13_MOOC", label: "MOOC Recommendations", model: "Tavily + Groq" },
    { id: "A14", key: "A14_GuestSpeaker", label: "Guest Speaker Finder", model: "Tavily + Groq" },
    { id: "A15", key: "A15_CompetitionFinder", label: "Competition Finder", model: "Tavily + Groq" },
  ]},
  { title: "Layer 4 — Compliance & Assembly", agents: [
    { id: "A16", key: "A16_NBACompliance", label: "NBA Compliance Checker", model: "Groq" },
    { id: "A17", key: "A17_DocumentAssembler", label: "Document Assembler", model: "Python" },
  ]},
];
const ALL_AGENTS = AGENT_LAYERS.flatMap((layer) => layer.agents);
const AGENT_LABEL_BY_KEY = Object.fromEntries(ALL_AGENTS.map((a) => [a.key, `${a.id} ${a.label}`]));

function resolveStatus(value: string | undefined, jobStatus: GenerationJobStatus["status"] | undefined): AgentStatus {
  if (value?.startsWith("failed:")) return "failed";
  if (value === "complete" || value?.startsWith("skipped")) return "completed";
  if (value === "running") return "running";
  if (jobStatus === "complete") return "completed";
  return "pending";
}

function formatSeconds(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}m ${r}s`;
}

function AgentCard({ agent }: { agent: AgentCardData }) {
  const T = useTheme();
  const isRunning = agent.status === "running";
  const isFailed = agent.status === "failed";

  const badgeVariant =
    agent.status === "completed"
      ? "success"
      : agent.status === "running"
      ? "running"
      : agent.status === "failed"
      ? "failed"
      : "pending";

  const borderColor = isRunning ? T.status.running.border : isFailed ? T.status.failed.border : T.border;

  return (
    <div
      className="p-4 flex flex-col gap-2 relative overflow-hidden transition-colors duration-300"
      style={{
        background: T.cardBg,
        borderRadius: 12,
        border: `1px solid ${borderColor}`,
        boxShadow: isRunning ? `0 0 16px ${T.status.running.bg}` : "none",
      }}
    >
      {isRunning && (
        <div
          className="absolute bottom-0 left-0 h-0.5 w-full animate-pulse"
          style={{ background: T.status.running.text }}
        />
      )}
      <div className="flex items-center justify-between gap-2">
        <StepChip active={isRunning}>#{agent.id}</StepChip>
        <StatusBadge
          variant={badgeVariant}
          label={agent.status === "completed" ? "Completed" : agent.status === "running" ? "Running" : agent.status === "failed" ? "Failed" : "Pending"}
        />
      </div>
      <span
        className="text-xs font-mono self-start px-2 py-0.5 rounded-lg"
        style={{ background: T.surfaceSunken, color: T.textMuted, border: `1px solid ${T.border}` }}
      >
        {agent.model}
      </span>
      <p className="text-sm font-medium leading-snug" style={{ color: T.text }}>
        {agent.label}
      </p>
      <p
        className="text-xs break-words"
        style={{ color: isFailed ? T.status.danger.text : T.textSecondary }}
      >
        {agent.detail}
      </p>
    </div>
  );
}

function SectionTitle({ label }: { label: string }) {
  const T = useTheme();
  return (
    <div className="flex items-center gap-3 mb-3">
      <span
        className="text-xs font-semibold flex-shrink-0"
        style={{ color: T.textAccent, letterSpacing: "0.1em", textTransform: "uppercase" }}
      >
        {label}
      </span>
      <div className="flex-1 h-px" style={{ background: T.divider }} />
    </div>
  );
}

export function AgentsScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const T = useTheme();
  const courseId = searchParams.get("course");
  const jobId = searchParams.get("job") ?? getActiveGenerationJob(courseId);
  const [course, setCourse] = useState<CourseDetailResponse | null>(null);
  const [job, setJob] = useState<GenerationJobStatus | null>(null);
  const [pollWarning, setPollWarning] = useState<string | null>(null);
  const [pollRetries, setPollRetries] = useState(0);
  const [displayElapsed, setDisplayElapsed] = useState<number>(0);
  const [displayEta, setDisplayEta] = useState<number | null>(null);

  const pollTimerRef = useRef<number | undefined>(undefined);
  const inFlightRef = useRef<boolean>(false);
  const retriesRef = useRef<number>(0);

  useEffect(() => {
    if (!courseId) return;
    let cancelled = false;
    void courseApi.get(courseId).then((value) => {
      if (!cancelled) setCourse(value);
    }).catch((reason) => {
      if (!cancelled) setPollWarning(reason instanceof Error ? reason.message : "Unable to load course metadata.");
    });
    return () => { cancelled = true; };
  }, [courseId]);

  // Smooth 1-second elapsed & ETA ticker between polls while job is active
  useEffect(() => {
    if (!job || job.status === "complete" || job.status === "failed") return;
    const id = window.setInterval(() => {
      setDisplayElapsed((prev) => prev + 1);
      setDisplayEta((prev) => (prev !== null && prev > 1 ? prev - 1 : prev));
    }, 1000);
    return () => window.clearInterval(id);
  }, [job?.status]);

  const pollOnce = useCallback(async (cancelledRef: { current: boolean }) => {
    if (!jobId || cancelledRef.current || inFlightRef.current) return;
    inFlightRef.current = true;
    try {
      const next = await generateApi.status(jobId);
      if (cancelledRef.current) return;
      retriesRef.current = 0;
      setPollRetries(0);
      setPollWarning(null);
      setJob(next);
      if (typeof next.elapsed_seconds === "number") {
        setDisplayElapsed(Math.round(next.elapsed_seconds));
      }
      if (typeof next.estimated_remaining_seconds === "number") {
        setDisplayEta(Math.round(next.estimated_remaining_seconds));
      }
      if (next.status === "complete" || next.status === "failed") {
        if (courseId) {
          void courseApi.get(courseId).then((c) => {
            if (!cancelledRef.current) setCourse(c);
          }).catch(() => {});
        }
        return; // Stop polling cleanly on terminal state
      }
      pollTimerRef.current = window.setTimeout(() => void pollOnce(cancelledRef), 1200);
    } catch (reason) {
      if (cancelledRef.current) return;
      retriesRef.current += 1;
      setPollRetries(retriesRef.current);
      const msg = reason instanceof Error ? reason.message : "Connection lost while refreshing progress.";
      setPollWarning(msg);
      // Exponential backoff (1.5s -> 3s -> 5s -> max 8s) so backend restarts recover seamlessly
      const backoffMs = Math.min(8000, 1500 * Math.pow(1.6, Math.min(retriesRef.current - 1, 4)));
      pollTimerRef.current = window.setTimeout(() => void pollOnce(cancelledRef), backoffMs);
    } finally {
      inFlightRef.current = false;
    }
  }, [courseId, jobId]);

  useEffect(() => {
    if (!jobId) return;
    const cancelledRef = { current: false };
    void pollOnce(cancelledRef);
    return () => {
      cancelledRef.current = true;
      if (pollTimerRef.current) window.clearTimeout(pollTimerRef.current);
      inFlightRef.current = false;
    };
  }, [jobId, pollOnce]);

  const handleManualRetry = () => {
    if (pollTimerRef.current) window.clearTimeout(pollTimerRef.current);
    const cancelledRef = { current: false };
    void pollOnce(cancelledRef);
  };

  const cards = useMemo<AgentCardData[]>(() => ALL_AGENTS.map((agent) => {
    const raw = job?.progress?.[agent.key];
    const status = resolveStatus(raw, job?.status);
    return {
      ...agent,
      status,
      detail: raw?.startsWith("failed:")
        ? raw.replace(/^failed:\s*/, "")
        : raw?.startsWith("skipped")
        ? raw
        : status === "running"
        ? "Working now — updating automatically."
        : status === "completed"
        ? "Completed successfully."
        : "Waiting for prerequisite agents.",
    };
  }), [job]);

  const counts = {
    completed: cards.filter((card) => card.status === "completed").length,
    running: cards.filter((card) => card.status === "running").length,
    pending: cards.filter((card) => card.status === "pending").length,
    failed: cards.filter((card) => card.status === "failed").length,
  };
  const finished = counts.completed + counts.failed;
  // Credit in-flight running agents partially so the bar progresses smoothly without stalling at 0%
  const rawPct = job?.status === "complete"
    ? 100
    : Math.min(99, Math.round(((finished + counts.running * 0.35) / cards.length) * 100));
  const percentage = Math.max(job?.status === "running" ? 4 : 0, rawPct);
  const terminal = job?.status === "complete" || job?.status === "failed";

  const activeLabels = cards.filter((c) => c.status === "running").map((c) => `${c.id} ${c.label}`);
  const currentAgentText =
    activeLabels.length > 0
      ? `Running: ${activeLabels.slice(0, 3).join(", ")}${activeLabels.length > 3 ? ` (+${activeLabels.length - 3} more)` : ""}`
      : job?.current_agent
      ? `Last completed: ${AGENT_LABEL_BY_KEY[job.current_agent] ?? job.current_agent}`
      : null;

  const statusText =
    job?.status === "failed"
      ? `Generation stopped${job.error ? ` — ${job.error}` : " — see the failed agent below."}`
      : job?.status === "complete"
      ? `Generation complete in ${formatSeconds(displayElapsed)}`
      : currentAgentText ?? (job ? "Live updates every 1.2 seconds" : "Connecting to pipeline...");

  const statCards = [
    { label: "Pipeline Steps", value: cards.length, color: T.text, icon: Bot, bg: T.status.info.bg, iconColor: T.status.info.text },
    { label: "Completed", value: counts.completed, color: T.status.success.text, icon: CheckCircle2, bg: T.status.success.bg, iconColor: T.status.success.text },
    { label: "Running", value: counts.running, color: T.status.running.text, icon: Loader2, bg: T.status.running.bg, iconColor: T.status.running.text },
    { label: "Pending", value: counts.pending, color: T.textMuted, icon: Clock, bg: T.status.pending.bg, iconColor: T.status.pending.text },
    { label: "Failed", value: counts.failed, color: T.status.danger.text, icon: AlertCircle, bg: T.status.danger.bg, iconColor: T.status.danger.text },
  ];

  return (
    <div className="h-full flex flex-col" style={{ background: T.pageBg }}>
      <PipelineStepper currentStep={2} />
      <div className="flex-1 p-8 overflow-auto">
        <div className="max-w-6xl mx-auto">
          <div className="flex items-start justify-between mb-4 gap-4">
            <div>
              <h1 className="text-2xl font-semibold" style={{ color: T.text }}>AI Agent Pipeline</h1>
              <p className="text-sm mt-0.5" style={{ color: T.textSecondary }}>{statusText}</p>
            </div>
            <div className="flex items-center gap-3 text-xs" style={{ color: T.textSecondary }}>
              {displayElapsed > 0 && (
                <span className="px-2.5 py-1 rounded-lg border" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                  Elapsed: <strong>{formatSeconds(displayElapsed)}</strong>
                </span>
              )}
              {!terminal && displayEta !== null && displayEta > 0 && (
                <span className="px-2.5 py-1 rounded-lg border" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                  ETA: <strong>~{formatSeconds(displayEta)}</strong>
                </span>
              )}
              <div className="flex items-center gap-1.5 font-medium">
                <Clock className="w-4 h-4" />
                {job?.status ?? "connecting"}
              </div>
            </div>
          </div>

          {pollWarning && (
            <div
              role="alert"
              className="mb-4 p-3 rounded-xl border flex items-center justify-between gap-3 text-xs"
              style={{
                background: T.status.warning.bg,
                borderColor: T.status.warning.border,
                color: T.status.warning.text,
              }}
            >
              <div className="flex items-center gap-2 min-w-0">
                <AlertCircle className="w-4 h-4 flex-shrink-0" />
                <span className="truncate">
                  {pollWarning} {pollRetries > 0 ? `(retrying automatically — attempt ${pollRetries})` : ""}
                </span>
              </div>
              <button
                type="button"
                onClick={handleManualRetry}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-medium border flex-shrink-0"
                style={{ borderColor: T.status.warning.border, background: T.cardBg, color: T.text }}
              >
                <RefreshCw className="w-3 h-3" /> Retry now
              </button>
            </div>
          )}

          <div className="mb-7">
            <div className="flex justify-between text-xs mb-2" style={{ color: T.textSecondary }}>
              <span>{finished} of {cards.length} agents finished{counts.running > 0 ? ` (${counts.running} active)` : ""}</span>
              <span>{percentage}%</span>
            </div>
            <div className="h-2.5 rounded-full overflow-hidden" style={{ background: T.divider }}>
              <div
                className="h-full rounded-full transition-all duration-500 ease-out"
                style={{ width: `${percentage}%`, background: counts.failed ? T.status.danger.border : T.accent }}
              />
            </div>
          </div>

          <div className="grid grid-cols-5 gap-3 mb-8">
            {statCards.map(({ label, value, color, icon: Icon, bg, iconColor }) => (
              <div key={label} className="p-4 rounded-xl" style={{ ...T.cardStyle }}>
                <div className="flex items-center gap-2 mb-2">
                  <div className="w-7 h-7 rounded-lg flex items-center justify-center" style={{ background: bg }}>
                    <Icon className={label === "Running" && value ? "w-3.5 h-3.5 animate-spin" : "w-3.5 h-3.5"} style={{ color: iconColor }} />
                  </div>
                  <span className="text-xs" style={{ color: T.textMuted }}>{label}</span>
                </div>
                <p className="text-2xl font-semibold" style={{ color }}>{value}</p>
              </div>
            ))}
          </div>

          {course && (
            <div className="mb-6 p-4 rounded-xl flex items-center justify-between" style={{ ...T.cardStyle }}>
              <div>
                <p className="text-sm font-medium" style={{ color: T.text }}>{course.course_name}</p>
                <p className="text-xs" style={{ color: T.textSecondary }}>{course.course_code}</p>
              </div>
              {terminal && job?.status === "complete" && (
                <button
                  onClick={() => navigate(`/evaluator?course=${course.id}`)}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  Continue <ArrowRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}

          {AGENT_LAYERS.map((layer) => (
            <section key={layer.title} className="mb-7">
              <SectionTitle label={layer.title} />
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                {layer.agents.map((agent) => (
                  <AgentCard key={agent.key} agent={cards.find((card) => card.key === agent.key)!} />
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
