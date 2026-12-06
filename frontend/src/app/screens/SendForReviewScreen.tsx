import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import {
  AlertTriangle,
  CheckCircle2,
  CheckSquare,
  ChevronRight,
  Clock,
  ExternalLink,
  Loader2,
  MessageSquare,
  Plus,
  RotateCcw,
  Send,
  Square,
  Star,
  UserPlus,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import {
  DocumentLifecycleBadge,
  ReviewStatusChip,
} from "../components/DocumentLifecycleBadge";
import { Skeleton } from "../components/ui/skeleton";
import { getDisplayName } from "../lib/userUtils";
import {
  courseApi,
  reviewsApi,
  type ClusterItem,
  type CourseLifecycleResponse,
  type CourseListItem,
  type ReviewSubmissionDetail,
  type ReviewSubmissionItem,
} from "../lib/api";

const LOCKED_REVIEW_STATUSES = new Set(["submitted", "under_review", "resubmitted"]);

export function SendForReviewScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialSubId = searchParams.get("submission");

  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>("");
  const [lifecycle, setLifecycle] = useState<CourseLifecycleResponse | null>(null);
  const [selectedDocTypes, setSelectedDocTypes] = useState<string[]>([]);

  const [clusters, setClusters] = useState<ClusterItem[]>([]);
  const [selectedClusterId, setSelectedClusterId] = useState<string>("");
  const [selectedMentorId, setSelectedMentorId] = useState<string>("");

  const [submissions, setSubmissions] = useState<ReviewSubmissionItem[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<ReviewSubmissionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [resubmitting, setResubmitting] = useState(false);

  // Comment reply drafts keyed by commentId
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [replyingId, setReplyingId] = useState<string | null>(null);

  // Simple inline cluster admin / seed helper
  const [showAdmin, setShowAdmin] = useState(false);
  const [assignEmail, setAssignEmail] = useState("");
  const [assignRole, setAssignRole] = useState<"mentor" | "faculty">("mentor");
  const [newClusterName, setNewClusterName] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [cList, clList, mySubs] = await Promise.all([
        courseApi.list(),
        reviewsApi.listClusters(),
        reviewsApi.mine(),
      ]);
      setCourses(cList);
      setClusters(clList);
      setSubmissions(mySubs);
      if (cList.length > 0 && !selectedCourseId) {
        setSelectedCourseId(cList[0].id);
      }
      if (clList.length > 0 && !selectedClusterId) {
        setSelectedClusterId(clList[0].id);
        if (clList[0].mentors.length > 0) {
          setSelectedMentorId(clList[0].mentors[0].id);
        }
      }
      if (initialSubId) {
        const det = await reviewsApi.getDetail(initialSubId);
        setSelectedDetail(det);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load review workflow data");
    } finally {
      setLoading(false);
    }
  }, [initialSubId, selectedClusterId, selectedCourseId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!selectedCourseId) {
      setLifecycle(null);
      return;
    }
    reviewsApi
      .getCourseLifecycle(selectedCourseId)
      .then(setLifecycle)
      .catch(() => setLifecycle(null));
  }, [selectedCourseId]);

  const activeCourse = courses.find((c) => c.id === selectedCourseId) ?? null;

  useEffect(() => {
    if (!activeCourse || clusters.length === 0) return;
    // Auto-select cluster linked to course OR unique subject match
    if (activeCourse.cluster_id && clusters.some((c) => c.id === activeCourse.cluster_id)) {
      setSelectedClusterId(activeCourse.cluster_id);
      return;
    }
    const cname = (activeCourse.course_name || "").trim().toLowerCase();
    if (!cname) return;
    const exactMatches = clusters.filter((cl) => cl.name.trim().toLowerCase() === cname);
    if (exactMatches.length === 1) {
      setSelectedClusterId(exactMatches[0].id);
      return;
    }
    const partialMatches = clusters.filter((cl) => {
      const clLow = cl.name.trim().toLowerCase();
      return cname.includes(clLow) || clLow.includes(cname);
    });
    if (partialMatches.length === 1) {
      setSelectedClusterId(partialMatches[0].id);
    }
  }, [activeCourse, clusters]);

  const activeCluster = clusters.find((c) => c.id === selectedClusterId) ?? null;

  useEffect(() => {
    if (!activeCluster) {
      setSelectedMentorId("");
      return;
    }
    if (!activeCluster.mentors.some((m) => m.id === selectedMentorId)) {
      setSelectedMentorId(activeCluster.mentors[0]?.id ?? "");
    }
  }, [activeCluster, selectedMentorId]);

  const docEntries = lifecycle
    ? Object.values(lifecycle.documents).filter(
        (d) => d.document_type !== "lecturer_notes" && d.has_equivalent
      )
    : [];

  const isDocLocked = (doc: (typeof docEntries)[number]) =>
    Boolean(doc.latest_review_status && LOCKED_REVIEW_STATUSES.has(doc.latest_review_status));

  const selectableDocs = docEntries.filter((d) => !isDocLocked(d));
  const allSelectableChecked =
    selectableDocs.length > 0 && selectableDocs.every((d) => selectedDocTypes.includes(d.document_type));

  // Clear or prune selected checkboxes when course lifecycle updates
  useEffect(() => {
    setSelectedDocTypes((prev) =>
      prev.filter((dt) => {
        const d = docEntries.find((item) => item.document_type === dt);
        return d && !isDocLocked(d);
      })
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lifecycle, selectedCourseId]);

  const toggleDocSelection = (docType: string) => {
    setSelectedDocTypes((prev) =>
      prev.includes(docType) ? prev.filter((x) => x !== docType) : [...prev, docType]
    );
  };

  const handleToggleSelectAll = () => {
    if (allSelectableChecked) {
      setSelectedDocTypes([]);
    } else {
      setSelectedDocTypes(selectableDocs.map((d) => d.document_type));
    }
  };

  const handleSubmitForReview = async () => {
    if (!selectedCourseId || !selectedClusterId || !selectedMentorId) {
      toast.error("Select a course, cluster, and mentor first.");
      return;
    }
    if (selectedDocTypes.length === 0) {
      toast.error("Select at least one document to submit for review.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await reviewsApi.submitBatch({
        course_id: selectedCourseId,
        document_types: selectedDocTypes,
        cluster_id: selectedClusterId,
        mentor_id: selectedMentorId,
      });
      const createdList = res.submissions ?? [];
      toast.success(
        createdList.length === 1
          ? `Submitted ${createdList[0].document_label} (v${createdList[0].version_no}) to ${createdList[0].mentor_name}`
          : `Submitted ${createdList.length} documents independently to ${createdList[0]?.mentor_name ?? "Cluster Mentor"}`
      );
      setSelectedDocTypes([]);
      const [mySubs, lc] = await Promise.all([
        reviewsApi.mine(),
        reviewsApi.getCourseLifecycle(selectedCourseId),
      ]);
      setSubmissions(mySubs);
      setLifecycle(lc);
      if (createdList.length > 0) {
        const det = await reviewsApi.getDetail(createdList[0].id);
        setSelectedDetail(det);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Submission failed");
    } finally {
      setSubmitting(false);
    }
  };

  const openRow = async (subId: string) => {
    try {
      const det = await reviewsApi.getDetail(subId);
      setSelectedDetail(det);
      setSearchParams({ submission: subId });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load submission detail");
    }
  };

  const handleReply = async (commentId: string) => {
    if (!selectedDetail) return;
    const text = (replyDrafts[commentId] ?? "").trim();
    if (!text) {
      toast.error("Please enter a reply first.");
      return;
    }
    setReplyingId(commentId);
    try {
      await reviewsApi.reply(selectedDetail.submission.id, {
        comment_id: commentId,
        faculty_reply: text,
        resolve: true,
      });
      toast.success("Reply saved and comment marked resolved");
      setReplyDrafts((p) => ({ ...p, [commentId]: "" }));
      const det = await reviewsApi.getDetail(selectedDetail.submission.id);
      setSelectedDetail(det);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Reply failed");
    } finally {
      setReplyingId(null);
    }
  };

  const handleResubmit = async () => {
    if (!selectedDetail) return;
    setResubmitting(true);
    try {
      const vNext = await reviewsApi.resubmit(selectedDetail.submission.id);
      toast.success(`Resubmitted ${vNext.document_label} as v${vNext.version_no}`);
      const [mySubs, det] = await Promise.all([
        reviewsApi.mine(),
        reviewsApi.getDetail(vNext.id),
      ]);
      setSubmissions(mySubs);
      setSelectedDetail(det);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Resubmission failed");
    } finally {
      setResubmitting(false);
    }
  };

  const handleAssignMember = async () => {
    if (!selectedClusterId || !assignEmail.trim()) return;
    try {
      await reviewsApi.assignMember(selectedClusterId, { email: assignEmail.trim(), role: assignRole });
      toast.success(`Assigned ${assignEmail} as ${assignRole}`);
      setAssignEmail("");
      setClusters(await reviewsApi.listClusters());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Member assignment failed");
    }
  };

  const handleCreateCluster = async () => {
    if (!newClusterName.trim()) return;
    try {
      const cl = await reviewsApi.createCluster({ name: newClusterName.trim() });
      toast.success(`Cluster '${cl.name}' created`);
      setNewClusterName("");
      const updated = await reviewsApi.listClusters();
      setClusters(updated);
      setSelectedClusterId(cl.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create cluster");
    }
  };

  return (
    <>
      <Toaster />
      <div className="p-6 max-w-7xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
              Send for Cluster Mentor Review
            </h1>
            <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
              Submit one or more course documents for Cluster Mentor feedback, reply to section comments, and track independent review approvals.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowAdmin((v) => !v)}
            className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg border font-medium"
            style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textSecondary }}
          >
            <UserPlus className="w-3.5 h-3.5" />
            Manage Clusters & Mentors
          </button>
        </div>

        {/* Optional Cluster & Mentor Admin Panel */}
        {showAdmin && (
          <div className="rounded-xl p-4 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                Cluster & Membership Administration
              </span>
              <button
                type="button"
                onClick={async () => {
                  const res = await reviewsApi.seedClusters();
                  setClusters(res);
                  toast.success("Default IT subject clusters seeded");
                }}
                className="text-xs px-2.5 py-1 rounded border"
                style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
              >
                Seed Default Clusters
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="flex gap-2">
                <input
                  value={newClusterName}
                  onChange={(e) => setNewClusterName(e.target.value)}
                  placeholder="New cluster name (e.g. Cloud Computing)"
                  className="flex-1 px-3 py-1.5 rounded-lg border text-xs"
                  style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                />
                <button
                  type="button"
                  onClick={handleCreateCluster}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  <Plus className="w-3.5 h-3.5" /> Add
                </button>
              </div>
              <div className="flex gap-2">
                <input
                  value={assignEmail}
                  onChange={(e) => setAssignEmail(e.target.value)}
                  placeholder="User email to assign to selected cluster"
                  className="flex-1 px-3 py-1.5 rounded-lg border text-xs"
                  style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                />
                <select
                  value={assignRole}
                  onChange={(e) => setAssignRole(e.target.value as "mentor" | "faculty")}
                  className="px-2 py-1.5 rounded-lg border text-xs"
                  style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                >
                  <option value="mentor">Mentor</option>
                  <option value="faculty">Faculty</option>
                </select>
                <button
                  type="button"
                  onClick={handleAssignMember}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  Assign
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Submission Composer Card */}
        <div className="rounded-xl p-5 border space-y-4" style={{ ...CARD, borderColor: T.border }}>
          <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
            1. Submit Document(s) for Cluster Review
          </h2>

          {loading ? (
            <div className="space-y-4 py-1" aria-busy="true" aria-label="Loading courses and clusters">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <Skeleton className="h-9 w-full rounded-lg" />
                <Skeleton className="h-9 w-full rounded-lg" />
                <Skeleton className="h-9 w-full rounded-lg" />
              </div>
              <div className="flex justify-end">
                <Skeleton className="h-9 w-40 rounded-lg" />
              </div>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-medium mb-1" style={{ color: T.textSecondary }}>
                    Course
                  </label>
                  <select
                    value={selectedCourseId}
                    onChange={(e) => setSelectedCourseId(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border text-xs"
                    style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                  >
                    {courses.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.course_code ? `${c.course_code} — ${c.course_name}` : c.course_name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium mb-1" style={{ color: T.textSecondary }}>
                    Cluster
                  </label>
                  <select
                    value={selectedClusterId}
                    onChange={(e) => setSelectedClusterId(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border text-xs"
                    style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                  >
                    {[...clusters]
                      .sort((a, b) => a.name.localeCompare(b.name))
                      .map((cl) => (
                        <option key={cl.id} value={cl.id}>
                          {cl.name}
                        </option>
                      ))}
                  </select>
                  {activeCluster && (
                    <p className="text-[11px] mt-1" style={{ color: T.textMuted }}>
                      {activeCluster.mentors.length > 0
                        ? `Mentor${activeCluster.mentors.length > 1 ? "s" : ""}: ${activeCluster.mentors.map((m) => getDisplayName(m)).join(", ")}`
                        : "No mentor assigned to this cluster yet"}
                    </p>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-medium mb-1" style={{ color: T.textSecondary }}>
                    Cluster Mentor
                  </label>
                  <select
                    value={selectedMentorId}
                    onChange={(e) => setSelectedMentorId(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border text-xs"
                    style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                  >
                    {activeCluster && activeCluster.mentors.length > 0 ? (
                      activeCluster.mentors.map((m) => (
                        <option key={m.id} value={m.id}>
                          {getDisplayName(m)}
                        </option>
                      ))
                    ) : (
                      <option value="">No mentor assigned to this cluster yet</option>
                    )}
                  </select>
                </div>
              </div>

              {/* Multi-select per-document picker */}
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <label className="text-xs font-medium" style={{ color: T.textSecondary }}>
                    Select Documents (check one or more; each gets an independent submission & status)
                  </label>
                  <button
                    type="button"
                    disabled={selectableDocs.length === 0}
                    onClick={handleToggleSelectAll}
                    className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-md border disabled:opacity-45"
                    style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textPrimary }}
                  >
                    {allSelectableChecked ? (
                      <CheckSquare className="w-3.5 h-3.5" style={{ color: T.accent }} />
                    ) : (
                      <Square className="w-3.5 h-3.5" style={{ color: T.textSecondary }} />
                    )}
                    {allSelectableChecked ? "Deselect all" : "Select all"}
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {docEntries.map((doc) => {
                    const locked = isDocLocked(doc);
                    const isChecked = selectedDocTypes.includes(doc.document_type);
                    return (
                      <button
                        key={doc.document_type}
                        type="button"
                        disabled={locked}
                        onClick={() => !locked && toggleDocSelection(doc.document_type)}
                        className="text-left p-3 rounded-lg border transition-all disabled:opacity-65 disabled:cursor-not-allowed"
                        style={{
                          background: isChecked ? T.surfaceSunken : T.pageBg,
                          borderColor: isChecked ? T.accent : T.divider,
                          outline: isChecked ? `1px solid ${T.accent}` : "none",
                        }}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            {locked ? (
                              <Clock className="w-4 h-4 shrink-0" style={{ color: T.textMuted }} />
                            ) : isChecked ? (
                              <CheckSquare className="w-4 h-4 shrink-0" style={{ color: T.accent }} />
                            ) : (
                              <Square className="w-4 h-4 shrink-0" style={{ color: T.textSecondary }} />
                            )}
                            <span className="text-xs font-semibold truncate" style={{ color: T.textPrimary }}>
                              {doc.label}
                            </span>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {doc.latest_review_status && (
                              <ReviewStatusChip status={doc.latest_review_status} />
                            )}
                            <DocumentLifecycleBadge state={doc.lifecycle_state} compact />
                          </div>
                        </div>
                        <p className="text-[11px] mt-1.5 pl-6 line-clamp-2" style={{ color: T.textMuted }}>
                          {locked
                            ? `In review (${doc.latest_review_status?.replace(/_/g, " ")}, v${doc.latest_version_no}) — cannot duplicate while active`
                            : doc.latest_review_status === "changes_requested"
                            ? `Changes requested (v${doc.latest_version_no}) — check to re-submit updated version`
                            : doc.latest_review_status === "approved"
                            ? `Mentor approved (v${doc.latest_version_no}) — check to submit a newer revision`
                            : "Ready to submit"}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                {selectedCourseId && (
                  <button
                    type="button"
                    onClick={() =>
                      navigate(`/review?course=${encodeURIComponent(selectedCourseId)}&doc=aap`)
                    }
                    className="flex items-center gap-1.5 text-xs underline"
                    style={{ color: T.textAccent }}
                  >
                    <ExternalLink className="w-3.5 h-3.5" /> Open Review & Approve Hub
                  </button>
                )}
                <div className="ml-auto flex items-center gap-3">
                  {selectedDocTypes.length > 0 && (
                    <span className="text-xs font-medium" style={{ color: T.textSecondary }}>
                      {selectedDocTypes.length} selected
                    </span>
                  )}
                  <button
                    type="button"
                    disabled={submitting || selectedDocTypes.length === 0 || !selectedMentorId}
                    onClick={handleSubmitForReview}
                    className="flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-45"
                    style={{ background: T.accent, color: T.textOnAccent }}
                  >
                    {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                    {selectedDocTypes.length > 1
                      ? `Submit for Cluster Review (${selectedDocTypes.length})`
                      : "Submit for Cluster Review"}
                  </button>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Review Tracking Table */}
        <div className="rounded-xl border overflow-hidden" style={{ ...CARD, borderColor: T.border }}>
          <div className="px-5 py-3.5 border-b flex items-center justify-between" style={{ borderColor: T.divider }}>
            <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
              2. Review Tracking ({submissions.length})
            </h2>
            <span className="text-xs" style={{ color: T.textMuted }}>
              Click any submission row to view feedback, reply to comments, or resubmit
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b" style={{ background: T.surfaceSunken, borderColor: T.divider, color: T.textSecondary }}>
                  <th className="text-left px-4 py-2.5 font-semibold">Document</th>
                  <th className="text-left px-4 py-2.5 font-semibold">Status</th>
                  <th className="text-left px-4 py-2.5 font-semibold">Mentor</th>
                  <th className="text-left px-4 py-2.5 font-semibold">Rating</th>
                  <th className="text-left px-4 py-2.5 font-semibold">Updated</th>
                  <th className="w-8" />
                </tr>
              </thead>
              <tbody>
                {submissions.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center" style={{ color: T.textMuted }}>
                      No submissions yet. Approve a document and submit it above.
                    </td>
                  </tr>
                ) : (
                  submissions.map((s) => {
                    const isOpen = selectedDetail?.submission.id === s.id;
                    return (
                      <tr
                        key={s.id}
                        onClick={() => void openRow(s.id)}
                        className="border-b cursor-pointer transition-colors"
                        style={{
                          borderColor: T.divider,
                          background: isOpen ? T.surfaceSunken : "transparent",
                        }}
                      >
                        <td className="px-4 py-3">
                          <div className="font-semibold" style={{ color: T.textPrimary }}>
                            {s.course_code ? `${s.course_code} — ` : ""}{s.document_label}
                          </div>
                          <div className="text-[11px]" style={{ color: T.textMuted }}>
                            v{s.version_no} • {s.cluster_name}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <ReviewStatusChip status={s.status} />
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textPrimary }}>
                          {s.mentor_name}
                        </td>
                        <td className="px-4 py-3">
                          {s.rating ? (
                            <span className="inline-flex items-center gap-1 font-semibold" style={{ color: T.textPrimary }}>
                              <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-500" />
                              {s.rating}/5
                            </span>
                          ) : (
                            <span style={{ color: T.textMuted }}>--</span>
                          )}
                        </td>
                        <td className="px-4 py-3" style={{ color: T.textSecondary }}>
                          {new Date(s.updated_at || s.submitted_at).toLocaleString()}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <ChevronRight className="w-4 h-4" style={{ color: T.textMuted }} />
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Submission Feedback & History Drawer/Panel */}
        {selectedDetail && (
          <div className="rounded-xl p-5 border space-y-5" style={{ ...CARD, borderColor: T.accentBorder }}>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b pb-3" style={{ borderColor: T.divider }}>
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-base font-bold" style={{ color: T.textPrimary }}>
                    {selectedDetail.submission.course_name} — {selectedDetail.submission.document_label} (v{selectedDetail.submission.version_no})
                  </h3>
                  <ReviewStatusChip status={selectedDetail.submission.status} />
                  <DocumentLifecycleBadge
                    state={
                      selectedDetail.submission.status === "approved"
                        ? "mentor_approved"
                        : lifecycle?.documents?.[selectedDetail.submission.document_type]?.lifecycle_state ||
                          "ai_generated"
                    }
                  />
                </div>
                <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                  Cluster: {selectedDetail.submission.cluster_name} • Mentor: {selectedDetail.submission.mentor_name}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    navigate(
                      `/review?course=${encodeURIComponent(selectedDetail.submission.course_id)}&doc=${encodeURIComponent(
                        selectedDetail.submission.document_type === "lecturer_guide"
                          ? "handbook"
                          : selectedDetail.submission.document_type === "question_paper_audit"
                          ? "audit"
                          : selectedDetail.submission.document_type
                      )}`
                    )
                  }
                  className="px-3 py-1.5 rounded-lg border text-xs font-medium"
                  style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                >
                  Edit Document in Review Hub
                </button>
                <button
                  type="button"
                  disabled={selectedDetail.submission.status !== "changes_requested" || resubmitting}
                  onClick={handleResubmit}
                  title={
                    selectedDetail.submission.status === "changes_requested"
                      ? "Create a new immutable version from current edits"
                      : "Resubmit is only enabled when status is Changes requested"
                  }
                  className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold disabled:opacity-40"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  {resubmitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RotateCcw className="w-3.5 h-3.5" />}
                  Resubmit Updated Version
                </button>
              </div>
            </div>

            {/* Overall Feedback & Required Corrections */}
            {selectedDetail.submission.overall_feedback && (
              <div
                className="p-3.5 rounded-lg border"
                style={{
                  background: selectedDetail.submission.status === "changes_requested" ? T.status.warning.bg : T.surfaceSunken,
                  borderColor: selectedDetail.submission.status === "changes_requested" ? T.status.warning.border : T.divider,
                }}
              >
                <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textPrimary }}>
                  <AlertTriangle className="w-3.5 h-3.5" />
                  Mentor Overall Feedback {selectedDetail.submission.rating ? `(${selectedDetail.submission.rating}/5 ★)` : ""}
                </div>
                <p className="text-xs mt-1 whitespace-pre-wrap" style={{ color: T.textSecondary }}>
                  {selectedDetail.submission.overall_feedback}
                </p>
              </div>
            )}

            {/* Section-wise Comments + Reply Box */}
            <div className="space-y-3">
              <h4 className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                <MessageSquare className="w-3.5 h-3.5" />
                Section-wise Feedback & Required Corrections ({selectedDetail.comments.length})
              </h4>
              {selectedDetail.comments.length === 0 ? (
                <p className="text-xs italic" style={{ color: T.textMuted }}>
                  No section-specific mentor comments recorded on this version yet.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {selectedDetail.comments.map((cm) => (
                    <div
                      key={cm.id}
                      className="p-3 rounded-lg border space-y-2"
                      style={{
                        borderColor: cm.kind === "required_change" && !cm.resolved ? T.status.danger.border : T.divider,
                        background: T.pageBg,
                      }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-mono px-2 py-0.5 rounded" style={{ background: T.surfaceSunken, color: T.textPrimary }}>
                            {cm.section_key}
                          </span>
                          <span className="text-[11px] font-semibold uppercase" style={{ color: cm.kind === "required_change" ? T.status.danger.text : T.textAccent }}>
                            {cm.kind.replace("_", " ")}
                          </span>
                        </div>
                        {cm.resolved ? (
                          <span className="inline-flex items-center gap-1 text-[11px] font-semibold" style={{ color: T.status.success.text }}>
                            <CheckCircle2 className="w-3.5 h-3.5" /> Resolved
                          </span>
                        ) : (
                          <span className="text-[11px]" style={{ color: T.status.warning.text }}>Open</span>
                        )}
                      </div>
                      <p className="text-xs" style={{ color: T.textPrimary }}>{cm.text}</p>
                      {cm.faculty_reply && (
                        <div className="pl-3 border-l-2 text-xs" style={{ borderColor: T.accent, color: T.textSecondary }}>
                          <span className="font-semibold">Faculty reply:</span> {cm.faculty_reply}
                        </div>
                      )}
                      {!cm.resolved && (
                        <div className="flex gap-2 pt-1">
                          <input
                            value={replyDrafts[cm.id] ?? ""}
                            onChange={(e) => setReplyDrafts((p) => ({ ...p, [cm.id]: e.target.value }))}
                            placeholder="Write faculty response to mark resolved..."
                            className="flex-1 px-2.5 py-1.5 rounded border text-xs"
                            style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                          />
                          <button
                            type="button"
                            disabled={replyingId === cm.id}
                            onClick={() => void handleReply(cm.id)}
                            className="px-3 py-1.5 rounded text-xs font-medium"
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            {replyingId === cm.id ? "Saving..." : "Reply & Resolve"}
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Versions & Event History Timeline */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t" style={{ borderColor: T.divider }}>
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: T.textSecondary }}>
                  Submission Versions ({selectedDetail.versions.length})
                </h4>
                <div className="space-y-1.5">
                  {selectedDetail.versions.map((v) => (
                    <button
                      key={v.id}
                      type="button"
                      onClick={() => void openRow(v.id)}
                      className="w-full flex items-center justify-between px-3 py-2 rounded-lg border text-xs"
                      style={{
                        borderColor: v.id === selectedDetail.submission.id ? T.accent : T.divider,
                        background: v.id === selectedDetail.submission.id ? T.surfaceSunken : "transparent",
                      }}
                    >
                      <span className="font-semibold" style={{ color: T.textPrimary }}>Version {v.version_no}</span>
                      <div className="flex items-center gap-2">
                        <ReviewStatusChip status={v.status} />
                      </div>
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider mb-2 flex items-center gap-1" style={{ color: T.textSecondary }}>
                  <Clock className="w-3.5 h-3.5" /> History Timeline
                </h4>
                <div className="space-y-1.5 max-h-48 overflow-y-auto">
                  {selectedDetail.history.map((ev) => (
                    <div key={ev.id} className="text-xs flex items-start justify-between gap-2 px-2 py-1 rounded" style={{ background: T.pageBg }}>
                      <div>
                        <span className="font-semibold" style={{ color: T.textPrimary }}>{ev.event.replace("_", " ")}</span>
                        <span style={{ color: T.textSecondary }}> by {ev.actor_name}</span>
                      </div>
                      <span className="text-[10px]" style={{ color: T.textMuted }}>
                        {new Date(ev.at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
