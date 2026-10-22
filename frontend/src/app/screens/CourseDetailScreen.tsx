import { useNavigate, useParams } from "react-router";
import { useTheme } from "../context/ThemeContext";
import {
  CheckCircle2,
  Clock,
  XCircle,
  Download,
  RefreshCw,
  Copy,
  ArrowLeft,
  ChevronRight,
  FileText,
  User,
  Calendar,
} from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "../context/AuthContext";

type SectionStatus = "approved" | "pending" | "needs_review";

interface Section {
  id: number;
  name: string;
  status: SectionStatus;
  approvedBy?: string;
  approvedAt?: string;
  wordCount: number;
}

const sections: Section[] = [
  { id: 1,  name: "Course Information",          status: "approved",      approvedAt: "Today, 10:42 AM", wordCount: 312 },
  { id: 2,  name: "Course Objectives",           status: "approved",      approvedAt: "Today, 10:45 AM", wordCount: 278 },
  { id: 3,  name: "Course Outcomes (COs)",        status: "approved",      approvedAt: "Today, 10:48 AM", wordCount: 420 },
  { id: 4,  name: "Syllabus (Unit-wise)",         status: "needs_review",  approvedAt: "Today, 11:02 AM",  wordCount: 890 },
  { id: 5,  name: "CO-PO Mapping",               status: "pending",        wordCount: 154 },
  { id: 6,  name: "Assessment Plan",             status: "needs_review",  approvedAt: "Today, 11:10 AM",  wordCount: 560 },
  { id: 7,  name: "Lesson Plan (15 Weeks)",      status: "pending",        wordCount: 1840 },
  { id: 8,  name: "References",                  status: "approved",      approvedAt: "Today, 11:15 AM", wordCount: 210 },
  { id: 9,  name: "Lab Activities",              status: "pending",        wordCount: 630 },
  { id: 10, name: "CO-PO-PSO Matrix",            status: "pending",        wordCount: 98 },
  { id: 11, name: "Industry Mappings",           status: "approved",      approvedAt: "Today, 11:20 AM", wordCount: 345 },
  { id: 12, name: "Certifications & MOOCs",      status: "pending",        wordCount: 178 },
  { id: 13, name: "Research Paper Annotations",  status: "needs_review",  approvedAt: "Today, 11:25 AM",  wordCount: 520 },
  { id: 14, name: "Annexures",                   status: "pending",        wordCount: 240 },
];

const pipelineSteps = [
  { label: "Uploaded",   done: true },
  { label: "Processed",  done: true },
  { label: "Generated",  done: true },
  { label: "Reviewed",   done: false, active: true },
  { label: "Approved",   done: false },
];

const statusConfig: Record<SectionStatus, { icon: typeof CheckCircle2; color: string; bg: string; border: string; label: string }> = {
  approved:     { icon: CheckCircle2, color: "#34D399", bg: "#052E16", border: "1px solid #065F46", label: "Approved" },
  pending:      { icon: Clock,        color: "#94A3B8", bg: "#0D1117", border: "1px solid #2D3167", label: "Pending" },
  needs_review: { icon: XCircle,      color: "#FCD34D", bg: "#431407", border: "1px solid #92400E", label: "Needs Review" },
};

const courseData = {
  name: "Data Structures and Algorithms",
  code: "CS301",
  semester: "Semester 5",
  program: "B.Tech in Computer Engineering",
};

