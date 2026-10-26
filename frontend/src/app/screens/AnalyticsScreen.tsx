import { useState, useEffect, useCallback } from "react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
} from "recharts";
import { useTheme } from "../context/ThemeContext";
import {
  BarChart2, ShieldCheck, Target, Star, BookOpen,
  ChevronDown, AlertTriangle, Clock, RefreshCw,
  CheckCircle2, ArrowRight, FolderPlus
} from "lucide-react";
import { analyticsApi, AnalyticsDashboardResponse } from "../lib/api";

const BLOOM_COLORS = ["#4F46E5", "#5B52E8", "#6A61EB", "#7A70EE", "#8A80F1", "#818CF8"]; // color-ok: chart spectrum tokens

const ICON_MAP: Record<string, any> = {
  bar_chart: BarChart2,
  shield_check: ShieldCheck,
  target: Target,
  star: Star,
  book_open: BookOpen,
};

export function AnalyticsScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const TOOLTIP_STYLE = { backgroundColor: T.tooltipBg, border: `1px solid ${T.tooltipBorder}`, borderRadius: 8 };

  const [range, setRange] = useState("This Semester");
  const [data, setData] = useState<AnalyticsDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchDashboard = useCallback(async (isBackground = false) => {
    try {
      if (!isBackground) setLoading(true);
      else setRefreshing(true);
      setError(null);
      const res = await analyticsApi.getDashboard(range);
      setData(res);
    } catch (err: any) {
      if (!isBackground) {
        setError(err.message || "Failed to load faculty analytics");
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [range]);

  // Initial fetch and fetch on range change
  useEffect(() => {
    fetchDashboard(false);
  }, [fetchDashboard]);

  // Polling every 45s
  useEffect(() => {
    const timer = setInterval(() => {
      fetchDashboard(true);
    }, 45000);
    return () => clearInterval(timer);
  }, [fetchDashboard]);

  return (
    <div className="h-full overflow-auto" style={{ background: T.pageBg, transition: "background 200ms" }}>
      <div className="p-8 max-w-7xl mx-auto">

        {/* Page header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>Faculty Analytics</h1>
              {refreshing && <RefreshCw className="w-4 h-4 animate-spin" style={{ color: T.accent }} />}
            </div>
            <p className="text-sm mt-0.5" style={{ color: T.textSecondary }}>
              Comprehensive real-time analysis of your course dossiers, outcomes, and audit readiness
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={range}
              onChange={(e) => setRange(e.target.value)}
              className="px-3 py-2 rounded-xl text-sm font-medium border transition-colors cursor-pointer outline-none"
              style={{
                borderColor: T.border,
                color: T.textPrimary,
                background: T.inputBg || T.pageBg,
                colorScheme: T.isDark ? "dark" : "light",
              }}
            >
              <option value="This Semester" style={{ backgroundColor: T.surface, color: T.text }}>This Semester</option>
              <option value="Last 30 Days" style={{ backgroundColor: T.surface, color: T.text }}>Last 30 Days</option>
              <option value="All Time" style={{ backgroundColor: T.surface, color: T.text }}>All Time</option>
            </select>
            <button
              onClick={() => fetchDashboard(false)}
              className="p-2 rounded-xl border transition-colors"
              style={{ borderColor: T.border, color: T.textSecondary, background: T.surfaceSunken }}
              title="Refresh now"
            >
              <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>

        {/* Loading Skeleton */}
        {loading && !data && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="h-32 rounded-2xl animate-pulse" style={{ background: T.divider }} />
              ))}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              <div className="h-72 rounded-2xl animate-pulse" style={{ background: T.divider }} />
              <div className="h-72 rounded-2xl animate-pulse" style={{ background: T.divider }} />
            </div>
          </div>
        )}

        {/* Error State */}
        {error && !loading && (
          <div
            className="p-6 rounded-2xl border mb-6 flex items-center justify-between"
            style={{ background: T.status.danger.bg, borderColor: T.status.danger.border }}
          >
            <div className="flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 flex-shrink-0" style={{ color: T.status.danger.text }} />
              <p className="text-sm font-medium" style={{ color: T.status.danger.text }}>{error}</p>
            </div>
            <button
              onClick={() => fetchDashboard(false)}
              className="px-4 py-1.5 text-xs font-medium rounded-lg border transition-all"
              style={{ background: T.surfaceSunken, color: T.status.danger.text, borderColor: T.status.danger.border }}
            >
              Retry
            </button>
          </div>
        )}

        {/* Empty State Banner (if account has 0 courses) */}
        {data && data.empty && (
          <div
            className="p-8 rounded-2xl mb-8 border text-center"
            style={{ ...CARD, background: T.status.info.bg, borderColor: T.status.info.border }}
          >
            <FolderPlus className="w-12 h-12 mx-auto mb-3" style={{ color: T.accent }} />
            <h2 className="text-lg font-semibold mb-1" style={{ color: T.textPrimary }}>No Course Data Yet</h2>
            <p className="text-sm max-w-md mx-auto mb-5" style={{ color: T.textSecondary }}>
              Upload your course syllabus and marking scheme to unlock autonomous dossier generation, Bloom analytics, and NBA compliance tracking.
            </p>
            <a
              href="/"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl font-medium text-sm transition-all shadow-sm"
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              Go to Courses <ArrowRight className="w-4 h-4" />
            </a>
          </div>
        )}

        {data && (
          <>
            {/* KPI Cards */}
            <div className="grid grid-cols-1 gap-4 mb-6 md:grid-cols-2 xl:grid-cols-3">
              {data.kpis.map((k) => {
                const IconComponent = ICON_MAP[k.icon_type] || BarChart2;
                return (
                  <div key={k.label} className="p-5 rounded-2xl" style={CARD}>
                    <div className="flex items-center gap-3 mb-3">
                      <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: T.status.info.bg }}>
                        <IconComponent className="w-5 h-5" style={{ color: T.accent }} />
                      </div>
                      <p className="text-xs" style={{ color: T.textSecondary }}>{k.label}</p>
                    </div>
                    <p className="text-3xl font-bold" style={{ color: T.textPrimary }}>{k.value}</p>
                    <span
                      className="inline-block mt-1 text-xs px-2 py-0.5 rounded-full border font-medium"
                      style={{
                        background: T.status.success.bg,
                        color: T.status.success.text,
                        borderColor: T.status.success.border,
                      }}
                    >
                      {k.sub}
                    </span>
                  </div>
                );
              })}
            </div>

            {/* Charts row */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mb-5">
              {/* CO Coverage chart */}
              <div className="p-6 rounded-2xl" style={CARD}>
                <h3 className="font-medium mb-1" style={{ color: T.textPrimary, fontSize: 15 }}>CO Coverage by Course Outcome</h3>
                <p className="text-xs mb-5" style={{ color: T.textMuted }}>Attainment percentages across active courses</p>
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={data.co_data} barSize={36} style={{ background: "transparent" }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={T.border} />
                    <XAxis dataKey="co" stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} />
                    <YAxis stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} domain={[0, 100]} unit="%" />
                    <Tooltip
                      formatter={(v) => [`${v}%`, "Coverage"]}
                      contentStyle={TOOLTIP_STYLE as React.CSSProperties}
                      labelStyle={{ color: T.textPrimary }}
                    />
                    <Bar dataKey="pct" radius={[6, 6, 0, 0]}>
                      {data.co_data.map((d, i) => (
                        <Cell key={i} fill={d.pct < 75 ? T.status.warning.text : T.accent} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>

              {/* Bloom's chart */}
              <div className="p-6 rounded-2xl" style={CARD}>
                <h3 className="font-medium mb-1" style={{ color: T.textPrimary, fontSize: 15 }}>Bloom&apos;s Taxonomy Distribution</h3>
                <p className="text-xs mb-5" style={{ color: T.textMuted }}>Outcome count per cognitive level</p>
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={data.bloom_data} barSize={36} style={{ background: "transparent" }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={T.border} />
                    <XAxis dataKey="level" stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} />
                    <YAxis stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} allowDecimals={false} />
                    <Tooltip
                      formatter={(v, _n, props) => [v, props.payload.label]}
                      contentStyle={TOOLTIP_STYLE as React.CSSProperties}
                      labelStyle={{ color: T.textPrimary }}
                    />
                    <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                      {data.bloom_data.map((_d, i) => (
                        <Cell key={i} fill={BLOOM_COLORS[i % BLOOM_COLORS.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* CO Distribution + Quality Report */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mb-5">
              {/* CO Attainment Distribution List */}
              <div className="p-6 rounded-2xl" style={CARD}>
                <h3 className="font-medium mb-4" style={{ color: T.textPrimary, fontSize: 14 }}>CO Attainment Distribution</h3>
                {data.co_data.length === 0 ? (
                  <p className="text-xs" style={{ color: T.textMuted }}>No outcomes evaluated yet.</p>
                ) : (
                  <div className="flex flex-col gap-3">
                    {data.co_data.map((co) => {
                      const warn = co.pct < 75 && co.pct > 0;
                      return (
                        <div key={co.co}>
                          <div className="flex items-center justify-between mb-1">
                            <div className="flex items-center gap-1.5">
                              <span style={{ color: T.textSecondary, fontSize: 12 }}>{co.co}</span>
                              {warn && <AlertTriangle className="w-3 h-3" style={{ color: T.status.warning.text }} />}
                            </div>
                            <span style={{ color: T.textPrimary, fontSize: 12, fontWeight: 500 }}>{co.pct}%</span>
                          </div>
                          <div className="h-2 rounded-full overflow-hidden" style={{ background: T.border }}>
                            <div
                              className="h-full rounded-full transition-all duration-700"
                              style={{
                                width: `${Math.max(co.pct, 0)}%`,
                                background: warn ? T.status.warning.text : T.accent,
                              }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Quality Report */}
              <div className="p-6 rounded-2xl" style={CARD}>
                <h3 className="font-medium mb-5" style={{ color: T.textPrimary, fontSize: 14 }}>Quality & Compliance Report</h3>
                <div className="flex flex-col gap-5">
                  {/* Strengths */}
                  <div className="pl-3" style={{ borderLeft: `3px solid ${T.status.success.border}` }}>
                    <p className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: T.status.success.text }}>Strengths</p>
                    {data.quality_report.strengths.map((s, idx) => (
                      <p key={idx} className="text-sm mb-1" style={{ color: T.textSecondary }}>• {s}</p>
                    ))}
                  </div>

                  {/* Improvements */}
                  <div className="pl-3" style={{ borderLeft: `3px solid ${T.status.warning.border}` }}>
                    <p className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: T.status.warning.text }}>Areas for Improvement</p>
                    {data.quality_report.improvements.map((s, idx) => (
                      <p key={idx} className="text-sm mb-1" style={{ color: T.textSecondary }}>• {s}</p>
                    ))}
                  </div>

                  {/* Recommendations */}
                  <div className="pl-3" style={{ borderLeft: `3px solid ${T.status.info.border}` }}>
                    <p className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: T.status.info.text }}>Recommendations</p>
                    {data.quality_report.recommendations.map((s, idx) => (
                      <p key={idx} className="text-sm mb-1" style={{ color: T.textSecondary }}>• {s}</p>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* Time Saved Analysis */}
            <div className="p-7 rounded-2xl mb-5" style={CARD}>
              <h3 className="font-medium mb-6" style={{ color: T.textPrimary, fontSize: 15 }}>Time Saved Analysis</h3>
              <div className="flex flex-col sm:flex-row items-center justify-between gap-6">
                {/* Traditional */}
                <div className="flex-1 flex flex-col items-center text-center">
                  <p className="text-xs mb-2" style={{ color: T.textSecondary }}>Traditional Preparation</p>
                  <p className="font-bold leading-none" style={{ color: T.status.danger.text, fontSize: 44 }}>
                    {data.traditional_hours}h
                  </p>
                  <p className="text-xs mt-2" style={{ color: T.textMuted }}>~40h per course manual</p>
                </div>

                {/* VS */}
                <div className="flex items-center gap-4">
                  <div className="hidden sm:block w-px h-16" style={{ background: T.border }} />
                  <span className="font-medium" style={{ color: T.textMuted, fontSize: 16 }}>VS</span>
                  <div className="hidden sm:block w-px h-16" style={{ background: T.border }} />
                </div>

                {/* CourseCraft */}
                <div className="flex-1 flex flex-col items-center text-center">
                  <p className="text-xs mb-2" style={{ color: T.textSecondary }}>CourseCraft Preparation</p>
                  <p className="font-bold leading-none" style={{ color: T.textAccent, fontSize: 44 }}>
                    {data.coursecraft_hours}h
                  </p>
                  <p className="text-xs mt-2" style={{ color: T.textMuted }}>~8h review & validation</p>
                </div>

                {/* Divider */}
                <div className="hidden sm:block w-px h-16" style={{ background: T.border }} />

                {/* Saved */}
                <div className="flex-1 flex flex-col items-center text-center">
                  <p className="font-bold leading-none" style={{ color: T.status.success.text, fontSize: 36 }}>
                    {data.hours_saved}h Saved
                  </p>
                  <p className="text-xs mt-2" style={{ color: T.textMuted }}>autonomous dossier generation</p>
                </div>
              </div>
            </div>

            {/* Recent Faculty Activity Feed */}
            <div className="p-6 rounded-2xl" style={CARD}>
              <div className="flex items-center justify-between mb-4">
                <h3 className="font-medium" style={{ color: T.textPrimary, fontSize: 15 }}>Recent System Activity</h3>
                <span className="text-xs" style={{ color: T.textMuted }}>Auto-refreshes every 45s</span>
              </div>
              {data.recent_activity.length === 0 ? (
                <p className="text-sm py-4 text-center" style={{ color: T.textSecondary }}>
                  No recent activity recorded yet.
                </p>
              ) : (
                <div className="divide-y" style={{ borderColor: T.border }}>
                  {data.recent_activity.map((event) => (
                    <div key={event.id} className="py-3 flex items-start justify-between gap-4">
                      <div className="flex items-start gap-3">
                        <div
                          className="mt-0.5 w-6 h-6 rounded-full flex items-center justify-center border"
                          style={{
                            background: T.status.info.bg,
                            color: T.status.info.text,
                            borderColor: T.status.info.border,
                          }}
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        </div>
                        <div>
                          <p className="text-sm font-medium" style={{ color: T.textPrimary }}>
                            {event.description}
                          </p>
                          <div className="flex items-center gap-2 mt-0.5">
                            <span
                              className="text-xs capitalize px-1.5 py-0.5 rounded border font-mono"
                              style={{
                                background: T.surfaceSunken,
                                color: T.textSecondary,
                                borderColor: T.border,
                              }}
                            >
                              {event.event_type.replace('_', ' ')}
                            </span>
                            <span className="text-xs flex items-center gap-1" style={{ color: T.textMuted }}>
                              <Clock className="w-3 h-3" /> {event.timestamp}
                            </span>
                          </div>
                        </div>
                      </div>
                      <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.status.success.text }}>
                        {event.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

      </div>
    </div>
  );
}
