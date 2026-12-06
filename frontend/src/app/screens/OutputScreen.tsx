import { useState, useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { PipelineStepper } from "../components/PipelineStepper";
import { StatusBadge } from "../components/ThemeComponents";
import { useTheme } from "../context/ThemeContext";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  Archive,
  BookOpen,
  FileCheck,
  FileQuestion,
  Layers,
  Sparkles,
  XCircle,
  RotateCcw,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { exportApi, courseDocumentsApi, reviewsApi, MissingDataReport, DocumentSummaryItem, CourseLifecycleResponse } from "../lib/api";
import { DocumentLifecycleBadge } from "../components/DocumentLifecycleBadge";
import { SkeletonCard } from "../components/ui/skeleton";

export function OutputScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const courseId = searchParams.get("course");

  const [downloading, setDownloading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [docStatuses, setDocStatuses] = useState<
    Record<string, { status: "downloaded" | "not_available" | "error"; message?: string }>
  >({});
  const [missingReport, setMissingReport] = useState<MissingDataReport | null>(null);
  const [generatingBundle, setGeneratingBundle] = useState(false);
  const [bundleReady, setBundleReady] = useState(false);
  const [summary, setSummary] = useState<DocumentSummaryItem[] | null>(null);
  const [retrying, setRetrying] = useState<string | null>(null);
  const [lifecycle, setLifecycle] = useState<CourseLifecycleResponse | null>(null);
  const [loadingMeta, setLoadingMeta] = useState<boolean>(Boolean(courseId));

  useEffect(() => {
    if (!courseId) {
      setLoadingMeta(false);
      return;
    }
    let active = true;
    setLoadingMeta(true);
    Promise.all([
      courseDocumentsApi
        .getMissingDataReport(courseId)
        .then((res) => active && setMissingReport(res))
        .catch(console.error),
      reviewsApi
        .getCourseLifecycle(courseId)
        .then((res) => active && setLifecycle(res))
        .catch(() => active && setLifecycle(null)),
    ]).finally(() => {
      if (active) setLoadingMeta(false);
    });
    return () => {
      active = false;
    };
  }, [courseId]);

  const handleDownloadDoc = async (docType: string, defaultName: string) => {
    if (!courseId) return;
    setDownloading(docType);
    setError(null);
    try {
      if (docType === "aap_legacy") {
        await exportApi.downloadAap(courseId);
      } else {
        await courseDocumentsApi.downloadSingleDoc(courseId, docType, defaultName);
      }
      setDocStatuses((prev) => ({
        ...prev,
        [docType]: { status: "downloaded", message: "Downloaded" },
      }));
      toast.success(`${defaultName} downloaded`);
    } catch (e: any) {
      const msg = e.detail || (e instanceof Error ? e.message : "Download failed");
      const isNotCreated =
        msg.includes("not created yet") ||
        msg.includes("Not created") ||
        e.status === 400 ||
        e.status === 409;
      setDocStatuses((prev) => ({
        ...prev,
        [docType]: {
          status: "not_available",
          message: msg,
        },
      }));
      if (isNotCreated && docType === "question_paper") {
        toast.info("Question paper notice", { description: msg });
      } else {
        toast.error("Download failed", { description: msg });
      }
    } finally {
      setDownloading(null);
    }
  };

  const handleDownloadZip = async () => {
    if (!courseId) return;
    setDownloading("zip");
    setError(null);
    try {
      await courseDocumentsApi.downloadAllZip(courseId);
      toast.success("Complete Course Documents ZIP downloaded");
    } catch (e: any) {
      const msg = e.detail || (e instanceof Error ? e.message : "ZIP download failed");
      setError(msg);
      toast.error("Download failed", { description: msg });
    } finally {
      setDownloading(null);
    }
  };

  const [jobProgress, setJobProgress] = useState<number>(0);
  const [jobMessage, setJobMessage] = useState<string>("");

  const handleGenerateBundle = async () => {
    if (!courseId) return;
    setGeneratingBundle(true);
    setJobProgress(5);
    setJobMessage("Starting generation job...");
    setError(null);
    setSummary(null);
    try {
      const job = await courseDocumentsApi.startJob(courseId, "all");
      const jobId = job.job_id;

      let finished = false;
      while (!finished) {
        await new Promise((r) => setTimeout(r, 1200));
        const status = await courseDocumentsApi.getJobStatus(courseId, jobId);
        setJobProgress(status.progress || 10);
        setJobMessage(status.current_message || "Generating course documents...");

        if (status.status === "complete" || status.status === "success") {
          finished = true;
          setBundleReady(true);
          setSummary(status.documents ?? null);
          toast.success("All 5 course documents generated and validated successfully!");
        } else if (status.status === "partial") {
          finished = true;
          setBundleReady(true);
          setSummary(status.documents ?? null);
          const failCount = Object.keys(status.errors || {}).length;
          toast.warning(`${failCount} of 5 documents could not be generated. See the summary below.`);
        } else if (status.status === "failed") {
          finished = true;
          throw new Error(status.current_message || "Document generation job failed.");
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Generation failed";
      setError(msg);
      toast.error("Generation failed", { description: msg });
    } finally {
      setGeneratingBundle(false);
    }
  };

  const handleRetry = async (docKey: string) => {
    if (!courseId) return;
    setRetrying(docKey);
    setError(null);
    try {
      const res = await courseDocumentsApi.generateBundle(courseId, [docKey]);
      setSummary(res.documents);
      if (res.summary.total_failed === 0) {
        toast.success("All 5 course documents are now generated.");
      } else {
        const stillFailed = res.documents.find((d) => d.key === docKey && d.status === "failed");
        if (stillFailed) toast.error("Retry failed", { description: stillFailed.reason });
        else toast.success("Document generated.");
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Retry failed";
      setError(msg);
      toast.error("Retry failed", { description: msg });
    } finally {
      setRetrying(null);
    }
  };

  const DOCUMENTS = [
    {
      type: "aap",
      title: "1. Consolidated Academic Administration Plan (AAP)",
      desc: "Full 12-section document with all 89 tables matching VIT AAP format exactly.",
      filename: "AAP.docx",
      icon: FileText,
    },
    {
      type: "handbook",
      title: "2. Lecturer Guide / Course Handbook",
      desc: "Comprehensive handbook with TOC, module timings, pedagogic approaches, and private study tasks.",
      filename: "Lecturer_Handbook.docx",
      icon: BookOpen,
    },
    {
      type: "detailed_syllabus",
      title: "3. Detailed Autonomous Syllabus",
      desc: "Course scheme, contact hours, CO-LO-PO-PSO matrices, practical list, and performance indicators.",
      filename: "Detailed_Syllabus.docx",
      icon: Layers,
    },
    {
      type: "audit",
      title: "4. Question Paper Audit Document",
      desc: "Parts A1, A2, Part B question audit with 30:40:30 splits, compliance checklist, and computed totals.",
      filename: "Question_Paper_Audit.docx",
      icon: FileCheck,
    },
    {
      type: "question_paper",
      title: "5. Question Paper (Finalized Layout)",
      desc: "Official VIT examination paper format with choice rules, question blocks, and mapped CO statements.",
      filename: "Question_Paper.docx",
      icon: FileQuestion,
    },
  ];

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <PipelineStepper currentStep={7} />

        <div className="flex-1 p-8 overflow-auto">
          <div className="max-w-4xl mx-auto space-y-6">

            {!courseId ? (
              <div className="rounded-2xl p-10 text-center" style={{ ...CARD }}>
                <AlertTriangle className="w-10 h-10 mx-auto" style={{ color: T.status.warning.text }} />
                <h1 className="font-semibold mt-4" style={{ color: T.textPrimary, fontSize: 22 }}>
                  No course selected
                </h1>
                <p className="mt-2" style={{ color: T.textSecondary, fontSize: 14 }}>
                  Open this screen from Review after approving all sections.
                </p>
                <button
                  onClick={() => navigate(-1)}
                  className="mt-6 px-5 py-2 rounded-lg text-sm font-medium shadow-sm"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  Go back
                </button>
              </div>
            ) : (
              <>
                <div className="rounded-2xl p-8 flex flex-col items-center text-center" style={{ ...CARD }}>
                  <div
                    className="w-16 h-16 rounded-full flex items-center justify-center"
                    style={{ border: `2px solid ${T.status.success.border}`, background: T.status.success.bg }}
                  >
                    <CheckCircle2 className="w-8 h-8" style={{ color: T.status.success.text }} />
                  </div>
                  <h1 className="font-bold mt-4" style={{ color: T.textPrimary, fontSize: 26 }}>
                    VIT Course Documents Suite
                  </h1>
                  <p className="mt-2 max-w-xl text-sm" style={{ color: T.textSecondary }}>
                    Generate and download all 5 official VIT academic documents built in-place from pristine reference templates.
                  </p>

                  <div className="flex flex-wrap items-center justify-center gap-4 mt-6">
                    <button
                      onClick={handleGenerateBundle}
                      disabled={generatingBundle}
                      className="flex items-center gap-2 px-6 py-2.5 rounded-xl text-sm font-semibold shadow-sm transition-all"
                      style={{ background: T.accent, color: T.textOnAccent }}
                    >
                      {generatingBundle ? (
                        <><Loader2 className="w-4 h-4 animate-spin" /> Generating Documents...</>
                      ) : (
                        <><Sparkles className="w-4 h-4" /> Generate All Course Documents</>
                      )}
                    </button>
                    <button
                      onClick={handleDownloadZip}
                      disabled={downloading === "zip"}
                      className="flex items-center gap-2 px-6 py-2.5 rounded-xl text-sm font-semibold border transition-all"
                      style={{ borderColor: T.border, color: T.textPrimary, background: T.surfaceSunken }}
                    >
                      {downloading === "zip" ? (
                        <><Loader2 className="w-4 h-4 animate-spin" /> Preparing ZIP...</>
                      ) : (
                        <><Archive className="w-4 h-4" style={{ color: T.accent }} /> Download All (ZIP Package)</>
                      )}
                    </button>
                  </div>

                  {generatingBundle && (
                    <div
                      className="w-full max-w-md mt-6 p-4 rounded-xl border text-left"
                      style={{ background: T.status.info.bg, borderColor: T.status.info.border }}
                    >
                      <div className="flex justify-between text-xs font-semibold mb-1.5" style={{ color: T.textPrimary }}>
                        <span className="truncate pr-2">{jobMessage}</span>
                        <span className="flex-shrink-0">{jobProgress}%</span>
                      </div>
                      <div className="w-full rounded-full h-2 overflow-hidden" style={{ background: T.surfaceSunken }}>
                        <div
                          className="h-2 rounded-full cc-progress-fill"
                          style={{ background: T.accent, width: `${Math.max(5, jobProgress)}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {summary && (
                    <div
                      id="generation-summary"
                      className="w-full max-w-2xl mt-6 rounded-xl border text-left overflow-hidden"
                      style={{ borderColor: T.divider }}
                    >
                      <p className="px-4 py-2.5 text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary, borderBottom: `1px solid ${T.divider}` }}>
                        Generation summary — {summary.filter((d) => d.status === "generated").length} of {summary.length} documents generated
                      </p>
                      <ul>
                        {summary.map((d) => {
                          const ok = d.status === "generated";
                          return (
                            <li
                              key={d.key}
                              id={`summary-${d.key}`}
                              className="flex items-start gap-3 px-4 py-3"
                              style={{ borderBottom: `1px solid ${T.divider}` }}
                            >
                              <div className="flex-1 min-w-0">
                                <div className="flex items-center gap-2 mb-1">
                                  <span className="text-sm font-medium" style={{ color: T.textPrimary }}>
                                    {d.number}. {d.label}
                                  </span>
                                  <StatusBadge
                                    variant={ok ? "success" : "failed"}
                                    label={ok ? "Generated" : "Failed"}
                                  />
                                </div>
                                <p className="text-xs break-words" style={{ color: T.textSecondary }}>
                                  {ok ? d.filename : d.reason}
                                </p>
                              </div>
                              {!ok && (
                                <button
                                  id={`retry-${d.key}`}
                                  onClick={() => handleRetry(d.key)}
                                  disabled={!!retrying}
                                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border flex-shrink-0"
                                  style={{ borderColor: T.divider, color: T.textPrimary, background: T.surfaceSunken }}
                                >
                                  {retrying === d.key ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RotateCcw className="w-3.5 h-3.5" />}
                                  Retry
                                </button>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  )}
                </div>

                {/* Missing Data Checklist Banner */}
                {missingReport && (
                  <div
                    className="rounded-2xl p-5 border"
                    style={{
                      background: missingReport.ready ? T.status.success.bg : T.status.warning.bg,
                      borderColor: missingReport.ready ? T.status.success.border : T.status.warning.border,
                    }}
                  >
                    <div className="flex items-start gap-3">
                      {missingReport.ready ? (
                        <CheckCircle2 className="w-5 h-5 flex-shrink-0 mt-0.5" style={{ color: T.status.success.text }} />
                      ) : (
                        <AlertTriangle className="w-5 h-5 flex-shrink-0 mt-0.5" style={{ color: T.status.warning.text }} />
                      )}
                      <div className="flex-1 text-sm">
                        <p className="font-semibold" style={{ color: T.textPrimary }}>
                          Pre-Generation Data Quality: {missingReport.summary}
                        </p>
                        {missingReport.missing_critical.length > 0 && (
                          <p className="text-xs mt-1" style={{ color: T.status.danger.text }}>
                            Missing fields: {missingReport.missing_critical.join(", ")}
                          </p>
                        )}
                        {missingReport.warnings.length > 0 && (
                          <ul className="text-xs mt-1.5 list-disc list-inside space-y-0.5" style={{ color: T.textSecondary }}>
                            {missingReport.warnings.map((w, idx) => (
                              <li key={idx}>{w}</li>
                            ))}
                          </ul>
                        )}
                        {missingReport.faculty_fields && missingReport.faculty_fields.length > 0 && (
                          <div className="mt-2.5 pt-2 border-t text-xs" style={{ borderColor: T.divider }}>
                            <p className="font-semibold mb-1" style={{ color: T.textPrimary }}>
                              Faculty-Only Fields Shown as &quot;--&quot; in Documents:
                            </p>
                            <div className="grid grid-cols-1 md:grid-cols-3 gap-1.5">
                              {missingReport.faculty_fields.map((ff, idx) => (
                                <div key={idx} className="p-1.5 rounded border" style={{ borderColor: T.divider, background: T.surfaceSunken }}>
                                  <div className="font-medium" style={{ color: T.textPrimary }}>{ff.field}</div>
                                  <div style={{ color: T.textMuted }}>Section: {ff.section}</div>
                                  <div style={{ color: T.textAccent }}>Edit in: {ff.ui_location}</div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {/* Document Downloads List */}
                <div className="space-y-3">
                  <p className="text-xs font-semibold uppercase tracking-wider px-1" style={{ color: T.textSecondary }}>
                    Individual Document Downloads (.docx)
                  </p>

                  {loadingMeta ? (
                    <div className="space-y-3" aria-busy="true" aria-label="Loading course documents">
                      {[0, 1, 2, 3, 4].map((idx) => (
                        <SkeletonCard key={idx} lines={2} />
                      ))}
                    </div>
                  ) : (
                    DOCUMENTS.map((doc) => {
                      const Icon = doc.icon;
                      const isBusy = downloading === doc.type;
                      return (
                        <div
                          key={doc.type}
                          className="cc-card-hover p-5 rounded-2xl flex flex-col md:flex-row md:items-center justify-between gap-4"
                          style={{ ...CARD }}
                        >
                        <div className="flex items-start gap-4 flex-1">
                          <div
                            className="w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 mt-0.5"
                            style={{ background: T.status.info.bg }}
                          >
                            <Icon className="w-5 h-5" style={{ color: T.accent }} />
                          </div>
                          <div className="flex-1 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <p className="font-semibold text-sm" style={{ color: T.textPrimary }}>
                                {doc.title}
                              </p>
                              {(() => {
                                const lcKey =
                                  doc.type === "handbook"
                                    ? "lecturer_guide"
                                    : doc.type === "audit"
                                    ? "question_paper_audit"
                                    : doc.type;
                                const lc = lifecycle?.documents?.[lcKey];
                                return lc ? <DocumentLifecycleBadge state={lc.lifecycle_state} compact /> : null;
                              })()}
                            </div>
                            <p className="text-xs" style={{ color: T.textSecondary }}>
                              {doc.desc}
                            </p>
                            {docStatuses[doc.type] && (
                              <div className="pt-1.5 flex flex-wrap items-center gap-2">
                                {docStatuses[doc.type].status === "downloaded" ? (
                                  <span
                                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold"
                                    style={{
                                      background: T.status.success.bg,
                                      color: T.status.success.text,
                                      border: `1px solid ${T.status.success.border}`,
                                    }}
                                  >
                                    <CheckCircle2 className="w-3.5 h-3.5" /> Downloaded
                                  </span>
                                ) : (
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span
                                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium"
                                      style={{
                                        background: T.status.warning.bg,
                                        color: T.status.warning.text,
                                        border: `1px solid ${T.status.warning.border}`,
                                      }}
                                    >
                                      <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                                      {docStatuses[doc.type].message}
                                    </span>
                                    {doc.type === "question_paper" && (
                                      <button
                                        onClick={() => navigate(`/question-paper?course=${courseId}`)}
                                        className="text-xs font-semibold underline hover:opacity-80 transition-opacity"
                                        style={{ color: T.accent }}
                                      >
                                        Open Question Paper Studio &rarr;
                                      </button>
                                    )}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        </div>

                        <button
                          onClick={() => handleDownloadDoc(doc.type, doc.filename)}
                          disabled={!!downloading}
                          className="cc-pressable flex items-center justify-center gap-2 px-5 py-2 rounded-lg text-xs font-medium border flex-shrink-0"
                          style={{ borderColor: T.border, color: T.textPrimary, background: T.surfaceSunken }}
                        >
                          {isBusy ? (
                            <><Loader2 className="w-3.5 h-3.5 animate-spin" /> Preparing...</>
                          ) : (
                            <><Download className="w-3.5 h-3.5" /> Download (.docx)</>
                          )}
                        </button>
                      </div>
                    );
                  }))}
                </div>

                {error && (
                  <div
                    className="rounded-2xl p-5 flex items-start gap-3"
                    style={{ background: T.status.warning.bg, border: `1px solid ${T.status.warning.border}` }}
                  >
                    <AlertTriangle className="w-5 h-5 flex-shrink-0 mt-0.5" style={{ color: T.status.warning.text }} />
                    <div className="flex-1">
                      <p className="text-sm" style={{ color: T.textPrimary }}>{error}</p>
                      <button
                        onClick={() => navigate(`/review?course=${courseId}`)}
                        className="mt-3 text-sm font-medium"
                        style={{ color: T.textAccent }}
                      >
                        Back to Review
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}

          </div>
        </div>
      </div>
    </>
  );
}