export function CourseDetailScreen() {
  const navigate = useNavigate();
  const { id } = useParams();
  const T = useTheme();
  const { user } = useAuth();
  const facultyName = user?.full_name ?? "Faculty Member";

  const approved   = sections.filter((s) => s.status === "approved").length;
  const needsReview = sections.filter((s) => s.status === "needs_review").length;
  const pending    = sections.filter((s) => s.status === "pending").length;

  const handleDownload = () => toast.success("Downloading AAP as DOCX…");
  const handleRegenerate = () => toast.info("Re-generating AAP sections…");
  const handleClone = () => toast.success(`Course ${courseData.code} cloned successfully`);

  return (
    <div className="h-full overflow-y-auto p-6" style={{ background: T.pageBg, transition: "background 200ms" }}>
      {/* Back + breadcrumb */}
      <button
        onClick={() => navigate("/dashboard")}
        className="flex items-center gap-2 text-sm mb-6 transition-colors hover:opacity-70"
        style={{ color: T.textSecondary }}
      >
        <ArrowLeft className="w-4 h-4" />
        Back to Dashboard
      </button>

      {/* Course header */}
      <div
        className="rounded-2xl p-6 mb-6"
        style={{
          ...T.cardStyle,
          borderRadius: 14,
          boxShadow: "0 4px 32px rgba(8,9,32,0.6), 0 0 0 1px #1E2050",
        }}
      >
        <div className="flex items-start justify-between mb-5">
          <div>
            <div className="flex items-center gap-3 mb-2">
              <span
                className="text-xs font-mono px-2.5 py-1 rounded-lg"
                style={{ background: "#1E1B4B", color: "#818CF8", border: "1px solid #3730A3" }}
              >
                {courseData.code}
              </span>
              <span
                className="text-xs px-2.5 py-1 rounded-full"
                style={{ background: "#431407", color: "#FCD34D", border: "1px solid #92400E" }}
              >
                In Review
              </span>
            </div>
            <h1 className="text-2xl font-bold mb-1" style={{ color: T.textPrimary }}>{courseData.name}</h1>
            <div className="flex items-center gap-4 text-xs" style={{ color: T.textSecondary }}>
              <span className="flex items-center gap-1.5"><User className="w-3.5 h-3.5" />{facultyName}</span>
              <span>{courseData.semester}</span>
              <span>{courseData.program}</span>
            </div>
          </div>

          {/* Action buttons */}
          <div className="flex items-center gap-2">
            <button
              onClick={handleClone}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm transition-all"
              style={{ border: `1px solid ${T.inputBorder}`, color: T.textSecondary, background: T.inputBg }}
              onMouseEnter={(e) => (e.currentTarget.style.borderColor = "#4F46E5")}
              onMouseLeave={(e) => (e.currentTarget.style.borderColor = T.inputBorder)}
            >
              <Copy className="w-4 h-4" />
              Clone
            </button>
            <button
              onClick={handleRegenerate}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm transition-all"
              style={{ border: `1px solid ${T.inputBorder}`, color: T.textSecondary, background: T.inputBg }}
              onMouseEnter={(e) => (e.currentTarget.style.borderColor = "#4F46E5")}
              onMouseLeave={(e) => (e.currentTarget.style.borderColor = T.inputBorder)}
            >
              <RefreshCw className="w-4 h-4" />
              Re-generate
            </button>
            <button
              onClick={() => navigate("/review")}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm transition-all"
              style={{ border: "1px solid #3730A3", color: "#818CF8", background: "#1E1B4B" }}
              onMouseEnter={(e) => (e.currentTarget.style.borderColor = "#4F46E5")}
              onMouseLeave={(e) => (e.currentTarget.style.borderColor = "#3730A3")}
            >
              <FileText className="w-4 h-4" />
              Continue Review
            </button>
            <button
              onClick={handleDownload}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm text-white transition-all"
              style={{ background: "#4F46E5" }}
              onMouseEnter={(e) => {
                (e.currentTarget as HTMLButtonElement).style.background = "#6366F1";
                (e.currentTarget as HTMLButtonElement).style.boxShadow = "0 0 20px rgba(79,70,229,0.4)";
              }}
              onMouseLeave={(e) => {
                (e.currentTarget as HTMLButtonElement).style.background = "#4F46E5";
                (e.currentTarget as HTMLButtonElement).style.boxShadow = "none";
              }}
            >
              <Download className="w-4 h-4" />
              Download
            </button>
          </div>
        </div>

        {/* Horizontal status timeline */}
        <div className="flex items-center">
          {pipelineSteps.map((step, i) => (
            <div key={step.label} className="flex items-center flex-1">
              <div className="flex flex-col items-center">
                <div
                  className="w-9 h-9 rounded-full flex items-center justify-center border-2 transition-all"
                  style={{
                    borderColor: step.done ? "#4F46E5" : step.active ? "#818CF8" : T.inputBorder,
                    background: step.done
                      ? "#4F46E5"
                      : step.active
                      ? "#818CF8"
                      : "transparent",
                  }}
                >
                  {step.done ? (
                    <CheckCircle2 className="w-4 h-4 text-white" />
                  ) : (
                    <span
                      className="text-xs font-semibold"
                      style={{ color: step.active ? "#fff" : T.textMuted }}
                    >
                      {i + 1}
                    </span>
                  )}
                </div>
                <span
                  className="mt-1.5 text-xs font-medium"
                  style={{
                    color: step.done ? "#4F46E5" : step.active ? "#818CF8" : T.textMuted,
                  }}
                >
                  {step.label}
                </span>
              </div>
              {i < pipelineSteps.length - 1 && (
                <div
                  className="flex-1 h-0.5 mx-3 -mt-4"
                  style={{ background: step.done ? "#4F46E5" : T.divider }}
                />
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Summary chips */}
      <div className="flex items-center gap-3 mb-5">
        <div
          className="flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium"
          style={{ background: "#052E16", color: "#34D399", border: "1px solid #065F46" }}
        >
          <CheckCircle2 className="w-3.5 h-3.5" />
          {approved} Approved
        </div>
        <div
          className="flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium"
          style={{ background: "#431407", color: "#FCD34D", border: "1px solid #92400E" }}
        >
          <XCircle className="w-3.5 h-3.5" />
          {needsReview} Needs Review
        </div>
        <div
          className="flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium"
          style={{ background: T.inputBg, color: T.textSecondary, border: `1px solid ${T.inputBorder}` }}
        >
          <Clock className="w-3.5 h-3.5" />
          {pending} Pending
        </div>
        <div className="ml-auto text-xs" style={{ color: T.textSecondary }}>
          {sections.length} total sections
        </div>
      </div>

      {/* Sections table */}
      <div
        className="rounded-2xl overflow-hidden"
        style={{
          ...T.cardStyle,
          borderRadius: 14,
          boxShadow: "0 4px 32px rgba(8,9,32,0.6), 0 0 0 1px #1E2050",
        }}
      >
        {/* Table header */}
        <div
          className="grid px-5 py-3 text-xs font-semibold uppercase tracking-wide border-b"
          style={{
            gridTemplateColumns: "2.5rem 1fr 8rem 10rem 10rem 6rem 2rem",
            color: T.textSecondary,
            borderColor: T.divider,
            background: T.inputBg,
          }}
        >
          <span>#</span>
          <span>Section Name</span>
          <span>Status</span>
          <span>Approved By</span>
          <span className="flex items-center gap-1"><Calendar className="w-3 h-3" />Timestamp</span>
          <span>Words</span>
          <span />
        </div>

        {/* Rows */}
        {sections.map((section, idx) => {
          const cfg = statusConfig[section.status];
          const Icon = cfg.icon;
          return (
            <div
              key={section.id}
              className="grid px-5 py-3.5 items-center border-b last:border-b-0 transition-colors cursor-pointer"
              style={{
                gridTemplateColumns: "2.5rem 1fr 8rem 10rem 10rem 6rem 2rem",
                borderColor: T.divider,
              }}
              onClick={() => navigate("/review")}
              onMouseEnter={(e) => (e.currentTarget.style.background = "rgba(79,70,229,0.04)")}
              onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
            >
              <span className="text-xs font-mono" style={{ color: T.textMuted }}>{String(idx + 1).padStart(2, "0")}</span>

              <span className="text-sm font-medium" style={{ color: T.textPrimary }}>{section.name}</span>

              <div>
                <span
                  className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full"
                  style={{ background: cfg.bg, color: cfg.color, border: cfg.border }}
                >
                  <Icon className="w-3 h-3" />
                  {cfg.label}
                </span>
              </div>

              <span className="text-xs" style={{ color: section.approvedBy ? T.textSecondary : T.inputBorder }}>
                {section.approvedBy ?? "—"}
              </span>

              <span className="text-xs" style={{ color: section.approvedAt ? T.textSecondary : T.inputBorder }}>
                {section.approvedAt ?? "—"}
              </span>

              <span className="text-xs" style={{ color: T.textSecondary }}>
                {section.wordCount.toLocaleString()} w
              </span>

              <ChevronRight className="w-4 h-4" style={{ color: T.inputBorder }} />
            </div>
          );
        })}
      </div>
    </div>
  );
}
