import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Eye,
  Loader2,
  RefreshCw,
  Star,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { ReviewStatusChip } from "../components/DocumentLifecycleBadge";
import { SkeletonCard, SkeletonStatGrid } from "../components/ui/skeleton";
import { mentorApi, type MentorOverviewResponse } from "../lib/api";

export function MentorOverviewScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();
  const [data, setData] = useState<MentorOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    try {
      const res = await mentorApi.getOverview();
      setData(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load mentor overview");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const kpis = data?.kpis;
  const cards = kpis
    ? [
        { label: "Waiting for Review", value: kpis.waiting_for_review, icon: Clock, color: T.status.warning.text },
        { label: "Under Review", value: kpis.under_review, icon: Eye, color: T.status.info.text },
        { label: "Changes Requested", value: kpis.changes_requested, icon: AlertTriangle, color: T.status.danger.text },
        { label: "Approved This Month", value: kpis.approved_this_month, icon: CheckCircle2, color: T.status.success.text },
        {
          label: "Avg Turnaround (Days)",
          value: kpis.avg_turnaround_days !== null ? `${kpis.avg_turnaround_days}d` : "—",
          icon: Clock,
          color: T.textAccent,
        },
        {
          label: "Avg Rating Given",
          value: kpis.avg_rating_given !== null ? `${kpis.avg_rating_given} / 5` : "—",
          icon: Star,
          color: T.status.warning.text,
        },
      ]
    : [];

  return (
    <>
      <Toaster />
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
                Cluster Mentor Overview
              </h1>
              <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                Live workload metrics and prioritized submissions across your assigned subject clusters.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void loadOverview()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium"
                style={{ borderColor: T.border, background: T.surfaceSunken, color: T.text }}
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => navigate("/mentor/queue")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Open Review Queue
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {loading ? (
            <div className="space-y-6" aria-busy="true" aria-label="Loading mentor overview">
              <SkeletonStatGrid count={3} className="lg:grid-cols-3" />
              <SkeletonCard lines={4} withFooter />
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {cards.map((c) => {
                  const Icon = c.icon;
                  return (
                    <div
                      key={c.label}
                      className="rounded-xl p-4 border flex items-center justify-between"
                      style={{ ...CARD, borderColor: T.border }}
                    >
                      <div>
                        <p className="text-xs font-medium" style={{ color: T.textSecondary }}>
                          {c.label}
                        </p>
                        <p className="text-2xl font-bold mt-1" style={{ color: T.textPrimary }}>
                          {c.value}
                        </p>
                      </div>
                      <div
                        className="w-10 h-10 rounded-xl flex items-center justify-center"
                        style={{ background: T.surfaceSunken, border: `1px solid ${T.border}` }}
                      >
                        <Icon className="w-5 h-5" style={{ color: c.color }} />
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="rounded-xl p-5 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                    Needs Attention ({data?.needs_attention.length ?? 0})
                  </h2>
                  <span className="text-xs" style={{ color: T.textMuted }}>
                    Resubmitted & oldest waiting items first
                  </span>
                </div>

                {!data || data.needs_attention.length === 0 ? (
                  <div className="py-8 text-center space-y-1">
                    <CheckCircle2 className="w-6 h-6 mx-auto" style={{ color: T.status.success.text }} />
                    <p className="text-xs font-medium" style={{ color: T.textPrimary }}>
                      Queue caught up
                    </p>
                    <p className="text-xs" style={{ color: T.textSecondary }}>
                      No pending or resubmitted documents require attention right now.
                    </p>
                  </div>
                ) : (
                  <div className="divide-y" style={{ borderColor: T.divider }}>
                    {data.needs_attention.map((item) => (
                      <div key={item.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs font-semibold" style={{ color: T.textPrimary }}>
                              {item.course_code ? `${item.course_code} — ${item.course_name}` : item.course_name}
                            </span>
                            <span className="text-xs" style={{ color: T.textAccent }}>
                              {item.document_label} (v{item.version_no})
                            </span>
                            <ReviewStatusChip status={item.status} />
                            {item.overdue && (
                              <span
                                className="px-2 py-0.5 rounded-full text-[10px] font-semibold"
                                style={{
                                  background: T.status.danger.bg,
                                  color: T.status.danger.text,
                                  border: `1px solid ${T.status.danger.border}`,
                                }}
                              >
                                {item.days_waiting}d overdue
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] mt-0.5" style={{ color: T.textSecondary }}>
                            Cluster: {item.cluster_name} • Faculty: {item.faculty_name} • {item.priority_reason} ({item.days_waiting}d waiting)
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => navigate(`/mentor/review/${item.id}`)}
                          className="px-3 py-1.5 rounded-lg text-xs font-medium"
                          style={{ background: T.accent, color: T.textOnAccent }}
                        >
                          Open Review
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
