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
  FolderOpen,
  Info,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Users,
  X,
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
const AUTO_MODULE_VALUE = "Let CourseCraft choose";

const SIMPLE_PROGRESS_STEPS: Array<{ key: string; label: string }> = [
  { key: "designing", label: "Planning the assignment" },
  { key: "allocating", label: "Giving each student a different version" },
  { key: "writing_assignments", label: "Writing the assignments" },
  { key: "checking_quality", label: "Checking quality" },
  { key: "preparing_downloads", label: "Preparing downloads" },
];

interface DivisionDraftRow {
  key: string;
  division_name: string;
  student_count: string;
}

function formatBytesLabel(bytes?: number | null): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes) || bytes <= 0) return "Ready on demand";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatShortDate(iso?: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}

function mapJobStepToIndex(step?: string | null): number {
  switch (step) {
    case "queued":
    case "analysing_syllabus":
    case "designing":
      return 0;
    case "allocating":
    case "validating":
      return 1;
    case "writing_assignments":
      return 2;
    case "checking_quality":
      return 3;
    case "exporting":
    case "preparing_downloads":
    case "complete":
      return 4;
    default:
      return 0;
  }
}

function getFriendlyStatusLabel(
  status: string,
  contentProgress?: Record<string, unknown> | null,
  totalStudents?: number | null
): string {
  const ready = Number(contentProgress?.ready ?? 0);
  const att = Number(contentProgress?.needs_attention ?? 0);
  const failed = Number(contentProgress?.failed ?? 0);
  const total = Number(contentProgress?.total ?? totalStudents ?? 0);
  const needFix = att + failed;

  switch (status) {
    case "assignments_ready":
      return `${total || ready} assignments ready`;
    case "assignments_partial":
      return total > 0
        ? `${ready} ready, ${needFix} need${needFix === 1 ? "s" : ""} a quick fix`
        : "Some assignments need a quick fix";
    case "content_failed":
    case "allocation_failed":
    case "design_failed":
      return "Needs attention";
    case "designing":
    case "allocating":
    case "writing_assignments":
      return "In progress…";
    default:
      return "Draft saved";
  }
}

function friendlyCheckName(rawName: string): { title: string; summaryPrefix?: string } {
  switch (rawName) {
    case "completeness_and_mapping":
      return { title: "Every student covered" };
    case "uniqueness":
      return { title: "Distinct student combinations" };
    case "dimension_balance":
      return { title: "Balanced topics & choices" };
    case "tier_fairness":
      return { title: "Even difficulty across classes" };
    case "marks_and_rubric":
      return { title: "Marks & grading table" };
    case "co_and_syllabus_coverage":
      return { title: "Course outcomes & module topics" };
    case "neighbor_diversity":
      return { title: "Nearby students get different tasks" };
    case "schema_and_design_parity":
      return { title: "Complete structure & marks" };
    case "tuple_fidelity":
      return { title: "Every assigned detail included" };
    case "coherence":
      return { title: "Sensible combination pairings" };
    case "coherence_of_use":
      return { title: "Natural, consistent wording" };
    case "content_uniqueness":
      return { title: "Distinct wording across students" };
    case "workload_equivalence":
      return { title: "Even student workload" };
    case "duration_feasibility":
      return { title: "Fits deadline budget" };
    case "grounding_and_no_fabrication":
      return { title: "Grounded in course syllabus only" };
    default:
      return { title: "Quality check" };
  }
}

function sanitizeFriendlyMessage(msg: string): string {
  return String(msg || "")
    .replace(/tuple/gi, "version")
    .replace(/Jaccard/gi, "overlap")
    .replace(/allocation/gi, "distribution")
    .replace(/allocator/gi, "planner")
    .replace(/Phase\s*\d+[a-z]?/gi, "");
}

