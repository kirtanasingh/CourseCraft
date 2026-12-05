import { useCallback, useEffect, useState } from "react";
import { Loader2, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { mentorApi, type MentorInsightsResponse } from "../lib/api";

export function MentorInsightsScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;

  const [data, setData] = useState<MentorInsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadInsights = useCallback(async () => {
    setLoading(true);
    try {
      setData(await mentorApi.getInsights());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load mentor insights");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadInsights();
  }, [loadInsights]);

  const maxStatusCount = Math.max(1, ...(data?.status_distribution.map((s) => s.count) ?? [1]));
  const maxTurnaround = Math.max(1, ...(data?.turnaround_over_time.map((t) => t.avg_days) ?? [1]));
  const maxFeedback = Math.max(1, ...(data?.frequent_feedback_sections.map((f) => f.count) ?? [1]));

  return (
    <>
      <Toaster />
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-6">
          <div>
            <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
              Cluster Mentor Insights
            </h1>
            <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
              Analytics across ratings, review turnaround times, submission statuses, and recurring feedback sections.
            </p>
          </div>

          {loading ? (
            <div className="rounded-xl p-8 flex items-center gap-2 text-xs" style={CARD}>
              <Loader2 className="w-4 h-4 animate-spin" style={{ color: T.accent }} />
              <span style={{ color: T.textSecondary }}>Computing analytics across your cluster reviews...</span>
            </div>
          ) : !data || !data.has_data ? (
            <div className="rounded-xl p-10 text-center border space-y-1" style={{ ...CARD, borderColor: T.border }}>
              <TrendingUp className="w-7 h-7 mx-auto" style={{ color: T.textMuted }} />
              <p className="text-sm font-medium" style={{ color: T.textPrimary }}>No review data yet</p>
              <p className="text-xs" style={{ color: T.textSecondary }}>
                Insights charts will populate automatically as faculty submit documents and you complete reviews.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {/* Chart 1: Average Rating by Document Type */}
              <div className="rounded-xl p-5 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
                <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                  Rating by Document Type
                </h2>
                {data.rating_by_document_type.length === 0 ? (
                  <p className="text-xs py-6" style={{ color: T.textMuted }}>No rated submissions recorded yet.</p>
                ) : (
                  <div className="space-y-3">
                    {data.rating_by_document_type.map((row) => (
                      <div key={row.document_type} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span style={{ color: T.textPrimary }}>{row.label}</span>
                          <span style={{ color: T.textSecondary }}>{row.avg_rating} / 5 ({row.count})</span>
                        </div>
                        <div className="h-2 rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${(row.avg_rating / 5) * 100}%`, background: T.accent }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Chart 2: Review Turnaround Over Time */}
              <div className="rounded-xl p-5 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
                <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                  Review Turnaround Over Time (Days)
                </h2>
                {data.turnaround_over_time.length === 0 ? (
                  <p className="text-xs py-6" style={{ color: T.textMuted }}>No decided reviews yet to measure turnaround.</p>
                ) : (
                  <div className="space-y-3">
                    {data.turnaround_over_time.map((row) => (
                      <div key={row.period} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span style={{ color: T.textPrimary }}>{row.period}</span>
                          <span style={{ color: T.textSecondary }}>{row.avg_days} days avg ({row.count} review{row.count > 1 ? "s" : ""})</span>
                        </div>
                        <div className="h-2 rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${Math.min(100, (row.avg_days / maxTurnaround) * 100)}%`, background: T.status.info.text }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Chart 3: Status Distribution */}
              <div className="rounded-xl p-5 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
                <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                  Status Distribution
                </h2>
                {data.status_distribution.length === 0 ? (
                  <p className="text-xs py-6" style={{ color: T.textMuted }}>No submissions found.</p>
                ) : (
                  <div className="space-y-3">
                    {data.status_distribution.map((row) => (
                      <div key={row.status} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span style={{ color: T.textPrimary }}>{row.label}</span>
                          <span style={{ color: T.textSecondary }}>{row.count}</span>
                        </div>
                        <div className="h-2 rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${(row.count / maxStatusCount) * 100}%`, background: T.status.success.text }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Chart 4: Most Frequent Feedback Sections */}
              <div className="rounded-xl p-5 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
                <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                  Most Frequent Feedback Sections
                </h2>
                {data.frequent_feedback_sections.length === 0 ? (
                  <p className="text-xs py-6" style={{ color: T.textMuted }}>No section comments logged yet.</p>
                ) : (
                  <div className="space-y-3">
                    {data.frequent_feedback_sections.map((row) => (
                      <div key={row.section_key} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="font-mono" style={{ color: T.textPrimary }}>{row.section_key}</span>
                          <span style={{ color: T.textSecondary }}>{row.count} comment{row.count > 1 ? "s" : ""}</span>
                        </div>
                        <div className="h-2 rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${(row.count / maxFeedback) * 100}%`, background: T.status.warning.text }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
