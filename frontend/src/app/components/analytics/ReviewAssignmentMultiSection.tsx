import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowUpRight, CheckCircle2, Clock, FileCheck2, MessageSquare, Users, XCircle } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import type {
  AnalyticsAssignmentBatch,
  AnalyticsCourseSummary,
  AnalyticsReviewProgress,
} from "../../lib/api";
import { AnalyticsChartCard, type CsvColumn } from "./AnalyticsChartCard";

interface ReviewAssignmentMultiSectionProps {
  reviewProgress: AnalyticsReviewProgress;
  assignmentBatches: AnalyticsAssignmentBatch[];
  courses: AnalyticsCourseSummary[];
  selectedCourseId: string;
  reviewHeadline: string;
  assignHeadline: string;
  comparisonHeadline: string;
  onSelectCourse: (courseId: string) => void;
}

export function ReviewAssignmentMultiSection({
  reviewProgress,
  assignmentBatches,
  courses,
  selectedCourseId,
  reviewHeadline,
  assignHeadline,
  comparisonHeadline,
  onSelectCourse,
}: ReviewAssignmentMultiSectionProps) {
  const T = useTheme();
  const [selectedBatchId, setSelectedBatchId] = useState<string>("");
  const [sortMetric, setSortMetric] = useState<
    "health_score" | "co_coverage_pct" | "verified_resources_pct" | "approved_sections_pct"
  >("health_score");

  useEffect(() => {
    if (assignmentBatches.length > 0 && !assignmentBatches.some((b) => b.id === selectedBatchId)) {
      setSelectedBatchId(assignmentBatches[0].id);
    } else if (assignmentBatches.length === 0) {
      setSelectedBatchId("");
    }
  }, [assignmentBatches, selectedBatchId]);

  const activeBatch = useMemo(
    () => assignmentBatches.find((b) => b.id === selectedBatchId) || assignmentBatches[0] || null,
    [assignmentBatches, selectedBatchId]
  );

  // Review CSV
  const revCsvCols: CsvColumn[] = [
    { key: "label", label: "Document" },
    { key: "approved", label: "Approved Sections" },
    { key: "total", label: "Total Sections" },
    { key: "pct", label: "Approval %" },
  ];
  const revCsvRows = useMemo(
    () =>
      reviewProgress.section_approval_by_doc.map((d) => ({
        label: d.label,
        approved: d.approved,
        total: d.total,
        pct: d.total > 0 ? `${Math.round((d.approved / d.total) * 100)}%` : "0%",
      })),
    [reviewProgress.section_approval_by_doc]
  );

  // Assignment CSV
  const assignCsvCols: CsvColumn[] = [
    { key: "group", label: "Dimension / Division" },
    { key: "item", label: "Value" },
    { key: "count", label: "Students" },
  ];
  const assignCsvRows = useMemo(() => {
    if (!activeBatch) return [];
    const rows: Array<{ group: string; item: string; count: number }> = [];
    for (const d of activeBatch.divisions) {
      rows.push({ group: "Division", item: d.name, count: d.count });
    }
    for (const dim of activeBatch.dimensions) {
      for (const v of dim.values) {
        rows.push({ group: dim.name, item: v.value, count: v.count });
      }
    }
    return rows;
  }, [activeBatch]);

  // Multi-course sorted list
  const sortedCourses = useMemo(
    () => [...courses].sort((a, b) => (b[sortMetric] || 0) - (a[sortMetric] || 0)),
    [courses, sortMetric]
  );

  const multiCsvCols: CsvColumn[] = [
    { key: "course_code", label: "Code" },
    { key: "course_name", label: "Course Title" },
    { key: "semester", label: "Sem" },
    { key: "health_score", label: "Readiness %" },
    { key: "co_coverage_pct", label: "CO Coverage %" },
    { key: "verified_resources_pct", label: "Verified Resources %" },
    { key: "approved_sections_pct", label: "Approved Sections %" },
    { key: "open_comments", label: "Open Comments" },
  ];

  const statusTone = (st: string) => {
    const s = st.toLowerCase();
    if (s === "approved") return T.status.success;
    if (s === "changes_requested" || s === "rejected") return T.status.danger;
    if (s === "submitted" || s === "in_review") return T.status.info;
    return T.status.neutral;
  };

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {/* (g) Review Progress & Mentor Comment Heat Strip */}
        <AnalyticsChartCard
          id="analytics-review"
          title="Where do documents stand in internal approval and mentor review?"
          headline={reviewHeadline}
          howToRead="Top bars show approved sections per document; lower badges track submitted review versions, time in status, and open comments by section."
          csvFilename="review-progress.csv"
          csvColumns={revCsvCols}
          csvRows={revCsvRows}
          tableCaption="Document approval progress and review submissions"
        >
          <div className="space-y-4">
            {/* Document Section Approval Bars */}
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={reviewProgress.section_approval_by_doc.map((d) => ({
                    ...d,
                    pct: d.total > 0 ? Math.round((d.approved / d.total) * 100) : 0,
                  }))}
                  layout="vertical"
                  margin={{ top: 4, right: 32, left: 10, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke={T.divider} horizontal={false} />
                  <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fill: T.textMuted, fontSize: 11 }} stroke={T.border} />
                  <YAxis type="category" dataKey="label" width={130} interval={0} tick={{ fill: T.textSecondary, fontSize: 10 }} stroke={T.border} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: T.tooltipBg,
                      borderColor: T.tooltipBorder,
                      color: T.text,
                      fontSize: "12px",
                      borderRadius: "8px",
                    }}
                    formatter={(_, __, item) => {
                      const p = item?.payload;
                      return [`${p?.approved ?? 0} of ${p?.total ?? 0} sections (${p?.pct ?? 0}%)`, "Approved"];
                    }}
                  />
                  <Bar dataKey="pct" name="Approved %" fill={T.accent} radius={[0, 4, 4, 0]} barSize={15} />
                </BarChart>
              </ResponsiveContainer>
            </div>

            {/* Submissions & Version Timeline */}
            {reviewProgress.submissions.length > 0 ? (
              <div className="space-y-2">
                <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                  <FileCheck2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Mentor Review Versions ({reviewProgress.submissions.length})</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {reviewProgress.submissions.slice(0, 6).map((sub) => {
                    const tone = statusTone(sub.status);
                    return (
                      <div
                        key={sub.id}
                        className="p-2.5 rounded-lg border flex items-center justify-between gap-2 text-xs"
                        style={{ background: T.surfaceSunken, borderColor: T.border }}
                      >
                        <div className="min-w-0">
                          <div className="font-semibold truncate" style={{ color: T.text }}>
                            {sub.document_label} • v{sub.version_no}
                          </div>
                          <div className="flex items-center gap-1 text-[11px]" style={{ color: T.textMuted }}>
                            <Clock className="w-3 h-3" aria-hidden="true" />
                            <span>{sub.hours_in_status}h in stage</span>
                          </div>
                        </div>
                        <span
                          className="px-2 py-0.5 rounded-full text-[11px] font-semibold border whitespace-nowrap"
                          style={{
                            background: tone.bg,
                            borderColor: tone.border,
                            color: tone.text,
                          }}
                        >
                          {sub.status.replace(/_/g, " ")}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div
                className="p-3 rounded-lg border text-xs"
                style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
              >
                No Mentor Review submissions logged yet for this course. Submit approved documents in &ldquo;Send for Review&rdquo; to track review rounds here.
              </div>
            )}

            {/* Comment Heat Strip */}
            {reviewProgress.comment_heat_strip.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                  <MessageSquare className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Section Comment Heat Strip</span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {reviewProgress.comment_heat_strip.slice(0, 8).map((c) => {
                    const hasOpen = c.open_comments > 0;
                    return (
                      <span
                        key={c.section_key}
                        className="px-2 py-1 rounded-md border text-[11px] font-medium inline-flex items-center gap-1"
                        style={{
                          background: hasOpen ? T.status.warning.bg : T.status.success.bg,
                          borderColor: hasOpen ? T.status.warning.border : T.status.success.border,
                          color: hasOpen ? T.status.warning.text : T.status.success.text,
                        }}
                      >
                        <span>{c.section_key}</span>
                        <span className="font-bold">{c.open_comments} open / {c.total_comments}</span>
                      </span>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </AnalyticsChartCard>

        {/* (h) Assignment Batch Analytics */}
        <AnalyticsChartCard
          id="analytics-assignments"
          title="Are personalised student assignments balanced and evenly loaded?"
          headline={assignHeadline}
          howToRead="Shows per-division cohort headcounts, personalised word-count spread, and value frequency across dimensions to spot uneven duplicates."
          csvFilename="assignment-analytics.csv"
          csvColumns={assignCsvCols}
          csvRows={assignCsvRows}
          tableCaption="Assignment cohort distribution and personalised dimension balance"
          extraControls={
            assignmentBatches.length > 1 ? (
              <select
                aria-label="Select assignment batch"
                value={selectedBatchId}
                onChange={(e) => setSelectedBatchId(e.target.value)}
                className="px-2 py-1 rounded-lg border text-xs font-medium cursor-pointer"
                style={{
                  background: T.inputBg,
                  borderColor: T.inputBorder,
                  color: T.inputColor,
                }}
              >
                {assignmentBatches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.title.slice(0, 32)} ({b.total_students})
                  </option>
                ))}
              </select>
            ) : null
          }
        >
          {!activeBatch ? (
            <div
              className="py-12 text-center text-xs rounded-lg border space-y-1"
              style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
            >
              <div className="font-semibold" style={{ color: T.textSecondary }}>
                No assignment batches created yet
              </div>
              <p>Create a batch in Assignment Generator to inspect cohort spread, dimension balance, and validation gates.</p>
            </div>
          ) : (
            <div className="space-y-4">
              {/* Batch KPI Pills */}
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span
                  className="px-2.5 py-1 rounded-full border font-semibold inline-flex items-center gap-1"
                  style={{
                    background: activeBatch.overall_ready ? T.status.success.bg : T.status.warning.bg,
                    borderColor: activeBatch.overall_ready ? T.status.success.border : T.status.warning.border,
                    color: activeBatch.overall_ready ? T.status.success.text : T.status.warning.text,
                  }}
                >
                  {activeBatch.overall_ready ? (
                    <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  {activeBatch.overall_ready ? "Validated Ready" : activeBatch.status}
                </span>

                <span
                  className="px-2.5 py-1 rounded-full border inline-flex items-center gap-1 font-medium"
                  style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                >
                  <Users className="w-3.5 h-3.5" style={{ color: T.accent }} aria-hidden="true" />
                  {activeBatch.total_students} students ({activeBatch.divisions.length} div)
                </span>

                {activeBatch.min_neighbor_diff != null && (
                  <span
                    className="px-2.5 py-1 rounded-full border font-medium"
                    style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textSecondary }}
                  >
                    Min neighbor diff: {activeBatch.min_neighbor_diff}
                  </span>
                )}
              </div>

              {/* Divisions + Word Count Histogram */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="rounded-lg border p-3" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                  <div className="text-xs font-semibold mb-2" style={{ color: T.textSecondary }}>
                    Division Cohort Sizes
                  </div>
                  <div className="h-32 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={activeBatch.divisions} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke={T.divider} vertical={false} />
                        <XAxis dataKey="name" tick={{ fill: T.textMuted, fontSize: 10 }} stroke={T.border} />
                        <YAxis allowDecimals={false} tick={{ fill: T.textMuted, fontSize: 10 }} stroke={T.border} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: T.tooltipBg,
                            borderColor: T.tooltipBorder,
                            color: T.text,
                            fontSize: "12px",
                            borderRadius: "8px",
                          }}
                        />
                        <Bar dataKey="count" name="Students" fill={T.accent} radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="rounded-lg border p-3" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                  <div className="text-xs font-semibold mb-2" style={{ color: T.textSecondary }}>
                    Word Count Workload Histogram
                  </div>
                  {activeBatch.word_histogram.length > 0 ? (
                    <div className="h-32 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={activeBatch.word_histogram} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke={T.divider} vertical={false} />
                          <XAxis dataKey="bucket" tick={{ fill: T.textMuted, fontSize: 10 }} stroke={T.border} />
                          <YAxis allowDecimals={false} tick={{ fill: T.textMuted, fontSize: 10 }} stroke={T.border} />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: T.tooltipBg,
                              borderColor: T.tooltipBorder,
                              color: T.text,
                              fontSize: "12px",
                              borderRadius: "8px",
                            }}
                          />
                          <Bar dataKey="count" name="Students" fill={T.status.info.text} radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <div className="h-32 flex items-center justify-center text-xs" style={{ color: T.textMuted }}>
                      Word counts available after student generation completes.
                    </div>
                  )}
                </div>
              </div>

              {/* Personalised Dimension Value Balance */}
              {activeBatch.dimensions.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold" style={{ color: T.textSecondary }}>
                    Personalised Dimension Balance (top values per dimension)
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {activeBatch.dimensions.slice(0, 4).map((dim) => {
                      const maxCnt = Math.max(1, ...dim.values.map((v) => v.count));
                      return (
                        <div
                          key={dim.name}
                          className="p-2.5 rounded-lg border space-y-1.5"
                          style={{ background: T.surfaceSunken, borderColor: T.border }}
                        >
                          <div className="flex items-center justify-between text-xs font-semibold" style={{ color: T.text }}>
                            <span className="truncate">{dim.name}</span>
                            <span style={{ color: T.textMuted }}>{dim.unique_count} values</span>
                          </div>
                          {dim.values.slice(0, 4).map((v) => (
                            <div key={v.value} className="space-y-0.5 text-[11px]">
                              <div className="flex items-center justify-between gap-2">
                                <span className="truncate" style={{ color: T.textSecondary }}>{v.value}</span>
                                <span className="tabular-nums font-medium" style={{ color: T.text }}>{v.count}</span>
                              </div>
                              <div className="h-1.5 rounded-full overflow-hidden" style={{ background: T.border }}>
                                <div
                                  className="h-full rounded-full"
                                  style={{
                                    width: `${Math.round((v.count / maxCnt) * 100)}%`,
                                    background: T.accent,
                                  }}
                                />
                              </div>
                            </div>
                          ))}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </AnalyticsChartCard>
      </div>

      {/* (i) Multi-Course Comparison Small Multiples (shown when >= 2 courses) */}
      {courses.length >= 2 && (
        <AnalyticsChartCard
          id="analytics-comparison"
          title="How does this course compare across your portfolio?"
          headline={comparisonHeadline}
          howToRead="Small multiples compare CO Coverage, Verified Resources, Section Approvals, and Overall Readiness across courses. Click any card to inspect that course."
          csvFilename="portfolio-comparison.csv"
          csvColumns={multiCsvCols}
          csvRows={sortedCourses.map((c) => ({
            course_code: c.course_code,
            course_name: c.course_name,
            semester: c.semester,
            health_score: c.health_score,
            co_coverage_pct: c.co_coverage_pct,
            verified_resources_pct: c.verified_resources_pct,
            approved_sections_pct: c.approved_sections_pct,
            open_comments: c.open_comments,
          }))}
          tableCaption="Multi-course comparative readiness summary"
          extraControls={
            <label className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textSecondary }}>
              <span>Sort:</span>
              <select
                aria-label="Sort courses by metric"
                value={sortMetric}
                onChange={(e) => setSortMetric(e.target.value as typeof sortMetric)}
                className="px-2 py-1 rounded-lg border text-xs font-medium cursor-pointer"
                style={{
                  background: T.inputBg,
                  borderColor: T.inputBorder,
                  color: T.inputColor,
                }}
              >
                <option value="health_score">Overall Readiness</option>
                <option value="co_coverage_pct">CO Coverage %</option>
                <option value="verified_resources_pct">Verified Resources %</option>
                <option value="approved_sections_pct">Approved Sections %</option>
              </select>
            </label>
          }
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
            {sortedCourses.map((c) => {
              const isSelected = c.id === selectedCourseId;
              const bars = [
                { label: "CO", val: c.co_coverage_pct, color: T.accent },
                { label: "Res", val: c.verified_resources_pct, color: T.status.info.text },
                { label: "Appr", val: c.approved_sections_pct, color: T.status.success.text },
              ];
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => onSelectCourse(c.id)}
                  aria-pressed={isSelected}
                  className="text-left rounded-xl border p-3.5 space-y-2.5 cursor-pointer transition-colors"
                  style={{
                    background: isSelected ? T.navActiveBg : T.surfaceSunken,
                    borderColor: isSelected ? T.accent : T.border,
                    outline: isSelected ? `2px solid ${T.accent}` : "none",
                  }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs font-bold" style={{ color: T.textAccent }}>
                          {c.course_code}
                        </span>
                        <span className="text-[11px]" style={{ color: T.textMuted }}>
                          Sem {c.semester}
                        </span>
                      </div>
                      <div className="text-xs font-semibold truncate mt-0.5" style={{ color: T.text }}>
                        {c.course_name}
                      </div>
                    </div>
                    <span
                      className="px-2 py-0.5 rounded-full text-xs font-bold tabular-nums inline-flex items-center gap-0.5 shrink-0"
                      style={{
                        background: T.surface,
                        border: `1px solid ${T.border}`,
                        color: T.text,
                      }}
                    >
                      {Math.round(c.health_score)}%
                      <ArrowUpRight className="w-3 h-3" style={{ color: T.accent }} aria-hidden="true" />
                    </span>
                  </div>

                  {/* Mini 3-metric comparison bars */}
                  <div className="space-y-1">
                    {bars.map((b) => (
                      <div key={b.label} className="flex items-center gap-2 text-[11px]">
                        <span className="w-8 font-medium" style={{ color: T.textMuted }}>
                          {b.label}
                        </span>
                        <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: T.border }}>
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${Math.min(100, Math.round(b.val))}%`, background: b.color }}
                          />
                        </div>
                        <span className="w-9 text-right tabular-nums font-semibold" style={{ color: T.textSecondary }}>
                          {Math.round(b.val)}%
                        </span>
                      </div>
                    ))}
                  </div>

                  {/* Artifact Presence Tags */}
                  <div className="flex flex-wrap items-center gap-1 pt-0.5 text-[10px]">
                    {c.has_mappings && (
                      <span className="px-1.5 py-0.5 rounded border" style={{ background: T.surface, borderColor: T.border, color: T.textSecondary }}>
                        Map
                      </span>
                    )}
                    {c.has_qp && (
                      <span className="px-1.5 py-0.5 rounded border" style={{ background: T.status.info.bg, borderColor: T.status.info.border, color: T.status.info.text }}>
                        QP
                      </span>
                    )}
                    {c.has_batches && (
                      <span className="px-1.5 py-0.5 rounded border" style={{ background: T.status.success.bg, borderColor: T.status.success.border, color: T.status.success.text }}>
                        {c.batch_count} Batch
                      </span>
                    )}
                    {c.open_comments > 0 && (
                      <span className="px-1.5 py-0.5 rounded border" style={{ background: T.status.warning.bg, borderColor: T.status.warning.border, color: T.status.warning.text }}>
                        {c.open_comments} Open
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </AnalyticsChartCard>
      )}
    </div>
  );
}