export function AssignmentGeneratorScreen() {
  const T = useTheme();
  const scrollRootRef = useRef<HTMLDivElement | null>(null);

  // Step 1-3 Form State
  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>("");
  const [courseInfo, setCourseInfo] = useState<CourseAssignmentSummary | null>(null);
  const [loadingCourses, setLoadingCourses] = useState(true);
  const [loadingCourseInfo, setLoadingCourseInfo] = useState(false);

  const [selectedModule, setSelectedModule] = useState<string>(AUTO_MODULE_VALUE);
  const [divisions, setDivisions] = useState<DivisionDraftRow[]>([
    { key: "div-1", division_name: "Div 1", student_count: "60" },
  ]);

  // Collapsed optional Assignment Details
  const [detailsFormOpen, setDetailsFormOpen] = useState(false);
  const [titleOverride, setTitleOverride] = useState("");
  const [titleEditedManually, setTitleEditedManually] = useState(false);
  const [totalMarks, setTotalMarks] = useState("");
  const [duration, setDuration] = useState("1 week from date of issue");

  // Batches & Current Active Result State (NEVER auto-opened on mount)
  const [batches, setBatches] = useState<AssignmentBatchListItem[]>([]);
  const [activeBatch, setActiveBatch] = useState<AssignmentBatchDetail | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [loadingBatchDetail, setLoadingBatchDetail] = useState(false);

  // Unified Job Progress State
  const [jobStatus, setJobStatus] = useState<AssignmentJobStatus | null>(null);
  const pollTimerRef = useRef<number | null>(null);

  // Collapsed Results Details & Checks Section
  const [checksOpen, setChecksOpen] = useState(false);

  // Paginated Student Table inside "Details and checks"
  const [bankData, setBankData] = useState<PersonalisationBankResponse | null>(null);
  const [bankLoading, setBankLoading] = useState(false);
  const [bankPage, setBankPage] = useState(1);
  const [bankDivision, setBankDivision] = useState("");
  const [bankSearchInput, setBankSearchInput] = useState("");
  const [bankSearch, setBankSearch] = useState("");
  const [regeneratingItemId, setRegeneratingItemId] = useState<string | null>(null);

  // Per-student Preview Drawer (via Portal)
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<AssignmentItemPreview | null>(null);

  // Download spinners
  const [downloadingSheet, setDownloadingSheet] = useState(false);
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

  useEffect(() => () => stopPolling(), []);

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
    div = bankDivision,
    srch = bankSearch
  ) => {
    setBankLoading(true);
    try {
      const res = await assignmentsApi.getBank(batchId, {
        page,
        page_size: 25,
        division: div || undefined,
        search: srch || undefined,
      });
      setBankData(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load the student table.");
    } finally {
      setBankLoading(false);
    }
  };

  useEffect(() => {
    if (!activeBatch?.id) {
      setBankData(null);
      return;
    }
    if (
      activeBatch.status === "allocation_ready" ||
      activeBatch.status === "writing_assignments" ||
      activeBatch.status === "assignments_ready" ||
      activeBatch.status === "assignments_partial" ||
      activeBatch.status === "content_failed"
    ) {
      void fetchBank(activeBatch.id, bankPage, bankDivision, bankSearch);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeBatch?.id, activeBatch?.status, activeBatch?.design_version, bankPage, bankDivision, bankSearch]);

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
      // Deliberately do NOT auto-open batchList[0] so a fresh visit never shows a stale/wrong batch!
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
        setSelectedModule(AUTO_MODULE_VALUE);
        setTitleEditedManually(false);
        setTitleOverride(info.course_name ? `Assignment on ${info.course_name}` : "");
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

  const handleModuleChange = (val: string) => {
    setSelectedModule(val);
    if (!titleEditedManually && courseInfo) {
      if (val === AUTO_MODULE_VALUE) {
        setTitleOverride(courseInfo.course_name ? `Assignment on ${courseInfo.course_name}` : "");
      } else {
        const cleanMod = val.replace(/^Module\s*\d+\s*:\s*/i, "").trim();
        setTitleOverride(cleanMod ? `Assignment on ${cleanMod}` : `Assignment on ${courseInfo.course_name}`);
      }
    }
  };

  const divisionValidation = useMemo(() => {
    const errors: string[] = [];
    const seen = new Set<string>();
    let total = 0;

    if (divisions.length === 0) {
      errors.push("Add at least one class.");
    }
    divisions.forEach((row, idx) => {
      const cleanName = row.division_name.trim().replace(/\s+/g, " ");
      if (!cleanName) {
        errors.push(`Class ${idx + 1}: enter a class name.`);
      } else if (seen.has(cleanName.toLowerCase())) {
        errors.push(`Duplicate class name "${cleanName}".`);
      } else {
        seen.add(cleanName.toLowerCase());
      }
      const parsed = Number(row.student_count);
      if (!Number.isInteger(parsed) || parsed < 1) {
        errors.push(`${cleanName || `Class ${idx + 1}`}: enter at least 1 student.`);
      } else {
        total += parsed;
      }
    });
    if (total > MAX_BATCH_STUDENTS) {
      errors.push(`Total students (${total}) exceeds the ${MAX_BATCH_STUDENTS}-student batch limit.`);
    }
    return {
      isValid: errors.length === 0 && total >= 1 && total <= MAX_BATCH_STUDENTS,
      totalStudents: total,
      errors,
    };
  }, [divisions]);

  const largeClassWarning = divisionValidation.totalStudents >= 300;

  const startJobPolling = (batchId: string) => {
    stopPolling();
    const tick = async () => {
      try {
        const st = await assignmentsApi.getJobStatus(batchId);
        setJobStatus(st);
        if (st.status === "complete" || st.status === "failed") {
          stopPolling();
          const [detail, batchList] = await Promise.all([
            assignmentsApi.getBatch(batchId, false),
            assignmentsApi.listBatches().catch(() => batches),
          ]);
          setActiveBatch((prev) => (prev && prev.id !== batchId ? prev : detail));
          setBatches(batchList);
          setBankPage(1);
          void fetchBank(batchId, 1, bankDivision, bankSearch);
          if (st.status === "complete") {
            if (detail.status === "assignments_ready") {
              toast.success(`${detail.total_students} assignments ready for download.`);
            } else if (detail.status === "assignments_partial") {
              toast.warning(getFriendlyStatusLabel(detail.status, detail.content_progress, detail.total_students));
            }
          } else {
            toast.error(st.error || "Could not finish creating assignments.");
          }
        }
      } catch {
        // Keep polling across temporary hiccups
      }
    };
    void tick();
    pollTimerRef.current = window.setInterval(() => {
      void tick();
    }, 1500);
  };

  const handleAddDivision = () => {
    const nextNum = divisions.length + 1;
    setDivisions((prev) => [
      ...prev,
      { key: `div-${Date.now()}-${nextNum}`, division_name: `Div ${nextNum}`, student_count: "50" },
    ]);
  };

  const handleRemoveDivision = (key: string) => {
    if (divisions.length <= 1) return;
    setDivisions((prev) => prev.filter((r) => r.key !== key));
  };

  const handleDivisionChange = (key: string, field: "division_name" | "student_count", value: string) => {
    setDivisions((prev) => prev.map((r) => (r.key === key ? { ...r, [field]: value } : r)));
  };

  const handleCreateAssignments = async () => {
    if (!selectedCourseId || !divisionValidation.isValid) return;
    stopPolling();
    // Immediately clear any previously viewed batch so stale data can NEVER appear
    setActiveBatch(null);
    setBankData(null);
    setChecksOpen(false);
    setPreviewOpen(false);
    setPreviewData(null);
    setJobStatus(null);
    setSubmitting(true);

    try {
      const parsedMarks = totalMarks.trim() ? Number(totalMarks) : undefined;
      const created = await assignmentsApi.createBatch({
        course_id: selectedCourseId,
        divisions: divisions.map((d) => ({
          division_name: d.division_name.trim().replace(/\s+/g, " "),
          student_count: Number(d.student_count),
        })),
        title: titleOverride.trim() || undefined,
        module_scope: selectedModule,
        mode: "Individual",
        total_marks: parsedMarks && Number.isFinite(parsedMarks) ? parsedMarks : undefined,
        duration: duration.trim() || undefined,
      });

      const updatedList = await assignmentsApi.listBatches();
      setBatches(updatedList);
      setActiveBatch(created);
      setBankPage(1);
      setBankDivision("");
      setBankSearchInput("");
      setBankSearch("");

      const started = await assignmentsApi.runAll(created.id, { confirm_invalidate: false });
      setJobStatus(started);
      startJobPolling(created.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not start assignment creation.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleFixNow = async () => {
    if (!activeBatch) return;
    try {
      const st = await assignmentsApi.regenerateFailed(activeBatch.id);
      setJobStatus(st);
      startJobPolling(activeBatch.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not run quick fix.");
    }
  };

  const handleOpenBatch = async (batchId: string) => {
    stopPolling();
    setLoadingBatchDetail(true);
    setChecksOpen(false);
    setPreviewOpen(false);
    setPreviewData(null);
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
      toast.error(err instanceof Error ? err.message : "Could not open assignment.");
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
      }
      toast.success("Assignment deleted.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete assignment.");
    }
  };

  const openStudentPreview = async (itemId: string, version?: number) => {
    if (!activeBatch) return;
    setPreviewOpen(true);
    setPreviewLoading(true);
    try {
      const data = await assignmentsApi.getItemPreview(activeBatch.id, itemId, version);
      setPreviewData(data);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load student preview.");
      setPreviewOpen(false);
    } finally {
      setPreviewLoading(false);
    }
  };

  const closeStudentPreview = () => {
    setPreviewOpen(false);
    window.requestAnimationFrame(() => {
      scrollRootRef.current?.focus({ preventScroll: true });
    });
  };

  const handleRegenerateSingleStudent = async (itemId: string) => {
    if (!activeBatch) return;
    setRegeneratingItemId(itemId);
    try {
      await assignmentsApi.regenerateStudent(activeBatch.id, itemId, "content_only");
      toast.success("Rewrote assignment for this student.");
      await Promise.all([
        fetchBank(activeBatch.id, bankPage, bankDivision, bankSearch),
        assignmentsApi.getBatch(activeBatch.id, false).then(setActiveBatch),
      ]);
      if (previewOpen && previewData?.item_id === itemId) {
        const refreshed = await assignmentsApi.getItemPreview(activeBatch.id, itemId);
        setPreviewData(refreshed);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not rewrite this student's assignment.");
    } finally {
      setRegeneratingItemId(null);
    }
  };

  const handleDownloadSheet = async () => {
    if (!activeBatch) return;
    setDownloadingSheet(true);
    try {
      await assignmentsApi.downloadSheet(activeBatch.id, {
        fallbackName:
          activeBatch.export_metadata?.sheet_download_name ||
          `${activeBatch.course_code || "Course"}_Assignment_Sheet.docx`,
      });
      toast.success("Downloaded Assignment Sheet (Word).");
      const refreshed = await assignmentsApi.getBatch(activeBatch.id, false).catch(() => null);
      if (refreshed) setActiveBatch(refreshed);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download Assignment Sheet.");
    } finally {
      setDownloadingSheet(false);
    }
  };

  const handleDownloadZip = async (divisionIndex?: number) => {
    if (!activeBatch) return;
    const isPartial = activeBatch.status === "assignments_partial";
    if (divisionIndex) setDownloadingDivIdx(divisionIndex);
    else setDownloadingZip(true);
    try {
      const divName = divisionIndex
        ? `${activeBatch.course_code || "Course"}_Division_${divisionIndex}_Assignments${isPartial ? "_Partial" : ""}.zip`
        : activeBatch.export_metadata?.zip_filename ||
          `${activeBatch.course_code || "Course"}_Assignment_Batch${isPartial ? "_Partial" : ""}.zip`;
      await assignmentsApi.downloadZip(activeBatch.id, {
        partial: isPartial,
        divisionIndex,
        fallbackName: divName,
      });
      toast.success(divisionIndex ? `Downloaded Class ${divisionIndex} ZIP.` : "Downloaded student sheets (ZIP).");
      const refreshed = await assignmentsApi.getBatch(activeBatch.id, false).catch(() => null);
      if (refreshed) setActiveBatch(refreshed);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student ZIP.");
    } finally {
      if (divisionIndex) setDownloadingDivIdx(null);
      else setDownloadingZip(false);
    }
  };

  const handleDownloadExcel = async () => {
    if (!activeBatch) return;
    const isPartial = activeBatch.status === "assignments_partial";
    setDownloadingExcel(true);
    try {
      await assignmentsApi.downloadExcel(activeBatch.id, {
        partial: isPartial,
        fallbackName:
          activeBatch.export_metadata?.excel_filename ||
          `${activeBatch.course_code || "Course"}_Personalisation_Bank.xlsx`,
      });
      toast.success("Downloaded student table (Excel).");
      const refreshed = await assignmentsApi.getBatch(activeBatch.id, false).catch(() => null);
      if (refreshed) setActiveBatch(refreshed);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student Excel.");
    } finally {
      setDownloadingExcel(false);
    }
  };

  const handleDownloadStudentDocx = async (itemId: string, sid: string, version?: number) => {
    if (!activeBatch) return;
    setDownloadingItemDocxId(itemId);
    try {
      const safeSid = sid.replace(/[^A-Za-z0-9]+/g, "_");
      await assignmentsApi.downloadItemDocx(activeBatch.id, itemId, {
        version,
        fallbackName: `${safeSid}_Assignment.docx`,
      });
      toast.success(`Downloaded Word sheet for ${sid}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student Word file.");
    } finally {
      setDownloadingItemDocxId(null);
    }
  };

  const handleDownloadStudentPdf = async (itemId: string, sid: string, version?: number) => {
    if (!activeBatch) return;
    setDownloadingItemPdfId(itemId);
    try {
      const safeSid = sid.replace(/[^A-Za-z0-9]+/g, "_");
      await assignmentsApi.downloadItemPdf(activeBatch.id, itemId, {
        version,
        fallbackName: `${safeSid}_Assignment.pdf`,
      });
      toast.success(`Downloaded PDF for ${sid}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not convert this file to PDF.");
    } finally {
      setDownloadingItemPdfId(null);
    }
  };

  const isRunningJob = Boolean(
    activeBatch &&
      (jobStatus?.status === "queued" ||
        jobStatus?.status === "running" ||
        activeBatch.status === "designing" ||
        activeBatch.status === "allocating" ||
        activeBatch.status === "writing_assignments")
  );

  const isFinished = Boolean(
    activeBatch &&
      (activeBatch.status === "assignments_ready" || activeBatch.status === "assignments_partial")
  );
  const isPartialBatch = activeBatch?.status === "assignments_partial";
  const isFailedBatch = Boolean(
    activeBatch &&
      (activeBatch.status === "design_failed" ||
        activeBatch.status === "allocation_failed" ||
        activeBatch.status === "content_failed")
  );

  const designJson = activeBatch?.design_json ?? null;
  const contentValidation = activeBatch?.content_validation_report ?? null;
  const designValidation = activeBatch?.validation_report ?? null;
  const exportValidation = activeBatch?.export_validation_report ?? null;
  const exportMeta = activeBatch?.export_metadata ?? null;

  const readyCount = Number((activeBatch?.content_progress as Record<string, unknown> | null)?.ready ?? activeBatch?.total_students ?? 0);
  const totalCount = Number((activeBatch?.content_progress as Record<string, unknown> | null)?.total ?? activeBatch?.total_students ?? 0);
  const needFixCount = Math.max(0, totalCount - readyCount);

  const currentStepIdx = jobStatus ? mapJobStepToIndex(jobStatus.step) : 0;

  return (
    <div
      ref={scrollRootRef}
      tabIndex={-1}
      data-testid="assignments-scroll-root"
      className="h-full overflow-y-auto p-4 sm:p-6 lg:p-8 outline-none"
    >
      <div className="mx-auto max-w-7xl space-y-6 pb-16">
        <Toaster position="top-right" richColors />

        {/* Clean Faculty Page Header */}
        <div
          className="rounded-2xl border p-6"
          style={{
            background: T.cardBg,
            borderColor: T.cardBorder,
            boxShadow: T.cardShadow,
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-3">
                <div
                  className="flex h-10 w-10 items-center justify-center rounded-xl"
                  style={{ background: T.status.info.bg, color: T.textAccent }}
                >
                  <FileSpreadsheet className="h-5 w-5" />
                </div>
                <div>
                  <h1 className="text-xl font-semibold tracking-tight" style={{ color: T.text }}>
                    Assignments
                  </h1>
                  <p className="text-sm" style={{ color: T.textSecondary }}>
                    Create one focused class assignment where every student receives their own unique version, plus ready-to-share Word and Excel files.
                  </p>
                </div>
              </div>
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
              <span>Student names &amp; Roll Nos stay blank until you fill them in</span>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Left Column: 3-Step Creation Flow + Previous Assignments */}
          <div className="space-y-6 lg:col-span-5">
            <div
              className="rounded-2xl border p-5 space-y-5"
              style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
            >
              {/* Step 1: Course */}
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor="assignment-course-select" className="text-sm font-semibold flex items-center gap-2" style={{ color: T.text }}>
                    <BookOpen className="h-4 w-4" style={{ color: T.textAccent }} />
                    1. Course
                  </Label>
                  {loadingCourseInfo && (
                    <span className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textMuted }}>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Loading syllabus…
                    </span>
                  )}
                </div>

                {loadingCourses ? (
                  <div className="flex items-center gap-2 py-2 text-sm" style={{ color: T.textMuted }}>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Loading your courses…
                  </div>
                ) : courses.length === 0 ? (
                  <div
                    className="rounded-xl border p-3 text-sm"
                    style={{
                      background: T.status.warning.bg,
                      color: T.status.warning.text,
                      borderColor: T.status.warning.border,
                    }}
                  >
                    Create a course first from <strong>New Course</strong> or <strong>Detailed Syllabus</strong>.
                  </div>
                ) : (
                  <select
                    id="assignment-course-select"
                    value={selectedCourseId}
                    onChange={(e) => setSelectedCourseId(e.target.value)}
                    disabled={submitting || isRunningJob}
                    className="w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition-colors"
                    style={{
                      background: T.inputBg,
                      borderColor: T.inputBorder,
                      color: T.text,
                    }}
                  >
                    {courses.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.course_code} — {c.course_name} (Sem {c.semester})
                      </option>
                    ))}
                  </select>
                )}

                {courseInfo && courseInfo.modules_count === 0 && (
                  <div
                    className="rounded-xl border p-3 text-xs flex items-start gap-2"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <Info className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>Add modules in Detailed Syllabus first so assignments stay grounded in your syllabus.</span>
                  </div>
                )}
              </div>

              {/* Step 2: Module for this assignment */}
              <div className="space-y-2 border-t pt-4" style={{ borderColor: T.border }}>
                <Label htmlFor="assignment-module-select" className="text-sm font-semibold block" style={{ color: T.text }}>
                  2. Module for this assignment
                </Label>
                <select
                  id="assignment-module-select"
                  data-testid="assignment-module-select"
                  value={selectedModule}
                  onChange={(e) => handleModuleChange(e.target.value)}
                  disabled={!courseInfo || courseInfo.modules_count === 0 || submitting || isRunningJob}
                  className="w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition-colors"
                  style={{
                    background: T.inputBg,
                    borderColor: T.inputBorder,
                    color: T.text,
                  }}
                >
                  <option value={AUTO_MODULE_VALUE}>Let CourseCraft choose (recommended)</option>
                  {(courseInfo?.modules ?? []).map((m, idx) => {
                    const label = m.module_number
                      ? `Module ${m.module_number}: ${m.title}`
                      : m.title || `Module ${idx + 1}`;
                    return (
                      <option key={`${label}-${idx}`} value={label}>
                        {label}
                      </option>
                    );
                  })}
                </select>
                <p className="text-xs" style={{ color: T.textMuted }}>
                  Each assignment focuses on one module so the workload stays realistic.
                </p>
              </div>

              {/* Step 3: Classes & Student Counts */}
              <div className="space-y-3 border-t pt-4" style={{ borderColor: T.border }}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold flex items-center gap-2" style={{ color: T.text }}>
                    <Users className="h-4 w-4" style={{ color: T.textAccent }} />
                    3. Classes
                  </span>
                  <span
                    className="rounded-full border px-2.5 py-0.5 text-xs font-medium"
                    style={{
                      background: divisionValidation.isValid ? T.status.info.bg : T.status.danger.bg,
                      color: divisionValidation.isValid ? T.status.info.text : T.status.danger.text,
                      borderColor: divisionValidation.isValid ? T.status.info.border : T.status.danger.border,
                    }}
                  >
                    Total: {divisionValidation.totalStudents} students
                  </span>
                </div>

                <div className="space-y-2">
                  {divisions.map((row, idx) => (
                    <div key={row.key} className="grid grid-cols-12 items-center gap-2">
                      <div className="col-span-6">
                        <Input
                          id={`div-name-${idx}`}
                          aria-label={`Class ${idx + 1} name`}
                          value={row.division_name}
                          disabled={submitting || isRunningJob}
                          onChange={(e) => handleDivisionChange(row.key, "division_name", e.target.value)}
                          placeholder="Div 1"
                        />
                      </div>
                      <div className="col-span-4">
                        <Input
                          id={`div-count-${idx}`}
                          aria-label={`Class ${idx + 1} students`}
                          type="number"
                          min={1}
                          max={MAX_BATCH_STUDENTS}
                          value={row.student_count}
                          disabled={submitting || isRunningJob}
                          onChange={(e) => handleDivisionChange(row.key, "student_count", e.target.value)}
                          placeholder="60"
                        />
                      </div>
                      <div className="col-span-2 flex justify-end">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          disabled={divisions.length <= 1 || submitting || isRunningJob}
                          onClick={() => handleRemoveDivision(row.key)}
                          title="Remove class"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={submitting || isRunningJob}
                  onClick={handleAddDivision}
                  className="w-full"
                >
                  <Plus className="h-4 w-4 mr-1.5" />
                  Add class
                </Button>

                {!divisionValidation.isValid && (
                  <div
                    className="rounded-xl border p-2.5 text-xs space-y-0.5"
                    style={{
                      background: T.status.danger.bg,
                      borderColor: T.status.danger.border,
                      color: T.status.danger.text,
                    }}
                  >
                    {divisionValidation.errors.map((e, i) => (
                      <div key={i}>{e}</div>
                    ))}
                  </div>
                )}

                {largeClassWarning && divisionValidation.isValid && (
                  <div
                    data-testid="preflight-quota-warning"
                    className="rounded-xl border p-3 text-xs flex items-start gap-2"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <Clock className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>
                      Large group ({divisionValidation.totalStudents} students): writing will run steadily in the background so you can keep working while it finishes.
                    </span>
                  </div>
                )}
              </div>

              {/* Collapsed Assignment Details */}
              <div className="border-t pt-3" style={{ borderColor: T.border }}>
                <button
                  type="button"
                  data-testid="assignment-details-toggle"
                  onClick={() => setDetailsFormOpen((v) => !v)}
                  className="flex w-full items-center justify-between text-xs font-medium py-1"
                  style={{ color: T.textSecondary }}
                >
                  <span>Assignment details (optional)</span>
                  {detailsFormOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                </button>

                {detailsFormOpen && (
                  <div className="mt-3 space-y-3">
                    <div className="space-y-1">
                      <Label htmlFor="assignment-title-input" className="text-xs" style={{ color: T.textSecondary }}>
                        Title
                      </Label>
                      <Input
                        id="assignment-title-input"
                        value={titleOverride}
                        onChange={(e) => {
                          setTitleEditedManually(true);
                          setTitleOverride(e.target.value);
                        }}
                        placeholder="Assignment on <chosen module>"
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <Label htmlFor="assignment-marks-input" className="text-xs" style={{ color: T.textSecondary }}>
                          Total Marks
                        </Label>
                        <Input
                          id="assignment-marks-input"
                          type="number"
                          min={1}
                          max={200}
                          value={totalMarks}
                          onChange={(e) => setTotalMarks(e.target.value)}
                          placeholder="15"
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="assignment-duration-input" className="text-xs" style={{ color: T.textSecondary }}>
                          Duration
                        </Label>
                        <Input
                          id="assignment-duration-input"
                          value={duration}
                          onChange={(e) => setDuration(e.target.value)}
                          placeholder="1 week from date of issue"
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Single Primary Action */}
              <Button
                type="button"
                data-testid="create-assignments-btn"
                disabled={
                  submitting ||
                  isRunningJob ||
                  !selectedCourseId ||
                  !divisionValidation.isValid ||
                  (courseInfo?.modules_count ?? 0) === 0
                }
                onClick={() => void handleCreateAssignments()}
                className="w-full h-11 text-sm font-semibold"
                style={{
                  background: T.accent,
                  color: T.textOnAccent,
                }}
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                    Starting…
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4 mr-2" />
                    Create assignments
                  </>
                )}
              </Button>
            </div>

            {/* Previous Assignments List */}
            <div
              data-testid="previous-assignments-list"
              className="rounded-2xl border p-5 space-y-3"
              style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                  Previous assignments
                </h2>
                <span className="text-xs" style={{ color: T.textMuted }}>
                  {batches.length} saved
                </span>
              </div>

              {batches.length === 0 ? (
                <p className="text-xs py-2" style={{ color: T.textMuted }}>
                  No saved assignments yet. Create one using the form above.
                </p>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                  {batches.map((b, idx) => {
                    const isActive = activeBatch?.id === b.id;
                    const friendlySt = getFriendlyStatusLabel(b.status, undefined, b.total_students);
                    const isReadyRow = b.status === "assignments_ready";
                    const isPartRow = b.status === "assignments_partial";
                    return (
                      <div
                        key={b.id}
                        data-testid={`previous-batch-${idx}`}
                        className="rounded-xl border p-3 flex items-center justify-between gap-3 transition-colors"
                        style={{
                          background: isActive ? T.status.info.bg : T.inputBg,
                          borderColor: isActive ? T.status.info.border : T.border,
                        }}
                      >
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                            {b.title}
                          </div>
                          <div className="text-[11px] flex flex-wrap items-center gap-x-2 gap-y-0.5" style={{ color: T.textMuted }}>
                            <span>{b.course_code || b.course_name}</span>
                            <span>•</span>
                            <span>{b.total_students} students</span>
                            {b.created_at && (
                              <>
                                <span>•</span>
                                <span>{formatShortDate(b.created_at)}</span>
                              </>
                            )}
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          <span
                            className="rounded-full px-2 py-0.5 text-[10px] font-medium border"
                            style={{
                              background: isReadyRow
                                ? T.status.success.bg
                                : isPartRow
                                ? T.status.warning.bg
                                : T.surfaceSunken,
                              color: isReadyRow
                                ? T.status.success.text
                                : isPartRow
                                ? T.status.warning.text
                                : T.textSecondary,
                              borderColor: isReadyRow
                                ? T.status.success.border
                                : isPartRow
                                ? T.status.warning.border
                                : T.border,
                            }}
                          >
                            {isReadyRow ? "Ready" : isPartRow ? "Needs fix" : friendlySt}
                          </span>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            data-testid={`open-batch-${idx}`}
                            onClick={() => void handleOpenBatch(b.id)}
                          >
                            <FolderOpen className="h-3.5 w-3.5 mr-1" />
                            Open
                          </Button>
                          <Button
                            type="button"
                            size="icon"
                            variant="ghost"
                            data-testid={`delete-batch-${idx}`}
                            onClick={() => void handleDeleteBatch(b.id)}
                            title="Delete assignment"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Right Column: Progress Card OR Active Result Panel */}
          <div className="space-y-6 lg:col-span-7">
            {loadingBatchDetail && (
              <div
                className="rounded-2xl border p-8 flex items-center justify-center gap-3 text-sm"
                style={{ background: T.cardBg, borderColor: T.cardBorder, color: T.textSecondary }}
              >
                <Loader2 className="h-5 w-5 animate-spin" style={{ color: T.textAccent }} />
                Opening assignment…
              </div>
            )}

            {!activeBatch && !loadingBatchDetail && (
              <div
                data-testid="empty-result-panel"
                className="rounded-2xl border p-10 text-center space-y-3"
                style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
              >
                <div
                  className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl"
                  style={{ background: T.status.info.bg, color: T.textAccent }}
                >
                  <FileText className="h-6 w-6" />
                </div>
                <h2 className="text-base font-semibold" style={{ color: T.text }}>
                  Ready when you are
                </h2>
                <p className="text-sm max-w-md mx-auto" style={{ color: T.textSecondary }}>
                  Choose your course and classes on the left, then click <strong>Create assignments</strong> — or open one of your previous assignments.
                </p>
              </div>
            )}

            {/* Single Unified Progress Card */}
            {activeBatch && isRunningJob && (
              <div
                data-testid="generation-progress-card"
                className="rounded-2xl border p-6 space-y-5"
                style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
              >
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold" style={{ color: T.text }}>
                      {activeBatch.title}
                    </h2>
                    <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                      {sanitizeFriendlyMessage(jobStatus?.current_message || "Preparing assignments…")}
                    </p>
                  </div>
                  <span
                    className="rounded-full px-3 py-1 text-xs font-semibold border"
                    style={{
                      background: T.status.info.bg,
                      color: T.status.info.text,
                      borderColor: T.status.info.border,
                    }}
                  >
                    {Math.max(5, Math.min(100, Number(jobStatus?.progress ?? 10)))}%
                  </span>
                </div>

                {/* Progress Bar */}
                <div className="h-2.5 w-full rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                  <div
                    className="h-full rounded-full transition-all duration-300"
                    style={{
                      width: `${Math.max(5, Math.min(100, Number(jobStatus?.progress ?? 10)))}%`,
                      background: T.accent,
                    }}
                  />
                </div>

                {/* 5 Plain Steps */}
                <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
                  {SIMPLE_PROGRESS_STEPS.map((st, idx) => {
                    const isDone = idx < currentStepIdx;
                    const isCur = idx === currentStepIdx;
                    return (
                      <div
                        key={st.key}
                        className="rounded-xl border p-2.5 text-xs flex items-center gap-2"
                        style={{
                          background: isDone
                            ? T.status.success.bg
                            : isCur
                            ? T.status.info.bg
                            : T.surfaceSunken,
                          borderColor: isDone
                            ? T.status.success.border
                            : isCur
                            ? T.status.info.border
                            : T.border,
                          color: isDone
                            ? T.status.success.text
                            : isCur
                            ? T.status.info.text
                            : T.textMuted,
                        }}
                      >
                        {isDone ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                        ) : isCur ? (
                          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
                        ) : (
                          <Clock className="h-3.5 w-3.5 shrink-0" />
                        )}
                        <span className="font-medium leading-tight">{st.label}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Failure Notice */}
            {activeBatch && isFailedBatch && !isRunningJob && (
              <div
                className="rounded-2xl border p-5 space-y-3"
                style={{
                  background: T.status.danger.bg,
                  borderColor: T.status.danger.border,
                  color: T.status.danger.text,
                }}
              >
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="h-5 w-5 shrink-0 mt-0.5" />
                  <div className="space-y-1">
                    <h3 className="text-sm font-semibold">We hit a problem creating this assignment</h3>
                    <p className="text-xs">{sanitizeFriendlyMessage(activeBatch.error || "Please try again.")}</p>
                  </div>
                </div>
              </div>
            )}

            {/* Clean Result Panel: Status + Chosen Module Reason + 3 Download Cards + Collapsed Details */}
            {activeBatch && !isRunningJob && !loadingBatchDetail && (isFinished || designJson) && (
              <div data-testid="assignment-result-panel" className="space-y-5">
                {/* Status Banner & Chosen Module */}
                <div
                  className="rounded-2xl border p-5 space-y-3"
                  style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <h2 className="text-base font-semibold" style={{ color: T.text }}>
                        {activeBatch.title}
                      </h2>
                      <p className="text-xs" style={{ color: T.textMuted }}>
                        {activeBatch.course_code} — {activeBatch.course_name} • {activeBatch.total_marks} marks • {activeBatch.duration}
                      </p>
                    </div>

                    {isFinished && (
                      <div className="flex items-center gap-2">
                        <div
                          data-testid="result-status-pill"
                          className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold"
                          style={{
                            background: isPartialBatch ? T.status.warning.bg : T.status.success.bg,
                            color: isPartialBatch ? T.status.warning.text : T.status.success.text,
                            borderColor: isPartialBatch ? T.status.warning.border : T.status.success.border,
                          }}
                        >
                          {isPartialBatch ? (
                            <AlertTriangle className="h-3.5 w-3.5" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          <span>{getFriendlyStatusLabel(activeBatch.status, activeBatch.content_progress, activeBatch.total_students)}</span>
                        </div>

                        {isPartialBatch && (
                          <Button
                            type="button"
                            size="sm"
                            data-testid="fix-now-btn"
                            onClick={() => void handleFixNow()}
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
                            Fix now ({needFixCount})
                          </Button>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Chosen Module & Reason */}
                  {(designJson?.scope?.module_scope || designJson?.scope?.module_choice_reason) && (
                    <div
                      data-testid="chosen-module-banner"
                      className="rounded-xl border p-3 text-xs space-y-0.5"
                      style={{
                        background: T.status.info.bg,
                        borderColor: T.status.info.border,
                        color: T.status.info.text,
                      }}
                    >
                      <div className="font-semibold">
                        Focused topic: {designJson.scope?.module_scope || activeBatch.module_scope}
                        {designJson.scope?.cos_covered?.length
                          ? ` (${designJson.scope.cos_covered.join(", ")})`
                          : ""}
                      </div>
                      {designJson.scope?.module_choice_reason && (
                        <div style={{ color: T.textSecondary }}>{designJson.scope.module_choice_reason}</div>
                      )}
                    </div>
                  )}
                </div>

                {/* THREE BIG DOWNLOAD CARDS */}
                <div data-testid="downloads-card" className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {/* Card 1: DAV-style Class Assignment Sheet (Word) */}
                  <div
                    data-testid="download-sheet-card"
                    className="rounded-2xl border p-5 flex flex-col justify-between gap-4"
                    style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                  >
                    <div className="space-y-2">
                      <div
                        className="flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: T.status.info.bg, color: T.textAccent }}
                      >
                        <FileText className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                          Assignment sheet (Word)
                        </h3>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          The file you share with the class — instructions, marking table, and all {activeBatch.total_students} student rows.
                        </p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="text-[11px]" style={{ color: T.textMuted }}>
                        Size: {formatBytesLabel(exportMeta?.sheet_size_bytes)}
                      </div>
                      <Button
                        type="button"
                        data-testid="download-sheet-btn"
                        disabled={!designJson || downloadingSheet}
                        onClick={() => void handleDownloadSheet()}
                        className="w-full"
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        {downloadingSheet ? (
                          <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                        ) : (
                          <Download className="h-4 w-4 mr-1.5" />
                        )}
                        Download sheet
                      </Button>
                    </div>
                  </div>

                  {/* Card 2: Individual student sheets (ZIP) */}
                  <div
                    data-testid="download-zip-card"
                    className="rounded-2xl border p-5 flex flex-col justify-between gap-4"
                    style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                  >
                    <div className="space-y-2">
                      <div
                        className="flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: T.status.success.bg, color: T.status.success.text }}
                      >
                        <FileArchive className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                          Individual student sheets (ZIP)
                        </h3>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          {isPartialBatch
                            ? `${readyCount} ready student Word sheets + MANIFEST.txt`
                            : `All ${activeBatch.total_students} individual student Word sheets sorted by class.`}
                        </p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="text-[11px]" style={{ color: T.textMuted }}>
                        Size: {formatBytesLabel(exportMeta?.zip_size_bytes)}
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        data-testid="download-zip-btn"
                        disabled={!isFinished || downloadingZip}
                        onClick={() => void handleDownloadZip()}
                        className="w-full"
                      >
                        {downloadingZip ? (
                          <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                        ) : (
                          <Download className="h-4 w-4 mr-1.5" />
                        )}
                        {isPartialBatch ? "Download ready ZIP" : "Download ZIP"}
                      </Button>

                      {activeBatch.divisions.length > 1 && isFinished && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {activeBatch.divisions.map((d) => (
                            <Button
                              key={d.id}
                              type="button"
                              size="sm"
                              variant="ghost"
                              disabled={downloadingDivIdx === d.division_index}
                              onClick={() => void handleDownloadZip(d.division_index)}
                              className="h-6 px-2 text-[11px]"
                            >
                              {downloadingDivIdx === d.division_index ? (
                                <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                              ) : (
                                <Download className="h-3 w-3 mr-1" />
                              )}
                              {d.division_name} ({d.student_count})
                            </Button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Card 3: Student table (Excel) */}
                  <div
                    data-testid="download-excel-card"
                    className="rounded-2xl border p-5 flex flex-col justify-between gap-4"
                    style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                  >
                    <div className="space-y-2">
                      <div
                        className="flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: T.status.warning.bg, color: T.status.warning.text }}
                      >
                        <FileSpreadsheet className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                          Student table (Excel)
                        </h3>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          3-sheet workbook with Roll No and Name columns left blank for your class list.
                        </p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="text-[11px]" style={{ color: T.textMuted }}>
                        Size: {formatBytesLabel(exportMeta?.excel_size_bytes)}
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        data-testid="download-excel-btn"
                        disabled={!isFinished || downloadingExcel}
                        onClick={() => void handleDownloadExcel()}
                        className="w-full"
                      >
                        {downloadingExcel ? (
                          <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                        ) : (
                          <Download className="h-4 w-4 mr-1.5" />
                        )}
                        Download Excel
                      </Button>
                    </div>
                  </div>
                </div>

                {/* COLLAPSED BY DEFAULT: Details and checks (Design overview, quality checks, & per-student table/preview) */}
                <div
                  className="rounded-2xl border overflow-hidden"
                  style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                >
                  <button
                    type="button"
                    data-testid="details-and-checks-toggle"
                    onClick={() => setChecksOpen((v) => !v)}
                    className="flex w-full items-center justify-between px-5 py-4 text-left"
                  >
                    <div>
                      <span className="text-sm font-semibold" style={{ color: T.text }}>
                        Details and checks
                      </span>
                      <span className="block text-xs mt-0.5" style={{ color: T.textMuted }}>
                        Assignment structure, marking criteria, quality checks, and individual student previews
                      </span>
                    </div>
                    {checksOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </button>

                  {checksOpen && (
                    <div
                      data-testid="details-and-checks-body"
                      className="border-t p-5 space-y-6"
                      style={{ borderColor: T.border }}
                    >
                      {/* Assignment Plan Summary */}
                      {designJson && (
                        <div className="space-y-3">
                          <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                            Assignment structure &amp; grading table ({designJson.total_marks} marks)
                          </h3>
                          {designJson.learning_intent && (
                            <p className="text-xs italic" style={{ color: T.textSecondary }}>
                              {designJson.learning_intent}
                            </p>
                          )}
                          <div className="space-y-2">
                            {(designJson.requirements ?? []).map((req, ri) => (
                              <div
                                key={`${req.name}-${ri}`}
                                className="rounded-xl border p-3 text-xs space-y-1"
                                style={{ background: T.inputBg, borderColor: T.border }}
                              >
                                <div className="flex items-center justify-between font-semibold" style={{ color: T.text }}>
                                  <span>
                                    {ri + 1}. {req.name}
                                  </span>
                                  <span>{req.marks} marks</span>
                                </div>
                                <p style={{ color: T.textSecondary }}>{req.description}</p>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Plain Quality & Balance Checks */}
                      {(contentValidation?.checks?.length || designValidation?.checks?.length || exportValidation) && (
                        <div className="space-y-3 border-t pt-5" style={{ borderColor: T.border }}>
                          <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                            Quality &amp; fairness checks
                          </h3>
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            {[
                              ...(designValidation?.checks ?? []),
                              ...(contentValidation?.checks ?? []),
                            ].map((chk, ci) => {
                              const ok = chk.status === "pass";
                              const friendly = friendlyCheckName(chk.name);
                              return (
                                <div
                                  key={`${chk.name}-${ci}`}
                                  className="rounded-xl border p-3 text-xs space-y-0.5"
                                  style={{
                                    background: ok ? T.status.success.bg : T.status.warning.bg,
                                    borderColor: ok ? T.status.success.border : T.status.warning.border,
                                    color: ok ? T.status.success.text : T.status.warning.text,
                                  }}
                                >
                                  <div className="font-semibold flex items-center gap-1.5">
                                    {ok ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
                                    <span>{friendly.title}</span>
                                  </div>
                                  <p className="text-[11px]">{sanitizeFriendlyMessage(chk.message)}</p>
                                </div>
                              );
                            })}
                            {exportValidation && (
                              <div
                                className="rounded-xl border p-3 text-xs space-y-0.5"
                                style={{
                                  background: exportValidation.valid ? T.status.success.bg : T.status.warning.bg,
                                  borderColor: exportValidation.valid ? T.status.success.border : T.status.warning.border,
                                  color: exportValidation.valid ? T.status.success.text : T.status.warning.text,
                                }}
                              >
                                <div className="font-semibold flex items-center gap-1.5">
                                  <CheckCircle2 className="h-3.5 w-3.5" />
                                  <span>Download package verified</span>
                                </div>
                                <p className="text-[11px]">
                                  Checked {exportValidation.checked_docx_count}/{exportValidation.total_cohort_count} Word sheets and Excel rows cleanly.
                                </p>
                              </div>
                            )}
                          </div>
                        </div>
                      )}

                      {/* Student Table (Bank) for Individual Previews & Downloads */}
                      <div className="space-y-3 border-t pt-5" style={{ borderColor: T.border }}>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                            Student sheets ({bankData?.total_students ?? activeBatch.total_students})
                          </h3>
                          <div className="flex flex-wrap items-center gap-2">
                            {activeBatch.divisions.length > 1 && (
                              <select
                                value={bankDivision}
                                onChange={(e) => {
                                  setBankPage(1);
                                  setBankDivision(e.target.value);
                                }}
                                className="rounded-lg border px-2.5 py-1.5 text-xs"
                                style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.text }}
                              >
                                <option value="">All classes</option>
                                {activeBatch.divisions.map((d) => (
                                  <option key={d.id} value={d.division_name}>
                                    {d.division_name}
                                  </option>
                                ))}
                              </select>
                            )}
                            <div className="relative">
                              <Search className="h-3.5 w-3.5 absolute left-2.5 top-2.5" style={{ color: T.textMuted }} />
                              <Input
                                value={bankSearchInput}
                                onChange={(e) => setBankSearchInput(e.target.value)}
                                placeholder="Search student or topic…"
                                className="h-8 pl-8 text-xs w-48"
                              />
                            </div>
                          </div>
                        </div>

                        {bankLoading ? (
                          <div className="flex items-center gap-2 py-6 justify-center text-xs" style={{ color: T.textMuted }}>
                            <Loader2 className="h-4 w-4 animate-spin" />
                            Loading student rows…
                          </div>
                        ) : !bankData || bankData.rows.length === 0 ? (
                          <div className="text-xs py-4 text-center" style={{ color: T.textMuted }}>
                            No matching students found.
                          </div>
                        ) : (
                          <>
                            <div className="overflow-x-auto rounded-xl border" style={{ borderColor: T.border }}>
                              <table className="w-full text-left text-xs border-collapse">
                                <thead>
                                  <tr style={{ background: T.surfaceSunken, color: T.textSecondary }}>
                                    <th className="px-3 py-2 font-semibold">Student</th>
                                    <th className="px-3 py-2 font-semibold">Assigned focus</th>
                                    <th className="px-3 py-2 font-semibold text-right">Actions</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {bankData.rows.map((row, ridx) => {
                                    const dimEntries = Object.entries(row.tuple_values || {});
                                    return (
                                      <tr
                                        key={row.item_id}
                                        className="border-t"
                                        style={{ borderColor: T.border }}
                                      >
                                        <td className="px-3 py-2 font-medium whitespace-nowrap" style={{ color: T.text }}>
                                          <div>{row.student_identifier}</div>
                                          <div className="text-[10px]" style={{ color: T.textMuted }}>
                                            {row.status === "ready" ? `Ready • v${row.current_version}` : "Needs quick fix"}
                                          </div>
                                        </td>
                                        <td className="px-3 py-2" style={{ color: T.textSecondary }}>
                                          <div className="flex flex-wrap gap-1">
                                            {dimEntries.map(([dk, dv]) => (
                                              <span
                                                key={dk}
                                                className="rounded-md border px-1.5 py-0.5 text-[11px]"
                                                style={{ background: T.inputBg, borderColor: T.border }}
                                              >
                                                <strong>{dk}:</strong> {dv}
                                              </span>
                                            ))}
                                          </div>
                                        </td>
                                        <td className="px-3 py-2 text-right whitespace-nowrap">
                                          <div className="inline-flex items-center gap-1">
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="outline"
                                              data-testid={`preview-row-${ridx}`}
                                              disabled={!row.has_content}
                                              onClick={() => void openStudentPreview(row.item_id, row.current_version)}
                                            >
                                              <Eye className="h-3.5 w-3.5 mr-1" />
                                              Preview
                                            </Button>
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="ghost"
                                              disabled={!row.has_content || downloadingItemDocxId === row.item_id}
                                              onClick={() =>
                                                void handleDownloadStudentDocx(
                                                  row.item_id,
                                                  row.student_identifier,
                                                  row.current_version
                                                )
                                              }
                                              title="Download student Word sheet"
                                            >
                                              <Download className="h-3.5 w-3.5" />
                                            </Button>
                                          </div>
                                        </td>
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                            </div>

                            {/* Pagination */}
                            <div className="flex items-center justify-between text-xs pt-1" style={{ color: T.textMuted }}>
                              <span>
                                Page {bankData.page} of {Math.max(1, bankData.total_pages)}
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
                                  onClick={() => setBankPage((p) => p + 1)}
                                >
                                  <ChevronRight className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            </div>
                          </>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Portal Student Preview Drawer (avoids transform-ancestor scroll/fixed traps) */}
      {previewOpen &&
        createPortal(
          <div
            data-testid="student-preview-drawer"
            className="fixed inset-0 z-50 flex justify-end backdrop-blur-xs bg-foreground/25"
            onClick={(e) => {
              if (e.target === e.currentTarget) closeStudentPreview();
            }}
          >
            <div
              className="h-full w-full max-w-2xl overflow-y-auto border-l flex flex-col"
              style={{ background: T.cardBg, borderColor: T.cardBorder, color: T.text }}
            >
              <div
                className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b px-5 py-4"
                style={{ background: T.cardBg, borderColor: T.border }}
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium" style={{ color: T.textAccent }}>
                    {previewData?.division_name} • {previewData?.student_identifier}
                  </div>
                  <h2 className="text-sm font-semibold truncate" style={{ color: T.text }}>
                    {previewData?.content?.common?.title || activeBatch?.title || "Student assignment"}
                  </h2>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  data-testid="drawer-close-btn"
                  onClick={closeStudentPreview}
                  aria-label="Close preview"
                >
                  <X className="h-4 w-4" />
                </Button>

                {previewData && (
                  <div className="w-full flex flex-wrap items-center gap-2 pt-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-rewrite-btn"
                      disabled={regeneratingItemId === previewData.item_id}
                      onClick={() => void handleRegenerateSingleStudent(previewData.item_id)}
                    >
                      {regeneratingItemId === previewData.item_id ? (
                        <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                      ) : (
                        <RefreshCw className="h-3.5 w-3.5 mr-1" />
                      )}
                      Rewrite this assignment
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-download-docx"
                      disabled={!previewData.content || downloadingItemDocxId === previewData.item_id}
                      onClick={() =>
                        void handleDownloadStudentDocx(
                          previewData.item_id,
                          previewData.student_identifier,
                          previewData.selected_version
                        )
                      }
                    >
                      {downloadingItemDocxId === previewData.item_id ? (
                        <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                      ) : (
                        <Download className="h-3.5 w-3.5 mr-1" />
                      )}
                      Download Word
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-download-pdf"
                      disabled={!previewData.content || downloadingItemPdfId === previewData.item_id}
                      onClick={() =>
                        void handleDownloadStudentPdf(
                          previewData.item_id,
                          previewData.student_identifier,
                          previewData.selected_version
                        )
                      }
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

              <div className="p-6 space-y-5 text-xs leading-relaxed">
                {previewLoading ? (
                  <div className="flex items-center justify-center gap-2 py-12" style={{ color: T.textMuted }}>
                    <Loader2 className="h-5 w-5 animate-spin" />
                    Loading student sheet…
                  </div>
                ) : !previewData?.content ? (
                  <div className="py-8 text-center" style={{ color: T.textMuted }}>
                    No content available yet for this student.
                  </div>
                ) : (
                  <>
                    <div className="rounded-xl border p-4 space-y-2" style={{ background: T.inputBg, borderColor: T.border }}>
                      <div className="font-semibold" style={{ color: T.text }}>
                        Your assigned focus
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {(previewData.content.personal.personalised_parameters ?? []).map((p) => (
                          <div key={p.dimension} className="rounded-lg border px-2.5 py-1.5" style={{ borderColor: T.border }}>
                            <div className="text-[10px] font-semibold" style={{ color: T.textMuted }}>
                              {p.dimension}
                            </div>
                            <div className="font-medium" style={{ color: T.text }}>
                              {p.value}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                        Problem context
                      </h3>
                      <p style={{ color: T.text }}>{previewData.content.personal.scenario}</p>
                    </div>

                    <div className="space-y-3">
                      <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                        Tasks ({previewData.content.common.total_marks} marks)
                      </h3>
                      {previewData.content.personal.tasks.map((t, ti) => (
                        <div key={`${t.requirement_name}-${ti}`} className="rounded-xl border p-3.5 space-y-1.5" style={{ borderColor: T.border }}>
                          <div className="flex items-center justify-between font-semibold" style={{ color: T.text }}>
                            <span>
                              {ti + 1}. {t.requirement_name}
                            </span>
                            <span>{t.marks} marks</span>
                          </div>
                          <p style={{ color: T.textSecondary }}>{t.task_text}</p>
                          {t.sub_questions?.length > 0 && (
                            <ul className="list-disc pl-5 space-y-0.5" style={{ color: T.textMuted }}>
                              {t.sub_questions.map((sq, si) => (
                                <li key={si}>{sq}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ))}
                    </div>

                    {previewData.content.common.verified_references?.length > 0 && (
                      <div className="space-y-1.5 border-t pt-4" style={{ borderColor: T.border }}>
                        <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                          Course references
                        </h3>
                        {previewData.content.common.verified_references.map((ref, ri) => (
                          <div key={ri} className="flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                            <span>{ri + 1}. {ref.title}</span>
                            {ref.url && (
                              <a href={ref.url} target="_blank" rel="noreferrer" className="inline-flex items-center underline" style={{ color: T.textAccent }}>
                                <ExternalLink className="h-3 w-3 ml-1" />
                              </a>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
