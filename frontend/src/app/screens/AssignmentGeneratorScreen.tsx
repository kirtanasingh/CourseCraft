import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileArchive,
  FileSpreadsheet,
  FileText,
  Info,
  Loader2,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
  Users,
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
  type CourseAssignmentSummary,
  type CourseListItem,
} from "../lib/api";

const MAX_BATCH_STUDENTS = 1000;

interface DivisionDraftRow {
  key: string;
  division_name: string;
  student_count: string;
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
        const detail = await assignmentsApi.getBatch(batchList[0].id).catch(() => null);
        if (detail) setActiveBatch(detail);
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
    setDivisions((prev) =>
      prev.map((d) => (d.key === key ? { ...d, [field]: value } : d))
    );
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
      const updatedList = await assignmentsApi.listBatches();
      setBatches(updatedList);
      toast.success(
        `Created batch with ${created.total_students} anonymous student slots across ${created.divisions.length} division(s).`
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create assignment batch.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectBatch = async (batchId: string) => {
    setLoadingBatchDetail(true);
    try {
      const detail = await assignmentsApi.getBatch(batchId);
      setActiveBatch(detail);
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
        setActiveBatch(null);
      }
      toast.success("Assignment batch deleted.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete batch.");
    }
  };

  const previewItems = activeBatch?.items ?? [];

