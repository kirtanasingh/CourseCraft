import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  FileSearch,
  FileText,
  FlaskConical,
  Loader2,
  Pencil,
  Search,
  ShieldCheck,
  Upload,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { useTheme } from "../context/ThemeContext";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import {
  structureApi,
  type AssessmentBreakdown,
  type ConfirmedStructureFacts,
  type ExtractedCourseFact,
  type ExtractedSyllabusMetadata,
  type StructureCandidate,
  type StructureScanResponse,
} from "../lib/api";

export interface ExtractedFactsCardProps {
  /** Context label shown in header, e.g. "AAP Form" or "Detailed Syllabus Studio" */
  contextLabel?: string;
  /** Current course code / title / prerequisites from the parent form used as scan hints */
  courseCode?: string;
  courseTitle?: string;
  syllabusHints?: ExtractedSyllabusMetadata | null;
  prerequisiteCodes?: string;
  prerequisiteForCodes?: string;
  /** Previously confirmed facts loaded from course / approved Detailed Syllabus (no re-scan needed) */
  initialConfirmedFacts?: ConfirmedStructureFacts | null;
  /** Optional courseId — when provided, confirming also persists immediately to backend */
  courseId?: string | null;
  /** Called whenever confirmation state changes (non-null = confirmed, null = unconfirmed / edited) */
  onConfirmedChange: (facts: ConfirmedStructureFacts | null) => void;
  /** Optional callback to sync confirmed course fields back into parent form inputs */
  onApplyToForm?: (facts: ConfirmedStructureFacts) => void;
  /** Hide redundant yellow match/search warning boxes when candidate picker is visible */
  suppressCoursePickWarnings?: boolean;
}

function parseNullableNum(val: string): number | null {
  const trimmed = val.trim();
  if (!trimmed || trimmed === "-") return null;
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : null;
}

function computeClientValidationWarnings(
  course: ExtractedCourseFact | null,
  pairedLab: ExtractedCourseFact | null,
  theoryAssess: AssessmentBreakdown | null,
  labAssess: AssessmentBreakdown | null
): { warnings: string[]; creditOk: boolean | null; assessOk: boolean | null } {
  const warnings: string[] = [];
  if (!course) {
    return { warnings, creditOk: null, assessOk: null };
  }
  let creditOk = true;
  let assessOk = true;

  const checkCredits = (c: ExtractedCourseFact, label: string) => {
    if (c.practical_hours_note) return;
    if (c.credits == null) return;
    const th = c.theory_hours ?? 0;
    const tu = c.tutorial_hours ?? 0;
    const pr = c.practical_hours ?? 0;
    const expected = th + tu + 0.5 * pr;
    if (Math.abs(expected - c.credits) > 1e-6) {
      creditOk = false;
      warnings.push(
        `Credit formula mismatch for ${c.code || label}: theory (${th}) + tutorial (${tu}) + 0.5 × practical (${pr}) = ${expected}, but credits = ${c.credits}.`
      );
    }
  };

  const checkAssess = (a: AssessmentBreakdown | null, label: string) => {
    if (!a || a.total == null) return;
    const sum = (a.isa ?? 0) + (a.mse ?? 0) + (a.ese ?? 0);
    if (sum !== a.total) {
      assessOk = false;
      warnings.push(
        `Assessment total mismatch for ${label}: ISA (${a.isa ?? 0}) + MSE (${a.mse ?? 0}) + ESE (${a.ese ?? 0}) = ${sum}, but Total = ${a.total}.`
      );
    }
  };

  checkCredits(course, "course");
  if (pairedLab) checkCredits(pairedLab, "paired lab");
  checkAssess(theoryAssess, `${course.code || "Course"} (Theory)`);
  if (pairedLab || labAssess) {
    checkAssess(labAssess, `${pairedLab?.code || "Lab"} (Practical)`);
  }

  return { warnings, creditOk, assessOk };
}

function emptyCourseFact(code = "", title = ""): ExtractedCourseFact {
  return {
    code,
    title,
    vertical: "",
    theory_hours: 0,
    practical_hours: 0,
    tutorial_hours: 0,
    credits: 0,
    preferred_semester: null,
    source_pages: [],
    needs_review: false,
  };
}

function emptyAssessment(): AssessmentBreakdown {
  return { isa: null, mse: null, ese: null, total: null };
}

