import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { AlertCircle, ArrowRight, Bot, CheckCircle2, Clock, Loader2, Zap } from "lucide-react";
import { PipelineStepper } from "../components/PipelineStepper";
import { useTheme } from "../context/ThemeContext";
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

function resolveStatus(value: string | undefined, jobStatus: GenerationJobStatus["status"] | undefined): AgentStatus {
  if (value?.startsWith("failed:")) return "failed";
  if (value === "complete") return "completed";
  if (value === "running") return "running";
  if (jobStatus === "complete") return "completed";
  return "pending";
}

function AgentCard({ agent }: { agent: AgentCardData }) {
  const T = useTheme();
  const config = {
    completed: { bg: "#052E16", color: "#34D399", label: "Completed", icon: CheckCircle2 },
    running: { bg: "rgba(79,70,229,0.18)", color: "#818CF8", label: "Running", icon: Zap },
    pending: { bg: "#0D1117", color: "#475569", label: "Pending", icon: Clock },
    failed: { bg: "rgba(127,29,29,0.35)", color: "#F87171", label: "Failed", icon: AlertCircle },
  }[agent.status];
  const Icon = config.icon;
  return <div className="p-4 flex flex-col gap-2 relative overflow-hidden" style={{ background: T.cardBg, borderRadius: 12, border: agent.status === "running" ? "1px solid rgba(79,70,229,0.6)" : agent.status === "failed" ? "1px solid rgba(248,113,113,0.5)" : `1px solid ${T.cardBorder}`, boxShadow: agent.status === "running" ? "0 0 18px rgba(79,70,229,0.18)" : "none" }}>
    {agent.status === "running" && <div className="absolute bottom-0 left-0 h-0.5 w-full animate-pulse" style={{ background: "#818CF8" }} />}
    <div className="flex items-center justify-between gap-2"><span className="text-xs font-semibold px-2 py-0.5 rounded" style={{ background: "rgba(79,70,229,0.15)", color: "#818CF8" }}>#{agent.id}</span><span className="flex items-center gap-1 text-xs px-2 py-0.5 rounded-full font-medium" style={{ background: config.bg, color: config.color }}><Icon className={agent.status === "running" ? "w-3 h-3 animate-pulse" : "w-3 h-3"} />{config.label}</span></div>
    <span className="text-xs font-mono self-start px-2 py-0.5 rounded-lg" style={{ background: T.divider, color: T.textMuted }}>{agent.model}</span><p className="text-sm font-medium leading-snug" style={{ color: T.textPrimary }}>{agent.label}</p><p className="text-xs break-words" style={{ color: agent.status === "failed" ? "#FCA5A5" : T.textSecondary }}>{agent.detail}</p>
  </div>;
}

function SectionTitle({ label }: { label: string }) {
  const T = useTheme();
  return <div className="flex items-center gap-3 mb-3"><span className="text-xs font-semibold flex-shrink-0" style={{ color: "#4F46E5", letterSpacing: "0.1em", textTransform: "uppercase" }}>{label}</span><div className="flex-1 h-px" style={{ background: T.divider }} /></div>;
}

