import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useTheme } from "../context/ThemeContext";
import { DocumentLifecycleBadge } from "../components/DocumentLifecycleBadge";
import { PipelineStepper } from "../components/PipelineStepper";
import { SectionEditor } from "../components/SectionEditor";
import { ExtractedFactsCard } from "../components/ExtractedFactsCard";
import { Button } from "../components/ui/button";
import { Skeleton, SkeletonCard } from "../components/ui/skeleton";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../components/ui/dialog";
import { Loader2, AlertCircle, GitCompare, CheckCircle2, ShieldCheck, CheckCheck, AlertTriangle, RefreshCw, ChevronDown, ChevronUp } from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import {
  courseDocumentsApi,
  reviewsApi,
  sectionsApi,
  structureApi,
  type ApiRequestError,
  type ConfirmedStructureFacts,
  type CourseLifecycleResponse,
  type DocumentSectionItem,
  type DocumentSectionsResponse,
  type AllDocumentsApprovalStatusResponse,
  type MissingDataReport,
} from "../lib/api";

const DOC_TABS = [
  { key: "mapping", label: "Mapping", icon: "🔗" },
  { key: "aap", label: "AAP", icon: "📘" },
  { key: "detailed_syllabus", label: "Detailed Syllabus", icon: "📖" },
  { key: "handbook", label: "Handbook", icon: "📚" },
  { key: "audit", label: "Audit", icon: "📝" },
  { key: "question_paper", label: "Question Paper", icon: "📋" },
];

type ErrorInfo = {
  message: string;
  status?: number;
  errorId?: string;
};

function extractErrorInfo(err: unknown, fallback: string): ErrorInfo {
  const apiErr = err as ApiRequestError | undefined;
  return {
    message: err instanceof Error && err.message ? err.message : fallback,
    status: apiErr?.status,
    errorId: apiErr?.errorId,
  };
}

