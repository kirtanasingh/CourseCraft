import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import {
  AlertCircle,
  BookOpen,
  FilterX,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { analyticsApi, type AnalyticsWorkspaceResponse } from "../lib/api";
import { Skeleton } from "../components/ui/skeleton";
import { CourseHealthStrip } from "../components/analytics/CourseHealthStrip";
import { CoPoMatrixSection } from "../components/analytics/CoPoMatrixSection";
import { BloomCoverageSection } from "../components/analytics/BloomCoverageSection";
import { HoursResourcesSection } from "../components/analytics/HoursResourcesSection";
import { ReviewAssignmentMultiSection } from "../components/analytics/ReviewAssignmentMultiSection";

type DocFocusFilter = "all" | "mappings" | "bloom" | "resources" | "review" | "assignments";

export function AnalyticsScreen() {
  const T = useTheme();
  const navigate = useNavigate();

  const [courseId, setCourseId] = useState<string>("");
  const [semester, setSemester] = useState<string>("all");
  const [docFocus, setDocFocus] = useState<DocFocusFilter>("all");

  // Interactive cross-filters across all charts
  const [selectedCo, setSelectedCo] = useState<string | null>(null);
  const [selectedModuleNo, setSelectedModuleNo] = useState<number | null>(null);

  const [data, setData] = useState<AnalyticsWorkspaceResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchWorkspace = useCallback(
    async (opts?: { cid?: string; sem?: string; df?: DocFocusFilter }) => {
      const targetCid = opts?.cid !== undefined ? opts.cid : courseId;
      const targetSem = opts?.sem !== undefined ? opts.sem : semester;
      const targetDf = opts?.df !== undefined ? opts.df : docFocus;

      setLoading(true);
      setError(null);
      try {
        const res = await analyticsApi.getWorkspace({
          course_id: targetCid || null,
          semester: targetSem || "all",
          doc_type: targetDf || "all",
          scope: "faculty",
        });
        setData(res);
        if (res.selected_course?.id && !targetCid) {
          setCourseId(res.selected_course.id);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load curriculum analytics");
      } finally {
        setLoading(false);
      }
    },
    [courseId, semester, docFocus]
  );

  useEffect(() => {
    void fetchWorkspace();
  }, [fetchWorkspace]);

  const handleCourseChange = (newId: string) => {
    setSelectedCo(null);
    setSelectedModuleNo(null);
    setCourseId(newId);
  };

  const handleSemesterChange = (newSem: string) => {
    setSelectedCo(null);
    setSelectedModuleNo(null);
    setCourseId("");
    setSemester(newSem);
  };

  const insights = data?.insights || {};
  const showSection = (key: DocFocusFilter) => docFocus === "all" || docFocus === key;

  return (
    <div className="cc-page-scroll">
      <div className="cc-page-container space-y-6">
        {/* Standardized Page Header + Global Filter Bar */}
        <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1
                className="text-2xl font-semibold tracking-tight"
                style={{ color: T.text }}
              >
                Curriculum Analytics
              </h1>
              {data?.selected_course && (
                <span
                  className="px-2.5 py-0.5 rounded-full text-xs font-semibold border"
                  style={{
                    background: T.navActiveBg,
                    borderColor: T.accentBorder,
                    color: T.textAccent,
                  }}
                >
                  {data.selected_course.course_code}
                </span>
              )}
            </div>
            <p className="text-sm" style={{ color: T.textSecondary }}>
              Interactive evidence from CO–PO mappings, Bloom&apos;s audits, resource verification, reviews, and personalised assignments.
            </p>
          </div>

          {/* Global Filter Controls */}
          <div className="flex flex-wrap items-center gap-2.5">
            {data && !data.empty && (
              <>
                <label className="inline-flex items-center gap-1.5 text-xs">
                  <span className="sr-only">Filter by course</span>
                  <select
                    aria-label="Filter by course"
                    value={data.selected_course?.id || courseId}
                    onChange={(e) => handleCourseChange(e.target.value)}
                    className="h-9 px-3 rounded-lg border text-xs font-medium cursor-pointer max-w-[260px]"
                    style={{
                      background: T.inputBg,
                      borderColor: T.inputBorder,
                      color: T.inputColor,
                    }}
                  >
                    {data.courses.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.course_code} — {c.course_name} (Sem {c.semester})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 text-xs">
                  <span className="sr-only">Filter by semester</span>
                  <select
                    aria-label="Filter by semester"
                    value={semester}
                    onChange={(e) => handleSemesterChange(e.target.value)}
                    className="h-9 px-3 rounded-lg border text-xs font-medium cursor-pointer"
                    style={{
                      background: T.inputBg,
                      borderColor: T.inputBorder,
                      color: T.inputColor,
                    }}
                  >
                    <option value="all">All Semesters</option>
                    {data.semesters.map((sem) => (
                      <option key={sem} value={sem}>
                        Semester {sem}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 text-xs">
                  <SlidersHorizontal className="w-3.5 h-3.5 hidden sm:inline" style={{ color: T.textMuted }} aria-hidden="true" />
                  <select
                    aria-label="Filter by focus area"
                    value={docFocus}
                    onChange={(e) => setDocFocus(e.target.value as DocFocusFilter)}
                    className="h-9 px-3 rounded-lg border text-xs font-medium cursor-pointer"
                    style={{
                      background: T.inputBg,
                      borderColor: T.inputBorder,
                      color: T.inputColor,
                    }}
                  >
                    <option value="all">All Analytics Views</option>
                    <option value="mappings">CO–PO &amp; Syllabus Flow</option>
                    <option value="bloom">Bloom&apos;s &amp; Coverage Matrix</option>
                    <option value="resources">Hours &amp; Section 4 Audit</option>
                    <option value="review">Mentor Review Progress</option>
                    <option value="assignments">Assignment Batch Balance</option>
                  </select>
                </label>
              </>
            )}

            <button
              type="button"
              onClick={() => void fetchWorkspace()}
              disabled={loading}
              aria-label="Refresh analytics data"
              className="h-9 px-3 rounded-lg border inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer"
              style={{
                background: T.surface,
                borderColor: T.border,
                color: T.textSecondary,
              }}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              <span>Refresh</span>
            </button>
          </div>
        </header>

        {/* Active Cross-Filter Banner */}
        {(selectedCo || selectedModuleNo != null) && (
          <div
            className="px-4 py-2.5 rounded-xl border flex flex-wrap items-center justify-between gap-3 text-xs"
            style={{
              background: T.status.info.bg,
              borderColor: T.status.info.border,
              color: T.status.info.text,
            }}
          >
            <div className="flex flex-wrap items-center gap-2 font-medium">
              <Sparkles className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                Cross-filtering workspace by:
                {selectedCo ? ` ${selectedCo}` : ""}
                {selectedCo && selectedModuleNo != null ? " •" : ""}
                {selectedModuleNo != null ? ` Module ${selectedModuleNo}` : ""}
              </span>
            </div>
            <button
              type="button"
              onClick={() => {
                setSelectedCo(null);
                setSelectedModuleNo(null);
              }}
              className="px-2.5 py-1 rounded-lg border font-semibold inline-flex items-center gap-1 cursor-pointer"
              style={{
                background: T.surface,
                borderColor: T.status.info.border,
                color: T.text,
              }}
            >
              <FilterX className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Clear filter</span>
            </button>
          </div>
        )}

        {/* Loading Skeleton */}
        {loading && !data ? (
          <div className="space-y-6" aria-busy="true" aria-label="Loading analytics charts">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-28 w-full rounded-xl" />
              ))}
            </div>
            <Skeleton className="h-80 w-full rounded-xl" />
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
              <Skeleton className="h-80 w-full rounded-xl" />
              <Skeleton className="h-80 w-full rounded-xl" />
            </div>
          </div>
        ) : error ? (
          <div
            className="p-6 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-4"
            style={{
              background: T.status.danger.bg,
              borderColor: T.status.danger.border,
              color: T.status.danger.text,
            }}
            role="alert"
          >
            <div className="flex items-start gap-3">
              <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="space-y-1 text-sm">
                <div className="font-semibold">Unable to load analytics workspace</div>
                <div className="text-xs">{error}</div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => void fetchWorkspace()}
              className="px-4 py-2 rounded-lg border text-xs font-semibold cursor-pointer shrink-0"
              style={{
                background: T.surface,
                borderColor: T.status.danger.border,
                color: T.text,
              }}
            >
              Try again
            </button>
          </div>
        ) : !data || data.empty ? (
          <div
            className="p-10 rounded-xl border text-center space-y-3"
            style={{ background: T.surface, borderColor: T.border }}
          >
            <div
              className="w-12 h-12 rounded-xl mx-auto flex items-center justify-center border"
              style={{ background: T.surfaceSunken, borderColor: T.border }}
            >
              <BookOpen className="w-6 h-6" style={{ color: T.accent }} aria-hidden="true" />
            </div>
            <h2 className="text-base font-semibold" style={{ color: T.text }}>
              No courses found for the selected filter
            </h2>
            <p className="text-xs max-w-md mx-auto" style={{ color: T.textSecondary }}>
              Upload a course syllabus or switch the semester filter to view computed CO–PO mappings, Bloom&apos;s audits, resource quality, and assignment batch analytics.
            </p>
            <div className="pt-2 flex flex-wrap justify-center gap-2">
              {semester !== "all" && (
                <button
                  type="button"
                  onClick={() => handleSemesterChange("all")}
                  className="px-4 py-2 rounded-lg border text-xs font-semibold cursor-pointer"
                  style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                >
                  Reset semester filter
                </button>
              )}
              <button
                type="button"
                onClick={() => navigate("/upload")}
                className="px-4 py-2 rounded-lg text-xs font-semibold cursor-pointer"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Upload a Syllabus
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-6">
            {/* (a) Course Health Overview Strip */}
            {data.health_strip && (
              <CourseHealthStrip
                health={data.health_strip}
                headline={insights.health || ""}
              />
            )}

            {/* (b) CO-PO/PSO Heatmap + Sankey Flow */}
            {showSection("mappings") && data.co_po_matrix && (
              <CoPoMatrixSection
                matrix={data.co_po_matrix}
                headline={insights.co_po || ""}
                selectedCo={selectedCo}
                onSelectCo={setSelectedCo}
              />
            )}

            {/* (c) Bloom's Target vs Actual & (e) Assessment Coverage Matrix / Sankey */}
            {(showSection("bloom") || showSection("mappings")) &&
              data.bloom_analytics &&
              data.assessment_coverage && (
                <BloomCoverageSection
                  bloom={data.bloom_analytics}
                  coverage={data.assessment_coverage}
                  bloomHeadline={insights.bloom || ""}
                  coverageHeadline={insights.coverage || ""}
                  selectedCo={selectedCo}
                  selectedModuleNo={selectedModuleNo}
                  onSelectCo={setSelectedCo}
                  onSelectModuleNo={setSelectedModuleNo}
                />
              )}

            {/* (d) Module Hours / Weightage & (f) AAP Section 4 Resource Quality */}
            {showSection("resources") &&
              data.hours_and_weightage &&
              data.resource_quality && (
                <HoursResourcesSection
                  hoursWeightage={data.hours_and_weightage}
                  resourceQuality={data.resource_quality}
                  hoursHeadline={insights.hours || ""}
                  resourcesHeadline={insights.resources || ""}
                  selectedCo={selectedCo}
                  selectedModuleNo={selectedModuleNo}
                  onSelectModuleNo={setSelectedModuleNo}
                  onSelectCo={setSelectedCo}
                />
              )}

            {/* (g) Review Progress, (h) Assignment Batches & (i) Portfolio Small Multiples */}
            {(showSection("review") || showSection("assignments") || docFocus === "all") &&
              data.review_progress &&
              data.assignment_analytics && (
                <ReviewAssignmentMultiSection
                  reviewProgress={data.review_progress}
                  assignmentBatches={data.assignment_analytics.batches}
                  courses={data.multi_course_comparison || data.courses}
                  selectedCourseId={data.selected_course?.id || ""}
                  reviewHeadline={insights.review || ""}
                  assignHeadline={insights.assignments || ""}
                  comparisonHeadline={insights.comparison || ""}
                  onSelectCourse={handleCourseChange}
                />
              )}

            {/* Single-source-of-truth Footer */}
            <footer
              className="pt-2 pb-4 border-t flex flex-wrap items-center justify-between gap-2 text-xs"
              style={{ borderColor: T.divider, color: T.textMuted }}
            >
              <span>
                Showing real DB artifacts for {data.selected_course?.course_code} ({data.selected_course?.course_name})
              </span>
              <span className="tabular-nums">
                Snapshot hash {data.content_hash || "live"} • {data.cached ? "Cached" : "Computed"} in {data.timing_ms}ms
              </span>
            </footer>
          </div>
        )}
      </div>
    </div>
  );
}

export default AnalyticsScreen;
