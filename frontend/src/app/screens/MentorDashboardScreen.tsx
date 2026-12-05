import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  GitCompare,
  Loader2,
  MessageSquarePlus,
  ShieldAlert,
  ShieldCheck,
  Star,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import {
  DocumentLifecycleBadge,
  ReviewStatusChip,
  formatSnapshotValue,
} from "../components/DocumentLifecycleBadge";
import {
  reviewsApi,
  type ReviewDocumentPayload,
  type ReviewSubmissionDetail,
  type ReviewSubmissionItem,
} from "../lib/api";

export function MentorDashboardScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialSubId = searchParams.get("submission");

  const isMentor = Boolean(user?.roles?.includes("cluster_mentor"));

  const [submissions, setSubmissions] = useState<ReviewSubmissionItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [docFilter, setDocFilter] = useState<string>("");
  const [courseFilter, setCourseFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);

  const [activeDoc, setActiveDoc] = useState<ReviewDocumentPayload | null>(null);
  const [activeDetail, setActiveDetail] = useState<ReviewSubmissionDetail | null>(null);
  const [loadingDoc, setLoadingDoc] = useState(false);

  // Per-section comment box state
  const [commentKind, setCommentKind] = useState<Record<string, "suggestion" | "improvement" | "required_change">>({});
  const [commentText, setCommentText] = useState<Record<string, string>>({});
  const [postingSection, setPostingSection] = useState<string | null>(null);

  // Mentor rating & overall verdict form
  const [rating, setRating] = useState<number>(4);
  const [overallFeedback, setOverallFeedback] = useState<string>("");
  const [submittingDecision, setSubmittingDecision] = useState(false);

  const loadQueue = useCallback(async () => {
    if (!isMentor) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const list = await reviewsApi.assigned({
        status: statusFilter || undefined,
        document_type: docFilter || undefined,
      });
      setSubmissions(list);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load mentor review queue");
    } finally {
      setLoading(false);
    }
  }, [docFilter, isMentor, statusFilter]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const openSubmission = useCallback(
    async (subId: string) => {
      setLoadingDoc(true);
      try {
        const [docRes, detRes] = await Promise.all([
          reviewsApi.getDocument(subId),
          reviewsApi.getDetail(subId),
        ]);
        setActiveDoc(docRes);
        setActiveDetail(detRes);
        setRating(docRes.submission.rating ?? 4);
        setOverallFeedback(docRes.submission.overall_feedback ?? "");
        setSearchParams({ submission: subId });
        void loadQueue();
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Unable to load submission document");
      } finally {
        setLoadingDoc(false);
      }
    },
    [loadQueue, setSearchParams]
  );

  useEffect(() => {
    if (initialSubId && isMentor && (!activeDoc || activeDoc.submission.id !== initialSubId)) {
      void openSubmission(initialSubId);
    }
  }, [activeDoc, initialSubId, isMentor, openSubmission]);

  if (!isMentor) {
    return (
      <div className="p-8 max-w-xl mx-auto">
        <div className="rounded-2xl p-8 text-center border space-y-3" style={{ ...CARD, borderColor: T.status.danger.border }}>
          <ShieldAlert className="w-10 h-10 mx-auto" style={{ color: T.status.danger.text }} />
          <h1 className="text-base font-bold" style={{ color: T.textPrimary }}>Cluster Mentor Access Required</h1>
          <p className="text-xs" style={{ color: T.textSecondary }}>
            Only users assigned the Cluster Mentor role in one or more academic clusters can access the Mentor Dashboard.
          </p>
        </div>
      </div>
    );
  }

  const handleAddSectionComment = async (sectionKey: string) => {
    if (!activeDoc) return;
    const text = (commentText[sectionKey] ?? "").trim();
    if (!text) {
      toast.error("Write a comment before submitting.");
      return;
    }
    setPostingSection(sectionKey);
    try {
      await reviewsApi.addComment(activeDoc.submission.id, {
        section_key: sectionKey,
        kind: commentKind[sectionKey] ?? "suggestion",
        text,
      });
      toast.success(`Comment anchored to ${sectionKey}`);
      setCommentText((p) => ({ ...p, [sectionKey]: "" }));
      const [docRes, detRes] = await Promise.all([
        reviewsApi.getDocument(activeDoc.submission.id),
        reviewsApi.getDetail(activeDoc.submission.id),
      ]);
      setActiveDoc(docRes);
      setActiveDetail(detRes);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to add comment");
    } finally {
      setPostingSection(null);
    }
  };

  const handleSaveRating = async () => {
    if (!activeDoc) return;
    try {
      await reviewsApi.rate(activeDoc.submission.id, {
        rating,
        comment: overallFeedback.trim() || undefined,
      });
      toast.success(`Saved rating: ${rating}/5`);
      await openSubmission(activeDoc.submission.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save rating");
    }
  };

  const handleRequestChanges = async () => {
    if (!activeDoc) return;
    if (overallFeedback.trim().length < 3) {
      toast.error("Please enter overall feedback explaining the requested changes.");
      return;
    }
    setSubmittingDecision(true);
    try {
      await reviewsApi.requestChanges(activeDoc.submission.id, {
        overall_feedback: overallFeedback.trim(),
        rating,
      });
      toast.success("Requested changes from faculty and sent notification");
      await openSubmission(activeDoc.submission.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to request changes");
    } finally {
      setSubmittingDecision(false);
    }
  };

  const handleApprove = async () => {
    if (!activeDoc) return;
    setSubmittingDecision(true);
    try {
      await reviewsApi.approve(activeDoc.submission.id, {
        overall_feedback: overallFeedback.trim() || undefined,
        rating,
      });
      toast.success("Document Mentor-approved!");
      await openSubmission(activeDoc.submission.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setSubmittingDecision(false);
    }
  };

  const filteredSubs = submissions.filter((s) => {
    if (!courseFilter.trim()) return true;
    const q = courseFilter.toLowerCase();
    return s.course_name.toLowerCase().includes(q) || (s.course_code ?? "").toLowerCase().includes(q);
  });

  // Detail Review View
  if (activeDoc && activeDetail) {
    const sub = activeDoc.submission;
    const changedSet = new Set(activeDoc.changed_section_keys);

    return (
      <>
        <Toaster />
        <div className="p-6 max-w-7xl mx-auto space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => {
                  setActiveDoc(null);
                  setActiveDetail(null);
                  setSearchParams({});
                }}
                className="flex items-center gap-1 text-xs px-3 py-1.5 rounded-lg border"
                style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textPrimary }}
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Back to Queue
              </button>
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h1 className="text-lg font-bold" style={{ color: T.textPrimary }}>
                    {sub.course_code ? `${sub.course_code} — ` : ""}{sub.course_name} ({sub.document_label})
                  </h1>
                  <ReviewStatusChip status={sub.status} />
                  <DocumentLifecycleBadge
                    state={sub.status === "approved" ? "mentor_approved" : "ai_generated"}
                  />
                </div>
                <p className="text-xs" style={{ color: T.textSecondary }}>
                  Submitted by {sub.faculty_name} • Cluster: {sub.cluster_name} • Version {sub.version_no}
                </p>
              </div>
            </div>

            {/* Version Selector */}
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium" style={{ color: T.textSecondary }}>Version:</span>
              <select
                value={sub.id}
                onChange={(e) => void openSubmission(e.target.value)}
                className="px-3 py-1.5 rounded-lg border text-xs"
                style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
              >
                {activeDetail.versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.version_no} ({v.status})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {loadingDoc ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs" style={{ color: T.textSecondary }}>
              <Loader2 className="w-4 h-4 animate-spin" /> Loading frozen submission snapshot...
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              {/* Left 2 Columns: Section-by-Section Rendered Document */}
              <div className="lg:col-span-2 space-y-4">
                {sub.version_no > 1 && (
                  <div
                    className="rounded-xl p-4 border space-y-2"
                    style={{ background: T.status.info.bg, borderColor: T.status.info.border }}
                  >
                    <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textPrimary }}>
                      <GitCompare className="w-4 h-4" />
                      Resubmission Highlights (Changes since v{sub.version_no - 1})
                    </div>
                    <p className="text-xs" style={{ color: T.textSecondary }}>
                      {changedSet.size > 0
                        ? `Modified sections: ${activeDoc.changed_section_keys.join(", ")}`
                        : "No section content differences detected compared to previous snapshot."}
                    </p>
                    {activeDoc.previous_unresolved_comments.length > 0 && (
                      <div className="pt-1 space-y-1.5">
                        <p className="text-[11px] font-semibold" style={{ color: T.textPrimary }}>
                          Previous Version Comments & Faculty Replies:
                        </p>
                        {activeDoc.previous_unresolved_comments.map((pc) => (
                          <div key={pc.id} className="text-xs p-2 rounded border" style={{ background: T.pageBg, borderColor: T.divider }}>
                            <span className="font-mono text-[11px] font-semibold">[{pc.section_key}]</span>{" "}
                            <span style={{ color: T.textPrimary }}>{pc.text}</span>
                            {pc.faculty_reply && (
                              <div className="mt-1 text-[11px]" style={{ color: T.status.success.text }}>
                                Faculty reply: {pc.faculty_reply} ({pc.resolved ? "Resolved" : "Open"})
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {activeDoc.sections.map((sec) => {
                  const isRevised = changedSet.has(sec.section_key);
                  const secComments = activeDoc.comments_by_section[sec.section_key] ?? [];
                  return (
                    <div
                      key={sec.section_key}
                      className="rounded-xl p-4 border space-y-3"
                      style={{
                        ...CARD,
                        borderColor: isRevised ? T.status.warning.border : T.border,
                        borderLeftWidth: isRevised ? 4 : 1,
                      }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-bold flex items-center gap-2" style={{ color: T.textPrimary }}>
                            <span>{sec.title}</span>
                            {isRevised && (
                              <span
                                className="text-[10px] font-semibold px-2 py-0.5 rounded-full border"
                                style={{
                                  background: T.status.warning.bg,
                                  color: T.status.warning.text,
                                  borderColor: T.status.warning.border,
                                }}
                              >
                                Faculty Revised
                              </span>
                            )}
                          </h3>
                          {sec.description && (
                            <p className="text-[11px]" style={{ color: T.textMuted }}>{sec.description}</p>
                          )}
                        </div>
                        <span className="text-[10px] font-mono" style={{ color: T.textMuted }}>
                          {sec.section_key} (v{sec.version})
                        </span>
                      </div>

                      <pre
                        className="text-xs p-3 rounded-lg overflow-x-auto max-h-64 whitespace-pre-wrap break-words font-mono"
                        style={{ background: T.surfaceSunken, color: T.textPrimary }}
                      >
                        {formatSnapshotValue(sec.content)}
                      </pre>

                      {secComments.length > 0 && (
                        <div className="space-y-1.5">
                          {secComments.map((cm) => (
                            <div key={cm.id} className="text-xs p-2.5 rounded border" style={{ borderColor: T.divider, background: T.pageBg }}>
                              <div className="flex items-center justify-between">
                                <span className="font-semibold uppercase text-[10px]" style={{ color: T.textAccent }}>
                                  {cm.kind.replace("_", " ")} • {cm.author_name}
                                </span>
                                {cm.resolved && (
                                  <span className="text-[10px] font-semibold" style={{ color: T.status.success.text }}>Resolved</span>
                                )}
                              </div>
                              <p className="mt-1" style={{ color: T.textPrimary }}>{cm.text}</p>
                              {cm.faculty_reply && (
                                <p className="mt-1 text-[11px]" style={{ color: T.textSecondary }}>
                                  Reply: {cm.faculty_reply}
                                </p>
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      {/* Anchored Per-Section Comment Input */}
                      <div className="flex flex-wrap gap-2 pt-1 border-t" style={{ borderColor: T.divider }}>
                        <select
                          value={commentKind[sec.section_key] ?? "suggestion"}
                          onChange={(e) =>
                            setCommentKind((p) => ({
                              ...p,
                              [sec.section_key]: e.target.value as "suggestion" | "improvement" | "required_change",
                            }))
                          }
                          className="px-2 py-1.5 rounded border text-xs"
                          style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                        >
                          <option value="suggestion">Suggestion</option>
                          <option value="improvement">Improvement</option>
                          <option value="required_change">Required change</option>
                        </select>
                        <input
                          value={commentText[sec.section_key] ?? ""}
                          onChange={(e) => setCommentText((p) => ({ ...p, [sec.section_key]: e.target.value }))}
                          placeholder={`Comment on ${sec.title}...`}
                          className="flex-1 min-w-[180px] px-2.5 py-1.5 rounded border text-xs"
                          style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                        />
                        <button
                          type="button"
                          disabled={postingSection === sec.section_key}
                          onClick={() => void handleAddSectionComment(sec.section_key)}
                          className="flex items-center gap-1 px-3 py-1.5 rounded text-xs font-medium"
                          style={{ background: T.surfaceSunken, color: T.textAccent, border: `1px solid ${T.border}` }}
                        >
                          <MessageSquarePlus className="w-3.5 h-3.5" /> Add Comment
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Right Column: Mentor Decision & Rating Panel */}
              <div className="space-y-4">
                <div className="rounded-xl p-5 border space-y-4 sticky top-4" style={{ ...CARD, borderColor: T.border }}>
                  <h2 className="text-sm font-bold" style={{ color: T.textPrimary }}>
                    Mentor Assessment & Verdict
                  </h2>

                  <div>
                    <label className="block text-xs font-medium mb-1.5" style={{ color: T.textSecondary }}>
                      Quality Rating (1–5)
                    </label>
                    <div className="flex items-center gap-1.5">
                      {[1, 2, 3, 4, 5].map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() => setRating(n)}
                          className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold"
                          style={{
                            borderColor: rating >= n ? "#F59E0B" : T.border,
                            background: rating >= n ? "#FEF3C7" : T.surfaceSunken,
                            color: rating >= n ? "#92400E" : T.textSecondary,
                          }}
                        >
                          <Star className={`w-3.5 h-3.5 ${rating >= n ? "fill-amber-400 text-amber-500" : ""}`} />
                          {n}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-medium mb-1" style={{ color: T.textSecondary }}>
                      Overall Feedback / Decision Comment
                    </label>
                    <textarea
                      rows={4}
                      value={overallFeedback}
                      onChange={(e) => setOverallFeedback(e.target.value)}
                      placeholder="Summarize strengths, syllabus alignment, and any required revisions..."
                      className="w-full px-3 py-2 rounded-lg border text-xs"
                      style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                    />
                  </div>

                  <button
                    type="button"
                    onClick={handleSaveRating}
                    className="w-full py-2 rounded-lg border text-xs font-medium"
                    style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textPrimary }}
                  >
                    Save Rating Only
                  </button>

                  <div className="grid grid-cols-2 gap-2 pt-1">
                    <button
                      type="button"
                      disabled={submittingDecision || sub.status === "approved"}
                      onClick={handleRequestChanges}
                      className="flex items-center justify-center gap-1.5 py-2.5 rounded-lg border text-xs font-semibold disabled:opacity-45"
                      style={{
                        borderColor: T.status.danger.border,
                        background: T.status.danger.bg,
                        color: T.status.danger.text,
                      }}
                    >
                      <AlertTriangle className="w-3.5 h-3.5" /> Request changes
                    </button>
                    <button
                      type="button"
                      disabled={submittingDecision}
                      onClick={handleApprove}
                      className="flex items-center justify-center gap-1.5 py-2.5 rounded-lg text-xs font-semibold disabled:opacity-45"
                      style={{ background: "#047857", color: "#FFFFFF" }}
                    >
                      {submittingDecision ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ShieldCheck className="w-3.5 h-3.5" />}
                      Approve
                    </button>
                  </div>

                  <div className="pt-2 border-t text-[11px]" style={{ borderColor: T.divider, color: T.textMuted }}>
                    Mentor approval marks this specific document as <strong>Mentor approved</strong> without altering other documents of the course.
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </>
    );
  }

  // Queue View
  return (
    <>
      <Toaster />
      <div className="p-6 max-w-7xl mx-auto space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
              Cluster Mentor Dashboard
            </h1>
            <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
              Submissions across your assigned academic clusters. Inspect sections, verify revisions, comment, rate, and approve.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={courseFilter}
              onChange={(e) => setCourseFilter(e.target.value)}
              placeholder="Filter course code/name..."
              className="px-3 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All statuses</option>
              <option value="submitted">Pending review</option>
              <option value="under_review">Under review</option>
              <option value="changes_requested">Changes requested</option>
              <option value="resubmitted">Resubmitted</option>
              <option value="approved">Approved</option>
            </select>
            <select
              value={docFilter}
              onChange={(e) => setDocFilter(e.target.value)}
              className="px-3 py-1.5 rounded-lg border text-xs"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">All document types</option>
              <option value="aap">AAP</option>
              <option value="detailed_syllabus">Detailed Syllabus</option>
              <option value="question_paper">Question Paper</option>
              <option value="question_paper_audit">Question Paper Audit</option>
              <option value="lecturer_guide">Lecturer Guide (Handbook)</option>
            </select>
          </div>
        </div>

        <div className="rounded-xl border overflow-hidden" style={{ ...CARD, borderColor: T.border }}>
          {loading ? (
            <div className="p-8 flex items-center justify-center gap-2 text-xs" style={{ color: T.textSecondary }}>
              <Loader2 className="w-4 h-4 animate-spin" /> Loading assigned submissions...
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b" style={{ background: T.surfaceSunken, borderColor: T.divider, color: T.textSecondary }}>
                    <th className="text-left px-4 py-2.5 font-semibold">Course & Document</th>
                    <th className="text-left px-4 py-2.5 font-semibold">Cluster</th>
                    <th className="text-left px-4 py-2.5 font-semibold">Faculty</th>
                    <th className="text-left px-4 py-2.5 font-semibold">Status</th>
                    <th className="text-left px-4 py-2.5 font-semibold">Rating</th>
                    <th className="text-left px-4 py-2.5 font-semibold">Submitted</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredSubs.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-10 text-center" style={{ color: T.textMuted }}>
                        No submissions match the selected filters in your clusters.
                      </td>
                    </tr>
                  ) : (
                    filteredSubs.map((s) => (
                      <tr
                        key={s.id}
                        onClick={() => void openSubmission(s.id)}
                        className="border-b cursor-pointer hover:opacity-90"
                        style={{ borderColor: T.divider }}
                      >
                        <td className="px-4 py-3">
                          <div className="font-semibold" style={{ color: T.textPrimary }}>
                            {s.course_code ? `${s.course_code} — ` : ""}{s.course_name}
                          </div>
                          <div className="text-[11px]" style={{ color: T.textMuted }}>
                            {s.document_label} • v{s.version_no}
                          </div>
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textPrimary }}>{s.cluster_name}</td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>{s.faculty_name}</td>
                        <td className="px-4 py-3"><ReviewStatusChip status={s.status} /></td>
                        <td className="px-4 py-3">{s.rating ? `${s.rating}/5 ★` : "--"}</td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>
                          {new Date(s.submitted_at).toLocaleString()}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
