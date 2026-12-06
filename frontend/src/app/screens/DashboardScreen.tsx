import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import {
  Activity,
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  FileCheck,
  FileQuestion,
  FolderOpen,
  Layers,
  MessageSquare,
  MoreVertical,
  Plus,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { getDisplayName } from "../lib/userUtils";
import {
  analyticsApi,
  courseApi,
  exportApi,
  getActiveGenerationJob,
  reviewsApi,
  type ActivityEventItem,
  type CourseLifecycleResponse,
  type CourseListItem,
  type ReviewSubmissionItem,
} from "../lib/api";
import { Card, StatusBadge, type StatusVariant } from "../components/ThemeComponents";
import { AnimatedNumber } from "../components/ui/AnimatedNumber";
import { EmptyState } from "../components/ui/EmptyState";
import { StaggerItem } from "../components/ui/Motion";
import { SkeletonCard, SkeletonPageHeader, SkeletonStatGrid } from "../components/ui/skeleton";

type CourseStageInfo = {
  stage: "Upload" | "Processing" | "Review" | "Assembly" | "Output";
  variant: StatusVariant;
  resumePath: string;
  approvedCount: number;
};

type DocChipDisplay = {
  key: string;
  shortLabel: string;
  statusLabel: "Mentor approved" | "Changes requested" | "In review" | "Faculty approved" | "Draft";
  variant: StatusVariant;
  route: string;
};

const DASHBOARD_DOCS = [
  { key: "aap", reviewTab: "aap", shortLabel: "AAP" },
  { key: "lecturer_guide", reviewTab: "handbook", shortLabel: "Lecturer Handbook" },
  { key: "detailed_syllabus", reviewTab: "detailed_syllabus", shortLabel: "Detailed Syllabus" },
  { key: "question_paper_audit", reviewTab: "audit", shortLabel: "QP Audit" },
  { key: "question_paper", reviewTab: "question_paper", shortLabel: "Question Paper" },
] as const;

function deriveCourseStage(
  course: CourseListItem,
  lifecycle?: CourseLifecycleResponse | null,
): CourseStageInfo {
  const docs = lifecycle?.documents ?? {};
  const approvedCount = DASHBOARD_DOCS.filter((d) => {
    const item = docs[d.key];
    return Boolean(item?.faculty_approved || item?.mentor_approved);
  }).length;
  const mentorApprovedCount = DASHBOARD_DOCS.filter((d) => Boolean(docs[d.key]?.mentor_approved)).length;
  const hasChangesRequested = DASHBOARD_DOCS.some(
    (d) => docs[d.key]?.latest_review_status === "changes_requested",
  );
  const hasInReview = DASHBOARD_DOCS.some((d) => {
    const st = docs[d.key]?.latest_review_status;
    return st === "submitted" || st === "under_review" || st === "resubmitted";
  });
  const hasActiveJob = Boolean(getActiveGenerationJob(course.id));

  if (course.status === "generating" || course.status === "processing" || (course.status !== "complete" && hasActiveJob)) {
    return {
      stage: "Processing",
      variant: "running",
      resumePath: `/processing?course=${encodeURIComponent(course.id)}`,
      approvedCount,
    };
  }

  if (course.status === "complete" || approvedCount > 0 || hasInReview || mentorApprovedCount > 0 || hasChangesRequested) {
    if (hasChangesRequested || approvedCount < DASHBOARD_DOCS.length) {
      return {
        stage: "Review",
        variant: hasChangesRequested ? "warning" : "info",
        resumePath: `/review?course=${encodeURIComponent(course.id)}`,
        approvedCount,
      };
    }
    if (mentorApprovedCount === DASHBOARD_DOCS.length) {
      return {
        stage: "Output",
        variant: "success",
        resumePath: `/output?course=${encodeURIComponent(course.id)}`,
        approvedCount,
      };
    }
    return {
      stage: "Assembly",
      variant: "info",
      resumePath: `/assembly?course=${encodeURIComponent(course.id)}`,
      approvedCount,
    };
  }

  return {
    stage: "Upload",
    variant: course.status === "failed" ? "failed" : "neutral",
    resumePath: `/upload?course=${encodeURIComponent(course.id)}`,
    approvedCount,
  };
}

function buildDocChips(
  course: CourseListItem,
  lifecycle?: CourseLifecycleResponse | null,
): DocChipDisplay[] {
  const docs = lifecycle?.documents ?? {};
  return DASHBOARD_DOCS.map((doc) => {
    const info = docs[doc.key];
    const targetRoute =
      doc.key === "question_paper"
        ? `/question-paper?course=${encodeURIComponent(course.id)}`
        : `/review?course=${encodeURIComponent(course.id)}&doc=${encodeURIComponent(doc.reviewTab)}`;

    if (info?.mentor_approved) {
      return {
        key: doc.key,
        shortLabel: doc.shortLabel,
        statusLabel: "Mentor approved",
        variant: "success",
        route: `/send-for-review?course=${encodeURIComponent(course.id)}`,
      };
    }
    if (info?.latest_review_status === "changes_requested") {
      return {
        key: doc.key,
        shortLabel: doc.shortLabel,
        statusLabel: "Changes requested",
        variant: "failed",
        route: `/send-for-review?course=${encodeURIComponent(course.id)}`,
      };
    }
    if (
      info?.latest_review_status === "submitted" ||
      info?.latest_review_status === "under_review" ||
      info?.latest_review_status === "resubmitted"
    ) {
      return {
        key: doc.key,
        shortLabel: doc.shortLabel,
        statusLabel: "In review",
        variant: "warning",
        route: `/send-for-review?course=${encodeURIComponent(course.id)}`,
      };
    }
    if (info?.faculty_approved) {
      return {
        key: doc.key,
        shortLabel: doc.shortLabel,
        statusLabel: "Faculty approved",
        variant: "info",
        route: targetRoute,
      };
    }
    return {
      key: doc.key,
      shortLabel: doc.shortLabel,
      statusLabel: "Draft",
      variant: "neutral",
      route: course.status === "complete" ? targetRoute : `/upload?course=${encodeURIComponent(course.id)}`,
    };
  });
}

function formatRelativeOrDate(raw?: string | null): string {
  if (!raw) return "";
  const dt = new Date(raw);
  if (Number.isNaN(dt.getTime())) return "";
  const diffMs = Date.now() - dt.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins >= 0 && mins < 60) return `${Math.max(1, mins)}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs >= 0 && hrs < 24) return `${hrs}h ago`;
  return dt.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

export function DashboardScreen() {
  const T = useTheme();
  const navigate = useNavigate();
  const { user } = useAuth();

  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [lifecycles, setLifecycles] = useState<Record<string, CourseLifecycleResponse>>({});
  const [submissions, setSubmissions] = useState<ReviewSubmissionItem[]>([]);
  const [activity, setActivity] = useState<ActivityEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [courseList, mineList, analyticsRes] = await Promise.all([
        courseApi.list(),
        reviewsApi.mine().catch(() => [] as ReviewSubmissionItem[]),
        analyticsApi.getDashboard("This Semester").catch(() => null),
      ]);

      setCourses(courseList);
      setSubmissions(Array.isArray(mineList) ? mineList : []);
      setActivity(
        Array.isArray(analyticsRes?.recent_activity) ? analyticsRes.recent_activity : [],
      );

      // Fetch real 5-document lifecycle statuses per course (bounded in parallel)
      if (courseList.length > 0) {
        const entries = await Promise.all(
          courseList.slice(0, 12).map(async (c) => {
            try {
              const lc = await reviewsApi.getCourseLifecycle(c.id);
              return [c.id, lc] as const;
            } catch {
              return null;
            }
          }),
        );
        const map: Record<string, CourseLifecycleResponse> = {};
        for (const entry of entries) {
          if (entry) map[entry[0]] = entry[1];
        }
        setLifecycles(map);
      } else {
        setLifecycles({});
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const handleDownload = async (course: CourseListItem) => {
    setDownloadingId(course.id);
    setOpenMenuId(null);
    try {
      await exportApi.downloadAap(course.id);
      toast.success(`Downloaded ${course.course_code}_AAP.docx`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Download failed");
    } finally {
      setDownloadingId(null);
    }
  };

  const handleDelete = async (course: CourseListItem) => {
    setOpenMenuId(null);
    setConfirmDeleteId(null);
    try {
      await courseApi.remove(course.id);
      setCourses((prev) => prev.filter((item) => item.id !== course.id));
      toast.success(`Removed ${course.course_code || course.course_name}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const stats = useMemo(() => {
    let docsApproved = 0;
    let mentorApprovedDocs = 0;
    for (const c of courses) {
      const lc = lifecycles[c.id];
      if (!lc?.documents) continue;
      for (const d of DASHBOARD_DOCS) {
        const item = lc.documents[d.key];
        if (item?.faculty_approved || item?.mentor_approved) docsApproved += 1;
        if (item?.mentor_approved) mentorApprovedDocs += 1;
      }
    }
    const actionRequired = submissions.filter(
      (s) => s.status === "changes_requested" || s.unresolved_comment_count > 0,
    ).length;

    return {
      totalCourses: courses.length,
      completedCourses: courses.filter((c) => c.status === "complete").length,
      docsApproved,
      mentorApprovedDocs,
      actionRequired,
    };
  }, [courses, lifecycles, submissions]);

  const feedbackInbox = useMemo(() => {
    const relevant = submissions.filter(
      (s) =>
        s.status === "changes_requested" ||
        s.unresolved_comment_count > 0 ||
        Boolean(s.overall_feedback) ||
        s.status === "approved",
    );
    return [...relevant]
      .sort((a, b) => {
        // Prioritize changes requested & unresolved mentor notes first
        const aPriority = a.status === "changes_requested" || a.unresolved_comment_count > 0 ? 1 : 0;
        const bPriority = b.status === "changes_requested" || b.unresolved_comment_count > 0 ? 1 : 0;
        if (aPriority !== bPriority) return bPriority - aPriority;
        const aTime = new Date(a.decided_at || a.updated_at || a.submitted_at).getTime() || 0;
        const bTime = new Date(b.decided_at || b.updated_at || b.submitted_at).getTime() || 0;
        return bTime - aTime;
      })
      .slice(0, 6);
  }, [submissions]);

  const recentActivity = useMemo(() => {
    if (activity.length > 0) return activity.slice(0, 6);
    // Fallback strictly derived from real review submission timestamps if analytics list is empty
    return [...submissions]
      .sort((a, b) => {
        const aTime = new Date(a.decided_at || a.updated_at || a.submitted_at).getTime() || 0;
        const bTime = new Date(b.decided_at || b.updated_at || b.submitted_at).getTime() || 0;
        return bTime - aTime;
      })
      .slice(0, 5)
      .map((s) => ({
        id: s.id,
        event_type: s.status,
        description: `${s.course_code ? `${s.course_code} · ` : ""}${s.document_label} (v${s.version_no}) — ${s.status.replace(/_/g, " ")}`,
        timestamp: s.decided_at || s.updated_at || s.submitted_at,
        status: s.status === "approved" ? "success" : s.status === "changes_requested" ? "warning" : "info",
        course_id: s.course_id,
      }));
  }, [activity, submissions]);

  const onboardingChecklist = [
    {
      label: "Complete your faculty department & profile",
      description: user?.department
        ? `Set to ${user.department}`
        : "Helps auto-fill course headers, question papers, and department defaults.",
      done: Boolean(user?.department?.trim()),
      actionLabel: "Open Settings",
      onAction: () => navigate("/settings"),
    },
    {
      label: "Create a course and upload its syllabus",
      description: "Start from a Programme Structure PDF or syllabus document to generate your AAP suite.",
      done: courses.length > 0,
      actionLabel: "New Course",
      onAction: () => navigate("/upload"),
    },
    {
      label: "Create a Detailed Syllabus or Question Paper",
      description: "Build module plans or generate exam papers with synchronized Audit exports.",
      done: false,
      actionLabel: "Question Paper Studio",
      onAction: () => navigate("/question-paper"),
    },
  ];

  const greetingName = getDisplayName(user);
  const departmentLabel = user?.department?.trim() || "Department not configured yet";

  if (loading) {
    return (
      <div className="h-full overflow-y-auto p-4 sm:p-6 lg:p-8" aria-busy="true" aria-label="Loading faculty dashboard">
        <div className="max-w-7xl mx-auto space-y-6">
          <SkeletonPageHeader />
          <SkeletonStatGrid count={4} />
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-8 space-y-4">
              <SkeletonCard lines={4} withFooter />
              <SkeletonCard lines={4} withFooter />
            </div>
            <div className="lg:col-span-4 space-y-4">
              <SkeletonCard lines={4} />
              <SkeletonCard lines={4} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6 lg:p-8">
      <div className="max-w-7xl mx-auto space-y-6">
        {/* Top Greeting + Quick Actions */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight" style={{ color: T.text }}>
                Welcome back, {greetingName}
              </h1>
              <span
                className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border"
                style={{
                  background: "var(--cc-brand-soft)",
                  borderColor: "var(--cc-brand-border)",
                  color: T.textAccent,
                }}
              >
                {departmentLabel}
              </span>
            </div>
            <p className="text-sm" style={{ color: T.textSecondary }}>
              Resume in-progress courses, check per-document approval status, and respond to Cluster Mentor feedback.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => navigate("/upload")}
              className="cc-pressable inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold shadow-sm cursor-pointer"
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              <Plus className="w-4 h-4" aria-hidden="true" />
              New Course
            </button>
            <button
              type="button"
              onClick={() => navigate("/detailed-syllabus")}
              className="cc-pressable inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-sm font-medium border cursor-pointer"
              style={{
                background: T.surface,
                borderColor: T.border,
                color: T.text,
              }}
            >
              <BookOpenCheck className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
              Detailed Syllabus
            </button>
            <button
              type="button"
              onClick={() => navigate("/question-paper")}
              className="cc-pressable inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-sm font-medium border cursor-pointer"
              style={{
                background: T.surface,
                borderColor: T.border,
                color: T.text,
              }}
            >
              <FileQuestion className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
              Question Paper
            </button>
          </div>
        </div>

        {/* Real Stat Summary Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
          {[
            {
              label: "Total Courses",
              value: stats.totalCourses,
              icon: Layers,
              sub: `${stats.completedCourses} AAP complete`,
            },
            {
              label: "Faculty Approved",
              value: stats.docsApproved,
              icon: FileCheck,
              sub: courses.length ? `of ${courses.length * 5} course docs` : "Across 5 docs/course",
            },
            {
              label: "Mentor Approved",
              value: stats.mentorApprovedDocs,
              icon: CheckCircle2,
              sub: "Signed off by mentor",
            },
            {
              label: "Needs Action",
              value: stats.actionRequired,
              icon: MessageSquare,
              sub: "Changes requested / notes",
            },
          ].map((stat, idx) => {
            const Icon = stat.icon;
            return (
              <StaggerItem key={stat.label} index={idx} stepMs={35}>
                <Card hoverLift className="p-4 sm:p-5 space-y-2 h-full">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] sm:text-xs font-medium leading-tight" style={{ color: T.textSecondary }}>
                      {stat.label}
                    </span>
                    <div
                      className="w-8 h-8 rounded-lg flex items-center justify-center border flex-shrink-0"
                      style={{ background: T.surfaceSunken, borderColor: T.border }}
                    >
                      <Icon className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
                    </div>
                  </div>
                  <div className="text-2xl font-bold" style={{ color: T.text }}>
                    <AnimatedNumber value={stat.value} />
                  </div>
                  <p className="text-xs truncate" style={{ color: T.textMuted }}>
                    {stat.sub}
                  </p>
                </Card>
              </StaggerItem>
            );
          })}
        </div>

        {error && (
          <Card className="p-5 flex flex-wrap items-center justify-between gap-3" style={{ borderColor: T.status.danger.border }}>
            <div>
              <p className="text-sm font-semibold" style={{ color: T.status.danger.text }}>
                Unable to load dashboard data
              </p>
              <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                {error}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void loadDashboard()}
              className="cc-pressable px-3.5 py-2 rounded-lg text-xs font-semibold border cursor-pointer"
              style={{ borderColor: T.border, background: T.surfaceSunken, color: T.text }}
            >
              Retry
            </button>
          </Card>
        )}

        {/* Main Workspace Split */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* LEFT: Continue Where You Left Off */}
          <section className="lg:col-span-8 space-y-4" aria-labelledby="continue-heading">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 id="continue-heading" className="text-base font-semibold" style={{ color: T.text }}>
                  Continue where you left off
                </h2>
                <p className="text-xs" style={{ color: T.textSecondary }}>
                  Current workflow stage and 5-document approval status per course
                </p>
              </div>
              {courses.length > 0 && (
                <span className="text-xs font-medium" style={{ color: T.textMuted }}>
                  {courses.length} {courses.length === 1 ? "course" : "courses"}
                </span>
              )}
            </div>

            {courses.length === 0 ? (
              <EmptyState
                icon={Sparkles}
                title="Welcome to your CourseCraft Faculty Studio"
                description="You have not created a course yet. Follow these steps to prepare your first VIT submission bundle."
                checklist={onboardingChecklist}
                primaryAction={
                  <button
                    type="button"
                    onClick={() => navigate("/upload")}
                    className="cc-pressable inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold shadow-sm cursor-pointer"
                    style={{ background: T.accent, color: T.textOnAccent }}
                  >
                    <Plus className="w-4 h-4" /> Create first course
                  </button>
                }
                secondaryAction={
                  <button
                    type="button"
                    onClick={() => navigate("/question-paper")}
                    className="cc-pressable inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium border cursor-pointer"
                    style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                  >
                    Open Question Paper Studio
                  </button>
                }
              />
            ) : (
              <div className="space-y-4">
                {courses.map((course, idx) => {
                  const stageInfo = deriveCourseStage(course, lifecycles[course.id]);
                  const docChips = buildDocChips(course, lifecycles[course.id]);
                  const isMenuOpen = openMenuId === course.id;
                  const isConfirmDelete = confirmDeleteId === course.id;

                  return (
                    <StaggerItem key={course.id} index={idx} stepMs={30} maxDelayMs={180}>
                      <Card hoverLift className="p-4 sm:p-5 space-y-4">
                        {/* Course Row Header */}
                        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className="text-xs font-mono font-semibold px-2 py-0.5 rounded border"
                                style={{
                                  background: T.surfaceSunken,
                                  borderColor: T.border,
                                  color: T.textAccent,
                                }}
                              >
                                {course.course_code || "COURSE"}
                              </span>
                              <StatusBadge variant={stageInfo.variant} label={`Stage: ${stageInfo.stage}`} />
                              {course.semester && (
                                <span className="text-xs" style={{ color: T.textMuted }}>
                                  Sem {course.semester}
                                </span>
                              )}
                            </div>
                            <h3 className="text-base font-semibold truncate" style={{ color: T.text }}>
                              {course.course_name}
                            </h3>
                            <p className="text-xs truncate" style={{ color: T.textSecondary }}>
                              {[course.program, course.department].filter(Boolean).join(" · ") || "VIT Curriculum Course"} ·{" "}
                              {stageInfo.approvedCount}/5 docs faculty-approved
                            </p>
                          </div>

                          <div className="flex items-center gap-2 flex-shrink-0">
                            <button
                              type="button"
                              onClick={() => navigate(stageInfo.resumePath)}
                              className="cc-pressable inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold shadow-sm cursor-pointer"
                              style={{ background: T.accent, color: T.textOnAccent }}
                            >
                              Resume
                              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>

                            <div className="relative">
                              <button
                                type="button"
                                onClick={() => {
                                  setConfirmDeleteId(null);
                                  setOpenMenuId(isMenuOpen ? null : course.id);
                                }}
                                aria-label={`Course options for ${course.course_name}`}
                                className="cc-pressable p-2 rounded-xl border cursor-pointer"
                                style={{
                                  background: T.surfaceSunken,
                                  borderColor: T.border,
                                  color: T.textSecondary,
                                }}
                              >
                                <MoreVertical className="w-4 h-4" />
                              </button>

                              {isMenuOpen && (
                                <div
                                  className="cc-scale-in absolute right-0 mt-1 w-48 rounded-xl border py-1.5 z-30"
                                  style={{
                                    background: T.surfaceRaised,
                                    borderColor: T.border,
                                    boxShadow: "var(--shadow-md)",
                                  }}
                                >
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setOpenMenuId(null);
                                      navigate(`/course/${encodeURIComponent(course.id)}`);
                                    }}
                                    className="w-full px-3 py-2 text-left text-xs flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                    style={{ color: T.text }}
                                  >
                                    <FolderOpen className="w-3.5 h-3.5" /> Open Details
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setOpenMenuId(null);
                                      navigate(`/send-for-review?course=${encodeURIComponent(course.id)}`);
                                    }}
                                    className="w-full px-3 py-2 text-left text-xs flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                    style={{ color: T.text }}
                                  >
                                    <Send className="w-3.5 h-3.5" /> Send for Review
                                  </button>
                                  {course.status === "complete" && (
                                    <button
                                      type="button"
                                      disabled={downloadingId === course.id}
                                      onClick={() => void handleDownload(course)}
                                      className="w-full px-3 py-2 text-left text-xs flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                      style={{ color: T.text }}
                                    >
                                      <Download className="w-3.5 h-3.5" />
                                      {downloadingId === course.id ? "Downloading..." : "Download AAP (.docx)"}
                                    </button>
                                  )}
                                  <div className="my-1 border-t" style={{ borderColor: T.border }} />
                                  {!isConfirmDelete ? (
                                    <button
                                      type="button"
                                      onClick={() => setConfirmDeleteId(course.id)}
                                      className="w-full px-3 py-2 text-left text-xs flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                      style={{ color: T.status.danger.text }}
                                    >
                                      <Trash2 className="w-3.5 h-3.5" /> Delete Course
                                    </button>
                                  ) : (
                                    <button
                                      type="button"
                                      onClick={() => void handleDelete(course)}
                                      className="w-full px-3 py-2 text-left text-xs font-semibold flex items-center gap-2 cursor-pointer"
                                      style={{ background: T.status.danger.bg, color: T.status.danger.text }}
                                    >
                                      <Trash2 className="w-3.5 h-3.5" /> Confirm Delete
                                    </button>
                                  )}
                                </div>
                              )}
                            </div>
                          </div>
                        </div>

                        {/* 5 Document Status Chips */}
                        <div className="pt-3 border-t space-y-2" style={{ borderColor: T.border }}>
                          <span className="text-[11px] font-semibold uppercase tracking-wider block" style={{ color: T.textMuted }}>
                            Course Document Gate (5 Deliverables)
                          </span>
                          <div className="flex flex-wrap gap-2">
                            {docChips.map((chip) => {
                              const pair = T.status[chip.variant] || T.status.neutral;
                              return (
                                <button
                                  key={chip.key}
                                  type="button"
                                  onClick={() => navigate(chip.route)}
                                  title={`Open ${chip.shortLabel} (${chip.statusLabel})`}
                                  className="cc-pressable inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs cursor-pointer"
                                  style={{
                                    background: pair.bg,
                                    borderColor: pair.border,
                                    color: pair.text,
                                  }}
                                >
                                  <span className="font-medium">{chip.shortLabel}:</span>
                                  <span className="font-semibold">{chip.statusLabel}</span>
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      </Card>
                    </StaggerItem>
                  );
                })}
              </div>
            )}
          </section>

          {/* RIGHT: Feedback Inbox & Recent Activity */}
          <aside className="lg:col-span-4 space-y-5">
            {/* Feedback Inbox */}
            <Card className="p-5 space-y-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <MessageSquare className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
                  <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                    Feedback Inbox
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={() => navigate("/send-for-review")}
                  className="text-xs font-medium inline-flex items-center gap-1 hover:underline cursor-pointer"
                  style={{ color: T.textAccent }}
                >
                  View all <ExternalLink className="w-3 h-3" aria-hidden="true" />
                </button>
              </div>

              {feedbackInbox.length === 0 ? (
                <div
                  className="rounded-xl border p-4 text-xs leading-relaxed"
                  style={{
                    background: T.surfaceSunken,
                    borderColor: T.border,
                    color: T.textSecondary,
                  }}
                >
                  No mentor feedback or change requests yet. Submit an approved document to your Cluster Mentor to track comments here.
                </div>
              ) : (
                <ul className="space-y-2.5">
                  {feedbackInbox.map((sub) => {
                    const isChanges = sub.status === "changes_requested" || sub.unresolved_comment_count > 0;
                    const pair = isChanges
                      ? T.status.danger
                      : sub.status === "approved"
                        ? T.status.success
                        : T.status.info;
                    return (
                      <li key={sub.id}>
                        <button
                          type="button"
                          onClick={() => navigate(`/send-for-review?course=${encodeURIComponent(sub.course_id)}`)}
                          className="cc-pressable w-full text-left rounded-xl border p-3.5 space-y-1.5 cursor-pointer"
                          style={{
                            background: T.surfaceSunken,
                            borderColor: T.border,
                          }}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold truncate" style={{ color: T.text }}>
                              {sub.course_code ? `${sub.course_code} · ` : ""}
                              {sub.document_label}
                            </span>
                            <span
                              className="text-[10px] font-semibold px-2 py-0.5 rounded-full border flex-shrink-0"
                              style={{
                                background: pair.bg,
                                color: pair.text,
                                borderColor: pair.border,
                              }}
                            >
                              {isChanges ? "Changes requested" : sub.status === "approved" ? "Approved" : "Reviewed"}
                            </span>
                          </div>
                          {sub.overall_feedback && (
                            <p className="text-xs line-clamp-2" style={{ color: T.textSecondary }}>
                              “{sub.overall_feedback}”
                            </p>
                          )}
                          <div className="flex items-center justify-between text-[11px]" style={{ color: T.textMuted }}>
                            <span>Mentor: {sub.mentor_name || "Assigned"}</span>
                            <span>
                              {sub.unresolved_comment_count > 0
                                ? `${sub.unresolved_comment_count} open note${sub.unresolved_comment_count === 1 ? "" : "s"}`
                                : formatRelativeOrDate(sub.decided_at || sub.updated_at || sub.submitted_at)}
                            </span>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Card>

            {/* Recent Activity */}
            <Card className="p-5 space-y-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
                  <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                    Recent Activity
                  </h2>
                </div>
                <Clock className="w-3.5 h-3.5" style={{ color: T.textMuted }} aria-hidden="true" />
              </div>

              {recentActivity.length === 0 ? (
                <div
                  className="rounded-xl border p-4 text-xs leading-relaxed"
                  style={{
                    background: T.surfaceSunken,
                    borderColor: T.border,
                    color: T.textSecondary,
                  }}
                >
                  Recent course generation, approval, and review events will appear here automatically.
                </div>
              ) : (
                <ul className="divide-y" style={{ borderColor: T.border }}>
                  {recentActivity.map((ev) => (
                    <li key={ev.id} className="py-2.5 first:pt-0 last:pb-0 flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-xs leading-snug" style={{ color: T.text }}>
                          {ev.description}
                        </p>
                        <p className="text-[11px] mt-0.5" style={{ color: T.textMuted }}>
                          {formatRelativeOrDate(ev.timestamp) || ev.timestamp}
                        </p>
                      </div>
                      {ev.course_id && (
                        <button
                          type="button"
                          onClick={() => navigate(`/course/${encodeURIComponent(ev.course_id!)}`)}
                          className="text-[11px] font-medium flex-shrink-0 hover:underline cursor-pointer"
                          style={{ color: T.textAccent }}
                        >
                          Open
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </aside>
        </div>
      </div>
    </div>
  );
}
