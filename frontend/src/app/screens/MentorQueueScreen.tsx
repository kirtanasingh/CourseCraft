import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { AlertCircle, ArrowRight, Loader2, Play, Search } from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { ReviewStatusChip } from "../components/DocumentLifecycleBadge";
import { SkeletonTableRow } from "../components/ui/skeleton";
import { mentorApi, type MentorQueueItem, type MentorQueueResponse } from "../lib/api";

export function MentorQueueScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();

  const [data, setData] = useState<MentorQueueResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [clusterId, setClusterId] = useState("");
  const [courseId, setCourseId] = useState("");
  const [docType, setDocType] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [facultyId, setFacultyId] = useState("");
  const [search, setSearch] = useState("");

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const res = await mentorApi.getQueue({
        cluster_id: clusterId || undefined,
        course_id: courseId || undefined,
        document_type: docType || undefined,
        status: statusFilter || undefined,
        faculty_id: facultyId || undefined,
        search: search || undefined,
      });
      setData(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load review queue");
    } finally {
      setLoading(false);
    }
  }, [clusterId, courseId, docType, facultyId, search, statusFilter]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const items: MentorQueueItem[] = data?.items ?? [];
  const nextPending = items.find((i) => ["submitted", "resubmitted", "under_review"].includes(i.status)) ?? items[0];

  return (
    <>
      <Toaster />
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
                Review Queue
              </h1>
              <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                Filter submissions by cluster, course, document type, status, or faculty.
              </p>
            </div>
            <button
              type="button"
              disabled={!nextPending}
              onClick={() => nextPending && navigate(`/mentor/review/${nextPending.id}`)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-45"
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              <Play className="w-3.5 h-3.5" />
              Open Next
            </button>
          </div>

          {/* Filter Bar */}
          <div className="rounded-xl p-4 border grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5" style={{ ...CARD, borderColor: T.border }}>
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5" style={{ color: T.textMuted }} />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search course/faculty..."
                className="w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-xs"
                style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
              />
            </div>

            <select
              value={clusterId}
              onChange={(e) => setClusterId(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All clusters</option>
              {(data?.filters.clusters ?? []).map((cl) => (
                <option key={cl.id} value={cl.id}>{cl.name}</option>
              ))}
            </select>

            <select
              value={courseId}
              onChange={(e) => setCourseId(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All courses</option>
              {(data?.filters.courses ?? []).map((c) => (
                <option key={c.id} value={c.id}>{c.code ? `${c.code} — ${c.name}` : c.name}</option>
              ))}
            </select>

            <select
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All documents</option>
              <option value="aap">AAP</option>
              <option value="detailed_syllabus">Detailed Syllabus</option>
              <option value="question_paper">Question Paper</option>
              <option value="question_paper_audit">Question Paper Audit</option>
              <option value="lecturer_guide">Lecturer Guide</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All statuses</option>
              <option value="submitted">Submitted</option>
              <option value="under_review">Under Review</option>
              <option value="resubmitted">Resubmitted</option>
              <option value="changes_requested">Changes Requested</option>
              <option value="approved">Approved</option>
            </select>

            <select
              value={facultyId}
              onChange={(e) => setFacultyId(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All faculty</option>
              {(data?.filters.faculty ?? []).map((f) => (
                <option key={f.id} value={f.id}>{f.name}</option>
              ))}
            </select>
          </div>

          <div className="rounded-xl border overflow-hidden" style={{ ...CARD, borderColor: T.border }}>
            {loading ? (
              <div aria-busy="true" aria-label="Loading review queue">
                {[0, 1, 2, 3, 4].map((idx) => (
                  <SkeletonTableRow key={idx} columns={6} />
                ))}
              </div>
            ) : items.length === 0 ? (
              <div className="p-10 text-center space-y-1">
                <AlertCircle className="w-6 h-6 mx-auto" style={{ color: T.textMuted }} />
                <p className="text-xs font-medium" style={{ color: T.textPrimary }}>No matching submissions</p>
                <p className="text-xs" style={{ color: T.textSecondary }}>Try clearing one or more filters.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead style={{ background: T.surfaceSunken, borderBottom: `1px solid ${T.border}` }}>
                    <tr style={{ color: T.textSecondary }}>
                      <th className="px-4 py-3 font-semibold">Document</th>
                      <th className="px-4 py-3 font-semibold">Course</th>
                      <th className="px-4 py-3 font-semibold">Faculty</th>
                      <th className="px-4 py-3 font-semibold">Version</th>
                      <th className="px-4 py-3 font-semibold">Submitted Date</th>
                      <th className="px-4 py-3 font-semibold">Days Waiting</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 font-semibold text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y" style={{ borderColor: T.divider }}>
                    {items.map((item) => (
                      <tr key={item.id} className="hover:opacity-95">
                        <td className="px-4 py-3 font-medium" style={{ color: T.textPrimary }}>
                          <div>{item.document_label}</div>
                          <div className="text-[11px]" style={{ color: T.textMuted }}>{item.cluster_name}</div>
                        </td>
                        <td className="px-4 py-3" style={{ color: T.text }}>
                          {item.course_code ? `${item.course_code} — ${item.course_name}` : item.course_name}
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>{item.faculty_name}</td>
                        <td className="px-4 py-3" style={{ color: T.text }}>v{item.version_no}</td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>
                          {item.submitted_at ? new Date(item.submitted_at).toLocaleDateString() : "—"}
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className="px-2 py-0.5 rounded-full font-semibold"
                            style={
                              item.overdue
                                ? {
                                    background: T.status.danger.bg,
                                    color: T.status.danger.text,
                                    border: `1px solid ${T.status.danger.border}`,
                                  }
                                : { color: T.textSecondary }
                            }
                          >
                            {item.days_waiting}d{item.overdue ? " (Overdue)" : ""}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <ReviewStatusChip status={item.status} />
                        </td>
                        <td className="px-4 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => navigate(`/mentor/review/${item.id}`)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium"
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            Review <ArrowRight className="w-3 h-3" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
