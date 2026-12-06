import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { Download, History, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { ReviewStatusChip } from "../components/DocumentLifecycleBadge";
import { SkeletonTableRow } from "../components/ui/skeleton";
import { mentorApi, type MentorHistoryItem } from "../lib/api";

export function MentorHistoryScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();

  const [items, setItems] = useState<MentorHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [exportingId, setExportingId] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    try {
      setItems(await mentorApi.getHistory());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load review history");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleDownloadReport = async (item: MentorHistoryItem) => {
    setExportingId(item.id);
    try {
      // Async start -> poll before downloading the 1-page review report DOCX
      const started = await mentorApi.startReportJob(item.id);
      let done = false;
      for (let i = 0; i < 20 && !done; i++) {
        await new Promise((r) => setTimeout(r, 400));
        const st = await mentorApi.pollReportJob(started.job_id);
        if (st.status === "complete") {
          done = true;
          await mentorApi.downloadReportDocx(
            item.id,
            st.filename || `${item.course_code ?? "Course"}_Review_Report.docx`
          );
          toast.success("Downloaded 1-page review report");
        } else if (st.status === "failed") {
          throw new Error(st.error || "Report generation failed");
        }
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to generate report");
    } finally {
      setExportingId(null);
    }
  };

  return (
    <>
      <Toaster />
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-5">
          <div>
            <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
              Review History & Reports
            </h1>
            <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
              Completed reviews with rubric ratings, comment resolutions, and downloadable 1-page review reports.
            </p>
          </div>

          <div className="rounded-xl border overflow-hidden" style={{ ...CARD, borderColor: T.border }}>
            {loading ? (
              <div aria-busy="true" aria-label="Loading completed reviews">
                {[0, 1, 2, 3].map((idx) => (
                  <SkeletonTableRow key={idx} columns={5} />
                ))}
              </div>
            ) : items.length === 0 ? (
              <div className="p-10 text-center space-y-1">
                <History className="w-7 h-7 mx-auto" style={{ color: T.textMuted }} />
                <p className="text-sm font-medium" style={{ color: T.textPrimary }}>No finished reviews yet</p>
                <p className="text-xs" style={{ color: T.textSecondary }}>
                  Approved and changes-requested reviews will appear here with downloadable reports.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead style={{ background: T.surfaceSunken, borderBottom: `1px solid ${T.border}` }}>
                    <tr style={{ color: T.textSecondary }}>
                      <th className="px-4 py-3 font-semibold">Course / Document</th>
                      <th className="px-4 py-3 font-semibold">Faculty</th>
                      <th className="px-4 py-3 font-semibold">Decision</th>
                      <th className="px-4 py-3 font-semibold">Rating</th>
                      <th className="px-4 py-3 font-semibold">Turnaround</th>
                      <th className="px-4 py-3 font-semibold">Comments</th>
                      <th className="px-4 py-3 font-semibold">Decided On</th>
                      <th className="px-4 py-3 font-semibold text-right">Report</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y" style={{ borderColor: T.divider }}>
                    {items.map((item) => (
                      <tr key={item.id}>
                        <td className="px-4 py-3">
                          <button
                            type="button"
                            onClick={() => navigate(`/mentor/review/${item.id}`)}
                            className="text-left font-medium hover:underline"
                            style={{ color: T.textPrimary }}
                          >
                            {item.course_code ? `${item.course_code} — ${item.course_name}` : item.course_name}
                          </button>
                          <div className="text-[11px]" style={{ color: T.textSecondary }}>
                            {item.document_label} (v{item.version_no}) • {item.cluster_name}
                          </div>
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>{item.faculty_name}</td>
                        <td className="px-4 py-3"><ReviewStatusChip status={item.status} /></td>
                        <td className="px-4 py-3" style={{ color: T.textPrimary }}>
                          {item.rating ? `${item.rating}/5` : "—"}
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>
                          {item.turnaround_days}d
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>
                          {item.resolved_comment_count}/{item.comment_count} resolved
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>
                          {item.decided_at ? new Date(item.decided_at).toLocaleDateString() : "—"}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <button
                            type="button"
                            disabled={exportingId === item.id}
                            onClick={() => void handleDownloadReport(item)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-xs font-medium disabled:opacity-50"
                            style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textAccent }}
                          >
                            {exportingId === item.id ? (
                              <Loader2 className="w-3 h-3 animate-spin" />
                            ) : (
                              <Download className="w-3 h-3" />
                            )}
                            Report (.docx)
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
