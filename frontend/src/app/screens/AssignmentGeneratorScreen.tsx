import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Clock,
  Download,
  ExternalLink,
  Eye,
  FileArchive,
  FileSpreadsheet,
  FileText,
  Info,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  Users,
  X,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { useTheme } from "../context/ThemeContext";
import {
  assignmentsApi,
  courseApi,
  type AssignmentBatchDetail,
  type AssignmentBatchListItem,
  type AssignmentItemPreview,
  type AssignmentJobStatus,
  type CourseAssignmentSummary,
  type CourseListItem,
  type PersonalisationBankResponse,
} from "../lib/api";

const MAX_BATCH_STUDENTS = 1000;

function formatBytesLabel(bytes?: number | null): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes) || bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

const PIPELINE_PROGRESS_STEPS: Array<{ key: string; label: string }> = [
  { key: "analysing_syllabus", label: "Analysing syllabus" },
  { key: "designing", label: "Designing" },
  { key: "allocating", label: "Allocating" },
  { key: "validating", label: "Validating tuples" },
  { key: "writing_assignments", label: "Writing assignments" },
];

interface DivisionDraftRow {
  key: string;
  division_name: string;
  student_count: string;
}

function getBatchDisplayLabel(
  status: string,
  contentProgress?: Record<string, unknown> | null,
  totalStudents?: number | null
): string {
  const ready = Number(contentProgress?.ready ?? 0);
  const att = Number(contentProgress?.needs_attention ?? 0);
  const failed = Number(contentProgress?.failed ?? 0);
  const total = Number(contentProgress?.total ?? totalStudents ?? 0);

  switch (status) {
    case "assignments_ready":
      return "Assignments ready";
    case "assignments_partial":
      return contentProgress && total > 0
        ? `${ready}/${total} ready, ${att} needs_attention, ${failed} failed`
        : "Partial / Review validation";
    case "content_failed":
      return contentProgress && total > 0
        ? `${ready}/${total} ready, ${att} needs_attention, ${failed} failed`
        : "Content generation failed";
    case "writing_assignments":
      return total > 0 ? `Writing (${ready}/${total})…` : "Writing assignments…";
    case "allocation_ready":
      return "Allocation ready";
    case "allocation_failed":
      return "Validation failed";
    case "design_failed":
      return "Design failed";
    case "designed":
      return "Design ready";
    case "designing":
      return "Designing…";
    case "allocating":
      return "Allocating…";
    default:
      return "Batch created";
  }
}

