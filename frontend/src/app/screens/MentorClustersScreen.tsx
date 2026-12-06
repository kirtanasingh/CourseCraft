import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import {
  ArrowLeft,
  ArrowRightLeft,
  BookOpen,
  Layers,
  Lock,
  Plus,
  RefreshCw,
  ShieldCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { ReviewStatusChip } from "../components/DocumentLifecycleBadge";
import { SkeletonCard } from "../components/ui/skeleton";
import { getDisplayName } from "../lib/userUtils";
import {
  mentorApi,
  reviewsApi,
  type ClusterItem,
  type MentorClusterMatrix,
} from "../lib/api";

const MATRIX_COLS = [
  { key: "aap", label: "AAP" },
  { key: "detailed_syllabus", label: "Detailed Syllabus" },
  { key: "question_paper", label: "Question Paper" },
  { key: "question_paper_audit", label: "Audit" },
  { key: "lecturer_guide", label: "Lecturer Guide" },
];

export function MentorClustersScreen({ manageOnly = false }: { manageOnly?: boolean }) {
  const T = useTheme();
  const CARD = T.cardStyle;
  const navigate = useNavigate();
  const { user, hasMentorRole } = useAuth();

  const canEdit = Boolean(hasMentorRole || (user?.roles ?? []).includes("admin"));

  const [tab, setTab] = useState<"manage" | "matrix">(manageOnly ? "manage" : "manage");
  const [clusters, setClusters] = useState<ClusterItem[]>([]);
  const [matrixClusters, setMatrixClusters] = useState<MentorClusterMatrix[]>([]);
  const [loading, setLoading] = useState(true);

  // Create cluster form
  const [newClusterName, setNewClusterName] = useState("");
  const [newClusterDesc, setNewClusterDesc] = useState("");
  const [creatingCluster, setCreatingCluster] = useState(false);

  // Per-cluster member add drafts
  const [memberDrafts, setMemberDrafts] = useState<
    Record<string, { email: string; role: "mentor" | "faculty" }>
  >({});

  // Per-cluster assign new/unassigned subject drafts
  const [newSubjDrafts, setNewSubjDrafts] = useState<
    Record<string, { prefix: string; title: string }>
  >({});

  // Move target per subject (`prefix` -> `targetClusterId`)
  const [moveTargets, setMoveTargets] = useState<Record<string, string>>({});
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [clList, matList] = await Promise.all([
        reviewsApi.listClusters(),
        !manageOnly && hasMentorRole ? mentorApi.getClustersMatrix().catch(() => []) : Promise.resolve([]),
      ]);
      setClusters(clList);
      setMatrixClusters(matList);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load clusters");
    } finally {
      setLoading(false);
    }
  }, [hasMentorRole, manageOnly]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateCluster = async () => {
    const name = newClusterName.trim();
    if (!name) {
      toast.error("Enter a cluster name.");
      return;
    }
    setCreatingCluster(true);
    try {
      const created = await reviewsApi.createCluster({
        name,
        description: newClusterDesc.trim() || undefined,
      });
      toast.success(`Cluster '${created.name}' created`);
      setNewClusterName("");
      setNewClusterDesc("");
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to create cluster");
    } finally {
      setCreatingCluster(false);
    }
  };

  const handleSeedClusters = async () => {
    setBusyKey("seed");
    try {
      await reviewsApi.seedClusters();
      toast.success("IT subject clusters and programme mappings synced");
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to seed clusters");
    } finally {
      setBusyKey(null);
    }
  };

  const handleAddMember = async (clusterId: string) => {
    const draft = memberDrafts[clusterId] ?? { email: "", role: "mentor" as const };
    const email = draft.email.trim();
    if (!email) {
      toast.error("Enter a user email address.");
      return;
    }
    setBusyKey(`add:${clusterId}`);
    try {
      await reviewsApi.assignMember(clusterId, { email, role: draft.role });
      toast.success(`Added ${email} as ${draft.role}`);
      setMemberDrafts((p) => ({ ...p, [clusterId]: { email: "", role: draft.role } }));
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to assign member");
    } finally {
      setBusyKey(null);
    }
  };

  const handleRemoveMember = async (clusterId: string, userId: string, role: "mentor" | "faculty", name: string) => {
    setBusyKey(`rm:${clusterId}:${userId}:${role}`);
    try {
      await reviewsApi.removeMember(clusterId, userId, role);
      toast.success(`Removed ${name} (${role})`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to remove member");
    } finally {
      setBusyKey(null);
    }
  };

  const handleMoveSubject = async (prefix: string, currentClusterId: string, title?: string | null) => {
    const targetClusterId = moveTargets[prefix];
    if (!targetClusterId || targetClusterId === currentClusterId) {
      toast.error("Choose a different target cluster first.");
      return;
    }
    setBusyKey(`move:${prefix}`);
    try {
      const updatedTarget = await reviewsApi.moveSubject({
        subject_prefix: prefix,
        target_cluster_id: targetClusterId,
        subject_title: title || undefined,
      });
      toast.success(`Moved ${prefix} to ${updatedTarget.name}`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to move subject");
    } finally {
      setBusyKey(null);
    }
  };

  const handleAssignNewSubject = async (clusterId: string) => {
    const draft = newSubjDrafts[clusterId] ?? { prefix: "", title: "" };
    const prefix = draft.prefix.trim().toUpperCase();
    if (!prefix) {
      toast.error("Enter a course code or prefix (e.g. OEC02).");
      return;
    }
    setBusyKey(`assign-subj:${clusterId}`);
    try {
      const updated = await reviewsApi.moveSubject({
        subject_prefix: prefix,
        target_cluster_id: clusterId,
        subject_title: draft.title.trim() || undefined,
      });
      toast.success(`Assigned ${prefix} to ${updated.name}`);
      setNewSubjDrafts((p) => ({ ...p, [clusterId]: { prefix: "", title: "" } }));
      await loadAll();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to assign subject");
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <>
      <Toaster />
      <div className="h-full overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>
                Manage Clusters &amp; Mentors
              </h1>
              <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                Organize department subject areas, mapped course prefixes (theory + paired lab), cluster mentors, and teaching faculty.
              </p>
            </div>
            <div className="flex items-center gap-2">
              {manageOnly && (
                <button
                  type="button"
                  onClick={() => navigate("/send-for-review")}
                  className="inline-flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg border font-medium"
                  style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textPrimary }}
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  Back to Send for Review
                </button>
              )}
              {!manageOnly && hasMentorRole && (
                <div className="inline-flex rounded-lg border p-0.5" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                  <button
                    type="button"
                    onClick={() => setTab("manage")}
                    className="px-3 py-1 rounded-md text-xs font-medium"
                    style={{
                      background: tab === "manage" ? T.accent : "transparent",
                      color: tab === "manage" ? T.textOnAccent : T.textSecondary,
                    }}
                  >
                    Manage Clusters &amp; Subjects
                  </button>
                  <button
                    type="button"
                    onClick={() => setTab("matrix")}
                    className="px-3 py-1 rounded-md text-xs font-medium"
                    style={{
                      background: tab === "matrix" ? T.accent : "transparent",
                      color: tab === "matrix" ? T.textOnAccent : T.textSecondary,
                    }}
                  >
                    Document Coverage Matrix
                  </button>
                </div>
              )}
            </div>
          </div>

          {!canEdit && (
            <div
              className="rounded-xl p-3.5 border flex items-center gap-2.5 text-xs"
              style={{
                borderColor: T.border,
                background: T.surfaceSunken,
                color: T.textSecondary,
              }}
            >
              <Lock className="w-4 h-4 shrink-0" style={{ color: T.textMuted }} />
              <span>
                Read-only view: only Cluster Mentors or Admins can create clusters, move subjects, or add/remove mentors and faculty.
              </span>
            </div>
          )}

          {canEdit && tab === "manage" && (
            <div className="rounded-xl p-4 border space-y-3" style={{ ...CARD, borderColor: T.border }}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                  <ShieldCheck className="w-3.5 h-3.5" style={{ color: T.accent }} />
                  Create Subject Cluster
                </span>
                <button
                  type="button"
                  disabled={busyKey === "seed"}
                  onClick={() => void handleSeedClusters()}
                  className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg border font-medium disabled:opacity-50"
                  style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                >
                  <RefreshCw className={`w-3 h-3 ${busyKey === "seed" ? "animate-spin" : ""}`} />
                  Sync IT Subject Clusters
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                <input
                  value={newClusterName}
                  onChange={(e) => setNewClusterName(e.target.value)}
                  placeholder="Cluster name (e.g. Robotics & Automation)"
                  className="px-3 py-1.5 rounded-lg border text-xs"
                  style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                />
                <input
                  value={newClusterDesc}
                  onChange={(e) => setNewClusterDesc(e.target.value)}
                  placeholder="Short description (optional)"
                  className="px-3 py-1.5 rounded-lg border text-xs"
                  style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                />
                <button
                  type="button"
                  disabled={creatingCluster || !newClusterName.trim()}
                  onClick={() => void handleCreateCluster()}
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold disabled:opacity-45"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  <Plus className="w-3.5 h-3.5" />
                  Create Cluster
                </button>
              </div>
            </div>
          )}

          {loading ? (
            <div className="space-y-4" aria-busy="true" aria-label="Loading clusters">
              <SkeletonCard lines={4} />
              <SkeletonCard lines={4} />
            </div>
          ) : tab === "manage" ? (
            <div className="space-y-4">
              {clusters.length === 0 ? (
                <div className="rounded-xl p-10 text-center border space-y-1" style={{ ...CARD, borderColor: T.border }}>
                  <Layers className="w-7 h-7 mx-auto" style={{ color: T.textMuted }} />
                  <p className="text-sm font-medium" style={{ color: T.textPrimary }}>No clusters available</p>
                </div>
              ) : (
                clusters.map((cl) => {
                  const subjects = cl.subjects ?? [];
                  const memDraft = memberDrafts[cl.id] ?? { email: "", role: "mentor" as const };
                  const subjDraft = newSubjDrafts[cl.id] ?? { prefix: "", title: "" };
                  return (
                    <div key={cl.id} className="rounded-xl p-5 border space-y-4" style={{ ...CARD, borderColor: T.border }}>
                      <div className="flex flex-wrap items-start justify-between gap-3 border-b pb-3" style={{ borderColor: T.divider }}>
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <h2 className="text-base font-semibold" style={{ color: T.textPrimary }}>
                              {cl.name}
                            </h2>
                            <span
                              className="px-2 py-0.5 rounded-full text-[10px] font-medium border"
                              style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textSecondary }}
                            >
                              {cl.department || "Information Technology"}
                            </span>
                            <span
                              className="px-2 py-0.5 rounded-full text-[10px] font-semibold"
                              style={{ background: T.surfaceSunken, color: T.textAccent }}
                            >
                              {subjects.length} subject{subjects.length === 1 ? "" : "s"}
                            </span>
                          </div>
                          {cl.description && (
                            <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                              {cl.description}
                            </p>
                          )}
                        </div>
                      </div>

                      {/* Mentors & Faculty Rosters */}
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div className="space-y-2">
                          <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                            <ShieldCheck className="w-3.5 h-3.5" style={{ color: T.accent }} />
                            Cluster Mentors ({cl.mentors.length})
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {cl.mentors.length === 0 ? (
                              <span className="text-xs italic" style={{ color: T.textMuted }}>
                                No mentor assigned
                              </span>
                            ) : (
                              cl.mentors.map((m) => (
                                <span
                                  key={m.id}
                                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs"
                                  style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textPrimary }}
                                >
                                  <span>{getDisplayName(m)}</span>
                                  {canEdit && (
                                    <button
                                      type="button"
                                      title={`Remove mentor ${getDisplayName(m)}`}
                                      onClick={() => void handleRemoveMember(cl.id, m.id, "mentor", getDisplayName(m))}
                                      className="hover:opacity-75"
                                    >
                                      <X className="w-3 h-3" style={{ color: T.status.danger.text }} />
                                    </button>
                                  )}
                                </span>
                              ))
                            )}
                          </div>
                        </div>

                        <div className="space-y-2">
                          <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                            <Users className="w-3.5 h-3.5" />
                            Teaching Faculty ({cl.faculty.length})
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {cl.faculty.length === 0 ? (
                              <span className="text-xs italic" style={{ color: T.textMuted }}>
                                No faculty assigned
                              </span>
                            ) : (
                              cl.faculty.map((f) => (
                                <span
                                  key={f.id}
                                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs"
                                  style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textPrimary }}
                                >
                                  <span>{getDisplayName(f)}</span>
                                  {canEdit && (
                                    <button
                                      type="button"
                                      title={`Remove faculty ${getDisplayName(f)}`}
                                      onClick={() => void handleRemoveMember(cl.id, f.id, "faculty", getDisplayName(f))}
                                      className="hover:opacity-75"
                                    >
                                      <X className="w-3 h-3" style={{ color: T.status.danger.text }} />
                                    </button>
                                  )}
                                </span>
                              ))
                            )}
                          </div>
                        </div>
                      </div>

                      {canEdit && (
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <input
                            value={memDraft.email}
                            onChange={(e) =>
                              setMemberDrafts((p) => ({
                                ...p,
                                [cl.id]: { email: e.target.value, role: memDraft.role },
                              }))
                            }
                            placeholder="User email to add to cluster..."
                            className="flex-1 min-w-[200px] px-2.5 py-1.5 rounded-lg border text-xs"
                            style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                          />
                          <select
                            value={memDraft.role}
                            onChange={(e) =>
                              setMemberDrafts((p) => ({
                                ...p,
                                [cl.id]: { email: memDraft.email, role: e.target.value as "mentor" | "faculty" },
                              }))
                            }
                            className="px-2.5 py-1.5 rounded-lg border text-xs"
                            style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                          >
                            <option value="mentor">Mentor</option>
                            <option value="faculty">Faculty</option>
                          </select>
                          <button
                            type="button"
                            disabled={busyKey === `add:${cl.id}`}
                            onClick={() => void handleAddMember(cl.id)}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium"
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            <UserPlus className="w-3.5 h-3.5" /> Add Member
                          </button>
                        </div>
                      )}

                      {/* Mapped Subjects + Move Between Clusters */}
                      <div className="space-y-2 pt-2 border-t" style={{ borderColor: T.divider }}>
                        <div className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                          <BookOpen className="w-3.5 h-3.5" />
                          Mapped Subjects ({subjects.length})
                        </div>
                        {subjects.length === 0 ? (
                          <p className="text-xs italic" style={{ color: T.textMuted }}>
                            No subjects mapped to {cl.name} yet.
                          </p>
                        ) : (
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            {subjects.map((subj) => {
                              const selectedDest = moveTargets[subj.subject_prefix] ?? "";
                              return (
                                <div
                                  key={subj.id}
                                  className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border text-xs"
                                  style={{ background: T.pageBg, borderColor: T.divider }}
                                >
                                  <div className="min-w-0">
                                    <span className="font-mono font-semibold" style={{ color: T.textAccent }}>
                                      {subj.subject_prefix}
                                    </span>
                                    <span className="ml-2 truncate" style={{ color: T.textPrimary }}>
                                      {subj.subject_title || subj.subject_prefix}
                                    </span>
                                  </div>
                                  {canEdit && (
                                    <div className="flex items-center gap-1.5 shrink-0">
                                      <select
                                        value={selectedDest}
                                        onChange={(e) =>
                                          setMoveTargets((p) => ({
                                            ...p,
                                            [subj.subject_prefix]: e.target.value,
                                          }))
                                        }
                                        className="px-2 py-1 rounded border text-[11px] max-w-[165px]"
                                        style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                                      >
                                        <option value="">Move to cluster...</option>
                                        {clusters
                                          .filter((other) => other.id !== cl.id)
                                          .map((other) => (
                                            <option key={other.id} value={other.id}>
                                              {other.name}
                                            </option>
                                          ))}
                                      </select>
                                      <button
                                        type="button"
                                        disabled={!selectedDest || busyKey === `move:${subj.subject_prefix}`}
                                        onClick={() =>
                                          void handleMoveSubject(
                                            subj.subject_prefix,
                                            cl.id,
                                            subj.subject_title
                                          )
                                        }
                                        className="inline-flex items-center gap-1 px-2 py-1 rounded border text-[11px] font-medium disabled:opacity-40"
                                        style={{
                                          borderColor: T.border,
                                          background: T.surfaceSunken,
                                          color: T.textPrimary,
                                        }}
                                      >
                                        <ArrowRightLeft className="w-3 h-3" /> Move
                                      </button>
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}

                        {canEdit && (
                          <div className="flex flex-wrap items-center gap-2 pt-1.5">
                            <input
                              value={subjDraft.prefix}
                              onChange={(e) =>
                                setNewSubjDrafts((p) => ({
                                  ...p,
                                  [cl.id]: { prefix: e.target.value, title: subjDraft.title },
                                }))
                              }
                              placeholder="Assign course code/prefix (e.g. OEC02)"
                              className="w-48 px-2.5 py-1.5 rounded-lg border text-xs"
                              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                            />
                            <input
                              value={subjDraft.title}
                              onChange={(e) =>
                                setNewSubjDrafts((p) => ({
                                  ...p,
                                  [cl.id]: { prefix: subjDraft.prefix, title: e.target.value },
                                }))
                              }
                              placeholder="Subject title (optional)"
                              className="flex-1 min-w-[160px] px-2.5 py-1.5 rounded-lg border text-xs"
                              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
                            />
                            <button
                              type="button"
                              disabled={!subjDraft.prefix.trim() || busyKey === `assign-subj:${cl.id}`}
                              onClick={() => void handleAssignNewSubject(cl.id)}
                              className="px-3 py-1.5 rounded-lg border text-xs font-medium disabled:opacity-40"
                              style={{ borderColor: T.border, background: T.surfaceSunken, color: T.textPrimary }}
                            >
                              Assign Subject
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          ) : matrixClusters.length === 0 ? (
            <div className="rounded-xl p-10 text-center border space-y-1" style={{ ...CARD, borderColor: T.border }}>
              <Layers className="w-7 h-7 mx-auto" style={{ color: T.textMuted }} />
              <p className="text-sm font-medium" style={{ color: T.textPrimary }}>No assigned clusters yet</p>
              <p className="text-xs" style={{ color: T.textSecondary }}>
                Assign yourself as a Cluster Mentor on the Manage tab to track submissions here.
              </p>
            </div>
          ) : (
            matrixClusters.map((cl) => (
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
