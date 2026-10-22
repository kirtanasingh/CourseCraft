import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { AlertCircle, ArrowRight, Brain, CheckCircle2, Loader2 } from "lucide-react";
import { PipelineStepper } from "../components/PipelineStepper";
import { useTheme } from "../context/ThemeContext";
import { generateApi, saveActiveGenerationJob, getActiveGenerationJob, type GenerationJobStatus } from "../lib/api";

const POLL_MS = 1500;

function countByStatus(progress: Record<string, string>, want: string): number {
  return Object.values(progress).filter((v) => v === want || v.startsWith(`${want}:`)).length;
}

export function ProcessingScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const T = useTheme();
  const courseId = searchParams.get("course");

  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<GenerationJobStatus | null>(null);
  const [starting, setStarting] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  // Start (or resume) the job once, on mount. Never auto-navigates away.
  useEffect(() => {
    let cancelled = false;

    const begin = async () => {
      if (!courseId) {
        setError("Missing course id. Start generation from the upload screen.");
        setStarting(false);
        return;
      }
      setStarting(true);
      setError(null);
      try {
        const existing = getActiveGenerationJob(courseId);
        if (existing) {
          if (!cancelled) setJobId(existing);
        } else {
          const response = await generateApi.start(courseId);
          if (cancelled) return;
          saveActiveGenerationJob(courseId, response.job_id);
          setJobId(response.job_id);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Unable to start generation.");
        }
      } finally {
        if (!cancelled) setStarting(false);
      }
    };

    void begin();
    return () => {
      cancelled = true;
    };
  }, [courseId]);

  // Poll status for as long as this screen is mounted. Stops cleanly on
  // unmount (navigating away) but never redirects the user itself -- the
  // whole point is that visiting/leaving this screen never disturbs the
  // real background job.
  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;

    const tick = async () => {
      try {
        const next = await generateApi.status(jobId);
        if (cancelled) return;
        setJob(next);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Unable to fetch generation status.");
        }
      }
    };

    void tick();
    pollRef.current = window.setInterval(tick, POLL_MS);
    return () => {
      cancelled = true;
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, [jobId]);

  const totalAgents = 17;
  const completed = job ? countByStatus(job.progress, "complete") : 0;
  const failed = job ? countByStatus(job.progress, "failed") : 0;
  const percent = job ? Math.round((completed / totalAgents) * 100) : 0;

  const isRunning = job?.status === "queued" || job?.status === "running";
  const isDone = job?.status === "complete";
  const isFailed = job?.status === "failed";

  return (
    <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
      <PipelineStepper currentStep={1} />

      <div className="flex-1 p-8 overflow-auto">
        <div className="max-w-5xl mx-auto">
          <div className="mb-8">
            <h1 style={{ color: T.textPrimary }}>Processing Course Materials</h1>
            <p style={{ color: T.textSecondary }}>
              {starting
                ? "Connecting to the generation job..."
                : isDone
                ? "Generation complete. You can review the results whenever you're ready."
                : isFailed
                ? "Generation failed. See details below."
                : "Generation is running in the background. You can stay on this screen, or visit any other step -- it won't be interrupted."}
            </p>
          </div>

          <div className="mb-6">
            <div className="h-1.5 rounded-full overflow-hidden" style={{ background: T.divider }}>
              <div
                className="h-full rounded-full transition-all duration-700"
                style={{ background: isFailed ? "#F87171" : "#4F46E5", width: `${starting ? 5 : percent}%` }}
              />
            </div>
            {!starting && job && (
              <p className="text-xs mt-2" style={{ color: T.textSecondary }}>
                {completed}/{totalAgents} agents complete{failed > 0 ? `, ${failed} failed` : ""}
              </p>
            )}
          </div>

          {error && (
            <div className="mb-6 p-4 rounded-xl flex items-center gap-3" style={{ ...T.cardStyle, borderColor: "#7F1D1D" }}>
              <AlertCircle className="w-5 h-5" style={{ color: "#F87171" }} />
              <div>
                <p className="text-sm font-medium" style={{ color: T.textPrimary }}>Something went wrong</p>
                <p className="text-xs" style={{ color: T.textSecondary }}>{error}</p>
              </div>
            </div>
          )}

          <div className="p-6 rounded-xl" style={{ ...T.cardStyle }}>
            <div className="flex items-center gap-3 mb-6">
              <Brain className="w-6 h-6" style={{ color: "#4F46E5" }} />
              <h2 style={{ color: T.textPrimary }}>Pipeline Status</h2>
            </div>

            {starting || !job ? (
              <div className="flex items-center gap-3 p-4">
                <Loader2 className="w-5 h-5 animate-spin" style={{ color: "#818CF8" }} />
                <span className="text-sm" style={{ color: T.textSecondary }}>Waiting for the job to report in...</span>
              </div>
            ) : (
              <div className="space-y-2 max-h-80 overflow-auto">
                {Object.entries(job.progress).map(([agent, status]) => (
                  <div
                    key={agent}
                    className="flex items-center justify-between p-3 rounded-lg text-sm"
                    style={{ background: T.subCardBg, border: `1px solid ${T.cardBorder}` }}
                  >
                    <span style={{ color: T.textPrimary }}>{agent}</span>
                    <span
                      style={{
                        color: status.startsWith("failed")
                          ? "#F87171"
                          : status === "complete"
                          ? "#10B981"
                          : "#818CF8",
                      }}
                    >
                      {status}
                    </span>
                  </div>
                ))}
                {Object.keys(job.progress).length === 0 && (
                  <p className="text-sm" style={{ color: T.textSecondary }}>No agents have reported in yet.</p>
                )}
              </div>
            )}
          </div>

          {job && (isDone || isRunning) && courseId && (
            <div className="mt-6 flex justify-end">
              <button
                onClick={() => navigate(`/agents?course=${courseId}&job=${jobId}`)}
                className="flex items-center gap-2 px-4 py-2 rounded-xl text-white text-sm font-medium"
                style={{ background: "#4F46E5" }}
              >
                View agent summary
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          )}

          {isDone && (
            <div className="mt-4 flex items-center gap-2 text-sm" style={{ color: "#10B981" }}>
              <CheckCircle2 className="w-4 h-4" />
              All agents finished. Head to Evaluation or Review whenever you're ready.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}