export function ExtractedFactsCard({
  contextLabel = "Programme Structure",
  courseCode = "",
  courseTitle = "",
  syllabusHints = null,
  prerequisiteCodes = "",
  prerequisiteForCodes = "",
  initialConfirmedFacts = null,
  courseId = null,
  onConfirmedChange,
  onApplyToForm,
  suppressCoursePickWarnings = false,
}: ExtractedFactsCardProps) {
  const T = useTheme();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [scanning, setScanning] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);

  const [fileHash, setFileHash] = useState<string | null>(initialConfirmedFacts?.file_hash ?? null);
  const [sourceFilename, setSourceFilename] = useState<string | null>(
    initialConfirmedFacts?.source_filename ?? null
  );
  const [confidence, setConfidence] = useState<string>(
    initialConfirmedFacts?.confidence ?? ""
  );
  const [cachedHit, setCachedHit] = useState<boolean>(false);
  const [sourcePages, setSourcePages] = useState<number[]>(
    initialConfirmedFacts?.source_pages ?? []
  );
  const [serverWarnings, setServerWarnings] = useState<string[]>(
    initialConfirmedFacts?.warnings ?? []
  );
  const [candidates, setCandidates] = useState<StructureCandidate[]>([]);
  const [catalogueCount, setCatalogueCount] = useState<number>(0);

  const [courseFact, setCourseFact] = useState<ExtractedCourseFact | null>(
    initialConfirmedFacts?.course ?? null
  );
  const [pairedLab, setPairedLab] = useState<ExtractedCourseFact | null>(
    initialConfirmedFacts?.paired_lab_course ?? null
  );
  const [theoryAssess, setTheoryAssess] = useState<AssessmentBreakdown | null>(
    initialConfirmedFacts?.assessment?.theory ?? null
  );
  const [labAssess, setLabAssess] = useState<AssessmentBreakdown | null>(
    initialConfirmedFacts?.assessment?.practical ?? null
  );
  const [prereqsResolved, setPrereqsResolved] = useState(
    initialConfirmedFacts?.prerequisites_resolved ?? {
      prerequisites: [],
      prerequisite_for: [],
    }
  );
  const [isConfirmed, setIsConfirmed] = useState<boolean>(Boolean(initialConfirmedFacts?.confirmed));
  const [reusedFromSaved, setReusedFromSaved] = useState<boolean>(Boolean(initialConfirmedFacts?.confirmed));

  // "Not the right course?" catalogue search state
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchResults, setSearchResults] = useState<StructureCandidate[]>([]);
  const [selectingCode, setSelectingCode] = useState<string | null>(null);

  // Sync if parent passes initialConfirmedFacts asynchronously (e.g. after loading existing course)
  useEffect(() => {
    if (initialConfirmedFacts?.confirmed && !courseFact) {
      setFileHash(initialConfirmedFacts.file_hash ?? null);
      setSourceFilename(initialConfirmedFacts.source_filename ?? null);
      setConfidence(initialConfirmedFacts.confidence ?? "faculty_confirmed");
      setSourcePages(initialConfirmedFacts.source_pages ?? []);
      setServerWarnings(initialConfirmedFacts.warnings ?? []);
      setCourseFact(initialConfirmedFacts.course);
      setPairedLab(initialConfirmedFacts.paired_lab_course ?? null);
      setTheoryAssess(initialConfirmedFacts.assessment?.theory ?? null);
      setLabAssess(initialConfirmedFacts.assessment?.practical ?? null);
      setPrereqsResolved(
        initialConfirmedFacts.prerequisites_resolved ?? { prerequisites: [], prerequisite_for: [] }
      );
      setIsConfirmed(true);
      setReusedFromSaved(true);
      onConfirmedChange(initialConfirmedFacts);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialConfirmedFacts]);

  const liveValidation = useMemo(
    () => computeClientValidationWarnings(courseFact, pairedLab, theoryAssess, labAssess),
    [courseFact, pairedLab, theoryAssess, labAssess]
  );

  // Combine non-formula server warnings with live warnings
  const allWarnings = useMemo(() => {
    const preservedServer = serverWarnings.filter((w) => {
      if (w.startsWith("Credit formula mismatch") || w.startsWith("Assessment total mismatch")) {
        return false;
      }
      if (
        suppressCoursePickWarnings &&
        /not found in the uploaded Programme Structure PDF|Review candidates or search manually|Multiple plausible/i.test(w)
      ) {
        return false;
      }
      return true;
    });
    return Array.from(new Set([...preservedServer, ...liveValidation.warnings]));
  }, [serverWarnings, liveValidation.warnings, suppressCoursePickWarnings]);

  const choiceStorageKey = (hash: string) => {
    const fp = syllabusHints?.syllabus_fingerprint || "";
    return fp ? `cc_structure_choice_${hash}_${fp}` : `cc_structure_choice_${hash}`;
  };

  const persistChoice = (hash: string, code: string) => {
    try {
      if (code) {
        window.localStorage.setItem(choiceStorageKey(hash), code);
      }
    } catch {
      // ignore storage quota errors
    }
  };

  const loadSavedChoice = (hash: string): string | null => {
    try {
      return window.localStorage.getItem(choiceStorageKey(hash));
    } catch {
      return null;
    }
  };

  const markDirty = () => {
    if (isConfirmed) {
      setIsConfirmed(false);
      setReusedFromSaved(false);
      onConfirmedChange(null);
    }
  };

  const applyScanResponse = (res: StructureScanResponse, filename?: string, manualSelection = false) => {
    setFileHash(res.file_hash);
    if (filename || res.source_filename) {
      setSourceFilename(filename || res.source_filename || "Programme_Structure.pdf");
    }
    setConfidence(res.confidence);
    setCachedHit(Boolean(res.cached));
    setSourcePages(res.source_pages ?? []);
    const filteredWarnings = manualSelection
      ? (res.warnings ?? []).filter(
          (w) =>
            !w.includes("not found") &&
            !w.includes("Matched via") &&
            !w.includes("high certainty")
        )
      : res.warnings ?? [];
    setServerWarnings(filteredWarnings);
    setCandidates(res.candidates ?? []);
    setCatalogueCount(res.catalogue_count ?? 0);
    setCourseFact(
      res.course ??
        (res.confidence === "not_found" || res.confidence === "ambiguous"
          ? null
          : emptyCourseFact(courseCode, courseTitle))
    );
    setPairedLab(res.paired_lab_course ?? null);
    setTheoryAssess(res.assessment?.theory ?? (res.course ? emptyAssessment() : null));
    setLabAssess(res.assessment?.practical ?? (res.paired_lab_course ? emptyAssessment() : null));
    setPrereqsResolved(
      res.prerequisites_resolved ?? { prerequisites: [], prerequisite_for: [] }
    );
    setIsConfirmed(false);
    setReusedFromSaved(false);
    onConfirmedChange(null);

    if (res.confidence === "not_found" || res.confidence === "ambiguous") {
      setSearchOpen(true);
      setSearchQuery("");
      setSearchResults([]);
    } else {
      setSearchOpen(false);
    }
  };

  const handlePdfSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setScanning(true);
    setScanError(null);
    try {
      let res = await structureApi.scan(file, {
        course_code: courseCode || syllabusHints?.course_code,
        course_title: courseTitle || syllabusHints?.course_title,
        semester_hint: syllabusHints?.semester ?? undefined,
        credits_hint: syllabusHints?.credits ?? undefined,
        header_text: syllabusHints?.header_text,
        footer_text: syllabusHints?.footer_text,
        module_titles: syllabusHints?.module_titles,
        prerequisite_codes: prerequisiteCodes,
        prerequisite_for_codes: prerequisiteForCodes,
      });
      // Remember prior faculty selection for this syllabus + PDF hash when matcher wasn't exact
      const remembered = res.file_hash ? loadSavedChoice(res.file_hash) : null;
      if (remembered && (!res.course || res.confidence !== "exact_code")) {
        try {
          res = await structureApi.selectCourse(res.file_hash, {
            course_code: remembered,
            prerequisite_codes: prerequisiteCodes || undefined,
            prerequisite_for_codes: prerequisiteForCodes || undefined,
          });
          applyScanResponse(res, file.name, true);
        } catch {
          applyScanResponse(res, file.name);
        }
      } else {
        applyScanResponse(res, file.name);
      }
      if (res.course) {
        toast.success(
          `Extracted ${res.course.code}: ${res.course.title}`,
          {
            description: `Pages ${(res.source_pages || []).join(", ") || "N/A"} · ${res.catalogue_count} courses indexed${res.cached ? " (cached)" : ""}`,
          }
        );
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to scan Programme Structure PDF.";
      setScanError(msg);
      toast.error(msg);
    } finally {
      setScanning(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };

  // Re-rank top candidates automatically if Step 2 syllabus metadata arrives after PDF scan
  useEffect(() => {
    if (!fileHash || !syllabusHints?.syllabus_fingerprint || isConfirmed) return;
    const remembered = loadSavedChoice(fileHash);
    if (remembered && (!courseFact?.code || confidence === "not_found" || confidence === "ambiguous")) {
      void structureApi
        .selectCourse(fileHash, {
          course_code: remembered,
          prerequisite_codes: prerequisiteCodes || undefined,
          prerequisite_for_codes: prerequisiteForCodes || undefined,
        })
        .then((res) => applyScanResponse(res, undefined, true))
        .catch(() => {});
      return;
    }
    if (confidence === "not_found" || confidence === "ambiguous" || !courseFact?.code) {
      void structureApi
        .search(fileHash, "", 3, {
          course_code: syllabusHints.course_code,
          course_title: syllabusHints.course_title,
          semester_hint: syllabusHints.semester ?? undefined,
          credits_hint: syllabusHints.credits ?? undefined,
        })
        .then((res) => {
          if (res.results?.length) setCandidates(res.results.slice(0, 3));
        })
        .catch(() => {});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [syllabusHints?.syllabus_fingerprint]);

  // Live debounced search inside scanned catalogue when search box has query or user explicitly searches
  useEffect(() => {
    if (!searchOpen || !fileHash) return;
    if (!searchQuery.trim() && (confidence === "not_found" || confidence === "ambiguous") && candidates.length > 0) {
      // Keep top-3 ranked candidates cleanly visible above without overwriting with catalogue order
      setSearchResults([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setSearchLoading(true);
      try {
        const res = await structureApi.search(fileHash, searchQuery, 12, {
          course_code: courseCode || syllabusHints?.course_code,
          course_title: courseTitle || syllabusHints?.course_title,
          semester_hint: syllabusHints?.semester ?? undefined,
          credits_hint: syllabusHints?.credits ?? undefined,
        });
        if (!cancelled) {
          setSearchResults(res.results || []);
        }
      } catch (err) {
        if (!cancelled) {
          toast.error(err instanceof Error ? err.message : "Catalogue search failed.");
        }
      } finally {
        if (!cancelled) setSearchLoading(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [searchOpen, searchQuery, fileHash, confidence]);

  const handleSelectCandidate = async (code: string) => {
    if (!fileHash) return;
    setSelectingCode(code);
    try {
      const res = await structureApi.selectCourse(fileHash, {
        course_code: code,
        prerequisite_codes: prerequisiteCodes || undefined,
        prerequisite_for_codes: prerequisiteForCodes || undefined,
      });
      persistChoice(fileHash, code);
      applyScanResponse(res, undefined, true);
      toast.success(`Selected ${code}`, {
        description: res.course?.title || "Loaded extracted facts from scanned catalogue.",
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load selected course.");
    } finally {
      setSelectingCode(null);
    }
  };

  const handleConfirmFacts = async () => {
    if (!courseFact || (!courseFact.code.trim() && !courseFact.title.trim())) {
      toast.error("Enter or select a valid course code and title before confirming.");
      return;
    }

    const confirmedPayload: ConfirmedStructureFacts = {
      confirmed: true,
      file_hash: fileHash,
      source_filename: sourceFilename,
      course: {
        ...courseFact,
        code: courseFact.code.trim(),
        title: courseFact.title.trim(),
        vertical: courseFact.vertical?.trim() || null,
      },
      paired_lab_course: pairedLab
        ? {
            ...pairedLab,
            code: pairedLab.code.trim(),
            title: pairedLab.title.trim(),
            vertical: pairedLab.vertical?.trim() || courseFact.vertical?.trim() || null,
          }
        : null,
      assessment: {
        theory: theoryAssess,
        practical: pairedLab || labAssess ? labAssess : null,
      },
      prerequisites_resolved: prereqsResolved,
      source_pages: sourcePages,
      confidence: confidence || "faculty_confirmed",
      warnings: allWarnings,
      validation: {
        credit_formula_ok: liveValidation.creditOk,
        assessment_sum_ok: liveValidation.assessOk,
        catalogue_semester_credits_ok: true,
      },
    };

    setConfirming(true);
    try {
      let savedRecord = confirmedPayload;
      if (courseId) {
        const resp = await structureApi.confirmForCourse(courseId, confirmedPayload);
        savedRecord = resp.confirmed_structure_facts;
      }
      if (fileHash && savedRecord.course?.code) {
        persistChoice(fileHash, savedRecord.course.code);
      }
      setServerWarnings((prev) =>
        prev.filter(
          (w) =>
            !w.includes("not found") &&
            !w.includes("Matched via") &&
            !w.includes("high certainty")
        )
      );
      setIsConfirmed(true);
      setReusedFromSaved(false);
      onConfirmedChange(savedRecord);
      onApplyToForm?.(savedRecord);
      toast.success("Programme Structure facts confirmed", {
        description: "Saved for this run — later steps will reuse these facts without re-scanning.",
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save confirmed facts.");
    } finally {
      setConfirming(false);
    }
  };

  const updateCourseField = <K extends keyof ExtractedCourseFact>(
    field: K,
    value: ExtractedCourseFact[K]
  ) => {
    markDirty();
    setCourseFact((prev) => ({ ...(prev ?? emptyCourseFact()), [field]: value }));
  };

  const updatePairedLabField = <K extends keyof ExtractedCourseFact>(
    field: K,
    value: ExtractedCourseFact[K]
  ) => {
    markDirty();
    setPairedLab((prev) => ({ ...(prev ?? emptyCourseFact()), [field]: value }));
  };

  const updateAssess = (
    kind: "theory" | "practical",
    field: keyof AssessmentBreakdown,
    raw: string
  ) => {
    markDirty();
    const num = parseNullableNum(raw);
    if (kind === "theory") {
      setTheoryAssess((prev) => ({ ...(prev ?? emptyAssessment()), [field]: num }));
    } else {
      setLabAssess((prev) => ({ ...(prev ?? emptyAssessment()), [field]: num }));
    }
  };

  const INPUT_STYLE: React.CSSProperties = {
    background: T.inputBg,
    borderColor: T.inputBorder,
    borderRadius: "8px",
    color: T.inputColor,
    fontSize: "13px",
  };
  const LABEL_STYLE: React.CSSProperties = {
    color: T.textAccent,
    textTransform: "uppercase",
    fontSize: "10px",
    letterSpacing: "0.08em",
    fontWeight: 600,
  };

  const hasExtractedData = Boolean(courseFact);

  return (
    <div
      className="rounded-2xl border p-5 space-y-4 transition-all"
      style={{
        background: T.subCardBg,
        borderColor: isConfirmed ? T.status.success.border : T.cardBorder,
      }}
      data-testid="extracted-facts-card"
    >
      {/* Header row */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <div
            className="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
            style={{
              background: isConfirmed ? T.status.success.bg : T.status.info.bg,
              color: isConfirmed ? T.status.success.text : T.accent,
            }}
          >
            {isConfirmed ? <ShieldCheck className="w-5 h-5" /> : <FileSearch className="w-5 h-5" />}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                Extracted Facts — {contextLabel}
              </h3>
              {isConfirmed ? (
                <span
                  className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full border"
                  style={{
                    background: T.status.success.bg,
                    color: T.status.success.text,
                    borderColor: T.status.success.border,
                  }}
                >
                  <CheckCircle2 className="w-3 h-3" />
                  {reusedFromSaved ? "Confirmed (Reused — No Re-scan)" : "Confirmed by Faculty"}
                </span>
              ) : hasExtractedData ? (
                <span
                  className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full border"
                  style={{
                    background: T.status.warning.bg,
                    color: T.status.warning.text,
                    borderColor: T.status.warning.border,
                  }}
                >
                  <AlertTriangle className="w-3 h-3" />
                  Confirmation Required
                </span>
              ) : null}
              {sourcePages.length > 0 && (
                <span
                  className="text-[11px] font-mono px-2 py-0.5 rounded-md border"
                  style={{
                    background: T.inputBg,
                    color: T.textSecondary,
                    borderColor: T.border,
                  }}
                >
                  Pages: {sourcePages.join(", ")}
                </span>
              )}
              {confidence && (
                <span
                  className="text-[11px] px-2 py-0.5 rounded-md"
                  style={{ background: T.status.info.bg, color: T.textAccent }}
                >
                  {confidence.replace(/_/g, " ")}
                  {cachedHit ? " · cached" : ""}
                </span>
              )}
            </div>
            <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
              Upload the Programme Structure PDF for this run. Every extracted field is editable;
              confirming saves these facts with the job and Detailed Syllabus so later steps never re-scan.
            </p>
          </div>
        </div>

        {/* Upload / Replace PDF + Not the right course? actions */}
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handlePdfSelected}
            className="hidden"
            id={`structure-pdf-upload-${contextLabel.replace(/\s+/g, "-").toLowerCase()}`}
          />
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={scanning}
            onClick={() => fileInputRef.current?.click()}
            style={{
              borderColor: T.border,
              color: T.textAccent,
              background: T.inputBg,
            }}
          >
            {scanning ? (
              <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
            ) : (
              <Upload className="w-3.5 h-3.5 mr-1.5" />
            )}
            {scanning
              ? "Scanning PDF..."
              : sourceFilename
              ? "Scan Another PDF"
              : "Upload Structure PDF"}
          </Button>

          {fileHash && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setSearchOpen((v) => !v)}
              style={{
                borderColor: searchOpen ? T.accentBorder : T.border,
                color: searchOpen ? T.textAccent : T.textSecondary,
                background: searchOpen ? T.status.info.bg : T.inputBg,
              }}
            >
              <Search className="w-3.5 h-3.5 mr-1.5" />
              Not the right course?
            </Button>
          )}
        </div>
      </div>

      {/* File source strip */}
      {sourceFilename && (
        <div
          className="flex items-center justify-between text-xs px-3 py-2 rounded-lg border"
          style={{ background: T.inputBg, borderColor: T.divider, color: T.textSecondary }}
        >
          <span className="flex items-center gap-2 truncate">
            <FileText className="w-3.5 h-3.5 flex-shrink-0" style={{ color: T.accent }} />
            <strong style={{ color: T.textPrimary }}>{sourceFilename}</strong>
            {catalogueCount > 0 && <span>· {catalogueCount} courses indexed</span>}
          </span>
          {fileHash && (
            <span className="font-mono text-[10px]" style={{ color: T.textMuted }}>
              sha256:{fileHash.slice(0, 10)}
            </span>
          )}
        </div>
      )}

      {scanError && (
        <div
          className="rounded-xl border p-3 text-xs flex items-start gap-2"
          style={{
            background: T.status.danger.bg,
            borderColor: T.status.danger.border,
            color: T.status.danger.text,
          }}
        >
          <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <span>{scanError}</span>
        </div>
      )}

      {/* Inline amber banner when matcher could not auto-select with high certainty */}
      {!suppressCoursePickWarnings && fileHash && (confidence === "not_found" || confidence === "ambiguous") && (
        <div
          className="rounded-xl border p-3 text-xs flex items-start gap-2.5 min-w-0 break-words whitespace-normal"
          style={{
            background: T.status.warning.bg,
            borderColor: T.status.warning.border,
            color: T.status.warning.text,
          }}
        >
          <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <div className="min-w-0 flex-1 space-y-0.5">
            <p className="font-semibold">
              We couldn&apos;t tell which course this is. Please pick it below so the credits and hours are correct.
            </p>
            <p className="opacity-90">
              Select one of the top matches below or search the scanned catalogue by code or title.
            </p>
          </div>
        </div>
      )}

      {/* Top 3 candidate one-click cards shown ABOVE the search box */}
      {fileHash && candidates.length > 0 && (searchOpen || confidence !== "exact_code") && (
        <div
          className="rounded-xl border p-3.5 space-y-2.5"
          style={{ background: T.inputBg, borderColor: T.divider }}
        >
          <p className="text-xs font-semibold" style={{ color: T.textPrimary }}>
            Suggested matches from the Programme Structure PDF:
          </p>
          <div className="grid grid-cols-1 gap-2">
            {candidates.slice(0, 3).map((cand) => (
              <button
                key={cand.code}
                type="button"
                disabled={selectingCode === cand.code}
                onClick={() => void handleSelectCandidate(cand.code)}
                className="w-full text-left px-3 py-2.5 rounded-lg border flex items-center justify-between gap-2 transition-all hover:opacity-90"
                style={{
                  background: T.subCardBg,
                  borderColor: cand.code === courseFact?.code ? T.accentBorder : T.border,
                  color: T.textPrimary,
                }}
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium break-words">
                    Is this{" "}
                    <span className="font-mono font-semibold" style={{ color: T.textAccent }}>
                      {cand.code}
                    </span>{" "}
                    — {cand.title}?
                  </div>
                  <div className="text-[11px] flex flex-wrap items-center gap-2 mt-0.5" style={{ color: T.textSecondary }}>
                    {cand.vertical && <span>{cand.vertical}</span>}
                    {cand.preferred_semester != null && <span>· Sem {cand.preferred_semester}</span>}
                    {cand.credits != null && <span>· {cand.credits} cr</span>}
                    {cand.score > 0 && <span>· {Math.round(cand.score * 100)}% match</span>}
                  </div>
                </div>
                <span
                  className="text-[11px] font-medium px-2.5 py-1 rounded-md flex-shrink-0"
                  style={{ background: T.status.info.bg, color: T.textAccent }}
                >
                  {selectingCode === cand.code ? "Selecting..." : "Select"}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* "Not the right course?" live search box over scanned catalogue */}
      {searchOpen && fileHash && (
        <div
          className="rounded-xl border p-4 space-y-3"
          style={{ background: T.inputBg, borderColor: T.accentBorder }}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textPrimary }}>
              <Search className="w-3.5 h-3.5" style={{ color: T.accent }} />
              Search All {catalogueCount > 0 ? catalogueCount : ""} Courses (Code or Title)
            </span>
            <button
              type="button"
              onClick={() => setSearchOpen(false)}
              className="p-1 rounded hover:opacity-80"
              style={{ color: T.textMuted, background: "transparent" }}
              aria-label="Close catalogue search"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="relative">
            <Input
              placeholder="Type course code (e.g. PCIT15T, PCIT09) or title (e.g. Operating Systems)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={INPUT_STYLE}
            />
            {searchLoading && (
              <Loader2
                className="w-4 h-4 animate-spin absolute right-3 top-2.5"
                style={{ color: T.accent }}
              />
            )}
          </div>

          {(searchQuery.trim().length > 0 || searchResults.length > 0) && (
            <div className="max-h-52 overflow-y-auto space-y-1.5">
              {searchResults.map((cand) => (
                <button
                  key={cand.code}
                  type="button"
                  disabled={selectingCode === cand.code}
                  onClick={() => void handleSelectCandidate(cand.code)}
                  className="w-full text-left px-3 py-2 rounded-lg border flex items-center justify-between gap-2 transition-all hover:opacity-90"
                  style={{
                    background: T.subCardBg,
                    borderColor: T.divider,
                    color: T.textPrimary,
                  }}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono font-semibold" style={{ color: T.textAccent }}>
                        {cand.code}
                      </span>
                      <span className="text-xs font-medium break-words">{cand.title}</span>
                    </div>
                    <div className="text-[11px] flex flex-wrap items-center gap-2 mt-0.5" style={{ color: T.textSecondary }}>
                      {cand.vertical && <span>{cand.vertical}</span>}
                      {cand.preferred_semester != null && <span>· Sem {cand.preferred_semester}</span>}
                      {cand.credits != null && <span>· {cand.credits} cr</span>}
                      {cand.source_pages?.length > 0 && <span>· p.{cand.source_pages.join(",")}</span>}
                    </div>
                  </div>
                  <span
                    className="text-[11px] font-medium px-2 py-1 rounded-md flex-shrink-0"
                    style={{ background: T.status.info.bg, color: T.textAccent }}
                  >
                    {selectingCode === cand.code ? "Loading..." : "Select"}
                  </span>
                </button>
              ))}
              {!searchLoading && searchQuery.trim().length > 0 && searchResults.length === 0 && (
                <p className="text-xs py-2 text-center" style={{ color: T.textMuted }}>
                  No matching courses in the scanned catalogue.
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {/* Validation warnings (full text wrapped cleanly) */}
      {allWarnings.length > 0 && (!suppressCoursePickWarnings || Boolean(courseFact)) && (
        <div
          className="rounded-xl border p-3.5 space-y-1.5 min-w-0 w-full break-words whitespace-normal"
          style={{
            background: T.status.warning.bg,
            borderColor: T.status.warning.border,
            color: T.status.warning.text,
          }}
        >
          <div className="flex items-center gap-1.5 text-xs font-semibold">
            <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0" />
            <span>Validation Warnings ({allWarnings.length})</span>
          </div>
          <ul className="list-disc pl-5 text-xs space-y-1 leading-relaxed break-words whitespace-normal">
            {allWarnings.map((w, idx) => (
              <li key={idx} className="break-words whitespace-normal">{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Empty prompt before PDF upload */}
      {!hasExtractedData && !scanning && (
        <div
          className="border-2 border-dashed rounded-xl p-6 text-center space-y-2"
          style={{ borderColor: T.inputBorder, background: T.inputBg }}
        >
          <BookOpen className="w-8 h-8 mx-auto" style={{ color: T.accent }} />
          <p className="text-sm font-medium" style={{ color: T.textPrimary }}>
            Upload the Programme Structure PDF for this run
          </p>
          <p className="text-xs max-w-md mx-auto" style={{ color: T.textSecondary }}>
            Extracts course code, NEP-Vertical, L/P/T hours, credits, preferred semester, theory &amp;
            paired lab ISA/MSE/ESE assessment marks, and resolves prerequisites.
          </p>
          <div className="pt-1">
            <Button
              type="button"
              size="sm"
              onClick={() => fileInputRef.current?.click()}
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              <Upload className="w-3.5 h-3.5 mr-1.5" />
              Choose Programme Structure PDF
            </Button>
          </div>
        </div>
      )}

      {/* Editable Extracted Facts Grid */}
      {hasExtractedData && courseFact && (
        <div className="space-y-4">
          {/* Core Course Metadata */}
          <div
            className="rounded-xl border p-4 space-y-3"
            style={{ background: T.inputBg, borderColor: T.divider }}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textPrimary }}>
                <Pencil className="w-3.5 h-3.5" style={{ color: T.accent }} />
                Course Details &amp; Weekly Hours (Editable)
              </span>
              {courseFact.needs_review && (
                <span
                  className="text-[10px] font-semibold px-2 py-0.5 rounded-full border"
                  style={{
                    background: T.status.warning.bg,
                    color: T.status.warning.text,
                    borderColor: T.status.warning.border,
                  }}
                >
                  Needs Review (LLM fallback)
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div>
                <Label className="mb-1 block" style={LABEL_STYLE}>Course Code</Label>
                <Input
                  value={courseFact.code ?? ""}
                  onChange={(e) => updateCourseField("code", e.target.value)}
                  style={INPUT_STYLE}
                />
              </div>
              <div className="sm:col-span-2">
                <Label className="mb-1 block" style={LABEL_STYLE}>Course Title</Label>
                <Input
                  value={courseFact.title ?? ""}
                  onChange={(e) => updateCourseField("title", e.target.value)}
                  style={INPUT_STYLE}
                />
              </div>
              <div>
                <Label className="mb-1 block" style={LABEL_STYLE}>NEP-Vertical</Label>
                <Input
                  placeholder="e.g. PC_PCC"
                  value={courseFact.vertical ?? ""}
                  onChange={(e) => updateCourseField("vertical", e.target.value)}
                  style={INPUT_STYLE}
                />
              </div>

              <div>
                <Label className="mb-1 block" style={LABEL_STYLE}>Theory Hrs/Wk</Label>
                <Input
                  type="number"
                  value={courseFact.theory_hours ?? ""}
                  onChange={(e) => updateCourseField("theory_hours", parseNullableNum(e.target.value))}
                  style={INPUT_STYLE}
                />
              </div>
              <div>
                <Label className="mb-1 block" style={LABEL_STYLE}>Practical Hrs/Wk</Label>
                <Input
                  type="number"
                  value={courseFact.practical_hours ?? ""}
                  onChange={(e) => updateCourseField("practical_hours", parseNullableNum(e.target.value))}
                  style={INPUT_STYLE}
                />
              </div>
              <div>
                <Label className="mb-1 block" style={LABEL_STYLE}>Tutorial Hrs/Wk</Label>
                <Input
                  type="number"
                  value={courseFact.tutorial_hours ?? ""}
                  onChange={(e) => updateCourseField("tutorial_hours", parseNullableNum(e.target.value))}
                  style={INPUT_STYLE}
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <Label className="mb-1 block" style={LABEL_STYLE}>Credits</Label>
                  <Input
                    type="number"
                    step="0.5"
                    value={courseFact.credits ?? ""}
                    onChange={(e) => updateCourseField("credits", parseNullableNum(e.target.value))}
                    style={INPUT_STYLE}
                  />
                </div>
                <div>
                  <Label className="mb-1 block" style={LABEL_STYLE}>Pref. Sem</Label>
                  <Input
                    type="number"
                    value={courseFact.preferred_semester ?? ""}
                    onChange={(e) =>
                      updateCourseField("preferred_semester", parseNullableNum(e.target.value))
                    }
                    style={INPUT_STYLE}
                  />
                </div>
              </div>
            </div>

            {/* Theory Assessment Marks */}
            <div className="pt-2 border-t" style={{ borderColor: T.divider }}>
              <p className="text-[11px] font-semibold uppercase tracking-wider mb-2" style={{ color: T.textSecondary }}>
                Theory Assessment Marks (ISA / MSE / ESE / Total)
              </p>
              <div className="grid grid-cols-4 gap-3">
                <div>
                  <Label className="mb-1 block" style={LABEL_STYLE}>ISA</Label>
                  <Input
                    type="number"
                    placeholder="-"
                    value={theoryAssess?.isa ?? ""}
                    onChange={(e) => updateAssess("theory", "isa", e.target.value)}
                    style={INPUT_STYLE}
                  />
                </div>
                <div>
                  <Label className="mb-1 block" style={LABEL_STYLE}>MSE</Label>
                  <Input
                    type="number"
                    placeholder="-"
                    value={theoryAssess?.mse ?? ""}
                    onChange={(e) => updateAssess("theory", "mse", e.target.value)}
                    style={INPUT_STYLE}
                  />
                </div>
                <div>
                  <Label className="mb-1 block" style={LABEL_STYLE}>ESE</Label>
                  <Input
                    type="number"
                    placeholder="-"
                    value={theoryAssess?.ese ?? ""}
                    onChange={(e) => updateAssess("theory", "ese", e.target.value)}
                    style={INPUT_STYLE}
                  />
                </div>
                <div>
                  <Label className="mb-1 block" style={LABEL_STYLE}>Total</Label>
                  <Input
                    type="number"
                    placeholder="-"
                    value={theoryAssess?.total ?? ""}
                    onChange={(e) => updateAssess("theory", "total", e.target.value)}
                    style={INPUT_STYLE}
                  />
                </div>
              </div>
            </div>
          </div>

          {/* Paired Lab / Practical Course */}
          <div
            className="rounded-xl border p-4 space-y-3"
            style={{ background: T.inputBg, borderColor: T.divider }}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.textPrimary }}>
                <FlaskConical className="w-3.5 h-3.5" style={{ color: T.accent }} />
                Paired Practical / Lab Course
              </span>
              {pairedLab ? (
                <button
                  type="button"
                  onClick={() => {
                    markDirty();
                    setPairedLab(null);
                    setLabAssess(null);
                  }}
                  className="text-xs hover:underline"
                  style={{ color: T.textMuted, background: "transparent" }}
                >
                  Remove paired lab
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    markDirty();
                    setPairedLab(
                      emptyCourseFact(
                        courseFact.code.endsWith("T")
                          ? `${courseFact.code.slice(0, -1)}P`
                          : "",
                        courseFact.title ? `${courseFact.title} Lab` : ""
                      )
                    );
                    setLabAssess(emptyAssessment());
                  }}
                  className="text-xs font-medium hover:underline"
                  style={{ color: T.textAccent, background: "transparent" }}
                >
                  + Add paired lab course
                </button>
              )}
            </div>

            {pairedLab ? (
              <>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div>
                    <Label className="mb-1 block" style={LABEL_STYLE}>Lab Code</Label>
                    <Input
                      value={pairedLab.code ?? ""}
                      onChange={(e) => updatePairedLabField("code", e.target.value)}
                      style={INPUT_STYLE}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <Label className="mb-1 block" style={LABEL_STYLE}>Lab Title</Label>
                    <Input
                      value={pairedLab.title ?? ""}
                      onChange={(e) => updatePairedLabField("title", e.target.value)}
                      style={INPUT_STYLE}
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <Label className="mb-1 block" style={LABEL_STYLE}>Lab Hrs</Label>
                      <Input
                        type="number"
                        value={pairedLab.practical_hours ?? ""}
                        onChange={(e) =>
                          updatePairedLabField("practical_hours", parseNullableNum(e.target.value))
                        }
                        style={INPUT_STYLE}
                      />
                    </div>
                    <div>
                      <Label className="mb-1 block" style={LABEL_STYLE}>Credits</Label>
                      <Input
                        type="number"
                        step="0.5"
                        value={pairedLab.credits ?? ""}
                        onChange={(e) =>
                          updatePairedLabField("credits", parseNullableNum(e.target.value))
                        }
                        style={INPUT_STYLE}
                      />
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-3">
                  <div>
                    <Label className="mb-1 block" style={LABEL_STYLE}>Lab ISA</Label>
                    <Input
                      type="number"
                      placeholder="-"
                      value={labAssess?.isa ?? ""}
                      onChange={(e) => updateAssess("practical", "isa", e.target.value)}
                      style={INPUT_STYLE}
                    />
                  </div>
                  <div>
                    <Label className="mb-1 block" style={LABEL_STYLE}>Lab MSE</Label>
                    <Input
                      type="number"
                      placeholder="-"
                      value={labAssess?.mse ?? ""}
                      onChange={(e) => updateAssess("practical", "mse", e.target.value)}
                      style={INPUT_STYLE}
                    />
                  </div>
                  <div>
                    <Label className="mb-1 block" style={LABEL_STYLE}>Lab ESE</Label>
                    <Input
                      type="number"
                      placeholder="-"
                      value={labAssess?.ese ?? ""}
                      onChange={(e) => updateAssess("practical", "ese", e.target.value)}
                      style={INPUT_STYLE}
                    />
                  </div>
                  <div>
                    <Label className="mb-1 block" style={LABEL_STYLE}>Lab Total</Label>
                    <Input
                      type="number"
                      placeholder="-"
                      value={labAssess?.total ?? ""}
                      onChange={(e) => updateAssess("practical", "total", e.target.value)}
                      style={INPUT_STYLE}
                    />
                  </div>
                </div>
              </>
            ) : (
              <p className="text-xs" style={{ color: T.textMuted }}>
                No paired practical/lab course detected for {courseFact.code || "this course"}.
              </p>
            )}
          </div>

          {/* Resolved Prerequisites */}
          {((prereqsResolved.prerequisites?.length ?? 0) > 0 ||
            (prereqsResolved.prerequisite_for?.length ?? 0) > 0) && (
            <div
              className="rounded-xl border p-3.5 space-y-2"
              style={{ background: T.inputBg, borderColor: T.divider }}
            >
              <p className="text-xs font-semibold" style={{ color: T.textPrimary }}>
                Resolved Prerequisites
              </p>
              {prereqsResolved.prerequisites?.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  <span className="text-[11px] font-medium mr-1" style={{ color: T.textSecondary }}>
                    Requires:
                  </span>
                  {prereqsResolved.prerequisites.map((pr, i) => (
                    <span
                      key={`${pr.code}-${i}`}
                      className="text-[11px] px-2 py-0.5 rounded-md border"
                      style={{
                        background: pr.found ? T.status.success.bg : T.status.warning.bg,
                        color: pr.found ? T.status.success.text : T.status.warning.text,
                        borderColor: pr.found ? T.status.success.border : T.status.warning.border,
                      }}
                    >
                      {pr.code}
                      {pr.title ? ` — ${pr.title}` : " (not in PDF)"}
                      {pr.semester != null ? ` (Sem ${pr.semester})` : ""}
                    </span>
                  ))}
                </div>
              )}
              {prereqsResolved.prerequisite_for?.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  <span className="text-[11px] font-medium mr-1" style={{ color: T.textSecondary }}>
                    Prerequisite for:
                  </span>
                  {prereqsResolved.prerequisite_for.map((pr, i) => (
                    <span
                      key={`${pr.code}-${i}`}
                      className="text-[11px] px-2 py-0.5 rounded-md border"
                      style={{
                        background: pr.found ? T.status.info.bg : T.status.warning.bg,
                        color: pr.found ? T.textAccent : T.status.warning.text,
                        borderColor: pr.found ? T.accentBorder : T.status.warning.border,
                      }}
                    >
                      {pr.code}
                      {pr.title ? ` — ${pr.title}` : " (not in PDF)"}
                      {pr.semester != null ? ` (Sem ${pr.semester})` : ""}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Faculty Confirmation Footer */}
          <div
            className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t"
            style={{ borderColor: T.divider }}
          >
            <p className="text-xs" style={{ color: isConfirmed ? T.status.success.text : T.textSecondary }}>
              {isConfirmed
                ? "Confirmed. Generation is unlocked and these facts are saved for downstream steps."
                : "Review or edit the extracted facts above, then confirm to unlock generation."}
            </p>
            <Button
              type="button"
              size="sm"
              disabled={confirming || isConfirmed}
              onClick={() => void handleConfirmFacts()}
              style={{
                background: isConfirmed ? T.status.success.bg : T.accent,
                color: isConfirmed ? T.status.success.text : T.textOnAccent,
                border: `1px solid ${isConfirmed ? T.status.success.border : T.accentBorder}`,
              }}
            >
              {confirming ? (
                <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
              )}
              {isConfirmed ? "Facts Confirmed" : "Confirm Extracted Facts"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
