import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { PipelineStepper } from "../components/PipelineStepper";
import { StatusBadge } from "../components/ThemeComponents";
import { CheckCircle2, AlertCircle, Loader2, RefreshCw, BookOpen } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { courseApi } from "../lib/api";
import { CANONICAL_BLOOM_ORDER, normalizeBloomLevels } from "../lib/userUtils";
import { toast } from "sonner";

type CheckStatus = "passed" | "warning" | "pending";

interface NBAItem {
  id: string;
  label: string;
  detail: string;
  status: CheckStatus;
}

interface COStatus {
  co: string;
  label: string;
  status: "pass" | "warn" | "pending";
}

interface BloomVerb {
  level: string;
  found: boolean;
  coRef?: string;
}

// Friendly labels for the backend's actual check keys (see A16 NBAComplianceAgent).
// Only 4 real checks exist right now — this is intentionally NOT padded to 8,
// unlike the mock version, since fake checks that always pass are worse than
// fewer real ones.
const CHECK_LABELS: Record<string, string> = {
  all_cos_mapped_to_po: "CO-PO Mapping Completeness",
  all_cos_assessed: "Assessment Alignment",
  min_co_count_met: "Course Outcome Count",
  blooms_spread: "Bloom's Level Coverage",
};

const BLOOM_LEVELS = ["remember", "understand", "apply", "analyze", "evaluate", "create"];
const BLOOM_LABELS: Record<string, string> = {
  remember: "L1 Remember",
  understand: "L2 Understand",
  apply: "L3 Apply",
  analyze: "L4 Analyze",
  evaluate: "L5 Evaluate",
  create: "L6 Create",
};

