import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { Layers, Loader2, Users } from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { ReviewStatusChip } from "../components/DocumentLifecycleBadge";
import { mentorApi, type MentorClusterMatrix } from "../lib/api";

const MATRIX_COLS = [
  { key: "aap", label: "AAP" },
  { key: "detailed_syllabus", label: "Detailed Syllabus" },
  { key: "question_paper", label: "Question Paper" },
  { key: "question_paper_audit", label: "Audit" },
  { key: "lecturer_guide", label: "Lecturer Guide" },
];

export function MentorClustersScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();

  const [clusters, setClusters] = useState<MentorClusterMatrix[]>([]);
  const [loading, setLoading] = useState(true);

  const loadMatrix = useCallback(async () => {
    setLoading(true);
    try {
      const res = await mentorApi.getClustersMatrix();
      setClusters(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load cluster matrices");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMatrix();
  }, [loadMatrix]);

  return (
    <>
      <Toaster />
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-6">
          <div>
            <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
              My Subject Clusters
            </h1>
            <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
              Document review coverage across courses in each cluster, plus faculty roster.
            </p>
          </div>

          {loading ? (
            <div className="rounded-xl p-8 flex items-center gap-2 text-xs" style={CARD}>
              <Loader2 className="w-4 h-4 animate-spin" style={{ color: T.accent }} />
              <span style={{ color: T.textSecondary }}>Loading your assigned clusters...</span>
            </div>
          ) : clusters.length === 0 ? (
            <div className="rounded-xl p-10 text-center border space-y-1" style={{ ...CARD, borderColor: T.border }}>
              <Layers className="w-7 h-7 mx-auto" style={{ color: T.textMuted }} />
              <p className="text-sm font-medium" style={{ color: T.textPrimary }}>No assigned clusters yet</p>
              <p className="text-xs" style={{ color: T.textSecondary }}>Ask an administrator to assign you as Cluster Mentor for one or more clusters.</p>
            </div>
          ) : (
            clusters.map((cl) => (
              <div key={cl.id} className="rounded-xl p-5 border space-y-4" style={{ ...CARD, borderColor: T.border }}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold" style={{ color: T.textPrimary }}>
                      {cl.name}
                    </h2>
                    <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                      {cl.department || "Information Technology"} {cl.description ? `• ${cl.description}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 text-xs" style={{ color: T.textSecondary }}>
                    <Users className="w-3.5 h-3.5" />
                    <span>
                      Faculty Roster:{" "}
                      <strong style={{ color: T.textPrimary }}>
                        {cl.faculty.length > 0 ? cl.faculty.map((f) => f.full_name).join(", ") : "None assigned"}
                      </strong>
                    </span>
                  </div>
                </div>

                {cl.courses.length === 0 ? (
                  <p className="text-xs py-3" style={{ color: T.textMuted }}>
                    No courses submitted under {cl.name} yet.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-left border-t" style={{ borderColor: T.divider }}>
                      <thead style={{ background: T.surfaceSunken }}>
                        <tr style={{ color: T.textSecondary }}>
                          <th className="px-3 py-2.5 font-semibold">Course</th>
                          <th className="px-3 py-2.5 font-semibold">Faculty</th>
                          {MATRIX_COLS.map((col) => (
                            <th key={col.key} className="px-3 py-2.5 font-semibold text-center">{col.label}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y" style={{ borderColor: T.divider }}>
                        {cl.courses.map((course) => (
                          <tr key={course.course_id}>
                            <td className="px-3 py-2.5 font-medium" style={{ color: T.textPrimary }}>
                              {course.course_code ? `${course.course_code} — ${course.course_name}` : course.course_name}
                            </td>
                            <td className="px-3 py-2.5" style={{ color: T.textSecondary }}>
                              {course.faculty_name}
                            </td>
                            {MATRIX_COLS.map((col) => {
                              const cell = course.documents[col.key];
                              const clickable = Boolean(cell?.submission_id);
                              return (
                                <td key={col.key} className="px-3 py-2.5 text-center">
                                  {cell && cell.status !== "not_submitted" ? (
                                    <button
                                      type="button"
                                      disabled={!clickable}
                                      onClick={() => cell.submission_id && navigate(`/mentor/review/${cell.submission_id}`)}
                                      className="inline-flex items-center gap-1 hover:opacity-85"
                                    >
                                      <ReviewStatusChip status={cell.status} />
                                    </button>
                                  ) : (
                                    <span
                                      className="px-2 py-0.5 rounded-full text-[10px] font-medium"
                                      style={{ background: T.surfaceSunken, color: T.textMuted, border: `1px solid ${T.border}` }}
                                    >
                                      Not submitted
                                    </span>
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </>
  );
}
