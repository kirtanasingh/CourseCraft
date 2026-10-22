import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useTheme } from "../context/ThemeContext";
import { PipelineStepper } from "../components/PipelineStepper";
import { SectionEditor } from "../components/SectionEditor";
import { Button } from "../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../components/ui/dialog";
import { Loader2, AlertCircle, GitCompare, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { courseApi, sectionsApi } from "../lib/api";

interface CourseSection {
  key: string;
  title: string;
  content: unknown;
  status: string;
  needsReview: boolean;
}

interface CourseResponse {
  id: string;
  course_name: string;
  course_code: string;
  status?: string;
  sections: Record<string, { content: unknown; status: string; version: number; needs_review: boolean }>;
}

function humanizeKey(key: string): string {
  return key.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}

export function ReviewScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const courseId = searchParams.get("course");
  const T = useTheme();
  const cardStyle: React.CSSProperties = { ...T.cardStyle, boxShadow: "0 4px 32px rgba(8,9,32,0.6), 0 0 0 1px #1E2050" };

  const [course, setCourse] = useState<CourseResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [showRaw, setShowRaw] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [approving, setApproving] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadCourse = async () => {
    if (!courseId) {
      setError("Missing course id. Open Review from the agent summary screen (?course=<id>).");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await courseApi.get(courseId);
      setCourse(data as unknown as CourseResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load the course.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCourse();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseId]);

  const sections: CourseSection[] = useMemo(() => {
    if (!course?.sections) return [];
    return Object.entries(course.sections).map(([key, s]) => ({
      key,
      title: humanizeKey(key),
      content: s.content,
      status: s.status ?? "generated",
      needsReview: Boolean(s.needs_review),
    }));
  }, [course]);

  useEffect(() => {
    if (sections.length && !selectedKey) setSelectedKey(sections[0].key);
  }, [sections, selectedKey]);

  const current = sections.find((s) => s.key === selectedKey) ?? null;
  const allApproved = sections.length > 0 && sections.every((s) => s.status === "approved");
  const approvedCount = sections.filter((s) => s.status === "approved").length;

  const handleApprove = async () => {
    if (!courseId || !current) return;
    setApproving(true);
    try {
      await sectionsApi.approve(courseId, current.key);
      toast.success(`${current.title} approved`);
      await loadCourse();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to approve section");
    } finally {
      setApproving(false);
    }
  };

  const handleSaveSection = async (newContent: unknown) => {
    if (!courseId || !current) return;
    setSaving(true);
    try {
      const result = await sectionsApi.update(courseId, current.key, newContent);
      toast.success(`${current.title} saved`, {
        description: result.flagged_sections.length
          ? `Flagged for re-review: ${result.flagged_sections.map(humanizeKey).join(", ")}`
          : undefined,
      });
      await loadCourse();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save section");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <PipelineStepper currentStep={4} />

        <div className="px-6 py-3 border-b flex items-center justify-between" style={{ background: T.inputBg, borderColor: T.divider }}>
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4" style={{ color: "#818CF8" }} />
            <p className="text-sm" style={{ color: T.textSecondary }}>Review and edit each section, then approve it.</p>
          </div>
          <span className="text-sm" style={{ color: T.textSecondary }}>
            <strong style={{ color: "#818CF8" }}>{approvedCount}/{sections.length}</strong> approved
          </span>
        </div>

        {loading && (
          <div className="flex-1 flex items-center justify-center">
            <Loader2 className="w-8 h-8 animate-spin" style={{ color: "#4F46E5" }} />
          </div>
        )}

        {!loading && error && (
          <div className="flex-1 flex items-center justify-center p-8">
            <div className="max-w-md text-center">
              <AlertCircle className="w-8 h-8 mx-auto mb-3" style={{ color: "#F87171" }} />
              <p style={{ color: T.textPrimary }}>{error}</p>
            </div>
          </div>
        )}

        {!loading && !error && (
          <div className="flex-1 overflow-hidden">
            <div className="h-full flex gap-0">
              <div className="w-64 flex flex-col border-r overflow-y-auto" style={{ background: T.inputBg, borderColor: T.divider }}>
                <div className="p-4 border-b" style={{ borderColor: T.divider }}>
                  <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>AAP Sections</h2>
                  <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                    {course ? `${course.course_name} - ${course.course_code}` : ""}
                  </p>
                </div>
                <div className="flex-1 overflow-y-auto p-3 space-y-1">
                  {sections.map((s) => {
                    const isActive = s.key === selectedKey;
                    return (
                      <button
                        key={s.key}
                        onClick={() => setSelectedKey(s.key)}
                        className="w-full text-left px-3 py-2.5 rounded-xl transition-all flex items-center justify-between"
                        style={{
                          background: isActive ? "rgba(79,70,229,0.12)" : "transparent",
                          borderLeft: isActive ? "3px solid #4F46E5" : "3px solid transparent",
                        }}
                      >
                        <span className="text-xs font-medium" style={{ color: T.textPrimary }}>{s.title}</span>
                        {s.status === "approved" ? (
                          <CheckCircle2 className="w-3.5 h-3.5" style={{ color: "#10B981" }} />
                        ) : s.needsReview ? (
                          <span className="text-[10px] px-1.5 py-0.5 rounded-full" style={{ background: "rgba(245,158,11,0.15)", color: "#F59E0B" }}>review</span>
                        ) : null}
                      </button>
                    );
                  })}
                  {sections.length === 0 && (
                    <p className="text-xs px-2" style={{ color: T.textMuted }}>No sections yet for this course.</p>
                  )}
                </div>
                <div className="p-3 border-t" style={{ borderColor: T.divider }}>
                  <Button
                    className="w-full"
                    disabled={!allApproved}
                    onClick={() => setShowConfirm(true)}
                    style={{
                      background: allApproved ? "#4F46E5" : T.divider,
                      color: allApproved ? "#fff" : T.textMuted,
                      border: "none", borderRadius: "10px", fontSize: "13px",
                    }}
                  >
                    Proceed to Assembly
                  </Button>
                  {!allApproved && (
                    <p className="text-xs text-center mt-1.5" style={{ color: "#F59E0B" }}>
                      Approve all sections to continue ({approvedCount}/{sections.length} approved)
                    </p>
                  )}
                </div>
              </div>

              <div className="flex-1 flex flex-col overflow-hidden p-5 gap-4" style={{ background: T.pageBg }}>
                {current && (
                  <>
                    <div className="rounded-xl p-4 flex items-center justify-between" style={cardStyle}>
                      <h3 className="font-semibold" style={{ color: T.textPrimary }}>{current.title}</h3>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setShowRaw((v) => !v)}
                          className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg border transition-all"
                          style={{
                            borderColor: showRaw ? "#4F46E5" : T.inputBorder,
                            color: showRaw ? "#818CF8" : T.textSecondary,
                            background: showRaw ? "rgba(79,70,229,0.12)" : "transparent",
                          }}
                        >
                          <GitCompare className="w-3.5 h-3.5" /> Raw JSON
                        </button>
                        <button
                          onClick={handleApprove}
                          disabled={approving || current.status === "approved"}
                          className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg transition-all"
                          style={{
                            background: current.status === "approved" ? T.divider : "#10B981",
                            color: current.status === "approved" ? T.textMuted : "#fff",
                            opacity: approving ? 0.6 : 1,
                          }}
                        >
                          {approving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
                          {current.status === "approved" ? "Approved" : "Approve"}
                        </button>
                      </div>
                    </div>

                    <div className="flex-1 rounded-xl border overflow-hidden p-5 flex flex-col" style={{ background: T.inputBg, borderColor: T.divider }}>
                      <SectionEditor
                        key={current.key}
                        sectionKey={current.key}
                        content={current.content}
                        forceRaw={showRaw}
                        saving={saving}
                        onSave={handleSaveSection}
                      />
                    </div>
                  </>
                )}
                {!current && sections.length === 0 && (
                  <div className="flex-1 flex items-center justify-center">
                    <p style={{ color: T.textMuted }}>Nothing to review yet.</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      <Dialog open={showConfirm} onOpenChange={setShowConfirm}>
        <DialogContent style={{ ...T.cardStyle, color: T.textPrimary }}>
          <DialogHeader>
            <DialogTitle style={{ color: T.textPrimary }}>Proceed to Final Assembly?</DialogTitle>
            <DialogDescription style={{ color: T.textSecondary }}>
              The AAP document will be built from all approved sections, including any edits you made.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowConfirm(false)} style={{ borderColor: T.inputBorder, color: T.textSecondary, background: "transparent" }}>
              Cancel
            </Button>
            <Button
              disabled={!courseId}
              onClick={() => { setShowConfirm(false); navigate(`/assembly?course=${courseId}`); }}
              style={{ background: "#4F46E5", color: "#fff" }}
            >
              Proceed
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}