  return (
    <div className="mx-auto max-w-6xl space-y-6 pb-12">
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
            <div className="flex items-center gap-2.5">
              <div
                className="flex h-9 w-9 items-center justify-center rounded-xl"
                style={{ background: `${T.accent}18`, color: T.textAccent }}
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
                Phase 1: Batch &amp; Anonymous Cohort Setup
              </span>
            </div>
            <p className="text-sm" style={{ color: T.textSecondary }}>
              Select a course and define divisions with student counts. CourseCraft auto-fetches syllabus scope, COs/LOs, verified resources, and ISA marks—with zero student PII collected or stored.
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
        {/* Left: Course + Divisions Form */}
        <div className="space-y-6 lg:col-span-7">
          {/* Step 1: Course Selection + Auto-fetched Course Info */}
          <div
            className="rounded-2xl border p-5 space-y-4"
            style={{
              background: T.cardBg,
              borderColor: T.cardBorder,
              boxShadow: T.cardShadow,
            }}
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
                  style={{
                    background: T.surfaceSunken,
                    borderColor: T.border,
                    color: T.text,
                  }}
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

            {/* Compact Auto-fetched Course Info Card */}
            {courseInfo && (
              <div
                className="rounded-xl border p-4 space-y-3"
                style={{
                  background: T.surfaceSunken,
                  borderColor: T.border,
                }}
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
                  <div className="flex items-center gap-1.5">
                    {courseInfo.has_approved_detailed_syllabus ? (
                      <span
                        className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium"
                        style={{
                          background: T.status.success.bg,
                          color: T.status.success.text,
                          borderColor: T.status.success.border,
                        }}
                      >
                        <CheckCircle2 className="h-3 w-3" />
                        Approved Syllabus
                      </span>
                    ) : courseInfo.has_draft_detailed_syllabus ? (
                      <span
                        className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium"
                        style={{
                          background: T.status.info.bg,
                          color: T.status.info.text,
                          borderColor: T.status.info.border,
                        }}
                      >
                        Draft Syllabus
                      </span>
                    ) : (
                      <span
                        className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium"
                        style={{
                          background: T.status.warning.bg,
                          color: T.status.warning.text,
                          borderColor: T.status.warning.border,
                        }}
                      >
                        No Detailed Syllabus
                      </span>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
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
                    <div className="text-[11px]" style={{ color: T.textMuted }}>Verified Links</div>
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

          {/* Step 2: Cohort Divisions */}
          <div
            className="rounded-2xl border p-5 space-y-4"
            style={{
              background: T.cardBg,
              borderColor: T.cardBorder,
              boxShadow: T.cardShadow,
            }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4" style={{ color: T.textAccent }} />
                <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                  2. Cohort Divisions &amp; Student Counts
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
                <div key={div.key} className="flex flex-wrap items-end gap-2.5 sm:flex-nowrap">
                  <div className="flex-1 min-w-[160px]">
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
                  <div className="w-36">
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
                      placeholder="60"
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
                    className="shrink-0"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <Button type="button" variant="outline" size="sm" onClick={handleAddDivision}>
                <Plus className="h-4 w-4 mr-1.5" />
                Add Division
              </Button>
              <span className="text-xs" style={{ color: T.textMuted }}>
                Student write-in headers (&ldquo;Name: ____ Roll No: ____&rdquo;) are added at render time.
              </span>
            </div>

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

          {/* Step 3: Collapsed Optional Assignment Details */}
          <div
            className="rounded-2xl border overflow-hidden"
            style={{
              background: T.cardBg,
              borderColor: T.cardBorder,
              boxShadow: T.cardShadow,
            }}
          >
            <button
              type="button"
              onClick={() => setDetailsOpen((o) => !o)}
              className="flex w-full items-center justify-between px-5 py-4 text-left transition-colors"
              style={{ color: T.text }}
            >
              <div className="flex items-center gap-2">
                <Info className="h-4 w-4" style={{ color: T.textAccent }} />
                <span className="text-sm font-semibold">Assignment details (auto-filled, optional)</span>
              </div>
              <div className="flex items-center gap-2 text-xs" style={{ color: T.textMuted }}>
                <span>
                  Marks: {totalMarks || courseInfo?.default_total_marks || "—"}
                  {courseInfo?.marks_suggested !== false && !totalMarks ? " (suggested)" : ""}
                </span>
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
                    <Input
                      id="assign-title"
                      value={titleOverride}
                      onChange={(e) => setTitleOverride(e.target.value)}
                      placeholder="Auto-filled from course"
                      className="mt-1"
                    />
                  </div>
                  <div>
                    <Label htmlFor="assign-type" className="text-xs" style={{ color: T.textSecondary }}>
                      Assignment Type (leave blank for AI recommendation in Phase 2)
                    </Label>
                    <Input
                      id="assign-type"
                      value={assignmentType}
                      onChange={(e) => setAssignmentType(e.target.value)}
                      placeholder="e.g. Case Study, Mind Map, Mini-Project"
                      className="mt-1"
                    />
                  </div>
                  <div>
                    <Label htmlFor="assign-scope" className="text-xs" style={{ color: T.textSecondary }}>
                      Module Scope
                    </Label>
                    <Input
                      id="assign-scope"
                      value={moduleScope}
                      onChange={(e) => setModuleScope(e.target.value)}
                      placeholder="Auto-filled from syllabus modules"
                      className="mt-1"
                    />
                  </div>
                  <div>
                    <Label htmlFor="assign-marks" className="text-xs" style={{ color: T.textSecondary }}>
                      Total Marks{" "}
                      <span style={{ color: T.textMuted }}>
                        ({courseInfo?.marks_source === "programme_structure_isa" ? "from ISA scheme" : "suggested"})
                      </span>
                    </Label>
                    <Input
                      id="assign-marks"
                      type="number"
                      min={1}
                      max={500}
                      value={totalMarks}
                      onChange={(e) => setTotalMarks(e.target.value)}
                      placeholder="Suggested"
                      className="mt-1"
                    />
                  </div>
                  <div>
                    <Label htmlFor="assign-duration" className="text-xs" style={{ color: T.textSecondary }}>
                      Duration
                    </Label>
                    <Input
                      id="assign-duration"
                      value={duration}
                      onChange={(e) => setDuration(e.target.value)}
                      placeholder="1 week from date of issue"
                      className="mt-1"
                    />
                  </div>
                  <div>
                    <Label htmlFor="assign-co" className="text-xs" style={{ color: T.textSecondary }}>
                      Target CO (optional)
                    </Label>
                    <Input
                      id="assign-co"
                      value={coTarget}
                      onChange={(e) => setCoTarget(e.target.value)}
                      placeholder={courseInfo?.co_codes?.join(", ") || "Auto-selected"}
                      className="mt-1"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <Label htmlFor="assign-issue" className="text-xs" style={{ color: T.textSecondary }}>
                        Issue Date (optional)
                      </Label>
                      <Input
                        id="assign-issue"
                        value={issueDate}
                        onChange={(e) => setIssueDate(e.target.value)}
                        placeholder="Optional"
                        className="mt-1"
                      />
                    </div>
                    <div>
                      <Label htmlFor="assign-deadline" className="text-xs" style={{ color: T.textSecondary }}>
                        Deadline (optional)
                      </Label>
                      <Input
                        id="assign-deadline"
                        value={deadlineDate}
                        onChange={(e) => setDeadlineDate(e.target.value)}
                        placeholder="Optional"
                        className="mt-1"
                      />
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
                Creating Anonymous Batch…
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4 mr-2" />
                Create Assignment Batch ({divisionValidation.totalStudents} Students)
              </>
            )}
          </Button>
        </div>

        {/* Right: Active Batch Preview & Saved Batches */}
        <div className="space-y-6 lg:col-span-5">
          {activeBatch ? (
            <div
              className="rounded-2xl border p-5 space-y-4"
              style={{
                background: T.cardBg,
                borderColor: T.cardBorder,
                boxShadow: T.cardShadow,
              }}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-medium" style={{ color: T.textAccent }}>
                    {activeBatch.course_code || "Course"} · Seed #{activeBatch.allocator_seed}
                  </div>
                  <h3 className="text-base font-semibold mt-0.5" style={{ color: T.text }}>
                    {activeBatch.title}
                  </h3>
                  <div className="text-xs mt-1" style={{ color: T.textSecondary }}>
                    {activeBatch.total_students} slots · {activeBatch.total_marks ?? "—"} marks
                    {activeBatch.marks_suggested ? " (suggested)" : ""} · {activeBatch.duration}
                  </div>
                </div>
                <span
                  className="rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
                  style={{
                    background: T.status.info.bg,
                    color: T.status.info.text,
                    borderColor: T.status.info.border,
                  }}
                >
                  {activeBatch.status}
                </span>
              </div>

              {/* Divisions Summary */}
              <div className="flex flex-wrap gap-1.5">
                {activeBatch.divisions.map((div) => (
                  <span
                    key={div.id}
                    className="rounded-lg border px-2.5 py-1 text-xs"
                    style={{
                      background: T.surfaceSunken,
                      borderColor: T.border,
                      color: T.text,
                    }}
                  >
                    {div.division_name}: <strong>{div.student_count}</strong>
                  </span>
                ))}
              </div>

              {/* Phase 2 Disabled Placeholders */}
              <div
                className="rounded-xl border p-3 space-y-2"
                style={{ background: T.surfaceSunken, borderColor: T.border }}
              >
                <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                  Phase 2 Generation &amp; Exports (Upcoming)
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" size="sm" variant="outline" disabled title="Implemented in Phase 2">
                    <Sparkles className="h-3.5 w-3.5 mr-1.5" />
                    Design &amp; Generate
                  </Button>
                  <Button type="button" size="sm" variant="outline" disabled title="Implemented in Phase 2">
                    <FileArchive className="h-3.5 w-3.5 mr-1.5" />
                    Download ZIP
                  </Button>
                  <Button type="button" size="sm" variant="outline" disabled title="Implemented in Phase 2">
                    <FileSpreadsheet className="h-3.5 w-3.5 mr-1.5" />
                    Excel Bank
                  </Button>
                  <Button type="button" size="sm" variant="outline" disabled title="Implemented in Phase 2+">
                    <FileText className="h-3.5 w-3.5 mr-1.5" />
                    PDF on Demand
                  </Button>
                </div>
              </div>

              {/* Generated Anonymous Student Identifiers */}
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold" style={{ color: T.text }}>
                    Generated Anonymous Identifiers ({previewItems.length})
                  </span>
                  {loadingBatchDetail && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                </div>
                <div
                  className="max-h-72 overflow-y-auto rounded-xl border divide-y"
                  style={{ borderColor: T.border, background: T.surfaceSunken }}
                >
                  {previewItems.slice(0, 50).map((item) => (
                    <div
                      key={item.id}
                      className="flex items-center justify-between px-3 py-2 text-xs"
                      style={{ borderColor: T.border }}
                    >
                      <span className="font-medium" style={{ color: T.text }}>
                        #{item.global_index} · {item.student_identifier}
                      </span>
                      <span style={{ color: T.textMuted }}>{item.status}</span>
                    </div>
                  ))}
                  {previewItems.length > 50 && (
                    <div className="px-3 py-2 text-center text-[11px]" style={{ color: T.textMuted }}>
                      Showing first 50 of {previewItems.length} persisted anonymous student slots…
                    </div>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div
              className="rounded-2xl border p-6 text-center space-y-2"
              style={{
                background: T.cardBg,
                borderColor: T.cardBorder,
                boxShadow: T.cardShadow,
              }}
            >
              <FileSpreadsheet className="h-8 w-8 mx-auto" style={{ color: T.textMuted }} />
              <div className="text-sm font-medium" style={{ color: T.text }}>
                No Batch Selected
              </div>
              <p className="text-xs" style={{ color: T.textSecondary }}>
                Add your cohort divisions on the left and click <strong>Create Assignment Batch</strong> to persist anonymous student identifiers.
              </p>
            </div>
          )}

          {/* Saved Batches List */}
          <div
            className="rounded-2xl border p-5 space-y-3"
            style={{
              background: T.cardBg,
              borderColor: T.cardBorder,
              boxShadow: T.cardShadow,
            }}
          >
            <h3 className="text-sm font-semibold" style={{ color: T.text }}>
              Saved Assignment Batches ({batches.length})
            </h3>
            {batches.length === 0 ? (
              <p className="text-xs" style={{ color: T.textMuted }}>
                You have not created any assignment batches yet.
              </p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto">
                {batches.map((b) => {
                  const isSelected = activeBatch?.id === b.id;
                  return (
                    <div
                      key={b.id}
                      className="flex items-center justify-between gap-2 rounded-xl border p-3 transition-colors"
                      style={{
                        borderColor: isSelected ? T.accentBorder : T.border,
                        background: isSelected ? `${T.accent}10` : T.surfaceSunken,
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => handleSelectBatch(b.id)}
                        className="flex-1 text-left"
                      >
                        <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                          {b.title}
                        </div>
                        <div className="text-[11px] mt-0.5" style={{ color: T.textSecondary }}>
                          {b.course_code || b.course_name} · {b.total_students} students ·{" "}
                          {b.divisions.length} division(s)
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
      </div>
    </div>
  );
}