export function AgentsScreen() {
  const navigate = useNavigate(); const [searchParams] = useSearchParams(); const T = useTheme();
  const courseId = searchParams.get("course"); const jobId = searchParams.get("job") ?? getActiveGenerationJob(courseId);
  const [course, setCourse] = useState<CourseDetailResponse | null>(null); const [job, setJob] = useState<GenerationJobStatus | null>(null); const [error, setError] = useState<string | null>(null);

  useEffect(() => { if (!courseId) return; let cancelled = false; void courseApi.get(courseId).then((value) => { if (!cancelled) setCourse(value); }).catch((reason) => { if (!cancelled) setError(reason instanceof Error ? reason.message : "Unable to load the course."); }); return () => { cancelled = true; }; }, [courseId]);
  useEffect(() => {
    if (!jobId) return; let cancelled = false; let timer: number | undefined;
    const poll = async () => {
      try { const next = await generateApi.status(jobId); if (cancelled) return; setJob(next); if (next.status === "complete" || next.status === "failed") { if (courseId) setCourse(await courseApi.get(courseId)); return; } }
      catch (reason) { if (!cancelled) setError(reason instanceof Error ? reason.message : "Unable to refresh generation progress."); }
      if (!cancelled) timer = window.setTimeout(poll, 1500);
    };
    void poll(); return () => { cancelled = true; if (timer) window.clearTimeout(timer); };
  }, [courseId, jobId]);

  const cards = useMemo<AgentCardData[]>(() => ALL_AGENTS.map((agent) => { const raw = job?.progress?.[agent.key]; const status = resolveStatus(raw, job?.status); return { ...agent, status, detail: raw?.startsWith("failed:") ? raw.replace(/^failed:\s*/, "") : status === "running" ? "Working now — this updates automatically." : status === "completed" ? "Completed successfully." : "Waiting for earlier pipeline steps." }; }), [job]);
  const counts = { completed: cards.filter((card) => card.status === "completed").length, running: cards.filter((card) => card.status === "running").length, pending: cards.filter((card) => card.status === "pending").length, failed: cards.filter((card) => card.status === "failed").length };
  const finished = counts.completed + counts.failed; const percentage = Math.round((finished / cards.length) * 100); const terminal = job?.status === "complete" || job?.status === "failed";
  const statusText = error ?? (job?.status === "failed" ? "Generation stopped — see the failed agent below." : job?.status === "complete" ? "Generation complete" : job ? "Live updates every 1.5 seconds" : "Waiting for generation status");

  const statCards = [
    { label: "Pipeline Steps", value: cards.length, color: T.textPrimary, icon: Bot, bg: "rgba(79,70,229,0.12)", iconColor: "#818CF8" }, { label: "Completed", value: counts.completed, color: "#34D399", icon: CheckCircle2, bg: "rgba(52,211,153,0.12)", iconColor: "#34D399" }, { label: "Running", value: counts.running, color: "#818CF8", icon: Loader2, bg: "rgba(129,140,248,0.12)", iconColor: "#818CF8" }, { label: "Pending", value: counts.pending, color: T.textMuted, icon: Clock, bg: "rgba(71,85,105,0.12)", iconColor: T.textMuted }, { label: "Failed", value: counts.failed, color: "#F87171", icon: AlertCircle, bg: "rgba(248,113,113,0.12)", iconColor: "#F87171" },
  ];
  return <div className="h-full flex flex-col" style={{ background: T.pageBg }}><PipelineStepper currentStep={2} /><div className="flex-1 p-8 overflow-auto"><div className="max-w-6xl mx-auto">
    <div className="flex items-start justify-between mb-4"><div><h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>AI Agent Pipeline</h1><p className="text-sm mt-0.5" style={{ color: T.textSecondary }}>{statusText}</p></div><div className="flex items-center gap-1.5" style={{ color: T.textSecondary, fontSize: 13 }}><Clock className="w-4 h-4" />{job?.status ?? "connecting"}</div></div>
    <div className="mb-7"><div className="flex justify-between text-xs mb-2" style={{ color: T.textSecondary }}><span>{finished} of {cards.length} agents finished</span><span>{percentage}%</span></div><div className="h-2 rounded-full overflow-hidden" style={{ background: T.divider }}><div className="h-full rounded-full transition-all duration-500" style={{ width: `${percentage}%`, background: counts.failed ? "#F87171" : "#4F46E5" }} /></div></div>
    <div className="grid grid-cols-5 gap-3 mb-8">{statCards.map(({ label, value, color, icon: Icon, bg, iconColor }) => <div key={label} className="p-4 rounded-xl" style={{ ...T.cardStyle }}><div className="flex items-center gap-2 mb-2"><div className="w-7 h-7 rounded-lg flex items-center justify-center" style={{ background: bg }}><Icon className={label === "Running" && value ? "w-3.5 h-3.5 animate-spin" : "w-3.5 h-3.5"} style={{ color: iconColor }} /></div><span className="text-xs" style={{ color: T.textMuted }}>{label}</span></div><p className="text-2xl font-semibold" style={{ color }}>{value}</p></div>)}</div>
    {course && <div className="mb-6 p-4 rounded-xl flex items-center justify-between" style={{ ...T.cardStyle }}><div><p className="text-sm font-medium" style={{ color: T.textPrimary }}>{course.course_name}</p><p className="text-xs" style={{ color: T.textSecondary }}>{course.course_code}</p></div>{terminal && job?.status === "complete" && <button onClick={() => navigate(`/evaluator?course=${course.id}`)} className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium" style={{ background: "#4F46E5", color: "white" }}>Continue <ArrowRight className="w-3.5 h-3.5" /></button>}</div>}
    {AGENT_LAYERS.map((layer) => <section key={layer.title} className="mb-7"><SectionTitle label={layer.title} /><div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">{layer.agents.map((agent) => <AgentCard key={agent.key} agent={cards.find((card) => card.key === agent.key)!} />)}</div></section>)}
  </div></div></div>;
}
