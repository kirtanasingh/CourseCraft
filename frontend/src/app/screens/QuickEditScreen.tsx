import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Download, Info, Edit3, Loader2, AlertCircle } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
// NOTE: adjust this import to match wherever your project exports the
// courseApi client (compiled bundle calls it `Db`: courseApi.get / .generate / .create).
import { courseApi } from "../lib/api";

/**
 * ---------------------------------------------------------------------
 * WHY THIS FILE LOOKS DIFFERENT FROM THE ORIGINAL
 * ---------------------------------------------------------------------
 * The original QuickEditScreen had:
 *   - A hardcoded `SECTIONS` array of 14 fake AAP sections with fake
 *     status badges (Approved / In Review / Draft).
 *   - A hardcoded `courses` array (soft-computing / data-structures /
 *     machine-learning) used to populate the "Select Course AAP" dropdown.
 *   - A "Save Changes" button that only ever updated local React state
 *     and showed a fake success toast — nothing was persisted.
 *
 * All of that is removed. This screen now:
 *   1. Reads `?course=<id>` from the URL and fetches the real course
 *      via `courseApi.get(courseId)`.
 *   2. Builds the section list from whatever keys exist in
 *      `course.sections` (today: syllabus_analysis, course_outcomes,
 *      lesson_plan — not a fixed 14).
 *   3. Does NOT show a fake multi-course picker, because there is no
 *      "list my courses" endpoint to populate it with real courses.
 *   4. Local edits are kept in memory only, and the Save button is
 *      disabled with an explanation, because there's no PATCH/PUT
 *      endpoint to persist edited section content. This avoids the
 *      previous behavior of showing "saved" when nothing was saved.
 * ---------------------------------------------------------------------
 */

interface CourseResponse {
  id: string;
  course_name: string;
  course_code: string;
  semester?: string | number;
  sections: Record<string, unknown>;
}

function humanizeKey(key: string): string {
  return key.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}

function toEditableText(raw: unknown): string {
  return typeof raw === "string" ? raw : JSON.stringify(raw, null, 2);
}

