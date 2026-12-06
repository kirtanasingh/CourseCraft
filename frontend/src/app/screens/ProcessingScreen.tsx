import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { AlertCircle, AlertTriangle, ArrowRight, Brain, CheckCircle2, Loader2, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { PipelineStepper } from "../components/PipelineStepper";
import { StatusBadge } from "../components/ThemeComponents";
import { StaggerItem } from "../components/ui/Motion";
import { Skeleton } from "../components/ui/skeleton";
import { useTheme } from "../context/ThemeContext";
import { generateApi, saveActiveGenerationJob, getActiveGenerationJob, type GenerationJobStatus } from "../lib/api";

const POLL_MS = 1500;

function countByStatus(progress: Record<string, string>, want: string): number {
  return Object.values(progress).filter((v) => {
    if (want === "complete") {
      return v === "complete" || v.startsWith("skipped") || v.startsWith("degraded");
    }
    return v === want || v.startsWith(`${want}:`);
  }).length;
}

export function ProcessingScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const T = useTheme();
  const courseId = searchParams.get("course");

  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<GenerationJobStatus | null>(null);
  const [starting, setStarting] = useState(true);
  const [retryingResearch, setRetryingResearch] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  const handleRetryResearch = async () => {
    if (!courseId) return;
    setRetryingResearch(true);
    try {
      const res = await generateApi.retryResearch(courseId);
      setJob((prev) =>
        prev
          ? {
              ...prev,
              progress: { ...prev.progress, ...res.progress },
              has_degraded: res.has_degraded,
              degraded_agents: res.degraded_agents,
              search_banner: res.search_banner,
              search_quota_exhausted: Boolean(res.search_status?.quota_exhausted),
              search_status: res.search_status,
            }
          : prev
      );
      if (res.has_degraded) {
        toast.warning("Search still degraded — free fallback sources kept.");
      } else {
        toast.success("Layer 3 research agents updated cleanly.");
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not retry research");
    } finally {
      setRetryingResearch(false);
    }
  };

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
        if (next.status === "complete" || next.status === "failed") {
          if (pollRef.current) {
            window.clearInterval(pollRef.current);
            pollRef.current = null;
          }
        }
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
  const degradedCount = job ? countByStatus(job.progress, "degraded") : 0;
  const failed = job ? countByStatus(job.progress, "failed") : 0;
  const percent = job ? Math.round((completed / totalAgents) * 100) : 0;

  const isRunning = job?.status === "queued" || job?.status === "running";
  const isDone = job?.status === "complete";
  const isFailed = job?.status === "failed";
  const showQuotaBanner = Boolean(job && (job.has_degraded || job.search_quota_exhausted || degradedCount > 0));

  return (
    <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
      <PipelineStepper currentStep={1} />

      <div className="flex-1 p-8 overflow-auto">
        <div className="max-w-5xl mx-auto">
          <div className="mb-8">
            <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>Processing Course Materials</h1>
            <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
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
                className="h-full rounded-full cc-progress-fill"
                style={{ background: isFailed ? T.status.danger.text : T.accent, width: `${starting ? 5 : percent}%` }}
              />
            </div>
            {!starting && job && (
              <p className="text-xs mt-2" style={{ color: T.textSecondary }}>
                {completed}/{totalAgents} agents complete
                {degradedCount > 0 ? ` (${degradedCount} degraded using free fallback sources)` : ""}
                {failed > 0 ? `, ${failed} failed` : ""}
              </p>
            )}
          </div>

          {showQuotaBanner && (
            <div
              role="status"
              data-testid="search-quota-banner"
              className="mb-6 p-4 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              style={{
                borderColor: T.status.warning.border,
                background: T.status.warning.bg,
              }}
            >
              <div className="flex items-start gap-3 min-w-0">
                <AlertTriangle className="w-5 h-5 flex-shrink-0 mt-0.5" style={{ color: T.status.warning.text }} />
                <div className="min-w-0">
                  <p className="text-sm font-semibold" style={{ color: T.status.warning.text }}>
                    {job?.search_banner || "Search quota reached: some research sections use free sources"}
                  </p>
                  <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                    Core AAP sections completed normally. Research details were recorded in Sources &amp; Verification and can be re-run once search quota resets.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => void handleRetryResearch()}
                disabled={retryingResearch || isRunning}
                className="px-3.5 py-2 rounded-xl text-xs font-semibold border inline-flex items-center gap-1.5 shrink-0 cursor-pointer"
                style={{
                  background: T.surfaceRaised,
                  borderColor: T.status.warning.border,
                  color: T.textPrimary,
                  opacity: retryingResearch || isRunning ? 0.6 : 1,
                }}
              >
                {retryingResearch ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
                Retry research
              </button>
            </div>
          )}

          {(error || (isFailed && job?.error)) && (
            <div className="mb-6 p-4 rounded-xl flex items-start gap-3" style={{ ...T.cardStyle, borderColor: T.status.danger.border, background: T.status.danger.bg }}>
              <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5" style={{ color: T.status.danger.text }} />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium" style={{ color: T.status.danger.text }}>Generation Error</p>
                <p className="text-xs mt-1 whitespace-pre-wrap break-words font-mono" style={{ color: T.status.danger.text }}>
                  {error || job?.error}
                </p>
              </div>
            </div>
          )}

          <div className="p-6 rounded-xl" style={{ ...T.cardStyle }}>
            <div className="flex items-center gap-3 mb-6">
              <Brain className="w-6 h-6" style={{ color: T.accent }} />
              <h2 className="text-lg font-semibold" style={{ color: T.textPrimary }}>Pipeline Status</h2>
            </div>

            {starting || !job ? (
              <div className="space-y-2.5" aria-busy="true" aria-label="Loading pipeline agents">
                {[0, 1, 2, 3, 4].map((idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between p-3 rounded-lg"
                    style={{ background: T.subCardBg, border: `1px solid ${T.cardBorder}` }}
                  >
                    <Skeleton className="h-4 w-44" />
                    <Skeleton className="h-5 w-20 rounded-full" />
                  </div>
                ))}
              </div>
            ) : (
              <div className="space-y-2 max-h-80 overflow-auto">
                {Object.entries(job.progress).map(([agent, status], idx) => (
                  <StaggerItem
                    key={agent}
                    index={idx}
                    stepMs={30}
                    maxDelayMs={210}
                    className="flex items-center justify-between p-3 rounded-lg text-sm transition-colors"
                    style={{ background: T.subCardBg, border: `1px solid ${T.cardBorder}` }}
                  >
                    <span style={{ color: T.textPrimary }}>{agent}</span>
                    <span key={status} className="cc-chip-animate inline-flex">
                      <StatusBadge
                        variant={
                          status.startsWith("failed")
                            ? "failed"
                            : status.startsWith("degraded")
                            ? "warning"
                            : status === "complete" || status.startsWith("skipped")
                            ? "success"
                            : "running"
                        }
                        label={status}
                      />
                    </span>
                  </StaggerItem>
                ))}
                {Object.keys(job.progress).length === 0 && (
                  <p className="text-sm" style={{ color: T.textSecondary }}>
                    {isFailed && job.error
                      ? `Pipeline stopped before dispatching agents: ${job.error}`
                      : "No agents have reported in yet."}
                  </p>
                )}
              </div>
            )}
          </div>

          {isFailed && (
            <div className="mt-6 flex justify-end gap-3">
              <button
                onClick={() => navigate(courseId ? `/upload?course=${courseId}` : "/upload")}
                className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium shadow-sm"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Back to AAP Setup & Retry
              </button>
            </div>
          )}

          {job && (isDone || isRunning) && courseId && (
            <div className="mt-6 flex justify-end">
              <button
                onClick={() => navigate(`/agents?course=${courseId}&job=${jobId}`)}
                className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium shadow-sm"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                View agent summary
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          )}

          {isDone && (
            <div className="mt-4 flex items-center gap-2 text-sm" style={{ color: T.status.success.text }}>
              <CheckCircle2 className="w-4 h-4" />
              All agents finished. Head to Evaluation or Review whenever you're ready.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}