export function AssignmentGeneratorScreen() {
  const T = useTheme();

  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>("");
  const [courseInfo, setCourseInfo] = useState<CourseAssignmentSummary | null>(null);
  const [loadingCourses, setLoadingCourses] = useState(true);
  const [loadingCourseInfo, setLoadingCourseInfo] = useState(false);

  const [divisions, setDivisions] = useState<DivisionDraftRow[]>([
    { key: "div-1", division_name: "Division 1", student_count: "60" },
  ]);

  // Collapsible optional Assignment Details (auto-filled, editable)
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [titleOverride, setTitleOverride] = useState("");
  const [assignmentType, setAssignmentType] = useState("");
  const [moduleScope, setModuleScope] = useState("");
  const [coTarget, setCoTarget] = useState("");
  const [totalMarks, setTotalMarks] = useState("");
  const [duration, setDuration] = useState("1 week from date of issue");
  const [issueDate, setIssueDate] = useState("");
  const [deadlineDate, setDeadlineDate] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [batches, setBatches] = useState<AssignmentBatchListItem[]>([]);
  const [activeBatch, setActiveBatch] = useState<AssignmentBatchDetail | null>(null);
  const [loadingBatchDetail, setLoadingBatchDetail] = useState(false);

  // Phase 2 Live Pipeline State
  const [jobStatus, setJobStatus] = useState<AssignmentJobStatus | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const [designPreviewOpen, setDesignPreviewOpen] = useState(false);
  const [confirmRegenOpen, setConfirmRegenOpen] = useState(false);

  // Server-side Paginated Personalisation Bank State
  const [bankData, setBankData] = useState<PersonalisationBankResponse | null>(null);
  const [bankLoading, setBankLoading] = useState(false);
  const [bankPage, setBankPage] = useState(1);
  const [bankPageSize, setBankPageSize] = useState(25);
  const [bankDivision, setBankDivision] = useState("");
  const [bankSearchInput, setBankSearchInput] = useState("");
  const [bankSearch, setBankSearch] = useState("");
  const [regeneratingItemId, setRegeneratingItemId] = useState<string | null>(null);
  const [regeneratingMode, setRegeneratingMode] = useState<
    "variation_only" | "content_only" | "variation_and_content" | null
  >(null);

  // Phase 3 Student Assignment Preview Drawer State
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewItemId, setPreviewItemId] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<AssignmentItemPreview | null>(null);

  // Phase 4 Download / Export State
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const [downloadingDivIdx, setDownloadingDivIdx] = useState<number | null>(null);
  const [downloadingItemDocxId, setDownloadingItemDocxId] = useState<string | null>(null);
  const [downloadingItemPdfId, setDownloadingItemPdfId] = useState<string | null>(null);

  const stopPolling = () => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  };

  useEffect(() => {
    return () => stopPolling();
  }, []);

  // Debounce search filter
  useEffect(() => {
    const t = window.setTimeout(() => {
      setBankPage(1);
      setBankSearch(bankSearchInput);
    }, 250);
    return () => window.clearTimeout(t);
  }, [bankSearchInput]);

  const fetchBank = async (
    batchId: string,
    page = bankPage,
    pageSize = bankPageSize,
    div = bankDivision,
    srch = bankSearch
  ) => {
    setBankLoading(true);
    try {
      const res = await assignmentsApi.getBank(batchId, {
        page,
        page_size: pageSize,
        division: div || undefined,
        search: srch || undefined,
      });
      setBankData(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load Personalisation Bank.");
    } finally {
      setBankLoading(false);
    }
  };

  useEffect(() => {
    if (!activeBatch?.id) {
      setBankData(null);
      return;
    }
    void fetchBank(activeBatch.id, bankPage, bankPageSize, bankDivision, bankSearch);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeBatch?.id, activeBatch?.status, activeBatch?.design_version, bankPage, bankPageSize, bankDivision, bankSearch]);

  const loadInitialData = async () => {
    setLoadingCourses(true);
    try {
      const [courseList, batchList] = await Promise.all([
        courseApi.list(),
        assignmentsApi.listBatches().catch(() => [] as AssignmentBatchListItem[]),
      ]);
      setCourses(courseList);
      setBatches(batchList);
      if (courseList.length > 0 && !selectedCourseId) {
        setSelectedCourseId(courseList[0].id);
      }
      if (batchList.length > 0 && !activeBatch) {
        const detail = await assignmentsApi.getBatch(batchList[0].id, false).catch(() => null);
        if (detail) {
          setActiveBatch(detail);
          if (detail.status === "designing" || detail.status === "allocating") {
            startJobPolling(detail.id);
          }
        }
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load courses.");
    } finally {
      setLoadingCourses(false);
    }
  };

  useEffect(() => {
    void loadInitialData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedCourseId) {
      setCourseInfo(null);
      return;
    }
    let cancelled = false;
    setLoadingCourseInfo(true);
    assignmentsApi
      .getCourseInfo(selectedCourseId)
      .then((info) => {
        if (cancelled) return;
        setCourseInfo(info);
        setTitleOverride(info.suggested_title || "");
        setModuleScope(info.suggested_module_scope || "");
        setDuration(info.suggested_duration || "1 week from date of issue");
        setTotalMarks(
          info.default_total_marks !== null && info.default_total_marks !== undefined
            ? String(info.default_total_marks)
            : ""
        );
      })
      .catch((err) => {
        if (!cancelled) {
          setCourseInfo(null);
          toast.error(err instanceof Error ? err.message : "Could not load course details.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingCourseInfo(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedCourseId]);

  const divisionValidation = useMemo(() => {
    const errors: string[] = [];
    const seenNames = new Set<string>();
    let total = 0;

    if (divisions.length === 0) {
      errors.push("At least one division row is required.");
    }

    divisions.forEach((row, idx) => {
      const cleanName = row.division_name.trim().replace(/\s+/g, " ");
      if (!cleanName) {
        errors.push(`Row ${idx + 1}: Division name cannot be empty.`);
      } else if (seenNames.has(cleanName.toLowerCase())) {
        errors.push(`Duplicate division name "${cleanName}".`);
      } else {
        seenNames.add(cleanName.toLowerCase());
      }

      const parsed = Number(row.student_count);
      if (!row.student_count.trim() || !Number.isInteger(parsed) || parsed < 1) {
        errors.push(`Row ${idx + 1}: Student count must be a positive whole number.`);
      } else {
        total += parsed;
      }
    });

    if (total > MAX_BATCH_STUDENTS) {
      errors.push(`Total students (${total}) exceeds the maximum limit of ${MAX_BATCH_STUDENTS}.`);
    }

    return {
      totalStudents: total,
      errors,
      isValid: errors.length === 0 && total >= 1 && total <= MAX_BATCH_STUDENTS,
    };
  }, [divisions]);

  const startJobPolling = (batchId: string) => {
    stopPolling();
    const tick = async () => {
      try {
        const st = await assignmentsApi.getJobStatus(batchId);
        setJobStatus(st);
        if (st.status === "complete" || st.status === "failed") {
          stopPolling();
          const [detail, list] = await Promise.all([
            assignmentsApi.getBatch(batchId, false),
            assignmentsApi.listBatches().catch(() => batches),
          ]);
          setActiveBatch(detail);
          setBatches(list);
          await fetchBank(batchId, 1, bankPageSize, bankDivision, bankSearch);
          if (st.status === "complete") {
            if (detail.status === "assignments_partial" || detail.status === "content_failed") {
              const p = detail.content_progress;
              const ready = p?.ready ?? 0;
              const needsAtt = p?.needs_attention ?? 0;
              const failed = p?.failed ?? 0;
              toast.warning(
                `Partial content: ${ready}/${detail.total_students} ready, ${needsAtt} needs attention, ${failed} failed. Use Regenerate failed to retry.`
              );
            } else {
              toast.success(st.current_message || "Generation complete.");
            }
          } else {
            toast.error(st.error || st.current_message || "Generation failed.");
          }
        }
      } catch {
        // transient poll error ignored silently
      }
    };
    void tick();
    pollTimerRef.current = window.setInterval(() => void tick(), 900);
  };

  const handleAddDivision = () => {
    const nextNum = divisions.length + 1;
    setDivisions((prev) => [
      ...prev,
      {
        key: `div-${Date.now()}-${nextNum}`,
        division_name: `Division ${nextNum}`,
        student_count: "60",
      },
    ]);
  };

  const handleRemoveDivision = (key: string) => {
    if (divisions.length <= 1) return;
    setDivisions((prev) => prev.filter((d) => d.key !== key));
  };

  const handleDivisionChange = (key: string, field: "division_name" | "student_count", value: string) => {
    setDivisions((prev) => prev.map((d) => (d.key === key ? { ...d, [field]: value } : d)));
  };

  const handleCreateBatch = async () => {
    if (!selectedCourseId) {
      toast.error("Please select a course first.");
      return;
    }
    if (!divisionValidation.isValid) {
      toast.error(divisionValidation.errors[0] || "Check division inputs.");
      return;
    }

    const parsedMarks = totalMarks.trim() ? Number(totalMarks) : undefined;
    if (parsedMarks !== undefined && (!Number.isInteger(parsedMarks) || parsedMarks < 1)) {
      toast.error("Total marks must be a positive whole number.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await assignmentsApi.createBatch({
        course_id: selectedCourseId,
        divisions: divisions.map((d) => ({
          division_name: d.division_name.trim(),
          student_count: Number(d.student_count),
        })),
        title: titleOverride.trim() || undefined,
        assignment_type: assignmentType.trim() || undefined,
        module_scope: moduleScope.trim() || undefined,
        co_target: coTarget.trim() || undefined,
        total_marks: parsedMarks,
        duration: duration.trim() || undefined,
        issue_date: issueDate.trim() || undefined,
        deadline_date: deadlineDate.trim() || undefined,
      });

      setActiveBatch(created);
      setJobStatus(null);
      setBankPage(1);
      setBankDivision("");
      setBankSearchInput("");
      setBankSearch("");
      const updatedList = await assignmentsApi.listBatches();
      setBatches(updatedList);
      toast.success(
        `Created batch (${created.total_students} anonymous student slots). Click Generate to run Phase 2 personalisation.`
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create assignment batch.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleTriggerPhase2 = async (confirmInvalidate = false) => {
    if (!activeBatch) return;
    setConfirmRegenOpen(false);
    try {
      const st = await assignmentsApi.runPhase2(activeBatch.id, {
        regenerate: confirmInvalidate,
        confirm_invalidate: confirmInvalidate,
      });
      setJobStatus(st);
      setActiveBatch((prev) => (prev ? { ...prev, status: st.batch_status } : prev));
      startJobPolling(activeBatch.id);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not start Phase 2 generation.";
      if (msg.toLowerCase().includes("invalidate")) {
        setConfirmRegenOpen(true);
      } else {
        toast.error(msg);
      }
    }
  };

  const handleAllocateOnly = async () => {
    if (!activeBatch) return;
    try {
      const st = await assignmentsApi.runAllocate(activeBatch.id);
      setJobStatus(st);
      setActiveBatch((prev) => (prev ? { ...prev, status: st.batch_status } : prev));
      startJobPolling(activeBatch.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to run allocation.");
    }
  };

  const handleGenerateContent = async () => {
    if (!activeBatch) return;
    try {
      const st = await assignmentsApi.generateContent(activeBatch.id, {
        include_design_and_allocate: activeBatch.status === "created" || activeBatch.status === "designed",
      });
      setJobStatus(st);
      setActiveBatch((prev) => (prev ? { ...prev, status: st.batch_status } : prev));
      startJobPolling(activeBatch.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to start per-student assignment writing.");
    }
  };

  const handleRegenerateFailed = async () => {
    if (!activeBatch) return;
    try {
      const st = await assignmentsApi.regenerateFailed(activeBatch.id);
      setJobStatus(st);
      setActiveBatch((prev) => (prev ? { ...prev, status: st.batch_status } : prev));
      startJobPolling(activeBatch.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to regenerate failed student assignments.");
    }
  };

  const openStudentPreview = async (itemId: string, version?: number) => {
    if (!activeBatch) return;
    setPreviewOpen(true);
    setPreviewItemId(itemId);
    setPreviewLoading(true);
    try {
      const data = await assignmentsApi.getItemPreview(activeBatch.id, itemId, version);
      setPreviewData(data);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load student assignment preview.");
      if (!previewData) {
        setPreviewOpen(false);
      }
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleRegenerateSingleStudent = async (
    itemId: string,
    mode: "variation_only" | "content_only" | "variation_and_content" = "variation_only"
  ) => {
    if (!activeBatch) return;
    setRegeneratingItemId(itemId);
    setRegeneratingMode(mode);
    try {
      const res = await assignmentsApi.regenerateStudent(activeBatch.id, itemId, mode);
      setActiveBatch((prev) =>
        prev
          ? {
              ...prev,
              status: res.batch_status,
              validation_report: res.validation_report ?? prev.validation_report,
              content_validation_report: res.content_validation_report ?? prev.content_validation_report,
            }
          : prev
      );
      await fetchBank(activeBatch.id, bankPage, bankPageSize, bankDivision, bankSearch);
      if (previewOpen && previewItemId === itemId) {
        const refreshed = await assignmentsApi.getItemPreview(activeBatch.id, itemId);
        setPreviewData(refreshed);
      }
      const actionLabel =
        mode === "content_only"
          ? "Content regenerated"
          : mode === "variation_and_content"
          ? "Variation & content regenerated"
          : "Variation updated";
      toast.success(`${res.item.student_identifier}: ${actionLabel} (v${res.item.current_version}).`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to regenerate student assignment.");
    } finally {
      setRegeneratingItemId(null);
      setRegeneratingMode(null);
    }
  };

  const refreshActiveBatchMeta = async (batchId: string) => {
    const refreshed = await assignmentsApi.getBatch(batchId, false).catch(() => null);
    if (refreshed) setActiveBatch(refreshed);
  };

  const handleDownloadBatchZip = async (opts?: { partial?: boolean; divisionIndex?: number; filename?: string }) => {
    if (!activeBatch) return;
    const isDiv = opts?.divisionIndex !== undefined;
    if (isDiv) setDownloadingDivIdx(opts!.divisionIndex!);
    else setDownloadingZip(true);
    try {
      await assignmentsApi.downloadZip(activeBatch.id, {
        partial: Boolean(opts?.partial),
        divisionIndex: opts?.divisionIndex,
        fallbackName: opts?.filename,
      });
      await refreshActiveBatchMeta(activeBatch.id);
      toast.success(isDiv ? `Downloaded Division ${opts?.divisionIndex} ZIP.` : "Downloaded Assignment Batch ZIP.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download Assignment ZIP.");
    } finally {
      if (isDiv) setDownloadingDivIdx(null);
      else setDownloadingZip(false);
    }
  };

  const handleDownloadBatchExcel = async (partial = false) => {
    if (!activeBatch) return;
    setDownloadingExcel(true);
    try {
      await assignmentsApi.downloadExcel(activeBatch.id, {
        partial,
        fallbackName: `${activeBatch.course_code || "Course"}_Personalisation_Bank.xlsx`,
      });
      await refreshActiveBatchMeta(activeBatch.id);
      toast.success("Downloaded Personalisation Bank Excel.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download Excel Personalisation Bank.");
    } finally {
      setDownloadingExcel(false);
    }
  };

  const handleDownloadStudentDocx = async (itemId: string, studentLabel: string, version?: number) => {
    if (!activeBatch) return;
    setDownloadingItemDocxId(itemId);
    try {
      await assignmentsApi.downloadItemDocx(activeBatch.id, itemId, {
        version,
        fallbackName: `${studentLabel.replace(/[^A-Za-z0-9]+/g, "_")}.docx`,
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student DOCX.");
    } finally {
      setDownloadingItemDocxId(null);
    }
  };

  const handleDownloadStudentPdf = async (itemId: string, studentLabel: string, version?: number) => {
    if (!activeBatch) return;
    setDownloadingItemPdfId(itemId);
    try {
      await assignmentsApi.downloadItemPdf(activeBatch.id, itemId, {
        version,
        fallbackName: `${studentLabel.replace(/[^A-Za-z0-9]+/g, "_")}.pdf`,
      });
    } catch (err) {
      toast.error(
        err instanceof Error
          ? err.message
          : "PDF conversion failed or no local Word/LibreOffice converter is available. Download DOCX instead."
      );
    } finally {
      setDownloadingItemPdfId(null);
    }
  };

  const handleSelectBatch = async (batchId: string) => {
    stopPolling();
    setLoadingBatchDetail(true);
    setConfirmRegenOpen(false);
    setPreviewOpen(false);
    setPreviewData(null);
    setPreviewItemId(null);
    try {
      const detail = await assignmentsApi.getBatch(batchId, false);
      setActiveBatch(detail);
      setBankPage(1);
      setBankDivision("");
      setBankSearchInput("");
      setBankSearch("");
      if (
        detail.status === "designing" ||
        detail.status === "allocating" ||
        detail.status === "writing_assignments"
      ) {
        startJobPolling(detail.id);
      } else {
        setJobStatus(null);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load batch details.");
    } finally {
      setLoadingBatchDetail(false);
    }
  };

  const handleDeleteBatch = async (batchId: string) => {
    try {
      await assignmentsApi.deleteBatch(batchId);
      setBatches((prev) => prev.filter((b) => b.id !== batchId));
      if (activeBatch?.id === batchId) {
        stopPolling();
        setActiveBatch(null);
        setBankData(null);
        setJobStatus(null);
        setPreviewOpen(false);
        setPreviewData(null);
      }
      toast.success("Assignment batch deleted.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete batch.");
    }
  };

  const isRunningJob =
    activeBatch?.status === "designing" ||
    activeBatch?.status === "allocating" ||
    activeBatch?.status === "writing_assignments" ||
    jobStatus?.status === "queued" ||
    jobStatus?.status === "running";

  const design = activeBatch?.design_json ?? null;
  const validation = bankData?.validation_report ?? activeBatch?.validation_report ?? null;
  const contentValidation =
    bankData?.content_validation_report ?? activeBatch?.content_validation_report ?? null;
  const contentProgress = bankData?.content_progress ?? activeBatch?.content_progress ?? null;
  const readyCount = Number(contentProgress?.ready ?? 0);
  const hasExistingDesignOrAlloc = Boolean(
    activeBatch && (activeBatch.design_version > 0 || activeBatch.design_json)
  );
  const canWriteAssignments = Boolean(
    activeBatch &&
      (activeBatch.status === "allocation_ready" ||
        activeBatch.status === "assignments_partial" ||
        activeBatch.status === "assignments_ready" ||
        activeBatch.status === "content_failed")
  );
  const needsRetryCount =
    Number(contentProgress?.needs_attention ?? 0) + Number(contentProgress?.failed ?? 0);
  const hasFailedContentItems =
    needsRetryCount > 0 || (activeBatch?.status === "content_failed" && !contentProgress);

  const activeStepIndex = useMemo(() => {
    const s = jobStatus?.step || "";
    const idx = PIPELINE_PROGRESS_STEPS.findIndex((x) => x.key === s);
    if (s === "complete") return PIPELINE_PROGRESS_STEPS.length;
    return idx;
  }, [jobStatus?.step]);

  const statusTone = useMemo(() => {
    const s = activeBatch?.status || "created";
    if (s === "assignments_ready" && contentValidation?.overall_ready) return T.status.success;
    if (s === "assignments_partial") return T.status.warning;
    if (s === "allocation_ready" && validation?.overall_ready) return T.status.success;
    if (s === "design_failed" || s === "allocation_failed" || s === "content_failed") return T.status.danger;
    if (s === "designing" || s === "allocating" || s === "writing_assignments") return T.status.running;
    return T.status.info;
  }, [activeBatch?.status, validation?.overall_ready, contentValidation?.overall_ready, T.status]);

  const samplePreviewRows = useMemo(() => {
    if (!bankData || bankData.rows.length === 0) return [];
    if (
      activeBatch?.status !== "allocation_ready" &&
      activeBatch?.status !== "assignments_ready" &&
      activeBatch?.status !== "assignments_partial"
    ) {
      return [];
    }
    return bankData.rows.slice(0, 3);
  }, [bankData, activeBatch?.status]);

  return (
    <div className="mx-auto max-w-7xl space-y-6 pb-12">
      <Toaster position="top-right" richColors />

      {/* Page Header */}
      <div
        className="rounded-2xl border p-6"
        style={{
          background: T.cardBg,
          borderColor: T.cardBorder,
          boxShadow: T.cardShadow,
        }}
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5 flex-wrap">
              <div
                className="flex h-9 w-9 items-center justify-center rounded-xl"
                style={{ background: T.status.info.bg, color: T.textAccent }}
              >
                <FileSpreadsheet className="h-5 w-5" />
              </div>
              <h1 className="text-xl font-semibold tracking-tight" style={{ color: T.text }}>
                Assignment Generator
              </h1>
              <span
                className="rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
                style={{
                  background: T.status.info.bg,
                  color: T.status.info.text,
                  borderColor: T.status.info.border,
                }}
              >
                Phase 3: Per-Student Content &amp; Preview
              </span>
            </div>
            <p className="text-sm" style={{ color: T.textSecondary }}>
              Design syllabus-grounded assignments, allocate fair combinations across divisions, generate personalised per-student tasks, validate fidelity &amp; similarity, and inspect each student's preview before Phase 4 document export.
            </p>
          </div>

          <div
            className="flex items-center gap-2 rounded-xl border px-3 py-2 text-xs"
            style={{
              background: T.status.success.bg,
              color: T.status.success.text,
              borderColor: T.status.success.border,
            }}
          >
            <ShieldCheck className="h-4 w-4 shrink-0" />
            <span>Anonymous IDs only (&ldquo;Division 1 &ndash; Student 1&rdquo;)</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Batch Creation & Saved Batches */}
        <div className="space-y-6 lg:col-span-5">
          {/* 1. Select Course */}
          <div
            className="rounded-2xl border p-5 space-y-4"
            style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <BookOpen className="h-4 w-4" style={{ color: T.textAccent }} />
                <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                  1. Select Course
                </h2>
              </div>
              {loadingCourseInfo && (
                <span className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textMuted }}>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Syncing course facts…
                </span>
              )}
            </div>

            {loadingCourses ? (
              <div className="flex items-center gap-2 py-4 text-sm" style={{ color: T.textMuted }}>
                <Loader2 className="h-4 w-4 animate-spin" />
                Loading your courses…
              </div>
            ) : courses.length === 0 ? (
              <div
                className="rounded-xl border p-4 text-sm"
                style={{
                  background: T.status.warning.bg,
                  color: T.status.warning.text,
                  borderColor: T.status.warning.border,
                }}
              >
                No courses found yet. Create a course first via <strong>New Course</strong> or{" "}
                <strong>Detailed Syllabus</strong>.
              </div>
            ) : (
              <div>
                <Label htmlFor="assignment-course-select" className="text-xs font-medium" style={{ color: T.textSecondary }}>
                  Course
                </Label>
                <select
                  id="assignment-course-select"
                  value={selectedCourseId}
                  onChange={(e) => setSelectedCourseId(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border px-3 py-2.5 text-sm focus:outline-none"
                  style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                >
                  {courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.course_code ? `${c.course_code} — ` : ""}
                      {c.course_name} {c.semester ? `(Sem ${c.semester})` : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {courseInfo && (
              <div
                className="rounded-xl border p-4 space-y-3"
                style={{ background: T.surfaceSunken, borderColor: T.border }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold" style={{ color: T.text }}>
                      {courseInfo.course_code ? `${courseInfo.course_code} — ` : ""}
                      {courseInfo.course_name}
                    </div>
                    <div className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                      {[
                        courseInfo.semester ? `Semester ${courseInfo.semester}` : null,
                        courseInfo.program,
                        courseInfo.department,
                      ]
                        .filter(Boolean)
                        .join(" · ") || "Department metadata pending"}
                    </div>
                  </div>
                  <span
                    className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium"
                    style={
                      courseInfo.has_approved_detailed_syllabus
                        ? {
                            background: T.status.success.bg,
                            color: T.status.success.text,
                            borderColor: T.status.success.border,
                          }
                        : {
                            background: T.status.warning.bg,
                            color: T.status.warning.text,
                            borderColor: T.status.warning.border,
                          }
                    }
                  >
                    {courseInfo.has_approved_detailed_syllabus
                      ? "Approved Syllabus"
                      : courseInfo.has_draft_detailed_syllabus
                      ? "Draft Syllabus"
                      : "Partial Metadata"}
                  </span>
                </div>

                <div className="grid grid-cols-4 gap-2">
                  <div className="rounded-lg border px-2.5 py-2" style={{ borderColor: T.border, background: T.surface }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Modules</div>
                    <div className="text-sm font-semibold" style={{ color: T.text }}>{courseInfo.modules_count}</div>
                  </div>
                  <div className="rounded-lg border px-2.5 py-2" style={{ borderColor: T.border, background: T.surface }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>COs</div>
                    <div className="text-sm font-semibold" style={{ color: T.text }}>{courseInfo.cos_count}</div>
                  </div>
                  <div className="rounded-lg border px-2.5 py-2" style={{ borderColor: T.border, background: T.surface }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>LOs</div>
                    <div className="text-sm font-semibold" style={{ color: T.text }}>{courseInfo.los_count}</div>
                  </div>
                  <div className="rounded-lg border px-2.5 py-2" style={{ borderColor: T.border, background: T.surface }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Verified</div>
                    <div className="text-sm font-semibold" style={{ color: T.text }}>{courseInfo.verified_resources_count}</div>
                  </div>
                </div>

                {courseInfo.missing_notes.length > 0 && (
                  <div
                    className="rounded-lg border p-2.5 text-xs space-y-1"
                    style={{
                      background: T.status.warning.bg,
                      color: T.status.warning.text,
                      borderColor: T.status.warning.border,
                    }}
                  >
                    {courseInfo.missing_notes.map((note, i) => (
                      <div key={i} className="flex items-start gap-1.5">
                        <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                        <span>{note}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* 2. Cohort Divisions */}
          <div
            className="rounded-2xl border p-5 space-y-4"
            style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4" style={{ color: T.textAccent }} />
                <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                  2. Cohort Divisions &amp; Counts
                </h2>
              </div>
              <span
                data-testid="total-students-badge"
                className="rounded-full border px-2.5 py-0.5 text-xs font-medium"
                style={{
                  background: divisionValidation.totalStudents > MAX_BATCH_STUDENTS ? T.status.danger.bg : T.status.info.bg,
                  color: divisionValidation.totalStudents > MAX_BATCH_STUDENTS ? T.status.danger.text : T.status.info.text,
                  borderColor: divisionValidation.totalStudents > MAX_BATCH_STUDENTS ? T.status.danger.border : T.status.info.border,
                }}
              >
                Total: {divisionValidation.totalStudents} / {MAX_BATCH_STUDENTS} students
              </span>
            </div>

            <div className="space-y-2.5">
              {divisions.map((div, index) => (
                <div key={div.key} className="flex flex-wrap items-end gap-2 sm:flex-nowrap">
                  <div className="flex-1 min-w-[140px]">
                    <Label htmlFor={`div-name-${index}`} className="text-[11px]" style={{ color: T.textMuted }}>
                      Division Name
                    </Label>
                    <Input
                      id={`div-name-${index}`}
                      value={div.division_name}
                      onChange={(e) => handleDivisionChange(div.key, "division_name", e.target.value)}
                      placeholder={`Division ${index + 1}`}
                      className="mt-1"
                    />
                  </div>
                  <div className="w-28">
                    <Label htmlFor={`div-count-${index}`} className="text-[11px]" style={{ color: T.textMuted }}>
                      Students
                    </Label>
                    <Input
                      id={`div-count-${index}`}
                      type="number"
                      min={1}
                      max={MAX_BATCH_STUDENTS}
                      value={div.student_count}
                      onChange={(e) => handleDivisionChange(div.key, "student_count", e.target.value)}
                      className="mt-1"
                    />
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    disabled={divisions.length <= 1}
                    onClick={() => handleRemoveDivision(div.key)}
                    title="Remove division"
                    aria-label={`Remove ${div.division_name}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>

            <Button type="button" variant="outline" size="sm" onClick={handleAddDivision}>
              <Plus className="h-4 w-4 mr-1.5" />
              Add Division
            </Button>

            {divisionValidation.errors.length > 0 && (
              <div
                className="rounded-xl border p-3 text-xs space-y-1"
                style={{
                  background: T.status.danger.bg,
                  color: T.status.danger.text,
                  borderColor: T.status.danger.border,
                }}
              >
                {divisionValidation.errors.map((errMsg, idx) => (
                  <div key={idx}>{errMsg}</div>
                ))}
              </div>
            )}

            {divisionValidation.isValid && divisionValidation.totalStudents >= 300 && (() => {
              const tpm = courseInfo?.groq_quota?.tpm ?? 150000;
              const rpm = courseInfo?.groq_quota?.rpm ?? 300;
              const model = courseInfo?.groq_quota?.model ?? "openai/gpt-oss-20b";
              const perStu = courseInfo?.groq_quota?.estimated_tokens_per_student ?? 1800;
              const projTok = divisionValidation.totalStudents * perStu;
              const projMin = Math.max(Math.round((projTok / Math.max(1, tpm)) * 10) / 10, Math.round((divisionValidation.totalStudents * 1.1) / 6) / 10);
              return (
                <div
                  data-testid="preflight-quota-warning"
                  className="rounded-xl border p-3 text-xs space-y-1"
                  style={{
                    background: T.status.warning.bg,
                    color: T.status.warning.text,
                    borderColor: T.status.warning.border,
                  }}
                >
                  <div className="flex items-start gap-2 font-medium">
                    <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
                    <div>
                      Large cohort quota notice ({divisionValidation.totalStudents} students): projected ~{(projTok / 1_000_000).toFixed(2)}M Groq tokens
                      (~{projMin} min under {tpm.toLocaleString()} TPM / {rpm} RPM on {model}). Exceeds single-minute TPM and may approach daily plan limits; generation runs asynchronously with resumable caching.
                    </div>
                  </div>
                </div>
              );
            })()}
          </div>

          {/* 3. Collapsed Optional Assignment Details */}
          <div
            className="rounded-2xl border overflow-hidden"
            style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
          >
            <button
              type="button"
              onClick={() => setDetailsOpen((o) => !o)}
              className="flex w-full items-center justify-between px-5 py-4 text-left"
              style={{ color: T.text }}
            >
              <div className="flex items-center gap-2">
                <Info className="h-4 w-4" style={{ color: T.textAccent }} />
                <span className="text-sm font-semibold">Assignment details (auto-filled, optional)</span>
              </div>
              <div className="flex items-center gap-2 text-xs" style={{ color: T.textMuted }}>
                <span>Marks: {totalMarks || courseInfo?.default_total_marks || "—"}</span>
                {detailsOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
              </div>
            </button>

            {detailsOpen && (
              <div className="border-t px-5 py-4 space-y-3" style={{ borderColor: T.border }}>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <Label htmlFor="assign-title" className="text-xs" style={{ color: T.textSecondary }}>
                      Assignment Title
                    </Label>
                    <Input id="assign-title" value={titleOverride} onChange={(e) => setTitleOverride(e.target.value)} className="mt-1" />
                  </div>
                  <div>
                    <Label htmlFor="assign-type" className="text-xs" style={{ color: T.textSecondary }}>
                      Assignment Type
                    </Label>
                    <Input id="assign-type" value={assignmentType} onChange={(e) => setAssignmentType(e.target.value)} placeholder="AI chooses if blank" className="mt-1" />
                  </div>
                  <div>
                    <Label htmlFor="assign-scope" className="text-xs" style={{ color: T.textSecondary }}>
                      Module Scope
                    </Label>
                    <Input id="assign-scope" value={moduleScope} onChange={(e) => setModuleScope(e.target.value)} className="mt-1" />
                  </div>
                  <div>
                    <Label htmlFor="assign-marks" className="text-xs" style={{ color: T.textSecondary }}>
                      Total Marks ({courseInfo?.marks_source === "programme_structure_isa" ? "ISA scheme" : "suggested"})
                    </Label>
                    <Input id="assign-marks" type="number" min={1} max={500} value={totalMarks} onChange={(e) => setTotalMarks(e.target.value)} className="mt-1" />
                  </div>
                  <div>
                    <Label htmlFor="assign-duration" className="text-xs" style={{ color: T.textSecondary }}>
                      Duration (relative)
                    </Label>
                    <Input id="assign-duration" value={duration} onChange={(e) => setDuration(e.target.value)} className="mt-1" />
                  </div>
                  <div>
                    <Label htmlFor="assign-co" className="text-xs" style={{ color: T.textSecondary }}>
                      Target CO(s) (optional)
                    </Label>
                    <Input id="assign-co" value={coTarget} onChange={(e) => setCoTarget(e.target.value)} placeholder={courseInfo?.co_codes?.join(", ") || "Auto-selected"} className="mt-1" />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <Label htmlFor="assign-issue" className="text-xs" style={{ color: T.textSecondary }}>Issue Date</Label>
                      <Input id="assign-issue" value={issueDate} onChange={(e) => setIssueDate(e.target.value)} placeholder="Optional" className="mt-1" />
                    </div>
                    <div>
                      <Label htmlFor="assign-deadline" className="text-xs" style={{ color: T.textSecondary }}>Deadline</Label>
                      <Input id="assign-deadline" value={deadlineDate} onChange={(e) => setDeadlineDate(e.target.value)} placeholder="Optional" className="mt-1" />
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

          <Button
            type="button"
            onClick={handleCreateBatch}
            disabled={submitting || !selectedCourseId || !divisionValidation.isValid}
            className="w-full h-11 rounded-xl font-medium"
            style={{ background: T.accent, color: T.textOnAccent }}
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                Creating Batch…
              </>
            ) : (
              <>
                <Plus className="h-4 w-4 mr-2" />
                Create Assignment Batch ({divisionValidation.totalStudents} Students)
              </>
            )}
          </Button>

          {/* Saved Assignment Batches List */}
          <div
            className="rounded-2xl border p-5 space-y-3"
            style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
          >
            <h3 className="text-sm font-semibold" style={{ color: T.text }}>
              Saved Assignment Batches ({batches.length})
            </h3>
            {batches.length === 0 ? (
              <p className="text-xs" style={{ color: T.textMuted }}>
                No assignment batches created yet.
              </p>
            ) : (
              <div className="space-y-2 max-h-72 overflow-y-auto">
                {batches.map((b) => {
                  const isSelected = activeBatch?.id === b.id;
                  return (
                    <div
                      key={b.id}
                      className="flex items-center justify-between gap-2 rounded-xl border p-3 transition-colors"
                      style={{
                        borderColor: isSelected ? T.accentBorder : T.border,
                        background: isSelected ? T.status.info.bg : T.surfaceSunken,
                      }}
                    >
                      <button type="button" onClick={() => handleSelectBatch(b.id)} className="flex-1 text-left min-w-0">
                        <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                          {b.title}
                        </div>
                        <div className="text-[11px] mt-0.5 flex flex-wrap items-center gap-1.5" style={{ color: T.textSecondary }}>
                          <span>{b.course_code || b.course_name}</span>
                          <span>· {b.total_students} students</span>
                          <span>· {getBatchDisplayLabel(b.status)}</span>
                        </div>
                      </button>
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        onClick={() => handleDeleteBatch(b.id)}
                        title="Delete batch"
                        aria-label={`Delete ${b.title}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" style={{ color: T.textMuted }} />
                      </Button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Right: Results Panel, Progress Stepper, Design Preview & Paginated Personalisation Bank */}
        <div className="space-y-6 lg:col-span-7">
          {!activeBatch ? (
            <div
              className="rounded-2xl border p-10 text-center space-y-3"
              style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
            >
              <FileSpreadsheet className="h-10 w-10 mx-auto" style={{ color: T.textMuted }} />
              <div className="text-base font-semibold" style={{ color: T.text }}>
                Select or Create an Assignment Batch
              </div>
              <p className="text-xs max-w-md mx-auto" style={{ color: T.textSecondary }}>
                Choose a course and set division counts on the left to register anonymous student slots, then click{" "}
                <strong>Generate</strong> to design and allocate fair personalised tuples.
              </p>
            </div>
          ) : (
            <div className="space-y-6">
              {/* Batch Summary + Action Controls */}
              <div
                className="rounded-2xl border p-5 space-y-4"
                style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2 text-xs font-medium" style={{ color: T.textAccent }}>
                      <span>{activeBatch.course_code || "Course"}</span>
                      <span>· Seed #{activeBatch.allocator_seed}</span>
                      {activeBatch.design_version > 0 && <span>· Design v{activeBatch.design_version}</span>}
                    </div>
                    <h3 className="text-lg font-semibold mt-0.5" style={{ color: T.text }}>
                      {activeBatch.title}
                    </h3>
                    <div className="text-xs mt-1" style={{ color: T.textSecondary }}>
                      {activeBatch.total_students} students · {activeBatch.total_marks ?? "—"} marks
                      {activeBatch.marks_suggested ? " (suggested)" : ""} · {activeBatch.duration}
                    </div>
                  </div>

                  <span
                    data-testid="batch-status-badge"
                    className="rounded-full border px-3 py-1 text-xs font-semibold"
                    style={{
                      background: statusTone.bg,
                      color: statusTone.text,
                      borderColor: statusTone.border,
                    }}
                  >
                    {getBatchDisplayLabel(activeBatch.status, contentProgress, activeBatch.total_students)}
                  </span>
                </div>

                {/* Action Buttons Row */}
                <div className="flex flex-wrap items-center gap-2">
                  {!hasExistingDesignOrAlloc ? (
                    <Button
                      type="button"
                      onClick={() => handleTriggerPhase2(false)}
                      disabled={isRunningJob || loadingBatchDetail}
                      style={{ background: T.accent, color: T.textOnAccent }}
                    >
                      {isRunningJob ? (
                        <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                      ) : (
                        <Sparkles className="h-4 w-4 mr-1.5" />
                      )}
                      Generate Tuples
                    </Button>
                  ) : (
                    <>
                      {activeBatch.status === "designed" && (
                        <Button
                          type="button"
                          onClick={handleAllocateOnly}
                          disabled={isRunningJob}
                          style={{ background: T.accent, color: T.textOnAccent }}
                        >
                          <Sparkles className="h-4 w-4 mr-1.5" />
                          Allocate &amp; Validate
                        </Button>
                      )}
                      {canWriteAssignments && (
                        <Button
                          type="button"
                          data-testid="write-assignments-btn"
                          onClick={handleGenerateContent}
                          disabled={isRunningJob}
                          variant={activeBatch.status === "assignments_ready" ? "outline" : "default"}
                          style={
                            activeBatch.status === "assignments_ready"
                              ? undefined
                              : { background: T.accent, color: T.textOnAccent }
                          }
                        >
                          {isRunningJob ? (
                            <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                          ) : (
                            <Sparkles className="h-4 w-4 mr-1.5" />
                          )}
                          {activeBatch.status === "assignments_ready"
                            ? "Re-write Assignments"
                            : "Write Assignments"}
                        </Button>
                      )}
                      {hasFailedContentItems && (
                        <Button
                          type="button"
                          data-testid="regenerate-failed-btn"
                          onClick={handleRegenerateFailed}
                          disabled={isRunningJob}
                          style={{
                            background: T.status.warning.bg,
                            color: T.status.warning.text,
                            border: `1px solid ${T.status.warning.border}`,
                          }}
                        >
                          <RefreshCw className="h-4 w-4 mr-1.5" />
                          Regenerate failed ({needsRetryCount})
                        </Button>
                      )}
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => setConfirmRegenOpen(true)}
                        disabled={isRunningJob}
                      >
                        <RefreshCw className="h-4 w-4 mr-1.5" />
                        Regenerate design
                      </Button>
                    </>
                  )}

                  {/* Phase 4 Export Shortcuts */}
                  {(() => {
                    const isFullReady = activeBatch.status === "assignments_ready";
                    const isPartial = activeBatch.status === "assignments_partial";
                    const canExportAny = isFullReady || (isPartial && readyCount > 0);
                    return (
                      <>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          data-testid="quick-download-zip-btn"
                          disabled={!canExportAny || isRunningJob || downloadingZip}
                          onClick={() => handleDownloadBatchZip({ partial: isPartial })}
                          title={
                            isFullReady
                              ? "Download full cohort ZIP + Excel Personalisation Bank"
                              : isPartial
                              ? "Partial export: includes only ready assignments + MANIFEST.txt"
                              : "Generate assignments before downloading ZIP"
                          }
                        >
                          {downloadingZip ? (
                            <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />
                          ) : (
                            <FileArchive className="h-3.5 w-3.5 mr-1.5" />
                          )}
                          {isPartial ? "Download ready items only (partial)" : "Download Batch ZIP"}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          data-testid="quick-download-excel-btn"
                          disabled={!canExportAny || isRunningJob || downloadingExcel}
                          onClick={() => handleDownloadBatchExcel(isPartial)}
                          title={
                            isFullReady
                              ? "Download 3-sheet Personalisation Bank Excel"
                              : isPartial
                              ? "Download Personalisation Bank Excel (partial cohort)"
                              : "Generate assignments before downloading Excel Bank"
                          }
                        >
                          {downloadingExcel ? (
                            <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />
                          ) : (
                            <FileSpreadsheet className="h-3.5 w-3.5 mr-1.5" />
                          )}
                          {isPartial ? "Excel Bank (partial)" : "Download Excel Bank"}
                        </Button>
                      </>
                    );
                  })()}
                </div>

                {/* Explicit Confirmation Prompt before Regenerating Design (invalidates allocations) */}
                {confirmRegenOpen && (
                  <div
                    className="rounded-xl border p-3.5 space-y-2.5"
                    style={{
                      background: T.status.warning.bg,
                      color: T.status.warning.text,
                      borderColor: T.status.warning.border,
                    }}
                  >
                    <div className="flex items-start gap-2 text-xs font-medium">
                      <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
                      <span>
                        Regenerating the assignment design will invalidate existing allocations for all{" "}
                        {activeBatch.total_students} students and re-run allocation &amp; fairness checks. Design version history will be preserved.
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => handleTriggerPhase2(true)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        Confirm Regenerate
                      </Button>
                      <Button type="button" size="sm" variant="outline" onClick={() => setConfirmRegenOpen(false)}>
                        Cancel
                      </Button>
                    </div>
                  </div>
                )}

                {/* Progress Steps (Analysing syllabus -> Designing -> Allocating -> Validating -> Writing assignments) */}
                {(isRunningJob || jobStatus) && (
                  <div
                    data-testid="phase2-progress-panel"
                    className="rounded-xl border p-4 space-y-3"
                    style={{ background: T.surfaceSunken, borderColor: T.border }}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold" style={{ color: T.text }}>
                        {jobStatus?.current_message || "Running generation pipeline…"}
                      </span>
                      <span style={{ color: T.textMuted }}>{jobStatus?.progress ?? 10}%</span>
                    </div>

                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                      {PIPELINE_PROGRESS_STEPS.map((st, idx) => {
                        const isDone = activeStepIndex > idx || jobStatus?.status === "complete";
                        const isActive = activeStepIndex === idx && jobStatus?.status !== "failed";
                        const stepStyle = isDone
                          ? T.status.success
                          : isActive
                          ? T.status.running
                          : T.status.neutral;
                        const labelText =
                          st.key === "writing_assignments" && Number(jobStatus?.counters?.total ?? 0) > 0
                            ? `${st.label} (${Number(jobStatus?.counters?.ready ?? 0)}/${Number(jobStatus?.counters?.total ?? 0)})`
                            : st.label;
                        return (
                          <div
                            key={st.key}
                            className="flex items-center gap-1.5 rounded-lg border px-2.5 py-2 text-[11px] font-medium"
                            style={{
                              background: stepStyle.bg,
                              color: stepStyle.text,
                              borderColor: stepStyle.border,
                            }}
                          >
                            {isDone ? (
                              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                            ) : isActive ? (
                              <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
                            ) : (
                              <span className="h-2 w-2 rounded-full border shrink-0" style={{ borderColor: stepStyle.text }} />
                            )}
                            <span className="truncate">{labelText}</span>
                          </div>
                        );
                      })}
                    </div>

                    {jobStatus?.counters && Number(jobStatus.counters.total ?? 0) > 0 && (
                      <div className="flex flex-wrap gap-2 text-[11px]">
                        <span
                          className="rounded-md border px-2 py-0.5"
                          style={{ borderColor: T.border, color: T.textSecondary, background: T.cardBg }}
                        >
                          Queued: {Number(jobStatus.counters.queued ?? 0)}
                        </span>
                        <span
                          className="rounded-md border px-2 py-0.5"
                          style={{ borderColor: T.border, color: T.textSecondary, background: T.cardBg }}
                        >
                          Generating: {Number(jobStatus.counters.generating ?? 0)}
                        </span>
                        <span
                          className="rounded-md border px-2 py-0.5"
                          style={{
                            borderColor: T.status.success.border,
                            color: T.status.success.text,
                            background: T.status.success.bg,
                          }}
                        >
                          Ready: {Number(jobStatus.counters.ready ?? 0)}
                        </span>
                        <span
                          className="rounded-md border px-2 py-0.5"
                          style={{
                            borderColor:
                              Number(jobStatus.counters.needs_attention ?? 0) > 0 ? T.status.warning.border : T.border,
                            color:
                              Number(jobStatus.counters.needs_attention ?? 0) > 0 ? T.status.warning.text : T.textSecondary,
                            background:
                              Number(jobStatus.counters.needs_attention ?? 0) > 0 ? T.status.warning.bg : T.cardBg,
                          }}
                        >
                          Needs attention: {Number(jobStatus.counters.needs_attention ?? 0)}
                        </span>
                        <span
                          className="rounded-md border px-2 py-0.5"
                          style={{
                            borderColor:
                              Number(jobStatus.counters.failed ?? 0) > 0 ? T.status.danger.border : T.border,
                            color:
                              Number(jobStatus.counters.failed ?? 0) > 0 ? T.status.danger.text : T.textSecondary,
                            background:
                              Number(jobStatus.counters.failed ?? 0) > 0 ? T.status.danger.bg : T.cardBg,
                          }}
                        >
                          Failed: {Number(jobStatus.counters.failed ?? 0)}
                        </span>
                        <span
                          className="rounded-md border px-2 py-0.5"
                          style={{ borderColor: T.border, color: T.textSecondary, background: T.cardBg }}
                        >
                          Cache hits: {Number(jobStatus.counters.cache_hits ?? 0)} · LLM calls: {Number(jobStatus.counters.llm_calls ?? 0)} · Retries: {Number(jobStatus.counters.retries ?? 0)}
                        </span>
                        {(jobStatus.counters.eta_seconds !== null && jobStatus.counters.eta_seconds !== undefined && Number(jobStatus.counters.eta_seconds) > 0) ? (
                          <span
                            className="rounded-md border px-2 py-0.5 font-medium"
                            style={{ borderColor: T.status.info.border, color: T.status.info.text, background: T.status.info.bg }}
                          >
                            ETA ~{Math.round(Number(jobStatus.counters.eta_seconds))}s ({Number(jobStatus.counters.sec_per_student ?? 0).toFixed(2)}s/student)
                          </span>
                        ) : Number(jobStatus.counters.elapsed_seconds ?? 0) > 0 ? (
                          <span
                            className="rounded-md border px-2 py-0.5"
                            style={{ borderColor: T.border, color: T.textSecondary, background: T.cardBg }}
                          >
                            Elapsed: {Number(jobStatus.counters.elapsed_seconds).toFixed(1)}s ({Number(jobStatus.counters.sec_per_student ?? 0).toFixed(2)}s/student)
                          </span>
                        ) : null}
                      </div>
                    )}
                  </div>
                )}

                {/* Error Banner */}
                {activeBatch.error && (
                  <div
                    className="rounded-xl border p-3.5 text-xs flex items-start gap-2"
                    style={{
                      background: T.status.danger.bg,
                      color: T.status.danger.text,
                      borderColor: T.status.danger.border,
                    }}
                  >
                    <XCircle className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>{activeBatch.error}</span>
                  </div>
                )}

                {/* Extension Loop Applied Banner */}
                {design?.extensions_applied && design.extensions_applied.length > 0 && (
                  <div
                    className="rounded-xl border p-3 text-xs space-y-1"
                    style={{
                      background: T.status.info.bg,
                      color: T.status.info.text,
                      borderColor: T.status.info.border,
                    }}
                  >
                    <div className="font-semibold">Capacity Extension Applied Automatically</div>
                    {design.extensions_applied.map((note, idx) => (
                      <div key={idx}>{note}</div>
                    ))}
                  </div>
                )}

                {/* Status Metrics Grid */}
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <div className="rounded-xl border p-3" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Divisions</div>
                    <div className="text-xs font-semibold mt-0.5" style={{ color: T.text }}>
                      {activeBatch.divisions.map((d) => `${d.division_name}: ${d.student_count}`).join(" · ")}
                    </div>
                  </div>
                  <div className="rounded-xl border p-3" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Status</div>
                    <div className="text-xs font-semibold mt-0.5" style={{ color: T.text }}>
                      {getBatchDisplayLabel(activeBatch.status, contentProgress, activeBatch.total_students)}
                    </div>
                  </div>
                  <div className="rounded-xl border p-3" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>
                      {contentProgress ? "Content Ready" : "Uniqueness"}
                    </div>
                    <div className="text-xs font-semibold mt-0.5" style={{ color: T.text }}>
                      {contentProgress
                        ? `${Number(contentProgress.ready ?? 0)}/${Number(contentProgress.total ?? activeBatch.total_students)} ready · ${Number(contentProgress.needs_attention ?? 0)} needs_attention · ${Number(contentProgress.failed ?? 0)} failed`
                        : validation
                        ? `${validation.summary.unique_tuples}/${validation.summary.total_students} unique`
                        : "Pending allocation"}
                    </div>
                  </div>
                  <div className="rounded-xl border p-3" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Coverage &amp; Capacity</div>
                    <div className="text-xs font-semibold mt-0.5" style={{ color: T.text }}>
                      {validation
                        ? `${validation.summary.passed_hard}/${validation.summary.passed_hard + validation.summary.failed_hard} hard checks · cap ${design?.combinatorial_capacity ?? 0}`
                        : design?.combinatorial_capacity
                        ? `Capacity: ${design.combinatorial_capacity}`
                        : "—"}
                    </div>
                  </div>
                </div>

                {/* Phase 3 Content Validation Report */}
                {contentValidation && (
                  <div data-testid="content-validation-report" className="space-y-2 pt-1">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold" style={{ color: T.text }}>
                        Per-Student Content Validation Report ({contentValidation.status_label})
                      </span>
                      <span style={{ color: T.textMuted }}>
                        {(contentValidation.summary as Record<string, unknown>)?.max_pairwise_similarity !== undefined
                          ? `Personal Jaccard med ${String((contentValidation.summary as Record<string, unknown>).similarity_median ?? "—")} / p95 ${String((contentValidation.summary as Record<string, unknown>).similarity_p95 ?? "—")} / max ${String((contentValidation.summary as Record<string, unknown>).max_pairwise_similarity)} · Words med ${String((contentValidation.summary as Record<string, unknown>).word_count_median ?? "—")}`
                          : ""}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {contentValidation.checks.map((chk) => {
                        const tone =
                          chk.status === "pass"
                            ? T.status.success
                            : chk.status === "warn"
                            ? T.status.warning
                            : T.status.danger;
                        return (
                          <div
                            key={chk.name}
                            className="rounded-lg border px-3 py-2 text-[11px] flex items-start gap-2"
                            style={{ background: tone.bg, color: tone.text, borderColor: tone.border }}
                          >
                            {chk.status === "pass" ? (
                              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            ) : chk.status === "warn" ? (
                              <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            ) : (
                              <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            )}
                            <div>
                              <div className="font-semibold uppercase tracking-wide text-[10px]">
                                {chk.name.replace(/_/g, " ")} ({chk.status})
                              </div>
                              <div className="mt-0.5">{chk.message}</div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Validation Checks Report */}
                {validation && (
                  <div className="space-y-2 pt-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold" style={{ color: T.text }}>
                        Fairness &amp; Uniqueness Validation Report
                      </span>
                      <span style={{ color: T.textMuted }}>
                        Neighbor Hamming avg {validation.summary.avg_neighbor_diff}/{validation.summary.dimensions} · Tier dev {validation.summary.worst_tier_deviation} &le; {validation.summary.tier_tolerance}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {validation.checks.map((chk) => {
                        const tone =
                          chk.status === "pass"
                            ? T.status.success
                            : chk.status === "warn"
                            ? T.status.warning
                            : T.status.danger;
                        return (
                          <div
                            key={chk.name}
                            className="rounded-lg border px-3 py-2 text-[11px] flex items-start gap-2"
                            style={{ background: tone.bg, color: tone.text, borderColor: tone.border }}
                          >
                            {chk.status === "pass" ? (
                              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            ) : chk.status === "warn" ? (
                              <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            ) : (
                              <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            )}
                            <div>
                              <div className="font-semibold uppercase tracking-wide text-[10px]">
                                {chk.name.replace(/_/g, " ")} ({chk.status})
                              </div>
                              <div className="mt-0.5">{chk.message}</div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Phase 4 Downloads & Export Validation Card */}
                {(() => {
                  const isFullReady = activeBatch.status === "assignments_ready";
                  const isPartial = activeBatch.status === "assignments_partial";
                  const canExportAny = isFullReady || (isPartial && readyCount > 0);
                  const expMeta = activeBatch.export_metadata;
                  const expVal = activeBatch.export_validation_report;
                  const expTone = expVal
                    ? expVal.valid
                      ? T.status.success
                      : T.status.danger
                    : isPartial
                    ? T.status.warning
                    : T.status.info;
                  const divList = expMeta?.divisions?.length
                    ? expMeta.divisions
                    : activeBatch.divisions.map((d) => ({
                        division_index: d.division_index,
                        division_name: d.division_name,
                        student_count: d.student_count,
                        ready_count: isFullReady ? d.student_count : readyCount,
                        filename: `${activeBatch.course_code || "Course"}_Division_${d.division_index}_Assignments${isPartial ? "_Partial" : ""}.zip`,
                        size_bytes: 0,
                      }));
                  return (
                    <div
                      data-testid="downloads-card"
                      className="rounded-xl border p-4 space-y-3"
                      style={{ borderColor: T.border, background: T.surfaceSunken }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Download className="h-4 w-4" style={{ color: T.textAccent }} />
                          <span className="text-xs font-semibold" style={{ color: T.text }}>
                            Phase 4 Exports &amp; Validation
                          </span>
                        </div>
                        <span
                          data-testid="export-validation-badge"
                          className="rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
                          style={{ background: expTone.bg, color: expTone.text, borderColor: expTone.border }}
                        >
                          {expVal
                            ? expVal.valid
                              ? `Export validated (${expVal.checked_docx_count} DOCX${expVal.is_partial ? ", partial" : ""})`
                              : `Export validation failed (${expVal.issues_count} issue${expVal.issues_count === 1 ? "" : "s"})`
                            : isFullReady
                            ? "Ready to package & validate"
                            : isPartial
                            ? `Partial cohort (${readyCount}/${activeBatch.total_students} ready)`
                            : "Locked until content generation completes"}
                        </span>
                      </div>

                      {!canExportAny && (
                        <div className="text-[11px]" style={{ color: T.textMuted }}>
                          Disabled reason: Complete Phase 2 allocation and Phase 3 assignment writing first.
                        </div>
                      )}

                      {isPartial && (
                        <div
                          className="rounded-lg border px-3 py-2 text-[11px]"
                          style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}
                        >
                          Full cohort downloads stay disabled while {needsRetryCount} student(s) need attention or failed. Partial ZIP includes only {readyCount} ready DOCX files plus <code>MANIFEST.txt</code>.
                        </div>
                      )}

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div
                          className="rounded-lg border p-3 flex items-center justify-between gap-2"
                          style={{ borderColor: T.border, background: T.cardBg }}
                        >
                          <div className="min-w-0">
                            <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                              {isPartial ? "Ready Items ZIP (partial)" : "Full Batch ZIP + Bank"}
                            </div>
                            <div className="text-[11px]" style={{ color: T.textMuted }}>
                              Size: {formatBytesLabel(expMeta?.zip_size_bytes)}
                              {expMeta?.generated_at ? ` · ${new Date(expMeta.generated_at).toLocaleTimeString()}` : ""}
                            </div>
                          </div>
                          <Button
                            type="button"
                            size="sm"
                            data-testid="downloads-card-zip-btn"
                            disabled={!canExportAny || isRunningJob || downloadingZip}
                            onClick={() =>
                              handleDownloadBatchZip({
                                partial: isPartial,
                                filename: expMeta?.zip_filename,
                              })
                            }
                            style={canExportAny ? { background: T.accent, color: T.textOnAccent } : undefined}
                          >
                            {downloadingZip ? (
                              <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                            ) : (
                              <FileArchive className="h-3.5 w-3.5 mr-1" />
                            )}
                            {isPartial ? "Download partial ZIP" : "Download ZIP"}
                          </Button>
                        </div>

                        <div
                          className="rounded-lg border p-3 flex items-center justify-between gap-2"
                          style={{ borderColor: T.border, background: T.cardBg }}
                        >
                          <div className="min-w-0">
                            <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                              Personalisation Bank (.xlsx){isPartial ? " — Partial" : ""}
                            </div>
                            <div className="text-[11px]" style={{ color: T.textMuted }}>
                              3 sheets (blank Roll No/Name) · Size: {formatBytesLabel(expMeta?.excel_size_bytes)}
                            </div>
                          </div>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            data-testid="downloads-card-excel-btn"
                            disabled={!canExportAny || isRunningJob || downloadingExcel}
                            onClick={() => handleDownloadBatchExcel(isPartial)}
                          >
                            {downloadingExcel ? (
                              <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                            ) : (
                              <FileSpreadsheet className="h-3.5 w-3.5 mr-1" />
                            )}
                            Download Excel
                          </Button>
                        </div>
                      </div>

                      {divList.length > 0 && (
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[11px] font-medium" style={{ color: T.textMuted }}>
                            Per-division ZIPs:
                          </span>
                          {divList.map((d) => (
                            <Button
                              key={d.division_index}
                              type="button"
                              size="sm"
                              variant="outline"
                              data-testid={`downloads-div-zip-${d.division_index}`}
                              disabled={!canExportAny || isRunningJob || downloadingDivIdx === d.division_index}
                              onClick={() =>
                                handleDownloadBatchZip({
                                  partial: isPartial,
                                  divisionIndex: d.division_index,
                                  filename: d.filename,
                                })
                              }
                            >
                              {downloadingDivIdx === d.division_index ? (
                                <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                              ) : (
                                <FileArchive className="h-3 w-3 mr-1" />
                              )}
                              {d.division_name} ({d.student_count})
                              {d.size_bytes > 0 ? ` · ${formatBytesLabel(d.size_bytes)}` : ""}
                            </Button>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>
            </div>
          )}
        </div>
      </div>

      {activeBatch && (
        <div className="space-y-6">
              {/* Collapsible Design Preview */}
              {design && (
                <div
                  className="rounded-2xl border overflow-hidden"
                  style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                >
                  <button
                    type="button"
                    onClick={() => setDesignPreviewOpen((o) => !o)}
                    className="flex w-full items-center justify-between px-5 py-4 text-left"
                    style={{ color: T.text }}
                  >
                    <div>
                      <div className="text-sm font-semibold">
                        Design Preview: {design.assignment_type} · {design.total_marks} marks
                      </div>
                      <div className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                        {design.requirements?.length ?? 0} requirements · {design.dimensions?.length ?? 0} dimensions · Capacity{" "}
                        {design.combinatorial_capacity ?? 0}
                      </div>
                    </div>
                    {designPreviewOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </button>

                  {designPreviewOpen && (
                    <div className="border-t p-5 space-y-5" style={{ borderColor: T.border }}>
                      {/* Dimensions Grid */}
                      <div className="space-y-2">
                        <div className="text-xs font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                          Personalisation Dimensions (Combinatorial Capacity: {design.combinatorial_capacity})
                        </div>
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          {(design.dimensions ?? []).map((dim) => (
                            <div
                              key={dim.name}
                              className="rounded-xl border p-3 text-xs space-y-1"
                              style={{ borderColor: T.border, background: T.surfaceSunken }}
                            >
                              <div className="flex items-center justify-between">
                                <span className="font-semibold" style={{ color: T.text }}>{dim.name}</span>
                                <span
                                  className="rounded-full border px-2 py-0.5 text-[10px] font-medium uppercase"
                                  style={{
                                    background: T.status.info.bg,
                                    color: T.status.info.text,
                                    borderColor: T.status.info.border,
                                  }}
                                >
                                  {dim.kind} · {dim.values.length}
                                </span>
                              </div>
                              <div className="text-[11px] truncate" style={{ color: T.textSecondary }}>
                                {dim.values.slice(0, 4).map((v) => v.value).join(", ")}
                                {dim.values.length > 4 ? ` (+${dim.values.length - 4} more)` : ""}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Requirements + Criterion-Specific Rubric Table */}
                      <div className="space-y-2">
                        <div className="text-xs font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                          Requirements &amp; Criterion-Specific Rubric ({design.total_marks} Marks)
                        </div>
                        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: T.border }}>
                          <table className="w-full text-left text-xs">
                            <thead style={{ background: T.surfaceSunken, color: T.textSecondary }}>
                              <tr>
                                <th className="px-3 py-2 font-semibold">Requirement</th>
                                <th className="px-3 py-2 font-semibold">Marks / CO</th>
                                <th className="px-3 py-2 font-semibold">Full Marks</th>
                                <th className="px-3 py-2 font-semibold">Partial / Zero</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y" style={{ borderColor: T.border }}>
                              {(design.requirements ?? []).map((req) => (
                                <tr key={req.name} style={{ color: T.text }}>
                                  <td className="px-3 py-2.5 align-top">
                                    <div className="font-semibold">{req.name}</div>
                                    <div className="text-[11px] mt-0.5" style={{ color: T.textSecondary }}>{req.description}</div>
                                  </td>
                                  <td className="px-3 py-2.5 align-top whitespace-nowrap">
                                    <div className="font-semibold">{req.marks}m</div>
                                    <div className="text-[11px]" style={{ color: T.textMuted }}>{req.co_mapping?.join(", ")}</div>
                                  </td>
                                  <td className="px-3 py-2.5 align-top text-[11px]">{req.rubric?.full_marks}</td>
                                  <td className="px-3 py-2.5 align-top text-[11px]" style={{ color: T.textSecondary }}>
                                    <div><strong>Partial:</strong> {req.rubric?.partial_marks}</div>
                                    <div className="mt-1"><strong>Zero:</strong> {req.rubric?.zero_marks}</div>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Optional Sample 3 Students Preview */}
              {samplePreviewRows.length > 0 && (
                <div
                  className="rounded-2xl border p-5 space-y-3"
                  style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                >
                  <div className="text-xs font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                    Sample Student Allocations (Preview)
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                    {samplePreviewRows.map((row) => (
                      <div
                        key={row.item_id}
                        className="rounded-xl border p-3 text-xs space-y-1.5 flex flex-col justify-between"
                        style={{ borderColor: T.border, background: T.surfaceSunken }}
                      >
                        <div className="space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold" style={{ color: T.text }}>{row.student_identifier}</span>
                            {row.total_estimated_hours ? (
                              <span className="text-[10px]" style={{ color: T.textMuted }}>
                                ~{row.total_estimated_hours}h
                              </span>
                            ) : null}
                          </div>
                          {row.scenario_preview && (
                            <p className="text-[11px] line-clamp-2" style={{ color: T.textSecondary }}>
                              {row.scenario_preview}
                            </p>
                          )}
                          <div className="space-y-0.5 pt-0.5">
                            {Object.entries(row.tuple_values).map(([k, v]) => (
                              <div key={k} className="text-[11px]">
                                <span style={{ color: T.textMuted }}>{k}: </span>
                                <span style={{ color: T.textSecondary }}>{v}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="w-full mt-2 h-7 text-[11px]"
                          onClick={() => openStudentPreview(row.item_id)}
                        >
                          <Eye className="h-3 w-3 mr-1" />
                          Preview Assignment
                        </Button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Paginated Personalisation Bank */}
              <div
                data-testid="personalisation-bank-panel"
                className="rounded-2xl border p-5 space-y-4"
                style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                      Personalisation Bank
                    </h3>
                    <div className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                      {bankData ? `${bankData.filtered_total} matching rows (${bankData.total_students} total)` : "Loading…"}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <div className="relative">
                      <Search className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2" style={{ color: T.textMuted }} />
                      <Input
                        value={bankSearchInput}
                        onChange={(e) => setBankSearchInput(e.target.value)}
                        placeholder="Search ID or topic…"
                        className="pl-8 h-8 w-44 text-xs"
                      />
                    </div>
                    <select
                      aria-label="Filter by division"
                      value={bankDivision}
                      onChange={(e) => {
                        setBankPage(1);
                        setBankDivision(e.target.value);
                      }}
                      className="h-8 rounded-lg border px-2 text-xs"
                      style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                    >
                      <option value="">All Divisions</option>
                      {activeBatch.divisions.map((d) => (
                        <option key={d.id} value={d.division_name}>
                          {d.division_name} ({d.student_count})
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Rows per page"
                      value={bankPageSize}
                      onChange={(e) => {
                        setBankPage(1);
                        setBankPageSize(Number(e.target.value));
                      }}
                      className="h-8 rounded-lg border px-2 text-xs"
                      style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                    >
                      <option value={25}>25 / page</option>
                      <option value={50}>50 / page</option>
                      <option value={100}>100 / page</option>
                    </select>
                  </div>
                </div>

                {bankLoading ? (
                  <div className="flex items-center gap-2 py-8 justify-center text-xs" style={{ color: T.textMuted }}>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Loading Personalisation Bank page…
                  </div>
                ) : !bankData || bankData.rows.length === 0 ? (
                  <div className="py-8 text-center text-xs" style={{ color: T.textMuted }}>
                    No rows match your current filter.
                  </div>
                ) : (
                  <div className="overflow-x-auto rounded-xl border" style={{ borderColor: T.border }}>
                    <table className="w-full text-left text-xs">
                      <thead style={{ background: T.surfaceSunken, color: T.textSecondary }}>
                        <tr>
                          <th className="px-3 py-2 font-semibold">#</th>
                          <th className="px-3 py-2 font-semibold">Division</th>
                          <th className="px-3 py-2 font-semibold">Student ID</th>
                          {bankData.dimensions.map((d) => (
                            <th key={d.name} className="px-3 py-2 font-semibold">
                              <div>{d.name}</div>
                              <div className="text-[10px] font-normal uppercase" style={{ color: T.textMuted }}>
                                {d.kind} ({d.values_count})
                              </div>
                            </th>
                          ))}
                          <th className="px-3 py-2 font-semibold">Status / Ver</th>
                          <th className="px-3 py-2 font-semibold text-right">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y" style={{ borderColor: T.border }}>
                        {bankData.rows.map((row) => {
                          const rowTone =
                            row.status === "ready" || row.status === "content_ready"
                              ? T.status.success
                              : row.status === "needs_attention"
                              ? T.status.warning
                              : row.status === "failed" || row.status === "content_failed"
                              ? T.status.danger
                              : T.status.neutral;
                          return (
                            <tr key={row.item_id} style={{ color: T.text }}>
                              <td className="px-3 py-2 whitespace-nowrap">{row.global_index}</td>
                              <td className="px-3 py-2 whitespace-nowrap">{row.division_name}</td>
                              <td className="px-3 py-2 whitespace-nowrap">
                                <div className="font-medium">{row.student_identifier}</div>
                                {row.scenario_preview && (
                                  <div
                                    className="text-[10px] truncate max-w-[160px]"
                                    style={{ color: T.textMuted }}
                                    title={row.scenario_preview}
                                  >
                                    {row.scenario_preview}
                                  </div>
                                )}
                              </td>
                              {bankData.dimensions.map((d) => (
                                <td key={d.name} className="px-3 py-2 max-w-[200px]">
                                  <span style={{ color: row.tuple_values[d.name] ? T.text : T.textMuted }}>
                                    {row.tuple_values[d.name] || "Pending"}
                                  </span>
                                </td>
                              ))}
                              <td className="px-3 py-2 whitespace-nowrap" style={{ color: T.textSecondary }}>
                                <div className="flex items-center gap-1.5">
                                  <span
                                    className="rounded px-1.5 py-0.5 text-[10px] font-medium border"
                                    style={{
                                      background: rowTone.bg,
                                      color: rowTone.text,
                                      borderColor: rowTone.border,
                                    }}
                                  >
                                    {row.status === "ready" || row.status === "content_ready"
                                      ? "Ready"
                                      : row.status === "needs_attention"
                                      ? "Needs attention"
                                      : row.status === "failed" || row.status === "content_failed"
                                      ? "Failed"
                                      : row.status === "allocated"
                                      ? "Tuple"
                                      : row.status}
                                  </span>
                                  <span>v{row.current_version}</span>
                                </div>
                                <div className="text-[10px] mt-0.5" style={{ color: T.textMuted }}>
                                  {row.difficulty_tier !== null && row.difficulty_tier !== undefined
                                    ? `Tier ${row.difficulty_tier.toFixed(1)}`
                                    : ""}
                                  {row.total_estimated_hours ? ` · ~${row.total_estimated_hours}h` : ""}
                                </div>
                              </td>
                              <td className="px-3 py-2 whitespace-nowrap text-right">
                                <div className="inline-flex items-center gap-1">
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    data-testid={`preview-row-${row.global_index}`}
                                    disabled={activeBatch.status === "created" || activeBatch.status === "designed"}
                                    onClick={() => openStudentPreview(row.item_id)}
                                    title="Preview full student assignment"
                                  >
                                    <Eye className="h-3 w-3 mr-1" />
                                    Preview
                                  </Button>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    data-testid={`docx-row-${row.global_index}`}
                                    disabled={!row.has_content || downloadingItemDocxId === row.item_id}
                                    onClick={() =>
                                      handleDownloadStudentDocx(row.item_id, row.student_identifier, row.current_version)
                                    }
                                    title={row.has_content ? "Download student DOCX" : "Generate assignment content first"}
                                  >
                                    {downloadingItemDocxId === row.item_id ? (
                                      <Loader2 className="h-3 w-3 animate-spin" />
                                    ) : (
                                      <Download className="h-3 w-3" />
                                    )}
                                  </Button>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    data-testid={`pdf-row-${row.global_index}`}
                                    disabled={!row.has_content || downloadingItemPdfId === row.item_id}
                                    onClick={() =>
                                      handleDownloadStudentPdf(row.item_id, row.student_identifier, row.current_version)
                                    }
                                    title={row.has_content ? "Render and download student PDF" : "Generate assignment content first"}
                                  >
                                    {downloadingItemPdfId === row.item_id ? (
                                      <Loader2 className="h-3 w-3 animate-spin" />
                                    ) : (
                                      <FileText className="h-3 w-3" />
                                    )}
                                  </Button>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    disabled={
                                      activeBatch.status === "created" ||
                                      activeBatch.status === "designed" ||
                                      isRunningJob ||
                                      regeneratingItemId === row.item_id
                                    }
                                    onClick={() =>
                                      handleRegenerateSingleStudent(
                                        row.item_id,
                                        row.has_content ? "content_only" : "variation_only"
                                      )
                                    }
                                    title={
                                      row.has_content
                                        ? "Regenerate personalised content for this student"
                                        : "Regenerate unused equivalent-tier combination"
                                    }
                                  >
                                    {regeneratingItemId === row.item_id ? (
                                      <Loader2 className="h-3 w-3 animate-spin" />
                                    ) : (
                                      <RefreshCw className="h-3 w-3" />
                                    )}
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Pagination Bar */}
                {bankData && bankData.total_pages > 1 && (
                  <div className="flex items-center justify-between pt-1 text-xs" style={{ color: T.textSecondary }}>
                    <span>
                      Page {bankData.page} of {bankData.total_pages}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={bankData.page <= 1}
                        onClick={() => setBankPage((p) => Math.max(1, p - 1))}
                      >
                        <ChevronLeft className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={bankData.page >= bankData.total_pages}
                        onClick={() => setBankPage((p) => Math.min(bankData.total_pages, p + 1))}
                      >
                        <ChevronRight className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                )}
              </div>
        </div>
      )}

      {/* Phase 3 Student Assignment Preview Drawer (portaled to document.body so parent animations never trap fixed positioning) */}
      {previewOpen &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            data-testid="student-preview-drawer"
            className="fixed inset-0 z-50 flex justify-end backdrop-blur-sm"
            style={{ background: `color-mix(in srgb, ${T.text} 35%, transparent)` }}
            onClick={() => setPreviewOpen(false)}
          >
          <div
            className="h-full w-full max-w-3xl overflow-y-auto border-l flex flex-col"
            style={{ background: T.cardBg, borderColor: T.cardBorder, color: T.text }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Drawer Header */}
            <div
              className="sticky top-0 z-10 border-b px-6 py-4 space-y-3"
              style={{ background: T.cardBg, borderColor: T.border }}
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-xs font-medium" style={{ color: T.textAccent }}>
                    {previewData?.division_name || "Division"} · {previewData?.student_identifier || "Loading…"}
                    {previewData?.difficulty_tier !== null && previewData?.difficulty_tier !== undefined
                      ? ` · Tier ${previewData.difficulty_tier.toFixed(1)}`
                      : ""}
                  </div>
                  <h3 className="text-base font-semibold mt-0.5" style={{ color: T.text }}>
                    {previewData?.content?.common?.title || activeBatch?.title || "Student Assignment Preview"}
                  </h3>
                </div>
                <Button
                  type="button"
                  size="icon"
                  variant="ghost"
                  onClick={() => setPreviewOpen(false)}
                  aria-label="Close preview"
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>

              {/* Action Bar inside Preview Drawer */}
              {previewData && (
                <div className="flex flex-wrap items-center gap-2">
                  <label className="text-xs flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                    <span>Version:</span>
                    <select
                      aria-label="Version selector"
                      value={previewData.selected_version}
                      onChange={(e) => openStudentPreview(previewData.item_id, Number(e.target.value))}
                      className="h-7 rounded-md border px-2 text-xs"
                      style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                    >
                      {previewData.versions.map((v) => (
                        <option key={v.version} value={v.version}>
                          v{v.version} ({v.created_by_action})
                        </option>
                      ))}
                    </select>
                  </label>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isRunningJob || regeneratingItemId === previewData.item_id}
                    onClick={() => handleRegenerateSingleStudent(previewData.item_id, "content_only")}
                  >
                    {regeneratingItemId === previewData.item_id && regeneratingMode === "content_only" ? (
                      <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5 mr-1" />
                    )}
                    Regenerate content
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={isRunningJob || regeneratingItemId === previewData.item_id}
                    onClick={() => handleRegenerateSingleStudent(previewData.item_id, "variation_and_content")}
                  >
                    {regeneratingItemId === previewData.item_id && regeneratingMode === "variation_and_content" ? (
                      <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5 mr-1" />
                    )}
                    Change variation
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    data-testid="drawer-download-docx"
                    disabled={!previewData.content || downloadingItemDocxId === previewData.item_id}
                    onClick={() =>
                      handleDownloadStudentDocx(
                        previewData.item_id,
                        previewData.student_identifier,
                        previewData.selected_version
                      )
                    }
                    title={`Download DOCX (v${previewData.selected_version})`}
                  >
                    {downloadingItemDocxId === previewData.item_id ? (
                      <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                    ) : (
                      <Download className="h-3.5 w-3.5 mr-1" />
                    )}
                    Download DOCX
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    data-testid="drawer-download-pdf"
                    disabled={!previewData.content || downloadingItemPdfId === previewData.item_id}
                    onClick={() =>
                      handleDownloadStudentPdf(
                        previewData.item_id,
                        previewData.student_identifier,
                        previewData.selected_version
                      )
                    }
                    title={`Render and download PDF (v${previewData.selected_version})`}
                  >
                    {downloadingItemPdfId === previewData.item_id ? (
                      <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                    ) : (
                      <FileText className="h-3.5 w-3.5 mr-1" />
                    )}
                    Download PDF
                  </Button>
                </div>
              )}
            </div>

            {/* Drawer Body */}
            <div className="p-6 space-y-6 text-xs leading-relaxed">
              {previewLoading && !previewData ? (
                <div className="flex items-center justify-center py-12 gap-2" style={{ color: T.textMuted }}>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Loading assignment content…
                </div>
              ) : previewData?.error && !previewData.content ? (
                <div
                  className="rounded-xl border p-4 space-y-2"
                  style={{
                    background: T.status.danger.bg,
                    color: T.status.danger.text,
                    borderColor: T.status.danger.border,
                  }}
                >
                  <div className="font-semibold">Generation failed for this student slot</div>
                  <div>{previewData.error}</div>
                </div>
              ) : !previewData?.content ? (
                <div className="space-y-4">
                  <div
                    className="rounded-xl border p-4 space-y-2"
                    style={{ background: T.surfaceSunken, borderColor: T.border }}
                  >
                    <div className="font-semibold" style={{ color: T.text }}>
                      Assigned Tuple (Content Not Written Yet)
                    </div>
                    <p style={{ color: T.textSecondary }}>
                      Click <strong>Write Assignments</strong> in the batch controls to generate this student&apos;s full personalised assignment.
                    </p>
                    <div className="grid grid-cols-1 gap-1.5 pt-2 sm:grid-cols-2">
                      {Object.entries(previewData?.tuple_json ?? {}).map(([k, v]) => (
                        <div key={k} className="rounded-lg border px-2.5 py-1.5" style={{ borderColor: T.border, background: T.cardBg }}>
                          <span style={{ color: T.textMuted }}>{k}: </span>
                          <span className="font-medium" style={{ color: T.text }}>{v}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                (() => {
                  const c = previewData.content!;
                  const common = c.common;
                  const personal = c.personal;
                  return (
                    <>
                      {/* Common Header + Student Write-In Box */}
                      <div
                        className="rounded-xl border p-4 space-y-3"
                        style={{ background: T.surfaceSunken, borderColor: T.border }}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <div className="font-semibold text-sm" style={{ color: T.text }}>
                              {common.course_code} — {common.course_name}
                            </div>
                            <div style={{ color: T.textSecondary }}>
                              {common.assignment_type} · {common.mode} · {common.duration} ·{" "}
                              <strong>{common.total_marks} Marks</strong>
                            </div>
                          </div>
                          {personal.total_estimated_hours ? (
                            <span
                              className="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
                              style={{
                                background: T.status.info.bg,
                                color: T.status.info.text,
                                borderColor: T.status.info.border,
                              }}
                            >
                              <Clock className="h-3 w-3" />
                              Est. {personal.total_estimated_hours}h
                            </span>
                          ) : null}
                        </div>

                        <div
                          className="grid grid-cols-1 gap-2 rounded-lg border px-3 py-2 sm:grid-cols-3"
                          style={{ background: T.cardBg, borderColor: T.border }}
                        >
                          <div>
                            <span style={{ color: T.textMuted }}>Name: </span>
                            <span>{common.write_in_fields?.blank_line || "______________________"}</span>
                          </div>
                          <div>
                            <span style={{ color: T.textMuted }}>Roll No.: </span>
                            <span>{common.write_in_fields?.blank_line || "______________________"}</span>
                          </div>
                          <div>
                            <span style={{ color: T.textMuted }}>Slot: </span>
                            <span className="font-semibold">{personal.student_identifier}</span>
                          </div>
                        </div>

                        {/* Assigned Combination Chips */}
                        <div className="flex flex-wrap gap-1.5">
                          {Object.entries(personal.assigned_tuple).map(([k, v]) => (
                            <span
                              key={k}
                              className="rounded-md border px-2 py-0.5 text-[11px]"
                              style={{ background: T.cardBg, borderColor: T.border, color: T.textSecondary }}
                            >
                              <strong style={{ color: T.text }}>{k}:</strong> {v}
                            </span>
                          ))}
                        </div>
                      </div>

                      {/* Code-generated Structured Block: Your personalised parameters */}
                      <div className="space-y-1.5" data-testid="personalised-parameters-block">
                        <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                          {personal.personalised_parameters_title || "Your personalised parameters"}
                        </div>
                        <div
                          className="rounded-xl border divide-y text-xs"
                          style={{ background: T.surfaceSunken, borderColor: T.border }}
                        >
                          {(personal.personalised_parameters && personal.personalised_parameters.length > 0
                            ? personal.personalised_parameters
                            : Object.entries(personal.assigned_tuple).map(([k, v]) => ({ dimension: k, value: v }))
                          ).map((entry) => (
                            <div key={entry.dimension} className="flex flex-wrap items-baseline justify-between gap-2 px-3.5 py-2">
                              <span className="font-semibold" style={{ color: T.text }}>
                                {entry.dimension}
                              </span>
                              <span style={{ color: T.textSecondary }}>{entry.value}</span>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Personalised Scenario */}
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                          Personalised Scenario
                        </div>
                        <div
                          className="rounded-xl border p-4"
                          style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                        >
                          {personal.scenario}
                        </div>
                      </div>

                      {/* Numbered Tasks + Sub-questions */}
                      <div className="space-y-2.5">
                        <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                          Personalised Tasks &amp; Mark Distribution
                        </div>
                        {personal.tasks.map((task, idx) => (
                          <div
                            key={`${task.requirement_name}-${idx}`}
                            className="rounded-xl border p-4 space-y-2"
                            style={{ background: T.cardBg, borderColor: T.border }}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="font-semibold text-sm" style={{ color: T.text }}>
                                {idx + 1}. {task.requirement_name}
                              </div>
                              <div className="flex items-center gap-2 text-[11px]">
                                <span
                                  className="rounded-full border px-2 py-0.5 font-semibold"
                                  style={{
                                    background: T.status.info.bg,
                                    color: T.status.info.text,
                                    borderColor: T.status.info.border,
                                  }}
                                >
                                  {task.marks} Marks {task.co_mapping?.length ? `· ${task.co_mapping.join(", ")}` : ""}
                                </span>
                                <span style={{ color: T.textMuted }}>~{task.estimated_hours}h</span>
                              </div>
                            </div>
                            <p style={{ color: T.textSecondary }}>{task.task_text}</p>
                            {task.sub_questions?.length > 0 && (
                              <ul className="list-disc pl-5 space-y-1" style={{ color: T.text }}>
                                {task.sub_questions.map((sq, sIdx) => (
                                  <li key={sIdx}>{sq}</li>
                                ))}
                              </ul>
                            )}
                          </div>
                        ))}
                      </div>

                      {/* Individual Requirements */}
                      {personal.individual_requirements?.length > 0 && (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                            Individual Requirements
                          </div>
                          <ul
                            className="rounded-xl border p-4 list-disc pl-8 space-y-1"
                            style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textSecondary }}
                          >
                            {personal.individual_requirements.map((ir, idx) => (
                              <li key={idx}>{ir}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {/* Common Deliverables, Format & Rubric */}
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <div className="rounded-xl border p-3.5 space-y-1.5" style={{ borderColor: T.border }}>
                          <div className="font-semibold" style={{ color: T.text }}>Deliverables</div>
                          <ul className="list-disc pl-5 space-y-0.5" style={{ color: T.textSecondary }}>
                            {(common.deliverables ?? []).map((d, i) => (
                              <li key={i}>{d}</li>
                            ))}
                          </ul>
                        </div>
                        <div className="rounded-xl border p-3.5 space-y-1.5" style={{ borderColor: T.border }}>
                          <div className="font-semibold" style={{ color: T.text }}>Submission Format</div>
                          <ul className="list-disc pl-5 space-y-0.5" style={{ color: T.textSecondary }}>
                            {(common.submission_format ?? []).map((f, i) => (
                              <li key={i}>{f}</li>
                            ))}
                          </ul>
                        </div>
                      </div>

                      {/* Rubric */}
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                          Common Grading Rubric ({common.total_marks} Marks)
                        </div>
                        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: T.border }}>
                          <table className="w-full text-left text-[11px]">
                            <thead style={{ background: T.surfaceSunken, color: T.textSecondary }}>
                              <tr>
                                <th className="px-3 py-2 font-semibold">Criterion</th>
                                <th className="px-3 py-2 font-semibold">Marks</th>
                                <th className="px-3 py-2 font-semibold">Full / Partial / Zero</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y" style={{ borderColor: T.border }}>
                              {(common.rubric ?? []).map((rb) => (
                                <tr key={rb.name}>
                                  <td className="px-3 py-2 font-medium align-top">{rb.name}</td>
                                  <td className="px-3 py-2 whitespace-nowrap align-top">{rb.marks}m</td>
                                  <td className="px-3 py-2 align-top space-y-0.5" style={{ color: T.textSecondary }}>
                                    <div><strong>Full:</strong> {rb.full_marks}</div>
                                    <div><strong>Partial:</strong> {rb.partial_marks}</div>
                                    <div><strong>Zero:</strong> {rb.zero_marks}</div>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>

                      {/* Verified References */}
                      {(common.verified_references ?? []).length > 0 && (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                            Verified Course References
                          </div>
                          <div className="space-y-1">
                            {common.verified_references.map((ref, idx) => (
                              <div
                                key={`${ref.title}-${idx}`}
                                className="rounded-lg border px-3 py-2 flex items-center justify-between gap-2"
                                style={{ borderColor: T.border, background: T.surfaceSunken }}
                              >
                                <span style={{ color: T.textSecondary }}>
                                  {ref.title} {ref.authors ? `— ${ref.authors}` : ""}
                                </span>
                                {ref.url && (
                                  <a
                                    href={ref.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 shrink-0 font-medium hover:underline"
                                    style={{ color: T.textAccent }}
                                  >
                                    Link <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </>
                  );
                })()
              )}
            </div>
          </div>
        </div>,
          document.body
        )}
    </div>
  );
}