export function QuickEditScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const isDark = T.isDark;
  const [searchParams] = useSearchParams();
  const courseId = searchParams.get("course");

  const [course, setCourse] = useState<CourseResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [contents, setContents] = useState<Record<string, string>>({});

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!courseId) {
        setError("Missing course id. Open Quick Edit from a course's detail page (?course=<id>).");
        setLoading(false);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const data = (await courseApi.get(courseId)) as CourseResponse;
        if (cancelled) return;
        setCourse(data);
        const initial: Record<string, string> = {};
        Object.entries(data.sections ?? {}).forEach(([key, raw]) => {
          initial[key] = toEditableText(raw);
        });
        setContents(initial);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unable to load the course.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [courseId]);

  const sectionKeys = useMemo(() => Object.keys(course?.sections ?? {}), [course]);

  useEffect(() => {
    if (sectionKeys.length && !selectedKey) setSelectedKey(sectionKeys[0]);
  }, [sectionKeys, selectedKey]);

  const original = selectedKey && course ? toEditableText(course.sections[selectedKey]) : "";
  const current = selectedKey ? contents[selectedKey] ?? "" : "";
  const isDirty = current !== original;

  const handleCancel = () => {
    if (!selectedKey) return;
    setContents((p) => ({ ...p, [selectedKey]: original }));
  };

  const handleSaveClick = () => {
    // Intentionally NOT calling toast.success here — there is no backend
    // endpoint to persist this edit, so claiming success would be false.
    toast.error("Saving isn't available yet", {
      description: "This needs a PATCH endpoint on the backend to persist section edits.",
    });
  };

  const handleDownloadClick = () => {
    toast.error("Download isn't available yet", {
      description: "This needs an export/download endpoint on the backend.",
    });
  };

  return (
    <>
      <Toaster />
      <style>{`
        .quick-edit-editor::-webkit-scrollbar { width: 4px; }
        .quick-edit-editor::-webkit-scrollbar-track { background: transparent; }
        .quick-edit-editor::-webkit-scrollbar-thumb { background: #4F46E5; border-radius: 999px; }
      `}</style>
      <div className="h-full overflow-auto" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <div className="min-h-full p-10 flex flex-col gap-6">

          <div>
            <h1 className="font-medium" style={{ color: T.textPrimary, fontSize: 24 }}>Quick Edit</h1>
            <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
              Make minor corrections to your generated AAP sections.
            </p>
          </div>

          {loading && (
            <div className="rounded-2xl p-8 flex items-center justify-center gap-3" style={CARD}>
              <Loader2 className="w-5 h-5 animate-spin" style={{ color: "#4F46E5" }} />
              <span style={{ color: T.textSecondary }}>Loading course…</span>
            </div>
          )}

          {!loading && error && (
            <div className="rounded-2xl p-8 flex items-center gap-3" style={CARD}>
              <AlertCircle className="w-5 h-5 flex-shrink-0" style={{ color: "#F87171" }} />
              <span style={{ color: T.textPrimary }}>{error}</span>
            </div>
          )}

          {!loading && !error && course && (
            <>
              {/* Course info card — no course picker: no endpoint exists to
                  list a faculty member's courses, so this just shows the
                  course that was passed in via ?course=<id>. */}
              <div className="rounded-2xl p-8 flex-shrink-0" style={CARD}>
                <p className="mb-2 font-semibold tracking-widest" style={{ color: T.textMuted, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.12em" }}>
                  Editing Course AAP
                </p>
                <div className="flex items-start gap-2 px-4 py-3 rounded-lg" style={{ background: isDark ? "rgba(79,70,229,0.08)" : "#F8FAFC", border: `1px solid ${isDark ? "rgba(79,70,229,0.16)" : "#E2E8F0"}` }}>
                  <Info className="w-4 h-4 flex-shrink-0 mt-0.5" style={{ color: T.textMuted }} />
                  <p style={{ color: "#475569", fontSize: 13 }}>
                    {course.course_name} — {course.course_code}
                    {course.semester ? ` — Semester ${course.semester}` : ""}
                  </p>
                </div>
              </div>

              {/* Section selector */}
              <div className="rounded-2xl p-8 flex-shrink-0" style={{ ...CARD, minHeight: 120 }}>
                <p className="mb-2 font-semibold tracking-widest" style={{ color: T.textMuted, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.12em" }}>
                  Select Section to Edit
                </p>
                <div className="flex flex-wrap gap-2">
                  {sectionKeys.map((key) => {
                    const active = key === selectedKey;
                    return (
                      <button
                        key={key}
                        onClick={() => setSelectedKey(key)}
                        className="px-4 py-2 rounded-lg text-sm font-medium transition-all"
                        style={{
                          background: active ? "rgba(79,70,229,0.12)" : isDark ? T.inputBg : "#FFFFFF",
                          border: `1px solid ${active ? "#4F46E5" : T.inputBorder}`,
                          color: active ? T.textPrimary : T.textSecondary,
                        }}
                      >
                        {humanizeKey(key)}
                      </button>
                    );
                  })}
                  {sectionKeys.length === 0 && (
                    <p className="text-sm" style={{ color: T.textMuted }}>No sections generated for this course yet.</p>
                  )}
                </div>
              </div>

              {/* Editor card */}
              <div className="flex-1 min-h-[500px] flex flex-col overflow-hidden rounded-2xl" style={CARD}>
                <div className="flex items-center justify-between px-7 py-6 flex-shrink-0" style={{ minHeight: 64, borderBottom: `1px solid ${T.divider}` }}>
                  <span className="font-semibold" style={{ color: T.textPrimary, fontSize: 18 }}>
                    {selectedKey ? humanizeKey(selectedKey) : "—"}
                  </span>
                </div>

                <div className="flex-1 min-h-[400px] overflow-auto">
                  {current ? (
                    <textarea
                      value={current}
                      onChange={(e) => selectedKey && setContents((p) => ({ ...p, [selectedKey]: e.target.value }))}
                      className="w-full h-full resize-none outline-none quick-edit-editor font-mono"
                      style={{
                        background: isDark ? "#080920" : "#F8FAFC",
                        color: isDark ? "#F8FAFC" : "#0F172A",
                        fontSize: 14,
                        lineHeight: 1.8,
                        padding: "40px",
                        minHeight: 400,
                      }}
                      spellCheck={false}
                    />
                  ) : (
                    <div className="flex flex-col items-center justify-center h-full gap-3" style={{ minHeight: 400 }}>
                      <Edit3 className="w-8 h-8" style={{ color: T.divider }} />
                      <p style={{ color: T.textMuted, fontSize: 14 }}>Select a section above to begin editing</p>
                    </div>
                  )}
                </div>

                <div className="flex items-center justify-between px-7 py-4 flex-shrink-0" style={{ minHeight: 64, background: isDark ? T.inputBg : "#FFFFFF", borderTop: `1px solid ${isDark ? "#1E2050" : "#E2E8F0"}` }}>
                  <p style={{ fontSize: 13 }}>
                    {isDirty ? (
                      <span style={{ color: "#FBB040" }}>Unsaved local changes (not persisted — see note below)</span>
                    ) : (
                      <span style={{ color: T.textMuted }}>No local changes</span>
                    )}
                  </p>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={handleCancel}
                      disabled={!isDirty}
                      className="px-5 py-2.5 rounded-xl text-sm border transition-all disabled:opacity-30"
                      style={{ borderColor: T.inputBorder, color: T.textSecondary, background: "transparent", height: 44 }}
                    >
                      Revert
                    </button>
                    <button
                      onClick={handleSaveClick}
                      className="px-7 py-2.5 rounded-xl text-sm font-medium transition-all"
                      style={{ background: T.divider, color: T.textMuted, height: 44, borderRadius: 10, cursor: "not-allowed" }}
                    >
                      Save Changes
                    </button>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-4 px-8 py-7 rounded-2xl flex-shrink-0" style={{ ...CARD, minHeight: 90 }}>
                <div className="rounded-xl flex items-center justify-center flex-shrink-0" style={{ width: 52, height: 52, background: "rgba(79,70,229,0.12)" }}>
                  <Download className="w-6 h-6" style={{ color: "#818CF8" }} />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="font-semibold" style={{ color: T.textPrimary, fontSize: 16 }}>Download AAP</p>
                  <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>Requires a backend export endpoint (not implemented yet)</p>
                </div>
                <button
                  onClick={handleDownloadClick}
                  className="px-7 py-2.5 rounded-xl text-sm font-medium border transition-all opacity-60 cursor-not-allowed flex-shrink-0"
                  style={{ borderColor: "#4F46E5", color: "#818CF8", background: "transparent", height: 44, borderRadius: 10 }}
                >
                  Download
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