export function EvaluatorScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const courseId = searchParams.get("course");
  const T = useTheme();

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nbaItems, setNbaItems] = useState<NBAItem[]>([]);
  const [coStatuses, setCOStatuses] = useState<COStatus[]>([]);
  const [bloomVerbs, setBloomVerbs] = useState<BloomVerb[]>([]);
  const [overallPass, setOverallPass] = useState<boolean | null>(null);
  const [summary, setSummary] = useState<string>("");

  const loadCompliance = async () => {
    if (!courseId) {
      setError("Missing course id. Open Evaluation from the Agents screen (?course=<id>).");
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const course = await courseApi.get(courseId);
      const sections = course.sections as Record<
        string,
        { content: any; status: string; version: number; needs_review: boolean }
      >;

      const nbaSection = sections["nba_annexure"];
      const coSection = sections["course_outcomes"];
      const mappingSection = sections["co_po_mapping"];

      if (!nbaSection || !coSection) {
        setError(
          "This course hasn't finished generating yet — NBA compliance results aren't available. " +
          "Go back to the Agents screen and wait for generation to complete."
        );
        setLoading(false);
        return;
      }

      // Real NBA checks from A16, not padded to a fixed count of 8.
      const checks: Record<string, boolean> = nbaSection.content?.checks ?? {};
      const notes: Record<string, string> = nbaSection.content?.notes ?? {};
      setNbaItems(
        Object.entries(checks).map(([key, passed]) => ({
          id: key,
          label: CHECK_LABELS[key] ?? key,
          detail: passed ? "Requirement met" : notes[key] ?? "Requirement not met",
          status: passed ? "passed" : "warning",
        }))
      );
      setOverallPass(nbaSection.content?.overall_pass ?? null);
      setSummary(nbaSection.content?.summary ?? "");

      // Real course outcomes, cross-referenced against real CO-PO mapping
      // to determine pass/warn — not a hardcoded pattern.
      const outcomes: Array<{ co_id?: string; co_no?: string; statement?: string; blooms_level?: string | null; bloom_level?: string | null }> =
        coSection.content ?? [];
      const mappedCoIds = new Set(
        (mappingSection?.content ?? []).map((m: any) => m.co_id)
      );
      setCOStatuses(
        outcomes.map((co) => {
          const cid = String(co.co_id || co.co_no || "");
          return {
            co: cid,
            label: String(co.statement || ""),
            status: mappedCoIds.has(cid) ? "pass" : "warn",
          };
        })
      );

      // Real Bloom's level coverage — normalized across L1-L6 (-ing, British Analysing, etc.)
      const levelsPresent = new Set<string>();
      const cosByLevel: Record<string, string[]> = {};
      for (const co of outcomes) {
        const cid = String(co.co_id || co.co_no || "").trim();
        const rawBloom = co.blooms_level ?? co.bloom_level;
        for (const norm of normalizeBloomLevels(rawBloom)) {
          levelsPresent.add(norm);
          if (cid) {
            cosByLevel[norm] = cosByLevel[norm] ?? [];
            if (!cosByLevel[norm].includes(cid)) cosByLevel[norm].push(cid);
          }
        }
      }
      const serverCoverage = (nbaSection.content?.bloom_coverage ?? {}) as Record<string, string[] | boolean>;
      for (const [lvl, listOrBool] of Object.entries(serverCoverage)) {
        const hasLvl = Array.isArray(listOrBool) ? listOrBool.length > 0 : Boolean(listOrBool);
        if (hasLvl) {
          for (const norm of normalizeBloomLevels(lvl)) {
            levelsPresent.add(norm);
            if (Array.isArray(listOrBool)) {
              cosByLevel[norm] = cosByLevel[norm] ?? [];
              for (const cid of listOrBool) {
                if (cid && !cosByLevel[norm].includes(cid)) cosByLevel[norm].push(cid);
              }
            }
          }
        }
      }

      setBloomVerbs(
        CANONICAL_BLOOM_ORDER.map((level) => ({
          level: BLOOM_LABELS[level],
          found: levelsPresent.has(level),
          coRef: (cosByLevel[level] ?? []).join(", "),
        }))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load compliance results.");
      toast.error("Failed to load NBA compliance results.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCompliance();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseId]);

  const passed = nbaItems.filter((i) => i.status === "passed").length;
  const warned = nbaItems.filter((i) => i.status === "warning").length;
  const coPassCount = coStatuses.filter((c) => c.status === "pass").length;
  const bloomFoundCount = bloomVerbs.filter((b) => b.found).length;

  const score = nbaItems.length > 0 ? Math.round((passed / nbaItems.length) * 100) : null;

  const cardStyle = {
    ...T.cardStyle,
  };

  const handleContinue = () => {
    if (!courseId) return;
    navigate(`/review?course=${courseId}`);
  };

  if (error) {
    return (
      <div className="h-full flex flex-col" style={{ background: T.pageBg }}>
        <PipelineStepper currentStep={3} />
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center max-w-md">
            <AlertCircle className="w-10 h-10 mx-auto mb-3" style={{ color: T.status.danger.text }} />
            <p style={{ color: T.textPrimary }}>{error}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
      <PipelineStepper currentStep={3} />

      <div className="flex-1 p-8 overflow-auto">
        <div className="max-w-5xl mx-auto">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>NBA Compliance Check</h1>
              <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                {summary || "Validating generated content against NBA accreditation criteria"}
              </p>
            </div>
            <button
              onClick={loadCompliance}
              disabled={loading}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium border transition-all"
              style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
              Re-check
            </button>
          </div>

          {loading ? (
            <div className="flex flex-col items-center justify-center py-24">
              <Loader2 className="w-8 h-8 animate-spin mb-3" style={{ color: T.accent }} />
              <p className="text-sm" style={{ color: T.textSecondary }}>Loading compliance results…</p>
            </div>
          ) : (
            <div className="grid grid-cols-3 gap-6">
              <div className="col-span-2 space-y-5">
                <div className="p-6 rounded-2xl" style={cardStyle}>
                  <h3 className="mb-4 font-semibold text-base" style={{ color: T.textPrimary }}>NBA Criteria Checklist</h3>
                  <div className="space-y-2">
                    {nbaItems.map((item) => (
                      <div
                        key={item.id}
                        className="flex items-start gap-3 p-3 rounded-xl border"
                        style={{
                          background: item.status === "passed" ? T.status.success.bg : T.status.warning.bg,
                          borderColor: item.status === "passed" ? T.status.success.border : T.status.warning.border,
                        }}
                      >
                        <div className="mt-0.5 flex-shrink-0">
                          {item.status === "passed" ? (
                            <CheckCircle2 className="w-4 h-4" style={{ color: T.status.success.text }} />
                          ) : (
                            <AlertCircle className="w-4 h-4" style={{ color: T.status.warning.text }} />
                          )}
                        </div>
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium" style={{ color: T.textPrimary }}>{item.label}</p>
                          <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>{item.detail}</p>
                        </div>
                        <StatusBadge
                          variant={item.status === "passed" ? "success" : "warning"}
                          label={item.status === "passed" ? "Pass" : "Review"}
                        />
                      </div>
                    ))}
                  </div>
                </div>

                <div className="p-6 rounded-2xl" style={cardStyle}>
                  <h3 className="mb-4 font-semibold text-base" style={{ color: T.textPrimary }}>Course Outcome Status</h3>
                  <div className="grid grid-cols-3 gap-3">
                    {coStatuses.map((co) => (
                      <div
                        key={co.co}
                        className="flex items-center gap-2 p-3 rounded-xl border"
                        style={{
                          background: co.status === "pass" ? T.status.success.bg : T.status.warning.bg,
                          borderColor: co.status === "pass" ? T.status.success.border : T.status.warning.border,
                        }}
                      >
                        {co.status === "pass" ? (
                          <CheckCircle2 className="w-4 h-4 flex-shrink-0" style={{ color: T.status.success.text }} />
                        ) : (
                          <AlertCircle className="w-4 h-4 flex-shrink-0" style={{ color: T.status.warning.text }} />
                        )}
                        <div className="min-w-0">
                          <p className="text-xs font-bold" style={{ color: T.textPrimary }}>{co.co}</p>
                          <p className="text-xs truncate" style={{ color: T.textSecondary }}>{co.label}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="p-6 rounded-2xl" style={cardStyle}>
                  <div className="flex items-center gap-2 mb-4">
                    <BookOpen className="w-4 h-4" style={{ color: T.accent }} />
                    <h3 className="font-semibold text-base" style={{ color: T.textPrimary }}>Bloom&apos;s Taxonomy Coverage</h3>
                  </div>
                  <div className="space-y-2">
                    {bloomVerbs.map((row) => (
                      <div key={row.level} className="flex items-center gap-3 py-2 border-b last:border-b-0" style={{ borderColor: T.divider }}>
                        {row.found ? (
                          <CheckCircle2 className="w-4 h-4 flex-shrink-0" style={{ color: T.status.success.text }} />
                        ) : (
                          <AlertCircle className="w-4 h-4 flex-shrink-0" style={{ color: T.status.warning.text }} />
                        )}
                        <span className="text-xs font-medium" style={{ color: row.found ? T.status.success.text : T.status.warning.text }}>
                          {row.level}
                        </span>
                        {row.found ? (
                          row.coRef ? (
                            <span className="text-xs ml-auto font-mono" style={{ color: T.status.success.text }}>
                              {row.coRef}
                            </span>
                          ) : null
                        ) : (
                          <span className="text-xs ml-auto" style={{ color: T.status.warning.text }}>Not used in any CO</span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="space-y-4">
                <div className="p-6 rounded-2xl" style={cardStyle}>
                  <h3 className="mb-4 font-semibold text-base" style={{ color: T.textPrimary }}>Compliance Score</h3>
                  <div className="text-center mb-4">
                    <div className="text-6xl font-bold mb-1" style={{ color: overallPass ? T.status.success.text : T.textAccent }}>
                      {score ?? "—"}
                    </div>
                    <p className="text-sm" style={{ color: T.textSecondary }}>out of 100</p>
                  </div>
                </div>

                <div className="p-4 rounded-2xl text-sm" style={cardStyle}>
                  <p className="font-medium mb-2" style={{ color: T.textPrimary }}>Summary</p>
                  <div className="space-y-1 text-xs">
                    <div className="flex justify-between">
                      <span style={{ color: T.textSecondary }}>Criteria passed</span>
                      <span className="font-medium" style={{ color: T.status.success.text }}>{passed} / {nbaItems.length}</span>
                    </div>
                    <div className="flex justify-between">
                      <span style={{ color: T.textSecondary }}>Needs review</span>
                      <span className="font-medium" style={{ color: T.status.warning.text }}>{warned}</span>
                    </div>
                    <div className="flex justify-between">
                      <span style={{ color: T.textSecondary }}>CO-PO mapped</span>
                      <span className="font-medium" style={{ color: T.status.success.text }}>{coPassCount} / {coStatuses.length}</span>
                    </div>
                    <div className="flex justify-between">
                      <span style={{ color: T.textSecondary }}>Bloom levels found</span>
                      <span className="font-medium" style={{ color: T.status.warning.text }}>{bloomFoundCount} / 6</span>
                    </div>
                  </div>
                </div>

                <button
                  onClick={handleContinue}
                  className="w-full py-3 rounded-xl font-medium shadow-sm transition-all"
                  style={{ background: T.accent, color: T.textOnAccent, border: "none" }}
                >
                  Continue to Review
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