export function ReviewScreen() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const courseId = searchParams.get("course");
  const docParam = searchParams.get("doc") || "aap";

  const [activeDoc, setActiveDoc] = useState<string>(docParam);
  const T = useTheme();
  const cardStyle: React.CSSProperties = { ...T.cardStyle };

  const [course, setCourse] = useState<{ id: string; course_name: string; course_code: string } | null>(null);
  const [sections, setSections] = useState<DocumentSectionItem[]>([]);
  const [gateStatus, setGateStatus] = useState<AllDocumentsApprovalStatusResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [tabLoading, setTabLoading] = useState(true);
  const [summaryError, setSummaryError] = useState<ErrorInfo | null>(null);
  const [tabError, setTabError] = useState<ErrorInfo | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [showRaw, setShowRaw] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [approving, setApproving] = useState(false);
  const [approvingAll, setApprovingAll] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirmedStructureFacts, setConfirmedStructureFacts] = useState<ConfirmedStructureFacts | null>(null);
  const [showStudioFacts, setShowStudioFacts] = useState(true);
  const [lifecycle, setLifecycle] = useState<CourseLifecycleResponse | null>(null);
  const [missingReport, setMissingReport] = useState<MissingDataReport | null>(null);
  const [showMissingModal, setShowMissingModal] = useState(false);

  // Per-tab response cache keyed by `${courseId}:${docType}` so switching tabs
  // never re-fetches already-loaded tabs unless mutated or explicitly refreshed.
  const tabCacheRef = useRef<Record<string, DocumentSectionsResponse>>({});
  const inFlightTabRef = useRef<string | null>(null);

  const loadSummary = useCallback(async () => {
    if (!courseId) {
      setSummaryError({
        message: "Missing course id. Open Review from the agent summary screen (?course=<id>).",
      });
      setSummaryLoading(false);
      return;
    }
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const summary = await sectionsApi.getDocumentsSummary(courseId);
      setGateStatus(summary);
      reviewsApi.getCourseLifecycle(courseId).then(setLifecycle).catch(() => setLifecycle(null));
      setCourse({
        id: summary.course_id,
        course_name: summary.course_name || "Course",
        course_code: summary.course_code || "",
      });
    } catch (err) {
      setSummaryError(extractErrorInfo(err, "Unable to load review summary."));
    } finally {
      setSummaryLoading(false);
    }
  }, [courseId]);

  const applyDocData = useCallback((docData: DocumentSectionsResponse) => {
    const list = docData.sections || [];
    setSections(list);
    if (list.length > 0) {
      setSelectedKey((prev) => {
        const match = list.find((s) => s.section_key === prev);
        return match ? match.section_key : list[0].section_key;
      });
    } else {
      setSelectedKey(null);
    }
  }, []);

  const loadTab = useCallback(
    async (targetDoc: string, forceRefresh = false) => {
      if (!courseId) {
        setTabLoading(false);
        return;
      }
      const cacheKey = `${courseId}:${targetDoc}`;
      if (!forceRefresh && tabCacheRef.current[cacheKey]) {
        setTabError(null);
        setTabLoading(false);
        applyDocData(tabCacheRef.current[cacheKey]);
        return;
      }

      setTabLoading(true);
      setTabError(null);
      inFlightTabRef.current = cacheKey;
      try {
        const docData = await sectionsApi.getDocumentSections(courseId, targetDoc);
        tabCacheRef.current[cacheKey] = docData;
        if (inFlightTabRef.current === cacheKey) {
          applyDocData(docData);
        }
      } catch (err) {
        if (inFlightTabRef.current === cacheKey) {
          setTabError(extractErrorInfo(err, `Unable to load ${targetDoc} sections.`));
        }
      } finally {
        if (inFlightTabRef.current === cacheKey) {
          setTabLoading(false);
        }
      }
    },
    [courseId, applyDocData]
  );

  // Reset cache when courseId changes & load summary once
  useEffect(() => {
    tabCacheRef.current = {};
    void loadSummary();
    if (courseId) {
      structureApi
        .getForCourse(courseId)
        .then((res) => {
          setConfirmedStructureFacts(res.confirmed ? res.confirmed_structure_facts : null);
        })
        .catch(() => {
          setConfirmedStructureFacts(null);
        });
      courseDocumentsApi
        .getMissingDataReport(courseId)
        .then((res) => setMissingReport(res))
        .catch(() => setMissingReport(null));
    } else {
      setConfirmedStructureFacts(null);
      setMissingReport(null);
    }
  }, [courseId, loadSummary]);

  // Lazy-load the active tab's sections only when opened
  useEffect(() => {
    void loadTab(activeDoc, false);
  }, [activeDoc, loadTab]);

  const refreshActiveAndSummary = async (targetDoc = activeDoc) => {
    if (!courseId) return;
    delete tabCacheRef.current[`${courseId}:${targetDoc}`];
    await Promise.all([loadSummary(), loadTab(targetDoc, true)]);
  };

  const handleTabChange = (newDoc: string) => {
    setActiveDoc(newDoc);
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("doc", newDoc);
      return next;
    });
  };

  const current = sections.find((s) => s.section_key === selectedKey) ?? null;
  const allDocApproved = sections.length > 0 && sections.every((s) => s.status === "approved" || s.approved);
  const docApprovedCount = sections.filter((s) => s.status === "approved" || s.approved).length;

  const handleApprove = async () => {
    if (!courseId || !current) return;
    setApproving(true);
    try {
      await sectionsApi.approveDocumentSection(courseId, activeDoc, current.section_key);
      toast.success(`${current.title} approved`);
      await refreshActiveAndSummary(activeDoc);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to approve section");
    } finally {
      setApproving(false);
    }
  };

  const handleApproveAll = async () => {
    if (!courseId) return;
    setApprovingAll(true);
    try {
      const res = await sectionsApi.approveAllDocumentSections(courseId, activeDoc);
      toast.success(`All ${res.total_count} sections in ${res.document_name} approved!`);
      await refreshActiveAndSummary(activeDoc);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to approve all sections");
    } finally {
      setApprovingAll(false);
    }
  };

  const handleSaveSection = async (newContent: unknown) => {
    if (!courseId || !current) return;
    setSaving(true);
    try {
      await sectionsApi.updateDocumentSection(courseId, activeDoc, current.section_key, newContent);
      toast.success(`${current.title} saved`);
      await refreshActiveAndSummary(activeDoc);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save section");
    } finally {
      setSaving(false);
    }
  };

  const activeError = tabError ?? summaryError;

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <PipelineStepper currentStep={4} />

        {/* Top Header with Document Tabs */}
        <div className="px-6 py-2.5 border-b flex flex-wrap items-center justify-between gap-3" style={{ background: T.inputBg, borderColor: T.divider }}>
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded" style={{ background: T.status.info.bg, color: T.textAccent }}>
              Review & Approve Hub
            </span>
            <div className="flex items-center gap-1.5 ml-2">
              {DOC_TABS.map((tab) => {
                const isActive = tab.key === activeDoc;
                const docInfo = gateStatus?.documents?.[tab.key];
                const isDocApproved = docInfo?.all_approved;
                return (
                  <button
                    key={tab.key}
                    onClick={() => handleTabChange(tab.key)}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all"
                    style={{
                      background: isActive ? T.accent : T.surfaceSunken,
                      color: isActive ? T.textOnAccent : T.textSecondary,
                      border: `1px solid ${isActive ? T.accentBorder : T.border}`,
                    }}
                  >
                    <span>{tab.icon}</span>
                    <span>{tab.label}</span>
                    {summaryLoading && !docInfo ? (
                      <Skeleton className="w-6 h-3 inline-block ml-0.5" />
                    ) : isDocApproved ? (
                      <CheckCircle2 className="w-3 h-3 ml-0.5" style={{ color: isActive ? T.textOnAccent : T.status.success.text }} />
                    ) : (
                      <span className="text-[10px] font-mono ml-0.5" style={{ color: isActive ? T.textOnAccent : T.textMuted }}>
                        {docInfo ? `${docInfo.approved_count}/${docInfo.total_count}` : ""}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* 5-Document Gate Badge */}
          <div className="flex items-center gap-2">
            {gateStatus?.all_5_approved ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full border" style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}>
                <ShieldCheck className="w-3.5 h-3.5" /> All 5 Documents Approved
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full border" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                <AlertTriangle className="w-3.5 h-3.5" /> Gate: {gateStatus?.total_approved_documents ?? 0}/5 Documents Complete
              </span>
            )}
            <span className="text-xs" style={{ color: T.textSecondary }}>
              <strong>{docApprovedCount}/{sections.length}</strong> approved in {DOC_TABS.find((t) => t.key === activeDoc)?.label}
            </span>
            {(() => {
              const lcKey = activeDoc === "handbook" ? "lecturer_guide" : activeDoc === "audit" ? "question_paper_audit" : activeDoc;
              const lcItem = lifecycle?.documents?.[lcKey];
              if (lcItem) {
                return <DocumentLifecycleBadge state={lcItem.lifecycle_state} />;
              }
              return (
                <DocumentLifecycleBadge state={allDocApproved ? "faculty_approved" : "ai_generated"} />
              );
            })()}
            {missingReport && (
              <button
                type="button"
                onClick={() => setShowMissingModal(true)}
                className="text-xs font-medium underline underline-offset-2 ml-1 cursor-pointer hover:opacity-80"
                style={{ color: T.textAccent }}
                data-testid="review-missing-data-link"
              >
                Missing-data &amp; faculty fields
                {missingReport.faculty_fields?.length ? ` (${missingReport.faculty_fields.length})` : ""}
              </button>
            )}
          </div>
        </div>

        {/* Error state with real HTTP status/detail and Retry button */}
        {!tabLoading && activeError && (
          <div className="flex-1 flex items-center justify-center p-8">
            <div className="max-w-lg w-full rounded-2xl p-6 text-center space-y-3 border" style={{ ...cardStyle, borderColor: T.status.danger.border }}>
              <AlertCircle className="w-9 h-9 mx-auto" style={{ color: T.status.danger.text }} />
              <div className="space-y-1">
                <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                  {activeError.status ? `Unable to load review data (HTTP ${activeError.status})` : "Unable to load review data"}
                </h2>
                <p className="text-xs break-words" style={{ color: T.textSecondary }}>
                  {activeError.message}
                </p>
                {activeError.errorId && (
                  <p className="text-[11px] font-mono" style={{ color: T.textMuted }}>
                    Error reference: {activeError.errorId}
                  </p>
                )}
              </div>
              <div className="pt-1 flex justify-center">
                <Button
                  onClick={() => void refreshActiveAndSummary(activeDoc)}
                  className="inline-flex items-center gap-1.5 text-xs"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Retry
                </Button>
              </div>
            </div>
          </div>
        )}

        {/* Skeleton Loader while the selected tab loads */}
        {tabLoading && !activeError && (
          <div className="flex-1 overflow-hidden" aria-busy="true" aria-label="Loading section review workspace">
            <div className="h-full flex gap-0">
              <div className="w-72 border-r p-3 space-y-2.5 hidden md:block" style={{ background: T.inputBg, borderColor: T.divider }}>
                <Skeleton className="h-5 w-40" />
                <Skeleton className="h-3 w-32 mb-4" />
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <Skeleton key={n} className="h-9 w-full rounded-xl" />
                ))}
              </div>
              <div className="flex-1 p-5 space-y-4">
                <SkeletonCard lines={2} />
                <SkeletonCard lines={6} withFooter />
              </div>
            </div>
          </div>
        )}

        {!tabLoading && !activeError && (
          <div className="flex-1 overflow-hidden">
            <div className="h-full flex gap-0">
              {/* Left Sidebar: Canonical Sections for Active Document */}
              <div className="w-72 flex flex-col border-r overflow-y-auto" style={{ background: T.inputBg, borderColor: T.divider }}>
                <div className="p-3.5 border-b flex items-center justify-between" style={{ borderColor: T.divider }}>
                  <div>
                    <h2 className="text-xs font-bold uppercase tracking-wider" style={{ color: T.textPrimary }}>
                      {DOC_TABS.find((t) => t.key === activeDoc)?.label} Sections
                    </h2>
                    <p className="text-[11px] truncate mt-0.5" style={{ color: T.textSecondary }}>
                      {course ? `${course.course_name} (${course.course_code})` : ""}
                    </p>
                  </div>
                  <button
                    onClick={handleApproveAll}
                    disabled={approvingAll || allDocApproved}
                    className="text-[11px] font-medium flex items-center gap-1 px-2.5 py-1 rounded border transition-all"
                    style={{
                      borderColor: allDocApproved ? T.border : T.status.success.border,
                      background: allDocApproved ? T.surfaceSunken : T.status.success.bg,
                      color: allDocApproved ? T.textMuted : T.status.success.text,
                    }}
                    title="Approve all sections for this document"
                  >
                    {approvingAll ? <Loader2 className="w-3 h-3 animate-spin" /> : <CheckCheck className="w-3 h-3" />}
                    {allDocApproved ? "All Approved" : "Approve all"}
                  </button>
                </div>

                <div className="flex-1 overflow-y-auto p-2 space-y-1">
                  {sections.map((s, idx) => {
                    const isActive = s.section_key === selectedKey;
                    const isAppr = s.status === "approved" || s.approved;
                    const hasWarns = s.warnings && s.warnings.length > 0;
                    const hasFacOnly = s.faculty_only_warnings && s.faculty_only_warnings.length > 0;
                    return (
                      <button
                        key={s.section_key}
                        onClick={() => setSelectedKey(s.section_key)}
                        className="w-full text-left px-3 py-2 rounded-xl transition-all flex items-center justify-between"
                        style={{
                          background: isActive ? T.status.info.bg : "transparent",
                          borderLeft: isActive ? `3px solid ${T.accent}` : "3px solid transparent",
                        }}
                      >
                        <div className="flex items-center gap-1.5 overflow-hidden">
                          <span className="text-[11px] font-mono" style={{ color: T.textMuted }}>{idx + 1}.</span>
                          <span className="text-xs font-medium truncate" style={{ color: T.textPrimary }}>{s.title}</span>
                        </div>
                        <div className="flex items-center gap-1 flex-shrink-0">
                          {hasWarns && (
                            <span
                              className="text-[10px] px-1 py-0.2 rounded font-semibold border"
                              style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}
                              title={s.warnings.join("\n")}
                            >
                              NA
                            </span>
                          )}
                          {hasFacOnly && (
                            <span
                              className="text-[10px] px-1.5 py-0.2 rounded font-medium border"
                              style={{ background: T.status.info.bg, color: T.textAccent, borderColor: T.accentBorder }}
                              title={(s.faculty_only_warnings ?? []).join("\n")}
                            >
                              Faculty-only
                            </span>
                          )}
                          {isAppr ? (
                            s.badge || s.approved_by === "system-auto" ? (
                              <span className="text-[10px] px-1.5 py-0.5 rounded-full font-semibold border" style={{ background: T.status.info.bg, color: T.accent, borderColor: T.accentBorder }} title="Auto-approved">
                                Auto
                              </span>
                            ) : (
                              <CheckCircle2 className="w-3.5 h-3.5" style={{ color: T.status.success.text }} />
                            )
                          ) : (
                            <span className="text-[10px] px-1.5 py-0.5 rounded-full border" style={{ background: T.status.neutral.bg, color: T.status.neutral.text, borderColor: T.status.neutral.border }}>
                              {s.status}
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                  {sections.length === 0 && (
                    <p className="text-xs px-2 py-4" style={{ color: T.textMuted }}>No sections available for this document.</p>
                  )}
                </div>

                {/* Bottom Assembly / Export Gate Status */}
                <div className="p-3 border-t space-y-2" style={{ borderColor: T.divider }}>
                  <Button
                    className="w-full font-medium shadow-sm"
                    disabled={!gateStatus?.all_5_approved}
                    onClick={() => setShowConfirm(true)}
                    style={{
                      background: gateStatus?.all_5_approved ? T.accent : T.surfaceSunken,
                      color: gateStatus?.all_5_approved ? T.textOnAccent : T.textMuted,
                      border: `1px solid ${gateStatus?.all_5_approved ? T.accentBorder : T.border}`,
                      borderRadius: "10px",
                      fontSize: "13px",
                    }}
                  >
                    Proceed to Assembly
                  </Button>
                  {!gateStatus?.all_5_approved && (
                    <p className="text-[11px] text-center" style={{ color: T.status.warning.text }}>
                      All 5 documents must be approved ({gateStatus?.total_approved_documents ?? 0}/5 complete)
                    </p>
                  )}
                </div>
              </div>

              {/* Main Content: Generic Schema-Driven SectionEditor */}
              <div className="flex-1 flex flex-col overflow-y-auto p-5 gap-4" style={{ background: T.pageBg }}>
                {activeDoc === "detailed_syllabus" && (
                  <div className="space-y-2 flex-shrink-0">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textAccent }}>
                        Detailed Syllabus Studio — Programme Structure Facts
                      </span>
                      <button
                        type="button"
                        onClick={() => setShowStudioFacts((v) => !v)}
                        className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-lg border"
                        style={{
                          borderColor: T.border,
                          color: T.textSecondary,
                          background: T.inputBg,
                        }}
                      >
                        {showStudioFacts ? (
                          <>
                            <ChevronUp className="w-3.5 h-3.5" /> Collapse
                          </>
                        ) : (
                          <>
                            <ChevronDown className="w-3.5 h-3.5" />{" "}
                            {confirmedStructureFacts?.confirmed ? "View Confirmed Facts" : "Upload / Confirm Structure PDF"}
                          </>
                        )}
                      </button>
                    </div>
                    {showStudioFacts && (
                      <ExtractedFactsCard
                        contextLabel="Detailed Syllabus Studio"
                        courseCode={course?.course_code}
                        courseTitle={course?.course_name}
                        initialConfirmedFacts={confirmedStructureFacts}
                        courseId={courseId}
                        onConfirmedChange={(facts) => {
                          setConfirmedStructureFacts(facts);
                          if (facts?.confirmed) {
                            void refreshActiveAndSummary("detailed_syllabus");
                          }
                        }}
                      />
                    )}
                  </div>
                )}

                {current && (
                  <>
                    <div className="rounded-xl p-3.5 flex items-center justify-between" style={cardStyle}>
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="font-semibold text-sm" style={{ color: T.textPrimary }}>{current.title}</h3>
                          {(current.badge || current.approved_by === "system-auto") && (
                            <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full font-semibold border" style={{ background: T.status.info.bg, color: T.accent, borderColor: T.accentBorder }}>
                              <CheckCircle2 className="w-3 h-3" /> {current.badge || "Auto-approved"}
                            </span>
                          )}
                          {current.warnings && current.warnings.length > 0 && (
                            <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded font-medium border" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                              <AlertTriangle className="w-3 h-3" /> {current.warnings.length} field(s) empty/NA
                            </span>
                          )}
                        </div>
                        {current.description && (
                          <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>{current.description}</p>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setShowRaw((v) => !v)}
                          className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg border transition-all"
                          style={{
                            borderColor: showRaw ? T.accentBorder : T.border,
                            color: showRaw ? T.textAccent : T.textSecondary,
                            background: showRaw ? T.status.info.bg : T.surfaceSunken,
                          }}
                        >
                          <GitCompare className="w-3.5 h-3.5" /> Raw JSON
                        </button>
                        <button
                          onClick={handleApprove}
                          disabled={approving || current.status === "approved" || current.approved}
                          className="flex items-center gap-1.5 text-xs px-3.5 py-1.5 rounded-lg font-medium transition-all"
                          style={{
                            background: (current.status === "approved" || current.approved) ? T.surfaceSunken : T.status.success.bg,
                            color: (current.status === "approved" || current.approved) ? T.textMuted : T.status.success.text,
                            border: `1px solid ${(current.status === "approved" || current.approved) ? T.border : T.status.success.border}`,
                          }}
                        >
                          {approving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
                          {(current.status === "approved" || current.approved) ? "Approved" : "Approve section"}
                        </button>
                      </div>
                    </div>

                    <div className="flex-1 rounded-xl border overflow-hidden p-5 flex flex-col" style={{ background: T.inputBg, borderColor: T.divider }}>
                      <SectionEditor
                        key={`${activeDoc}-${current.section_key}`}
                        sectionKey={current.section_key}
                        content={current.content}
                        forceRaw={showRaw}
                        saving={saving}
                        onSave={handleSaveSection}
                        courseId={courseId ?? undefined}
                        onReload={() => void refreshActiveAndSummary(activeDoc)}
                      />
                    </div>
                  </>
                )}
                {!current && sections.length === 0 && (
                  <div className="flex-1 flex items-center justify-center">
                    <p style={{ color: T.textMuted }}>No sections to review for this document.</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      <Dialog open={showConfirm} onOpenChange={setShowConfirm}>
        <DialogContent style={{ ...T.cardStyle, color: T.textPrimary }}>
          <DialogHeader>
            <DialogTitle style={{ color: T.textPrimary }}>Proceed to Final Assembly?</DialogTitle>
            <DialogDescription style={{ color: T.textSecondary }}>
              All 5 course documents have been reviewed and approved. The final course pack will be assembled from your approved content and edits.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowConfirm(false)} style={{ borderColor: T.inputBorder, color: T.textSecondary, background: "transparent" }}>
              Cancel
            </Button>
            <Button
              disabled={!courseId}
              onClick={() => { setShowConfirm(false); navigate(`/assembly?course=${courseId}`); }}
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              Proceed to Assembly
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={showMissingModal} onOpenChange={setShowMissingModal}>
        <DialogContent className="max-w-2xl max-h-[80vh] overflow-y-auto" style={{ ...T.cardStyle, color: T.textPrimary }}>
          <DialogHeader>
            <DialogTitle style={{ color: T.textPrimary }}>Missing Data &amp; Faculty-Only Fields</DialogTitle>
            <DialogDescription style={{ color: T.textSecondary }}>
              {missingReport?.summary || "Fields shown as '--' require manual faculty entry in Course Details or Section editors."}
            </DialogDescription>
          </DialogHeader>

          {missingReport && (
            <div className="space-y-4 text-xs py-1">
              {missingReport.missing_critical.length > 0 && (
                <div className="p-3 rounded-xl border" style={{ background: T.status.danger.bg, borderColor: T.status.danger.border }}>
                  <p className="font-semibold" style={{ color: T.status.danger.text }}>
                    Missing critical fields: {missingReport.missing_critical.join(", ")}
                  </p>
                </div>
              )}

              {missingReport.warnings.length > 0 && (
                <div className="space-y-1">
                  <p className="font-semibold" style={{ color: T.textPrimary }}>Notices:</p>
                  <ul className="list-disc list-inside space-y-1" style={{ color: T.textSecondary }}>
                    {missingReport.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              {missingReport.faculty_fields && missingReport.faculty_fields.length > 0 && (
                <div className="space-y-2">
                  <p className="font-semibold" style={{ color: T.textPrimary }}>
                    Faculty-Only Fields Shown as &quot;--&quot; in Documents:
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {missingReport.faculty_fields.map((ff, idx) => (
                      <div key={idx} className="p-2.5 rounded-xl border" style={{ borderColor: T.divider, background: T.surfaceSunken }}>
                        <div className="font-semibold" style={{ color: T.textPrimary }}>{ff.field}</div>
                        <div style={{ color: T.textMuted }}>Section: {ff.section}</div>
                        <div style={{ color: T.textAccent }}>Edit in: {ff.ui_location}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={() => setShowMissingModal(false)} style={{ borderColor: T.inputBorder, color: T.textSecondary }}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
