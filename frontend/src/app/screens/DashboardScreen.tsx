import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import {
  BookOpen,
  CheckCircle2,
  Clock,
  Award,
  Plus,
  Download,
  Trash2,
  MoreVertical,
  TrendingUp,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { courseApi, exportApi, type CourseListItem } from "../lib/api";
interface CompletedCourse {
  id: string;
  name: string;
  code: string;
  semester: string;
  program: string;
}

function formatProgram(program: string | null) {
  return program?.trim() || "Program not set";
}

function formatSemester(semester: string | null) {
  return semester?.trim() || "Semester not set";
}

export function DashboardScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const { user } = useAuth();
  const [allCourses, setAllCourses] = useState<CourseListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const loadCourses = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await courseApi.list();
      setAllCourses(response);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Unable to load your courses.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCourses();
  }, []);

  // Only courses with a real, downloadable AAP are shown here.
  const completed: CompletedCourse[] = allCourses
    .filter((c) => c.status === "complete")
    .map((c) => ({
      id: c.id,
      name: c.course_name,
      code: c.course_code,
      semester: formatSemester(c.semester),
      program: formatProgram(c.program),
    }));

  const inProgressCount = allCourses.filter((c) => c.status === "generating").length;
  const totalCount = allCourses.length;
  const completedCount = completed.length;
  const completionRate = totalCount === 0 ? 0 : Math.round((completedCount / totalCount) * 100);

  const analytics = [
    { label: "Total Courses", value: String(totalCount), icon: BookOpen, color: "#818CF8", bg: "rgba(79,70,229,0.12)" },
    { label: "Completed AAPs", value: String(completedCount), icon: CheckCircle2, color: "#10B981", bg: "rgba(16,185,129,0.12)" },
    { label: "In Generation", value: String(inProgressCount), icon: Clock, color: "#60A5FA", bg: "rgba(96,165,250,0.12)" },
    { label: "Completion Rate", value: `${completionRate}%`, icon: Award, color: "#10B981", bg: "rgba(16,185,129,0.12)" },
  ];

  const handleDownload = async (course: CompletedCourse) => {
    setOpenMenuId(null);
    setDownloadingId(course.id);
    try {
      await exportApi.downloadAap(course.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Unable to download this AAP.");
    } finally {
      setDownloadingId(null);
    }
  };

  const handleDelete = async (course: CompletedCourse) => {
    setOpenMenuId(null);
    const confirmed = window.confirm(`Delete "${course.name}" (${course.code})? This cannot be undone.`);
    if (!confirmed) return;
    setDeletingId(course.id);
    try {
      await courseApi.remove(course.id);
      setAllCourses((prev) => prev.filter((c) => c.id !== course.id));
      toast.success("Course deleted");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Unable to delete this course.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="h-full overflow-y-auto p-6" style={{ background: T.pageBg, transition: "background 200ms" }} onClick={() => setOpenMenuId(null)}>
      <Toaster />
      {/* Page header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>Faculty Dashboard</h1>
          <p className="text-sm mt-0.5" style={{ color: T.textSecondary }}>Welcome back, {user?.full_name ?? "Faculty Member"}</p>
        </div>
        <button
          onClick={() => navigate("/upload")}
          className="flex items-center gap-2 px-5 py-2.5 rounded-xl text-white text-sm font-medium transition-all"
          style={{ background: "#4F46E5", boxShadow: "none" }}
          onMouseEnter={(e) => {
            (e.currentTarget as HTMLButtonElement).style.background = "#6366F1";
            (e.currentTarget as HTMLButtonElement).style.boxShadow = "0 0 20px rgba(79,70,229,0.4)";
          }}
          onMouseLeave={(e) => {
            (e.currentTarget as HTMLButtonElement).style.background = "#4F46E5";
            (e.currentTarget as HTMLButtonElement).style.boxShadow = "none";
          }}
        >
          <Plus className="w-4 h-4" />
          Generate AAP
        </button>
      </div>

      {/* Stat cards */}
      <div className="grid grid-cols-4 gap-4 mb-8">
        {analytics.map((s) => {
          const Icon = s.icon;
          return (
            <div key={s.label} className="rounded-2xl p-5" style={{ ...T.cardStyle, padding: 20 }}>
              <div className="flex items-center justify-between mb-3">
                <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: s.bg }}>
                  <Icon className="w-5 h-5" style={{ color: s.color }} />
                </div>
                <TrendingUp className="w-4 h-4" style={{ color: "#10B981" }} />
              </div>
              <p className="text-3xl font-bold mb-1" style={{ color: T.textPrimary }}>{s.value}</p>
              <p className="text-xs" style={{ color: T.textSecondary }}>{s.label}</p>
            </div>
          );
        })}
      </div>

      {/* Section header */}
      <div className="flex items-center justify-between mb-4">
        <div>
          <h2 className="text-base font-semibold" style={{ color: T.textPrimary }}>Completed AAPs</h2>
          <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
            Only courses with a finished, downloadable AAP appear here.
          </p>
        </div>
        <span
          className="text-xs px-3 py-1 rounded-full"
          style={{ background: "#1E1B4B", color: "#818CF8", border: "1px solid #3730A3" }}
        >
          {loading ? "Loading..." : `${completed.length} completed`}
        </span>
      </div>

      {loading ? (
        <div className="grid grid-cols-3 gap-4">
          {Array.from({ length: 3 }).map((_, index) => (
            <div key={index} className="rounded-2xl p-5 animate-pulse" style={{ ...T.cardStyle, minHeight: 180 }}>
              <div className="h-4 w-1/2 rounded mb-4" style={{ background: T.divider }} />
              <div className="h-6 w-3/4 rounded mb-3" style={{ background: T.divider }} />
              <div className="h-4 w-2/5 rounded" style={{ background: T.divider }} />
            </div>
          ))}
        </div>
      ) : error ? (
        <div className="rounded-2xl p-6" style={{ ...T.cardStyle }}>
          <p className="text-sm font-medium" style={{ color: T.textPrimary }}>Unable to load your courses</p>
          <p className="text-xs mt-1" style={{ color: T.textSecondary }}>{error}</p>
        </div>
      ) : completed.length === 0 ? (
        <div className="grid grid-cols-1 gap-4 max-w-md">
          <div className="rounded-2xl p-6" style={{ ...T.cardStyle }}>
            <p className="text-sm font-medium mb-1" style={{ color: T.textPrimary }}>No completed AAPs yet</p>
            <p className="text-xs" style={{ color: T.textSecondary }}>
              {inProgressCount > 0
                ? `${inProgressCount} course(s) are still generating. They'll appear here once finished.`
                : "Generate a course's AAP to see it here, ready to download."}
            </p>
          </div>
          <button
            onClick={() => navigate("/upload")}
            className="rounded-2xl border-2 border-dashed p-5 flex flex-col items-center justify-center gap-3 transition-all min-h-[200px]"
            style={{ borderColor: T.inputBorder, background: "rgba(79,70,229,0.04)", borderRadius: 14 }}
          >
            <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: "#4F46E5" }}>
              <Plus className="w-5 h-5 text-white" />
            </div>
            <div className="text-center">
              <p className="text-sm font-medium" style={{ color: "#818CF8" }}>Add New Course</p>
              <p className="text-xs mt-1" style={{ color: T.textMuted }}>Upload syllabus to begin</p>
            </div>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-4">
          {completed.map((course) => (
            <div
              key={course.id}
              className="flex flex-col gap-4 group transition-all hover:scale-[1.02] relative"
              style={{ ...T.cardStyle, padding: 20 }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-start justify-between">
                <div className="flex-1 min-w-0">
                  <h3 className="text-sm font-semibold leading-tight mb-1 pr-2" style={{ color: T.textPrimary, fontWeight: 600 }}>
                    {course.name}
                  </h3>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className="text-xs font-mono px-2 py-0.5 rounded-md"
                      style={{
                        background: T.isDark ? T.inputBg : "#F1F5F9",
                        color: T.isDark ? T.textSecondary : "#475569",
                        border: `1px solid ${T.isDark ? T.inputBorder : "#E2E8F0"}`,
                      }}
                    >
                      {course.code}
                    </span>
                    <span className="text-xs" style={{ color: T.textSecondary }}>{course.program}</span>
                  </div>
                </div>
                <div className="relative flex-shrink-0">
                  <button
                    className="p-1 rounded-lg transition-colors"
                    style={{ background: "transparent" }}
                    onClick={() => setOpenMenuId((id) => (id === course.id ? null : course.id))}
                  >
                    <MoreVertical className="w-4 h-4" style={{ color: T.isDark ? "#475569" : "#94A3B8" }} />
                  </button>
                  {openMenuId === course.id && (
                    <div
                      className="absolute right-0 top-8 z-10 rounded-lg overflow-hidden"
                      style={{ ...T.cardStyle, minWidth: 140 }}
                    >
                      <button
                        onClick={() => handleDelete(course)}
                        disabled={deletingId === course.id}
                        className="w-full flex items-center gap-2 px-3 py-2 text-xs text-left"
                        style={{ color: "#F87171" }}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        {deletingId === course.id ? "Deleting..." : "Delete"}
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-3 text-xs" style={{ color: T.isDark ? T.textSecondary : "#94A3B8" }}>
                <span>{course.semester}</span>
              </div>

              <div className="flex items-center justify-between pt-1 border-t" style={{ borderColor: T.divider }}>
                <span
                  className="text-xs font-medium px-2.5 py-1 rounded-full"
                  style={{ background: "rgba(16,185,129,0.12)", color: "#34D399", border: "1px solid rgba(16,185,129,0.3)" }}
                >
                  Complete
                </span>
                <button
                  onClick={() => handleDownload(course)}
                  disabled={downloadingId === course.id}
                  className="flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg transition-all"
                  style={{ background: "#4F46E5", color: "#fff", border: "none" }}
                >
                  <Download className="w-3.5 h-3.5" />
                  {downloadingId === course.id ? "Downloading..." : "Download"}
                </button>
              </div>
            </div>
          ))}

          <button
            onClick={() => navigate("/upload")}
            className="rounded-2xl border-2 border-dashed p-5 flex flex-col items-center justify-center gap-3 transition-all min-h-[200px]"
            style={{ borderColor: T.inputBorder, background: "rgba(79,70,229,0.04)", borderRadius: 14 }}
          >
            <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: "#4F46E5" }}>
              <Plus className="w-5 h-5 text-white" />
            </div>
            <div className="text-center">
              <p className="text-sm font-medium" style={{ color: "#818CF8" }}>Add New Course</p>
              <p className="text-xs mt-1" style={{ color: T.textMuted }}>Upload syllabus to begin</p>
            </div>
          </button>
        </div>
      )}
    </div>
  );
}
