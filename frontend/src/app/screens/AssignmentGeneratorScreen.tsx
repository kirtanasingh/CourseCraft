import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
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
  type AssignmentJobStatus,
  type CourseAssignmentSummary,
  type CourseListItem,
  type PersonalisationBankResponse,
} from "../lib/api";

const MAX_BATCH_STUDENTS = 1000;

const PHASE2_PROGRESS_STEPS: Array<{ key: string; label: string }> = [
  { key: "analysing_syllabus", label: "Analysing syllabus" },
  { key: "designing", label: "Designing" },
  { key: "allocating", label: "Allocating" },
  { key: "validating", label: "Validating" },
];

interface DivisionDraftRow {
  key: string;
  division_name: string;
  student_count: string;
}

function getBatchDisplayLabel(status: string): string {
  switch (status) {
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
            toast.success(st.current_message || "Personalisation complete.");
          } else {
            toast.error(st.error || st.current_message || "Personalisation failed.");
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

  const handleRegenerateSingleStudent = async (itemId: string) => {
    if (!activeBatch) return;
    setRegeneratingItemId(itemId);
    try {
      const res = await assignmentsApi.regenerateStudent(activeBatch.id, itemId);
      setActiveBatch((prev) =>
        prev
          ? {
              ...prev,
              status: res.batch_status,
              validation_report: res.validation_report ?? prev.validation_report,
            }
          : prev
      );
      await fetchBank(activeBatch.id, bankPage, bankPageSize, bankDivision, bankSearch);
      toast.success(`${res.item.student_identifier} updated to v${res.item.current_version}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to regenerate student tuple.");
    } finally {
      setRegeneratingItemId(null);
    }
  };

  const handleSelectBatch = async (batchId: string) => {
    stopPolling();
    setLoadingBatchDetail(true);
    setConfirmRegenOpen(false);
    try {
      const detail = await assignmentsApi.getBatch(batchId, false);
      setActiveBatch(detail);
      setBankPage(1);
      setBankDivision("");
      setBankSearchInput("");
      setBankSearch("");
      if (detail.status === "designing" || detail.status === "allocating") {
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
      }
      toast.success("Assignment batch deleted.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete batch.");
    }
  };

  const isRunningJob =
    activeBatch?.status === "designing" ||
    activeBatch?.status === "allocating" ||
    jobStatus?.status === "queued" ||
    jobStatus?.status === "running";

  const design = activeBatch?.design_json ?? null;
  const validation = bankData?.validation_report ?? activeBatch?.validation_report ?? null;
  const hasExistingDesignOrAlloc = Boolean(
    activeBatch && (activeBatch.design_version > 0 || activeBatch.design_json)
  );

  const activeStepIndex = useMemo(() => {
    const s = jobStatus?.step || "";
    const idx = PHASE2_PROGRESS_STEPS.findIndex((x) => x.key === s);
    if (s === "complete") return PHASE2_PROGRESS_STEPS.length;
    return idx;
  }, [jobStatus?.step]);

  const statusTone = useMemo(() => {
    const s = activeBatch?.status || "created";
    if (s === "allocation_ready" && validation?.overall_ready) return T.status.success;
    if (s === "design_failed" || s === "allocation_failed") return T.status.danger;
    if (s === "designing" || s === "allocating") return T.status.running;
    return T.status.info;
  }, [activeBatch?.status, validation?.overall_ready, T.status]);

  const samplePreviewRows = useMemo(() => {
    if (!bankData || bankData.rows.length === 0 || activeBatch?.status !== "allocation_ready") return [];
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
                Phase 2: Personalisation Engine &amp; Fairness Validator
              </span>
            </div>
            <p className="text-sm" style={{ color: T.textSecondary }}>
              Design syllabus-grounded assignments, allocate unique fair combinations per student across divisions, inspect the searchable Personalisation Bank, and validate fairness before Phase 3 document rendering.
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
                    {getBatchDisplayLabel(activeBatch.status)}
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
                      Generate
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

                  {/* Phase 3 Disabled Export Placeholders */}
                  <Button type="button" size="sm" variant="outline" disabled title="Documents are Phase 3">
                    <FileText className="h-3.5 w-3.5 mr-1.5" />
                    Docs (Phase 3)
                  </Button>
                  <Button type="button" size="sm" variant="outline" disabled title="ZIP export is Phase 3">
                    <FileArchive className="h-3.5 w-3.5 mr-1.5" />
                    ZIP (Phase 3)
                  </Button>
                  <Button type="button" size="sm" variant="outline" disabled title="Excel bank export is Phase 3">
                    <FileSpreadsheet className="h-3.5 w-3.5 mr-1.5" />
                    Excel (Phase 3)
                  </Button>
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

                {/* Progress Steps (Analysing syllabus -> Designing -> Allocating -> Validating) */}
                {(isRunningJob || jobStatus) && (
                  <div
                    data-testid="phase2-progress-panel"
                    className="rounded-xl border p-4 space-y-3"
                    style={{ background: T.surfaceSunken, borderColor: T.border }}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold" style={{ color: T.text }}>
                        {jobStatus?.current_message || "Running Phase 2 pipeline…"}
                      </span>
                      <span style={{ color: T.textMuted }}>{jobStatus?.progress ?? 10}%</span>
                    </div>

                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                      {PHASE2_PROGRESS_STEPS.map((st, idx) => {
                        const isDone = activeStepIndex > idx || jobStatus?.status === "complete";
                        const isActive = activeStepIndex === idx && jobStatus?.status !== "failed";
                        const stepStyle = isDone
                          ? T.status.success
                          : isActive
                          ? T.status.running
                          : T.status.neutral;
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
                            <span className="truncate">{st.label}</span>
                          </div>
                        );
                      })}
                    </div>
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
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Allocation Status</div>
                    <div className="text-xs font-semibold mt-0.5" style={{ color: T.text }}>
                      {getBatchDisplayLabel(activeBatch.status)}
                    </div>
                  </div>
                  <div className="rounded-xl border p-3" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Uniqueness</div>
                    <div className="text-xs font-semibold mt-0.5" style={{ color: T.text }}>
                      {validation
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
                        className="rounded-xl border p-3 text-xs space-y-1.5"
                        style={{ borderColor: T.border, background: T.surfaceSunken }}
                      >
                        <div className="font-semibold" style={{ color: T.text }}>{row.student_identifier}</div>
                        <div className="space-y-1">
                          {Object.entries(row.tuple_values).map(([k, v]) => (
                            <div key={k} className="text-[11px]">
                              <span style={{ color: T.textMuted }}>{k}: </span>
                              <span style={{ color: T.textSecondary }}>{v}</span>
                            </div>
                          ))}
                        </div>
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
                          <th className="px-3 py-2 font-semibold">Ver / Tier</th>
                          <th className="px-3 py-2 font-semibold text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y" style={{ borderColor: T.border }}>
                        {bankData.rows.map((row) => (
                          <tr key={row.item_id} style={{ color: T.text }}>
                            <td className="px-3 py-2 whitespace-nowrap">{row.global_index}</td>
                            <td className="px-3 py-2 whitespace-nowrap">{row.division_name}</td>
                            <td className="px-3 py-2 whitespace-nowrap font-medium">{row.student_identifier}</td>
                            {bankData.dimensions.map((d) => (
                              <td key={d.name} className="px-3 py-2 max-w-[200px]">
                                <span style={{ color: row.tuple_values[d.name] ? T.text : T.textMuted }}>
                                  {row.tuple_values[d.name] || "Pending"}
                                </span>
                              </td>
                            ))}
                            <td className="px-3 py-2 whitespace-nowrap" style={{ color: T.textSecondary }}>
                              v{row.current_version}
                              {row.difficulty_tier !== null && row.difficulty_tier !== undefined
                                ? ` · ${row.difficulty_tier.toFixed(1)}`
                                : ""}
                            </td>
                            <td className="px-3 py-2 whitespace-nowrap text-right">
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
                                onClick={() => handleRegenerateSingleStudent(row.item_id)}
                                title="Regenerate unused equivalent-tier combination"
                              >
                                {regeneratingItemId === row.item_id ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <RefreshCw className="h-3 w-3" />
                                )}
                              </Button>
                            </td>
                          </tr>
                        ))}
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
    </div>
  );
}
