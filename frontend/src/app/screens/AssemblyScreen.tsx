import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import {
  AlertTriangle,
  Archive,
  ArrowRight,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  Play,
  RotateCcw,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { PipelineStepper } from "../components/PipelineStepper";
import { useTheme } from "../context/ThemeContext";
import { SizeBadge, StatusBadge, type StatusVariant } from "../components/ThemeComponents";
import { StaggerItem } from "../components/ui/Motion";
import { SkeletonCard } from "../components/ui/skeleton";
import {
  courseApi,
  courseDocumentsApi,
  type AssemblyPreviewResponse,
  type AssemblyStepItem,
  type CourseListItem,
  type DocumentJobResponse,
  type DocumentSummaryItem,
} from "../lib/api";

// Module-level deduplication map prevents React StrictMode double-mount from firing two starts
const inFlightAutoStartByCourse = new Map<string, Promise<DocumentJobResponse>>();

const DEFAULT_STEP_BLUEPRINT: AssemblyStepItem[] = [
  { key: "aap", label: "Generating Academic Administration Plan (AAP)", sub: "Document 1 of 5", status: "pending" },
  { key: "handbook", label: "Generating Lecturer Handbook", sub: "Document 2 of 5", status: "pending" },
  { key: "detailed_syllabus", label: "Generating Detailed Syllabus", sub: "Document 3 of 5", status: "pending" },
  { key: "audit", label: "Generating Question Paper Audit", sub: "Document 4 of 5", status: "pending" },
  { key: "question_paper", label: "Generating Question Paper", sub: "Document 5 of 5", status: "pending" },
  { key: "zip", label: "Packaging course ZIP bundle", sub: "Bundling generated DOCX files for download", status: "pending" },
];

export function AssemblyScreen() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const T = useTheme();

  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [courseId, setCourseId] = useState<string>(searchParams.get("course") ?? "");
  const [preview, setPreview] = useState<AssemblyPreviewResponse | null>(null);
  const [steps, setSteps] = useState<AssemblyStepItem[]>(DEFAULT_STEP_BLUEPRINT);
  const [documents, setDocuments] = useState<DocumentSummaryItem[]>([]);
  const [zipFilename, setZipFilename] = useState<string>("");
  const [zipSizeLabel, setZipSizeLabel] = useState<string>("—");
  const [progress, setProgress] = useState<number>(0);
  const [statusMessage, setStatusMessage] = useState<string>("Ready to assemble course documents");
  const [loadingPreview, setLoadingPreview] = useState<boolean>(true);
  const [assembling, setAssembling] = useState<boolean>(false);
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(0);
  const [estimatedRemainingSeconds, setEstimatedRemainingSeconds] = useState<number | null>(null);
  const [retryingKey, setRetryingKey] = useState<string | null>(null);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);

  const pollTimerRef = useRef<number | null>(null);
  const activeJobIdRef = useRef<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (pollTimerRef.current) window.clearTimeout(pollTimerRef.current);
    };
  }, []);

  // Client-side elapsed timer ticks smoothly while assembling
  useEffect(() => {
    if (!assembling) return;
    const t = window.setInterval(() => {
      setElapsedSeconds((prev) => Number((prev + 0.3).toFixed(1)));
      setEstimatedRemainingSeconds((prev) => (prev !== null ? Math.max(0, Number((prev - 0.3).toFixed(1))) : null));
    }, 300);
    return () => window.clearInterval(t);
  }, [assembling]);

  // Load user's courses and resolve active courseId cleanly
  useEffect(() => {
    let active = true;
    courseApi
      .list()
      .then((list) => {
        if (!active) return;
        setCourses(list);
        if (!courseId && list.length > 0) {
          setCourseId(list[0].id);
        }
      })
      .catch((err) => {
        toast.error(err instanceof Error ? err.message : "Failed to load courses");
      });
    return () => {
      active = false;
    };
  }, [courseId]);

  const applyPreviewData = useCallback((p: AssemblyPreviewResponse) => {
    setPreview(p);
    setDocuments(p.documents);
    setZipFilename(p.zip_filename);
    setZipSizeLabel(p.zip_size_label || "—");
    if (p.active_job && Array.isArray(p.active_job.steps) && p.active_job.steps.length > 0) {
      setSteps(p.active_job.steps);
      setProgress(p.active_job.progress ?? 5);
      setStatusMessage(p.active_job.current_message || "Assembling documents...");
      if (typeof p.active_job.elapsed_seconds === "number") {
        setElapsedSeconds(p.active_job.elapsed_seconds);
      }
      if (typeof p.active_job.estimated_remaining_seconds === "number") {
        setEstimatedRemainingSeconds(p.active_job.estimated_remaining_seconds);
      }
      return;
    }
    const derivedSteps: AssemblyStepItem[] = p.documents.map((d) => ({
      key: d.key,
      label: `Generating ${d.label}`,
      sub: d.filename,
      status:
        d.status === "generated"
          ? "completed"
          : d.status === "failed" || d.status.startsWith("Not created")
            ? "failed"
            : "pending",
      reason: d.reason || "",
    }));
    const allDone = p.documents.length > 0 && p.documents.every((d) => d.status === "generated");
    derivedSteps.push({
      key: "zip",
      label: "Packaging course ZIP bundle",
      sub: p.zip_filename,
      status: allDone && p.zip_size_bytes > 0 ? "completed" : "pending",
    });
    setSteps(derivedSteps);
    setProgress(allDone ? 100 : 0);
    if (p.all_approved === false && (p.missing_sections?.length ?? 0) > 0) {
      setStatusMessage("Approval incomplete — approve remaining sections in Review before assembly");
    } else if (allDone && !p.needs_reassembly) {
      setStatusMessage("All documents assembled and up to date");
    } else {
      setStatusMessage("Ready to assemble course documents");
    }
  }, []);

  const loadPreview = useCallback(async (cid: string): Promise<AssemblyPreviewResponse | null> => {
    if (!cid) return null;
    setLoadingPreview(true);
    try {
      const p = await courseDocumentsApi.getAssemblyPreview(cid);
      if (!mountedRef.current) return null;
      applyPreviewData(p);
      return p;
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load assembly preview");
      return null;
    } finally {
      if (mountedRef.current) setLoadingPreview(false);
    }
  }, [applyPreviewData]);

  const pollJobUntilDone = useCallback(
    async (cid: string, jobId: string) => {
      if (activeJobIdRef.current === jobId && assembling) return;
      activeJobIdRef.current = jobId;
      while (mountedRef.current && activeJobIdRef.current === jobId) {
        await new Promise<void>((resolve) => {
          pollTimerRef.current = window.setTimeout(resolve, 400);
        });
        if (!mountedRef.current || activeJobIdRef.current !== jobId) return;
        const job = await courseDocumentsApi.getJobStatus(cid, jobId);
        if (!mountedRef.current || activeJobIdRef.current !== jobId) return;

        if (Array.isArray(job.steps) && job.steps.length > 0) {
          setSteps(job.steps);
        }
        if (Array.isArray(job.documents) && job.documents.length > 0) {
          setDocuments(job.documents);
        }
        if (job.zip_filename) setZipFilename(job.zip_filename);
        if (job.zip_size_label) setZipSizeLabel(job.zip_size_label);
        if (typeof job.elapsed_seconds === "number") setElapsedSeconds(job.elapsed_seconds);
        if (typeof job.estimated_remaining_seconds === "number") {
          setEstimatedRemainingSeconds(job.estimated_remaining_seconds);
        }
        setProgress(job.progress ?? 0);
        setStatusMessage(job.current_message || "Assembling documents...");

        if (["complete", "success", "partial", "failed"].includes(job.status)) {
          activeJobIdRef.current = null;
          setAssembling(false);
          setEstimatedRemainingSeconds(0);
          await loadPreview(cid);
          if (job.status === "success" || job.status === "complete") {
            toast.success("All course documents assembled successfully.");
          } else if (job.status === "partial") {
            toast.warning(job.current_message || "Assembly finished with one or more incomplete documents.");
          } else {
            toast.error(job.current_message || "Assembly job failed.");
          }
          return;
        }
      }
    },
    [assembling, loadPreview]
  );

  const handleStartAssembly = useCallback(
    async (onlyKeys?: string[], force = true) => {
      if (!courseId || assembling) return;
      setAssembling(true);
      setElapsedSeconds(0);
      setEstimatedRemainingSeconds(12);
      setProgress(8);
      setStatusMessage(
        onlyKeys?.length
          ? `Retrying ${onlyKeys.join(", ")}...`
          : "Starting parallel document assembly..."
      );
      try {
        const started = await courseDocumentsApi.startJob(courseId, "all", onlyKeys, force);
        if (!mountedRef.current) return;
        if (started.steps?.length) setSteps(started.steps);
        if (typeof started.elapsed_seconds === "number") setElapsedSeconds(started.elapsed_seconds);
        if (typeof started.estimated_remaining_seconds === "number") {
          setEstimatedRemainingSeconds(started.estimated_remaining_seconds);
        }
        if (started.already_complete) {
          setProgress(100);
          setStatusMessage(started.current_message || "Already assembled for current approved sections.");
          setAssembling(false);
          await loadPreview(courseId);
          return;
        }
        await pollJobUntilDone(courseId, started.job_id);
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Failed to start document assembly");
        if (mountedRef.current) setAssembling(false);
      }
    },
    [assembling, courseId, loadPreview, pollJobUntilDone]
  );

  // On course change / arrival: load preview, attach to active job, OR idempotently auto-start when all sections approved
  useEffect(() => {
    if (!courseId) {
      setLoadingPreview(false);
      return;
    }
    let cancelled = false;
    activeJobIdRef.current = null;
    if (pollTimerRef.current) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }

    void (async () => {
      const p = await loadPreview(courseId);
      if (!p || cancelled || !mountedRef.current) return;

      // 1. If a job is already running (e.g. page refresh or second tab), attach cleanly
      if (p.active_job_id) {
        setAssembling(true);
        await pollJobUntilDone(courseId, p.active_job_id);
        return;
      }

      // 2. If sections are NOT all approved, do not auto-start (UI shows exact missing items)
      if (p.all_approved === false) {
        return;
      }

      // 3. If already assembled and nothing changed, show finished state with Re-assemble button
      if (!p.needs_reassembly && p.can_auto_start === false) {
        return;
      }

      // 4. Auto-start assembly cleanly with strict double-start guard (handles React StrictMode)
      if (p.all_approved && p.needs_reassembly) {
        setAssembling(true);
        setElapsedSeconds(0);
        setEstimatedRemainingSeconds(12);
        setProgress(8);
        setStatusMessage("Auto-starting document assembly...");
        try {
          let req = inFlightAutoStartByCourse.get(courseId);
          if (!req) {
            req = courseDocumentsApi.startJob(courseId, "all", undefined, false).finally(() => {
              inFlightAutoStartByCourse.delete(courseId);
            });
            inFlightAutoStartByCourse.set(courseId, req);
          }
          const started = await req;
          if (cancelled || !mountedRef.current) return;
          if (started.steps?.length) setSteps(started.steps);
          if (started.already_complete) {
            setProgress(100);
            setAssembling(false);
            await loadPreview(courseId);
            return;
          }
          await pollJobUntilDone(courseId, started.job_id);
        } catch (err) {
          if (!cancelled && mountedRef.current) {
            setAssembling(false);
            toast.error(err instanceof Error ? err.message : "Auto-assembly failed to start");
          }
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [courseId]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleRetryStep = async (docKey: string) => {
    if (!courseId || docKey === "zip") {
      await handleStartAssembly();
      return;
    }
    setRetryingKey(docKey);
    try {
      const res = await courseDocumentsApi.generateBundle(courseId, [docKey]);
      if (res.documents?.length) {
        setDocuments(res.documents);
      }
      if (res.zip_filename) setZipFilename(res.zip_filename);
      if (res.zip_size_label) setZipSizeLabel(res.zip_size_label);
      await loadPreview(courseId);
      const updated = res.documents?.find((d) => d.key === docKey);
      if (updated?.status === "generated") {
        toast.success(`Regenerated ${updated.filename}`);
      } else {
        toast.error(updated?.reason || `Could not generate ${docKey}`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Retry failed");
    } finally {
      if (mountedRef.current) setRetryingKey(null);
    }
  };

  const handleDownloadDoc = async (doc: DocumentSummaryItem) => {
    if (!courseId) return;
    setDownloadingKey(doc.key);
    try {
      await courseDocumentsApi.downloadSingleDoc(courseId, doc.key, doc.filename);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : `Failed to download ${doc.filename}`);
    } finally {
      setDownloadingKey(null);
    }
  };

  const handleDownloadZip = async () => {
    if (!courseId) return;
    setDownloadingKey("zip");
    try {
      await courseDocumentsApi.downloadAllZip(courseId);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to download course ZIP");
    } finally {
      setDownloadingKey(null);
    }
  };

  const docVariant = (status: string): StatusVariant => {
    if (status === "generated") return "success";
    if (status === "failed" || status.startsWith("Not created")) return "failed";
    if (status === "active") return "running";
    return "pending";
  };

  const generatedCount = documents.filter((d) => d.status === "generated").length;
  const anyGenerated = generatedCount > 0;

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <PipelineStepper currentStep={5} />

        <div className="flex-1 cc-page-scroll">
          <div className="cc-page-container space-y-6">
            {/* Header with Real Course Context & Selector */}
            <div className="flex flex-wrap items-start justify-between gap-4 min-w-0">
              <div>
                <h1 className="text-2xl font-semibold" style={{ color: T.text }}>
                  {preview
                    ? `Assembling ${preview.course_code} — ${preview.course_name}`
                    : "Assembling Your Course Documents"}
                </h1>
                <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                  {preview
                    ? `${preview.approved_sections_count} of ${preview.total_sections_count} sections approved (${preview.aap_approved_count} of ${preview.aap_total_count} AAP sections approved)`
                    : "Compiling verified sections into official Word documents and ZIP archive"}
                </p>
                {preview?.per_document_counts && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {Object.entries(preview.per_document_counts).map(([dt, cnt]) => {
                      const ok = cnt.approved >= cnt.total && cnt.total > 0;
                      return (
                        <span
                          key={dt}
                          className="text-[11px] font-medium px-2 py-0.5 rounded-md border"
                          style={{
                            background: ok ? T.status.success.bg : T.status.warning.bg,
                            borderColor: ok ? T.status.success.border : T.status.warning.border,
                            color: ok ? T.status.success.text : T.status.warning.text,
                          }}
                        >
                          {cnt.label}: {cnt.approved}/{cnt.total}
                        </span>
                      );
                    })}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                {courses.length > 0 && (
                  <select
                    value={courseId}
                    onChange={(e) => {
                      setCourseId(e.target.value);
                      setSearchParams({ course: e.target.value });
                    }}
                    className="px-3 py-2 rounded-lg border text-xs font-medium"
                    style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                  >
                    {courses.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.course_code ? `${c.course_code} — ${c.course_name}` : c.course_name}
                      </option>
                    ))}
                  </select>
                )}

                <button
                  type="button"
                  disabled={!courseId || assembling || preview?.all_approved === false}
                  onClick={() => void handleStartAssembly(undefined, true)}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-50"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  {assembling ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      Assembling...
                    </>
                  ) : (
                    <>
                      {anyGenerated ? <RotateCcw className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      {anyGenerated ? "Re-assemble" : "Assemble Bundle"}
                    </>
                  )}
                </button>

                <button
                  type="button"
                  disabled={!courseId}
                  onClick={() => navigate(`/output?course=${encodeURIComponent(courseId)}`)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-medium disabled:opacity-50"
                  style={{ borderColor: T.border, background: T.surfaceSunken, color: T.text }}
                >
                  Output Screen
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {preview && preview.all_approved === false && (preview.missing_sections?.length ?? 0) > 0 && (
              <div
                className="rounded-xl border p-4 space-y-2"
                style={{
                  background: T.status.warning.bg,
                  borderColor: T.status.warning.border,
                  color: T.status.warning.text,
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold">
                    <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                    <span>
                      Assembly paused — {preview.missing_sections!.length} section
                      {preview.missing_sections!.length === 1 ? "" : "s"} still need approval
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate(`/review?course=${encodeURIComponent(courseId)}`)}
                    className="text-xs font-semibold underline hover:opacity-80"
                  >
                    Go to Review
                  </button>
                </div>
                <ul className="list-disc pl-5 text-xs space-y-0.5 max-h-36 overflow-y-auto">
                  {preview.missing_sections!.map((m) => (
                    <li key={`${m.document_type}:${m.section_key}`}>
                      <strong>{m.document_label}:</strong> {m.title}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {loadingPreview && !preview ? (
              <div className="grid gap-6 md:grid-cols-5" aria-busy="true" aria-label="Loading course assembly details">
                <SkeletonCard lines={6} className="md:col-span-3" />
                <SkeletonCard lines={5} withFooter className="md:col-span-2" />
              </div>
            ) : !courseId ? (
              <div className="rounded-2xl p-8 text-center space-y-2" style={{ ...T.cardStyle }}>
                <AlertTriangle className="w-6 h-6 mx-auto" style={{ color: T.status.warning.text }} />
                <p className="text-sm font-medium" style={{ color: T.text }}>
                  No course selected
                </p>
                <p className="text-xs" style={{ color: T.textSecondary }}>
                  Create or select a course first to assemble official DOCX outputs and the ZIP package.
                </p>
              </div>
            ) : (
              <div className="grid gap-6 md:grid-cols-5">
                {/* LEFT — Real Assembly Progress Steps */}
                <div className="md:col-span-3 min-w-0 rounded-2xl p-4 sm:p-6" style={{ ...T.cardStyle }}>
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                    <div>
                      <h2 className="font-medium" style={{ color: T.text, fontSize: 15 }}>
                        Assembly Progress
                      </h2>
                      <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                        {statusMessage}
                      </p>
                    </div>
                    <div className="text-right text-xs" style={{ color: T.textSecondary }}>
                      {(assembling || elapsedSeconds > 0) && (
                        <span className="font-mono font-medium" style={{ color: T.text }}>
                          {assembling
                            ? `Elapsed: ${elapsedSeconds.toFixed(1)}s${
                                estimatedRemainingSeconds !== null && estimatedRemainingSeconds > 0
                                  ? ` · ~${Math.ceil(estimatedRemainingSeconds)}s left`
                                  : ""
                              }`
                            : `Completed in ${elapsedSeconds.toFixed(1)}s`}
                        </span>
                      )}
                      {!assembling && elapsedSeconds === 0 && preview?.last_assembled_at && (
                        <span>
                          Last assembled {new Date(preview.last_assembled_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-col divide-y" style={{ borderColor: T.divider }}>
                    {steps.map((step, i) => {
                      const isCompleted = step.status === "completed";
                      const isActive = step.status === "active";
                      const isFailed = step.status === "failed";
                      return (
                        <StaggerItem
                          key={step.key}
                          index={i}
                          stepMs={35}
                          className="flex flex-wrap sm:flex-nowrap items-start gap-3 sm:gap-4 py-4 min-w-0"
                          style={{ minHeight: 56 }}
                        >
                          <div className="flex-shrink-0 pt-0.5">
                            {isCompleted && (
                              <div
                                className="w-7 h-7 rounded-full flex items-center justify-center cc-chip-animate"
                                style={{ background: T.status.success.bg, border: `1px solid ${T.status.success.border}` }}
                              >
                                <CheckCircle2 className="w-4 h-4" style={{ color: T.status.success.text }} />
                              </div>
                            )}
                            {isActive && (
                              <div
                                className="w-7 h-7 rounded-full flex items-center justify-center cc-chip-animate"
                                style={{ background: T.status.running.bg, border: `2px solid ${T.status.running.border}` }}
                              >
                                <Loader2 className="w-3.5 h-3.5 animate-spin" style={{ color: T.status.running.text }} />
                              </div>
                            )}
                            {isFailed && (
                              <div
                                className="w-7 h-7 rounded-full flex items-center justify-center cc-chip-animate"
                                style={{ background: T.status.failed.bg, border: `1px solid ${T.status.failed.border}` }}
                              >
                                <XCircle className="w-4 h-4" style={{ color: T.status.failed.text }} />
                              </div>
                            )}
                            {step.status === "pending" && (
                              <div
                                className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-medium"
                                style={{ background: T.surfaceSunken, border: `1px solid ${T.border}`, color: T.textMuted }}
                              >
                                {i + 1}
                              </div>
                            )}
                          </div>

                          <div className="flex-1 min-w-0">
                            <p
                              className="text-sm font-medium leading-tight"
                              style={{ color: isFailed ? T.status.failed.text : isActive || isCompleted ? T.text : T.textMuted }}
                            >
                              {step.label}
                            </p>
                            <p className="text-xs mt-0.5 truncate" style={{ color: T.textSecondary }}>
                              {step.sub}
                              {typeof step.elapsed_seconds === "number" && isCompleted
                                ? ` · ${step.elapsed_seconds.toFixed(1)}s`
                                : ""}
                            </p>
                            {isFailed && step.reason && (
                              <p className="text-xs mt-1" style={{ color: T.status.failed.text }}>
                                {step.reason}
                              </p>
                            )}
                          </div>

                          <div className="flex items-center gap-2 flex-shrink-0">
                            {isFailed && step.key !== "zip" && (
                              <button
                                type="button"
                                disabled={retryingKey === step.key || assembling}
                                onClick={() => void handleRetryStep(step.key)}
                                className="cc-pressable inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] font-medium disabled:opacity-50"
                                style={{ borderColor: T.border, background: T.surfaceSunken, color: T.text }}
                              >
                                {retryingKey === step.key ? (
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                ) : (
                                  <RotateCcw className="w-3 h-3" />
                                )}
                                Retry
                              </button>
                            )}
                            <span key={step.status} className="cc-chip-animate inline-flex">
                              <StatusBadge
                                variant={
                                  isCompleted
                                    ? "success"
                                    : isActive
                                      ? "running"
                                      : isFailed
                                        ? "failed"
                                        : "pending"
                                }
                                label={
                                  isCompleted
                                    ? "Completed"
                                    : isActive
                                      ? "In Progress"
                                      : isFailed
                                        ? "Failed"
                                        : "Pending"
                                }
                              />
                            </span>
                          </div>
                        </StaggerItem>
                      );
                    })}
                  </div>

                  {/* Real Progress Bar */}
                  <div className="mt-5">
                    <div className="h-1.5 rounded-full overflow-hidden" style={{ background: T.divider }}>
                      <div
                        className="h-full rounded-full cc-progress-fill"
                        style={{ width: `${progress}%`, background: T.accent }}
                      />
                    </div>
                    <div className="flex justify-between mt-1.5 text-xs" style={{ color: T.textMuted }}>
                      <span>{generatedCount} of {documents.length || 5} documents ready</span>
                      <span>{progress}%</span>
                    </div>
                  </div>
                </div>

                {/* RIGHT — Real Output Files + Unified ZIP */}
                <div className="md:col-span-2 min-w-0 rounded-2xl p-4 sm:p-6 space-y-2" style={{ ...T.cardStyle }}>
                  <h2 className="font-medium mb-3" style={{ color: T.text, fontSize: 15 }}>
                    Output Files
                  </h2>

                  <div className="flex flex-col divide-y" style={{ borderColor: T.divider }}>
                    {documents.map((doc) => {
                      const variant = docVariant(doc.status);
                      const canDownload = doc.status === "generated";
                      return (
                        <div key={doc.key} className="flex items-center gap-3 py-3.5" style={{ minHeight: 60 }}>
                          <div
                            className="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
                            style={{ background: T.status.info.bg, border: `1px solid ${T.status.info.border}` }}
                          >
                            <FileText className="w-4 h-4" style={{ color: T.status.info.text }} />
                          </div>

                          <div className="flex-1 min-w-0">
                            <p className="text-xs font-medium truncate" style={{ color: T.text }}>
                              {doc.filename}
                            </p>
                            <p className="text-[11px] mt-0.5 truncate" style={{ color: T.textSecondary }}>
                              {doc.label}
                            </p>
                          </div>

                          <div className="flex flex-col items-end gap-1 flex-shrink-0">
                            <SizeBadge size={doc.size_label || "—"} />
                            <div className="flex items-center gap-1.5">
                              <StatusBadge
                                variant={variant}
                                label={
                                  doc.status === "generated"
                                    ? "Ready"
                                    : doc.status === "pending"
                                      ? "Pending"
                                      : "Missing"
                                }
                              />
                              {canDownload && (
                                <button
                                  type="button"
                                  disabled={downloadingKey === doc.key}
                                  onClick={() => void handleDownloadDoc(doc)}
                                  title={`Download ${doc.filename}`}
                                  className="p-1 rounded border hover:opacity-80"
                                  style={{ borderColor: T.border, color: T.textAccent }}
                                >
                                  {downloadingKey === doc.key ? (
                                    <Loader2 className="w-3 h-3 animate-spin" />
                                  ) : (
                                    <Download className="w-3 h-3" />
                                  )}
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      );
                    })}

                    {/* ZIP Bundle Row */}
                    {zipFilename && (
                      <div className="flex items-center gap-3 py-3.5" style={{ minHeight: 60 }}>
                        <div
                          className="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
                          style={{ background: T.surfaceSunken, border: `1px solid ${T.border}` }}
                        >
                          <Archive className="w-4 h-4" style={{ color: T.textSecondary }} />
                        </div>

                        <div className="flex-1 min-w-0">
                          <p className="text-xs font-medium truncate" style={{ color: T.text }}>
                            {zipFilename}
                          </p>
                          <p className="text-[11px] mt-0.5 truncate" style={{ color: T.textSecondary }}>
                            All generated documents in one ZIP archive
                          </p>
                        </div>

                        <div className="flex flex-col items-end gap-1 flex-shrink-0">
                          <SizeBadge size={zipSizeLabel || "—"} />
                          <button
                            type="button"
                            disabled={!anyGenerated || downloadingKey === "zip"}
                            onClick={() => void handleDownloadZip()}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[11px] font-medium disabled:opacity-45"
                            style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                          >
                            {downloadingKey === "zip" ? (
                              <Loader2 className="w-3 h-3 animate-spin" />
                            ) : (
                              <Download className="w-3 h-3" />
                            )}
                            Download ZIP
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
