import React, { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import {
  AlertTriangle,
  BookOpen,
  BookOpenCheck,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  FileUp,
  History,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { ExtractedFactsCard } from "../components/ExtractedFactsCard";
import {
  courseApi,
  detailedSyllabusApi,
  type ConfirmedStructureFacts,
  type CourseListItem,
  type DetailedSyllabusJobStatus,
  type DetailedSyllabusListItem,
  type DetailedSyllabusRecord,
  type ExtractedSyllabusMetadata,
  type HoursValidationResult,
  type StudioModuleItem,
  type StudioOnlineRef,
  type StudioPracticalItem,
} from "../lib/api";

type StudioTab = "create" | "import" | "library" | "workspace";
type WorkspaceSectionKey =
  | "header"
  | "preamble"
  | "objectives"
  | "course_outcomes"
  | "modules"
  | "learning_outcomes"
  | "matrices"
  | "assessment_criteria"
  | "resources";

const WORKSPACE_SECTIONS: Array<{ key: WorkspaceSectionKey; label: string; regenerable: boolean }> = [
  { key: "header", label: "Header & Scheme", regenerable: false },
  { key: "preamble", label: "Preamble", regenerable: true },
  { key: "objectives", label: "Course Objectives (3)", regenerable: true },
  { key: "course_outcomes", label: "Course Outcomes", regenerable: true },
  { key: "modules", label: "Modules & Hours", regenerable: false },
  { key: "learning_outcomes", label: "Learning Outcomes & PIs", regenerable: true },
  { key: "matrices", label: "CO-LO / CO-PO / CO-PSO", regenerable: false },
  { key: "assessment_criteria", label: "Annexure (Assessment)", regenerable: true },
  { key: "resources", label: "Books & Online Links", regenerable: true },
];

export function DetailedSyllabusStudioScreen() {
  const T = useTheme();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialCourseParam = searchParams.get("course") || "";

  const [activeTab, setActiveTab] = useState<StudioTab>("create");
  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>(initialCourseParam);

  // Step 2a: Programme Structure PDF -> ExtractedFactsCard
  const [confirmedFacts, setConfirmedFacts] = useState<ConfirmedStructureFacts | null>(null);
  const [prereqCodesInput, setPrereqCodesInput] = useState("");
  const [prereqForCodesInput, setPrereqForCodesInput] = useState("");

  // Step 2b: Syllabus content & module hours validation
  const [syllabusFile, setSyllabusFile] = useState<File | null>(null);
  const [pastedSyllabus, setPastedSyllabus] = useState("");
  const [parsingSyllabus, setParsingSyllabus] = useState(false);
  const [parseDiagnostics, setParseDiagnostics] = useState<{ rawPreview: string; hint: string } | null>(null);
  const [parsedSyllabusMeta, setParsedSyllabusMeta] = useState<ExtractedSyllabusMetadata | null>(null);
  const [modules, setModules] = useState<StudioModuleItem[]>([]);
  const [hoursValidation, setHoursValidation] = useState<HoursValidationResult | null>(null);
  const [hoursConfirmed, setHoursConfirmed] = useState(false);

  // Step 2c: Optional inputs
  const [ksaMapping, setKsaMapping] = useState("Knowledge & Skill");
  const [textbooksText, setTextbooksText] = useState("");
  const [refBooksText, setRefBooksText] = useState("");
  const [onlineRefs, setOnlineRefs] = useState<StudioOnlineRef[]>([]);
  const [practicals, setPracticals] = useState<StudioPracticalItem[]>([]);

  // Generation job polling state
  const [activeJob, setActiveJob] = useState<DetailedSyllabusJobStatus | null>(null);
  const [startingJob, setStartingJob] = useState(false);
  const pollTimerRef = useRef<number | null>(null);

  // Import existing .docx state
  const [importingDocx, setImportingDocx] = useState(false);
  const importInputRef = useRef<HTMLInputElement | null>(null);

  // Saved versioned library & active workspace record
  const [library, setLibrary] = useState<DetailedSyllabusListItem[]>([]);
  const [loadingLibrary, setLoadingLibrary] = useState(false);
  const [activeRecord, setActiveRecord] = useState<DetailedSyllabusRecord | null>(null);
  const [activeSection, setActiveSection] = useState<WorkspaceSectionKey>("header");
  const [sectionSaving, setSectionSaving] = useState(false);
  const [sectionRegening, setSectionRegening] = useState(false);
  const [regenInstruction, setRegenInstruction] = useState("");
  const [approvingVersion, setApprovingVersion] = useState(false);
  const [downloadingDocx, setDownloadingDocx] = useState(false);

  // Inline section drafts inside Workspace
  const [draftPreamble, setDraftPreamble] = useState("");
  const [draftObjectives, setDraftObjectives] = useState<string[]>([]);
  const [draftCOs, setDraftCOs] = useState<Array<{ co_id: string; statement: string; blooms_level: string }>>([]);
  const [draftModules, setDraftModules] = useState<StudioModuleItem[]>([]);
  const [draftLOs, setDraftLOs] = useState<Array<Record<string, any>>>([]);
  const [draftAnnexure, setDraftAnnexure] = useState<Array<Record<string, any>>>([]);
  const [draftTextbooks, setDraftTextbooks] = useState("");
  const [draftRefBooks, setDraftRefBooks] = useState("");
  const [draftOnlineRefs, setDraftOnlineRefs] = useState<StudioOnlineRef[]>([]);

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
    fontSize: "11px",
    letterSpacing: "0.08em",
    fontWeight: 600,
  };

  const loadLibrary = async (courseFilter?: string) => {
    setLoadingLibrary(true);
    try {
      const items = await detailedSyllabusApi.list(courseFilter || undefined);
      setLibrary(items || []);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load Detailed Syllabi.");
    } finally {
      setLoadingLibrary(false);
    }
  };

  useEffect(() => {
    courseApi
      .list()
      .then((list) => setCourses(list || []))
      .catch(() => {});
    void loadLibrary(initialCourseParam || undefined);
    return () => {
      if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Load saved confirmed facts when user picks an existing course
  useEffect(() => {
    if (!selectedCourseId) return;
    courseApi
      .get(selectedCourseId)
      .then((c) => {
        if (c.confirmed_structure_facts?.confirmed) {
          setConfirmedFacts(c.confirmed_structure_facts);
        }
      })
      .catch(() => {});
  }, [selectedCourseId]);

  const hydrateWorkspaceDrafts = (rec: DetailedSyllabusRecord) => {
    const c = rec.content || {};
    setDraftPreamble(String(c.preamble || ""));
    setDraftObjectives(Array.isArray(c.objectives) ? c.objectives.map(String) : []);
    setDraftCOs(Array.isArray(c.course_outcomes) ? c.course_outcomes : []);
    setDraftModules(Array.isArray(c.modules) ? c.modules : []);
    setDraftLOs(Array.isArray(c.learning_outcomes) ? c.learning_outcomes : []);
    setDraftAnnexure(Array.isArray(c.assessment_criteria) ? c.assessment_criteria : []);
    setDraftTextbooks(Array.isArray(c.textbooks) ? c.textbooks.join("\n") : "");
    setDraftRefBooks(Array.isArray(c.reference_books) ? c.reference_books.join("\n") : "");
    setDraftOnlineRefs(Array.isArray(c.online_references) ? c.online_references : []);
  };

  const openRecordInWorkspace = async (syllabusId: string) => {
    try {
      const rec = await detailedSyllabusApi.get(syllabusId);
      setActiveRecord(rec);
      hydrateWorkspaceDrafts(rec);
      setActiveTab("workspace");
      setActiveSection("header");
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("syllabus", rec.id);
        return next;
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load Detailed Syllabus.");
    }
  };

  // Validate module hours live whenever modules or confirmed theory_hours change
  const theoryHoursPerWeek = Number(confirmedFacts?.course?.theory_hours ?? 0);
  const targetHours = theoryHoursPerWeek > 0 ? Math.round(theoryHoursPerWeek * 15) : 0;

  const runHoursValidation = async (modList: StudioModuleItem[], thHrs: number) => {
    if (!thHrs || thHrs <= 0 || modList.length === 0) {
      setHoursValidation(null);
      return;
    }
    try {
      const res = await detailedSyllabusApi.validateHours(modList, thHrs);
      setHoursValidation(res);
      setHoursConfirmed(res.valid);
    } catch {
      // ignore transient error
    }
  };

  useEffect(() => {
    if (modules.length > 0 && theoryHoursPerWeek > 0) {
      void runHoursValidation(modules, theoryHoursPerWeek);
    }
  }, [theoryHoursPerWeek]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleParseSyllabusInput = async (fileOverride?: File | null, rawTextOverride?: string) => {
    const fileToSend = fileOverride !== undefined ? fileOverride : syllabusFile;
    const textToSend = rawTextOverride !== undefined ? rawTextOverride : pastedSyllabus;
    if (!fileToSend && !textToSend.trim()) {
      toast.error("Upload a syllabus file (.docx, .pdf, .txt) or paste module content first.");
      return;
    }
    setParsingSyllabus(true);
    setParseDiagnostics(null);
    try {
      const res = await detailedSyllabusApi.parseInput({
        file: fileToSend,
        raw_text: textToSend,
        theory_hours_per_week: theoryHoursPerWeek > 0 ? theoryHoursPerWeek : undefined,
      });
      const parsedMods = res.modules || [];
      setModules(parsedMods);
      setParsedSyllabusMeta(res.extracted_metadata ?? null);
      if (res.textbooks?.length && !textbooksText.trim()) {
        setTextbooksText(res.textbooks.join("\n"));
      }
      if (res.reference_books?.length && !refBooksText.trim()) {
        setRefBooksText(res.reference_books.join("\n"));
      }
      if (res.online_references?.length && onlineRefs.length === 0) {
        setOnlineRefs(res.online_references);
      }
      if (res.practicals?.length && practicals.length === 0) {
        setPracticals(res.practicals);
      }
      if (parsedMods.length === 0) {
        setHoursValidation(null);
        setHoursConfirmed(false);
        setParseDiagnostics({
          rawPreview: res.raw_text_preview || textToSend.slice(0, 600),
          hint:
            res.parse_hint ||
            "Try formatting modules as 'Module 1 – Title', '1. Module 1 – Title', 'Unit 1: Title (5 hrs)', '1. Title', or 'Module | Content | Hours'.",
        });
        toast.warning("Could not detect module headings — review the format hint below.");
        return;
      }
      if (res.hours_validation && res.hours_validation.status !== "empty") {
        setHoursValidation(res.hours_validation);
        setHoursConfirmed(res.hours_validation.valid);
        if (res.hours_validation.status === "proposed") {
          setModules(res.hours_validation.proposed_modules);
          toast.info("Proposed module hours distributed by topic count — please confirm.");
        } else if (res.hours_validation.status === "mismatch") {
          toast.warning(res.hours_validation.error || "Module hours do not match theory_hours × 15.");
        } else {
          toast.success(`Parsed ${parsedMods.length} modules (${res.hours_validation.current_hours} hrs).`);
        }
      } else {
        toast.success(`Parsed ${parsedMods.length} module(s).`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to parse syllabus content.");
    } finally {
      setParsingSyllabus(false);
    }
  };

  const handleApplyProportionalFix = () => {
    if (!hoursValidation?.proposed_modules?.length) return;
    const fixed = hoursValidation.proposed_modules.map((m) => ({
      ...m,
      hours_status: "confirmed",
    }));
    setModules(fixed);
    setHoursConfirmed(true);
    setHoursValidation({
      ...hoursValidation,
      status: "valid",
      valid: true,
      requires_confirmation: false,
      current_hours: hoursValidation.target_hours,
      error: null,
      message: `Confirmed ${hoursValidation.target_hours} hrs (${theoryHoursPerWeek} × 15).`,
      proposed_modules: fixed,
    });
    toast.success(`Applied & confirmed ${hoursValidation.target_hours} hours across ${fixed.length} modules.`);
  };

  const updateModuleFields = (idx: number, patch: Partial<StudioModuleItem>) => {
    const next = modules.map((m, i) => (i === idx ? { ...m, ...patch } : m));
    setModules(next);
    if ("hours" in patch && theoryHoursPerWeek > 0) {
      void runHoursValidation(next, theoryHoursPerWeek);
    }
  };

  const updateModuleField = (idx: number, field: keyof StudioModuleItem, value: any) => {
    updateModuleFields(idx, { [field]: value } as Partial<StudioModuleItem>);
  };

  const addEmptyModule = () => {
    const nextNo = modules.length + 1;
    const next: StudioModuleItem[] = [
      ...modules,
      {
        module_no: nextNo,
        title: `Module ${nextNo}`,
        content: "",
        topics: [],
        hours: 5,
        self_learning_topics: "",
      },
    ];
    setModules(next);
    if (theoryHoursPerWeek > 0) void runHoursValidation(next, theoryHoursPerWeek);
  };

  const removeModule = (idx: number) => {
    const next = modules
      .filter((_, i) => i !== idx)
      .map((m, i) => ({ ...m, module_no: i + 1 }));
    setModules(next);
    if (theoryHoursPerWeek > 0) void runHoursValidation(next, theoryHoursPerWeek);
  };

  const totalCurrentHours = useMemo(
    () => modules.reduce((acc, m) => acc + (Number(m.hours) || 0), 0),
    [modules]
  );

  const canStartGeneration = Boolean(
    confirmedFacts?.confirmed &&
      modules.length > 0 &&
      (targetHours === 0 || (totalCurrentHours === targetHours && hoursConfirmed))
  );

  const handleStartGeneration = async () => {
    if (!confirmedFacts?.confirmed) {
      toast.error("Upload the Programme Structure PDF and confirm Extracted Facts first.");
      return;
    }
    if (modules.length === 0) {
      toast.error("Parse or add at least one syllabus module first.");
      return;
    }
    if (targetHours > 0 && (totalCurrentHours !== targetHours || !hoursConfirmed)) {
      toast.error(`Module hours must total ${targetHours} (${theoryHoursPerWeek} × 15) and be confirmed.`);
      return;
    }

    setStartingJob(true);
    try {
      const selectedCourseObj = courses.find((c) => c.id === selectedCourseId);
      const job = await detailedSyllabusApi.startGenerateJob({
        course_id: selectedCourseId || null,
        program: selectedCourseObj?.program || "B.Tech in Information Technology",
        confirmed_structure_facts: confirmedFacts,
        modules: modules.map((m, i) => ({
          ...m,
          module_no: i + 1,
          topics: m.topics?.length ? m.topics : m.content.split(/[,\n;]+/).map((s) => s.trim()).filter(Boolean),
        })),
        prerequisites_input: prereqCodesInput,
        prerequisite_for_input: prereqForCodesInput,
        ksa_mapping: ksaMapping,
        textbooks: textbooksText.split("\n").map((s) => s.trim()).filter(Boolean),
        reference_books: refBooksText.split("\n").map((s) => s.trim()).filter(Boolean),
        online_references: onlineRefs.filter((r) => r.url.trim()),
        practicals: practicals.filter((p) => p.title.trim()),
      });

      setActiveJob(job);
      toast.info("Detailed Syllabus generation started in background...");

      if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = window.setInterval(async () => {
        try {
          const updated = await detailedSyllabusApi.pollJob(job.job_id);
          setActiveJob(updated);
          if (updated.status === "complete" && updated.syllabus_id) {
            if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
            toast.success(`Detailed Syllabus v${updated.version ?? 1} generated!`);
            void loadLibrary(selectedCourseId || undefined);
            await openRecordInWorkspace(updated.syllabus_id);
          } else if (updated.status === "failed") {
            if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
            toast.error(updated.error || "Detailed Syllabus generation failed.");
          } else if (updated.status === "cancelled") {
            if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
            toast.info("Detailed Syllabus generation cancelled.");
          }
        } catch {
          // keep polling
        }
      }, 900);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to start generation job.");
    } finally {
      setStartingJob(false);
    }
  };

  const handleCancelGenerationJob = async () => {
    if (!activeJob?.job_id) return;
    try {
      const updated = await detailedSyllabusApi.cancelJob(activeJob.job_id);
      if (pollTimerRef.current) {
        window.clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      setActiveJob(updated);
      toast.info("Detailed Syllabus generation cancelled.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to cancel job.");
    }
  };

  const handleImportExistingDocx = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportingDocx(true);
    try {
      const selectedCourseObj = courses.find((c) => c.id === selectedCourseId);
      const rec = await detailedSyllabusApi.importDocx(file, {
        course_id: selectedCourseId || undefined,
        program: selectedCourseObj?.program || undefined,
      });
      setActiveRecord(rec);
      hydrateWorkspaceDrafts(rec);
      setActiveTab("workspace");
      setActiveSection("matrices");
      void loadLibrary(selectedCourseId || undefined);
      const audit = rec.content?.import_audit;
      if (audit?.matrix_diffs?.length > 0) {
        toast.warning(
          `Imported ${file.name} (${audit.lo_count} LOs) — ${audit.matrix_diffs.length} matrix discrepancy warning(s) detected.`
        );
      } else {
        toast.success(`Imported ${file.name} (${audit?.lo_count ?? 0} LOs).`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to import Detailed Syllabus DOCX.");
    } finally {
      setImportingDocx(false);
      if (importInputRef.current) importInputRef.current.value = "";
    }
  };

  const handleSaveWorkspaceSection = async (sectionKey: WorkspaceSectionKey, value: unknown) => {
    if (!activeRecord) return;
    setSectionSaving(true);
    try {
      const updated = await detailedSyllabusApi.editSection(activeRecord.id, sectionKey, value);
      setActiveRecord(updated);
      hydrateWorkspaceDrafts(updated);
      void loadLibrary(selectedCourseId || undefined);
      if (updated.forked_new_version) {
        toast.info(`Approved v${activeRecord.version} stayed frozen — created Draft v${updated.version} with your edits.`);
      } else {
        toast.success(`Saved ${sectionKey.replace(/_/g, " ")}.`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save section.");
    } finally {
      setSectionSaving(false);
    }
  };

  const handleRegenerateSection = async (sectionKey: WorkspaceSectionKey) => {
    if (!activeRecord) return;
    setSectionRegening(true);
    try {
      const updated = await detailedSyllabusApi.regenerateSection(
        activeRecord.id,
        sectionKey,
        regenInstruction
      );
      setActiveRecord(updated);
      hydrateWorkspaceDrafts(updated);
      setRegenInstruction("");
      void loadLibrary(selectedCourseId || undefined);
      if (updated.forked_new_version) {
        toast.info(`Created Draft v${updated.version} with regenerated ${sectionKey.replace(/_/g, " ")}.`);
      } else {
        toast.success(`Regenerated ${sectionKey.replace(/_/g, " ")}.`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to regenerate section.");
    } finally {
      setSectionRegening(false);
    }
  };

  const handleApproveSection = async (sectionKey: WorkspaceSectionKey) => {
    if (!activeRecord) return;
    try {
      const updated = await detailedSyllabusApi.approveSection(activeRecord.id, sectionKey);
      setActiveRecord(updated);
      toast.success(`Approved section: ${sectionKey.replace(/_/g, " ")}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to approve section.");
    }
  };

  const handleApproveAndFreeze = async () => {
    if (!activeRecord) return;
    setApprovingVersion(true);
    try {
      const updated = await detailedSyllabusApi.approveAndFreeze(activeRecord.id);
      setActiveRecord(updated);
      void loadLibrary(selectedCourseId || undefined);
      toast.success(`Detailed Syllabus v${updated.version} approved & frozen! Future edits will create v${updated.version + 1}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to approve Detailed Syllabus.");
    } finally {
      setApprovingVersion(false);
    }
  };

  const handleDownloadDocx = async () => {
    if (!activeRecord) return;
    setDownloadingDocx(true);
    try {
      await detailedSyllabusApi.downloadDocx(
        activeRecord.id,
        `${activeRecord.course_code || "Course"}_v${activeRecord.version}_Detailed_Syllabus.docx`
      );
      toast.success("Downloaded Detailed Syllabus DOCX.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to download DOCX.");
    } finally {
      setDownloadingDocx(false);
    }
  };

  const isSectionApproved = (k: string) => Boolean(activeRecord?.content?.section_approvals?.[k]);

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col overflow-hidden" style={{ background: T.pageBg }}>
        {/* Top Studio Bar */}
        <div
          className="px-4 sm:px-6 lg:px-8 py-4 border-b"
          style={{ background: T.inputBg, borderColor: T.divider }}
        >
          <div className="max-w-[1200px] mx-auto w-full flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <div
              className="w-10 h-10 rounded-xl flex items-center justify-center"
              style={{ background: T.status.info.bg, color: T.accent }}
            >
              <BookOpenCheck className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold" style={{ color: T.textPrimary }}>
                Detailed Syllabus Studio
              </h1>
              <p className="text-xs" style={{ color: T.textSecondary }}>
                Per-run Programme Structure facts, verified hours, official PIs, deterministic matrices &amp; versioned DOCX export
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "create", label: "Create New", icon: Sparkles },
                { id: "import", label: "Import Existing (.docx)", icon: FileUp },
                { id: "library", label: `Saved Versions (${library.length})`, icon: History },
              ] as const
            ).map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveTab(t.id)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition-all"
                  style={{
                    background: active ? T.accent : T.surfaceSunken,
                    color: active ? T.textOnAccent : T.textSecondary,
                    borderColor: active ? T.accentBorder : T.border,
                  }}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t.label}
                </button>
              );
            })}
            {activeRecord && (
              <button
                type="button"
                onClick={() => setActiveTab("workspace")}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition-all"
                style={{
                  background: activeTab === "workspace" ? T.accent : T.status.success.bg,
                  color: activeTab === "workspace" ? T.textOnAccent : T.status.success.text,
                  borderColor: activeTab === "workspace" ? T.accentBorder : T.status.success.border,
                }}
              >
                <FileText className="w-3.5 h-3.5" />
                Active: {activeRecord.course_code || "Draft"} v{activeRecord.version}
              </button>
            )}
          </div>
          </div>
        </div>

        {/* Main Scroll Area */}
        <div className="flex-1 cc-page-scroll">
          <div className="cc-page-container space-y-6">
            {/* ==================== CREATE NEW FORM ==================== */}
            {activeTab === "create" && (
              <>
                {/* Optional Link to Existing Course */}
                <div className="rounded-2xl border p-5 space-y-3" style={{ ...T.cardStyle }}>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <Label className="mb-1.5 block" style={LABEL_STYLE}>
                        Link to Course (Optional — ties versioned syllabus to course)
                      </Label>
                      <select
                        value={selectedCourseId}
                        onChange={(e) => setSelectedCourseId(e.target.value)}
                        className="w-full px-3 py-2 text-sm border rounded-lg outline-none"
                        style={{
                          background: T.inputBg,
                          borderColor: T.inputBorder,
                          color: T.inputColor,
                        }}
                      >
                        <option value="">Standalone (not linked to a course yet)</option>
                        {courses.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.course_code} — {c.course_name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <Label className="mb-1.5 block" style={LABEL_STYLE}>
                          Pre-requisite Codes (Optional)
                        </Label>
                        <Input
                          placeholder="e.g. VSEC01T, PCIT01T"
                          value={prereqCodesInput}
                          onChange={(e) => setPrereqCodesInput(e.target.value)}
                          style={INPUT_STYLE}
                        />
                      </div>
                      <div>
                        <Label className="mb-1.5 block" style={LABEL_STYLE}>
                          Pre-requisite For Codes
                        </Label>
                        <Input
                          placeholder="e.g. PEIT21T"
                          value={prereqForCodesInput}
                          onChange={(e) => setPrereqForCodesInput(e.target.value)}
                          style={INPUT_STYLE}
                        />
                      </div>
                    </div>
                  </div>
                </div>

                {/* 2a. Programme Structure PDF -> ExtractedFactsCard */}
                <div className="space-y-2">
                  <h2 className="text-sm font-bold uppercase tracking-wider" style={{ color: T.textAccent }}>
                    Step 1 — Programme Structure PDF (Required)
                  </h2>
                  <ExtractedFactsCard
                    contextLabel="Detailed Syllabus Studio"
                    suppressCoursePickWarnings
                    courseCode={
                      courses.find((c) => c.id === selectedCourseId)?.course_code ||
                      parsedSyllabusMeta?.course_code ||
                      ""
                    }
                    courseTitle={
                      courses.find((c) => c.id === selectedCourseId)?.course_name ||
                      parsedSyllabusMeta?.course_title ||
                      ""
                    }
                    syllabusHints={parsedSyllabusMeta}
                    prerequisiteCodes={prereqCodesInput}
                    prerequisiteForCodes={prereqForCodesInput}
                    initialConfirmedFacts={confirmedFacts}
                    courseId={selectedCourseId || null}
                    onConfirmedChange={setConfirmedFacts}
                  />
                </div>

                {/* 2b. Syllabus Content Upload/Paste + Module Hours Validator */}
                <div className="rounded-2xl border p-5 space-y-4" style={{ ...T.cardStyle }}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-bold uppercase tracking-wider" style={{ color: T.textAccent }}>
                        Step 2 — Syllabus Content &amp; Module Hours Validation
                      </h2>
                      <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                        Upload a syllabus (.docx, .pdf, .txt) or paste topics below.
                        {targetHours > 0
                          ? ` Module hours must total ${targetHours} (${theoryHoursPerWeek} theory hrs/wk × 15).`
                          : " Confirm Programme Structure facts above to lock target module hours."}
                      </p>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={addEmptyModule}
                      style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                    >
                      <Plus className="w-3.5 h-3.5 mr-1" /> Add Module
                    </Button>
                  </div>

                  {/* Upload or Paste */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div
                      className="border-2 border-dashed rounded-xl p-4 flex flex-col justify-between gap-3"
                      style={{ borderColor: T.inputBorder, background: T.subCardBg }}
                    >
                      <div className="space-y-1">
                        <Label style={LABEL_STYLE}>Upload Syllabus (.docx / .pdf / .txt)</Label>
                        <p className="text-xs" style={{ color: T.textSecondary }}>
                          {syllabusFile ? `Selected: ${syllabusFile.name}` : "Extract modules, topics, hours, books, and practicals."}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <input
                          type="file"
                          accept=".docx,.pdf,.txt"
                          id="ds-syllabus-file"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0] || null;
                            setSyllabusFile(f);
                            if (f) void handleParseSyllabusInput(f);
                          }}
                        />
                        <label htmlFor="ds-syllabus-file">
                          <Button type="button" size="sm" variant="outline" asChild style={{ borderColor: T.border, color: T.textAccent }}>
                            <span className="cursor-pointer">
                              <Upload className="w-3.5 h-3.5 mr-1.5" /> Choose File
                            </span>
                          </Button>
                        </label>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <Label style={LABEL_STYLE}>Or Paste Syllabus Text</Label>
                      <textarea
                        rows={4}
                        placeholder={"1. Module 1 – Overview of Operating System\nIntroduction, OS structure, OS services...\n2. Module 2 – Process Management\nProcess concept, PCB, threads..."}
                        value={pastedSyllabus}
                        onChange={(e) => setPastedSyllabus(e.target.value)}
                        onPaste={(e) => {
                          const clip = e.clipboardData?.getData("text");
                          if (clip && clip.trim()) {
                            window.setTimeout(() => {
                              void handleParseSyllabusInput(null, clip);
                            }, 30);
                          }
                        }}
                        className="w-full rounded-lg border p-2.5 text-xs outline-none"
                        style={INPUT_STYLE}
                      />
                      <div className="flex items-center gap-2">
                        <Button
                          type="button"
                          size="sm"
                          disabled={parsingSyllabus}
                          onClick={() => void handleParseSyllabusInput()}
                          style={{ background: T.accent, color: T.textOnAccent }}
                        >
                          {parsingSyllabus ? <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 mr-1.5" />}
                          Parse into Modules
                        </Button>
                        <span className="text-[11px]" style={{ color: T.textMuted }}>
                          Auto-parses when text is pasted or a file is chosen
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Empty / Unrecognized Format Diagnostics (never "No modules provided" + "Required 30") */}
                  {parseDiagnostics && modules.length === 0 && (
                    <div
                      className="rounded-xl border p-3.5 space-y-2 text-xs"
                      style={{ background: T.status.warning.bg, borderColor: T.status.warning.border, color: T.status.warning.text }}
                    >
                      <div className="flex items-start gap-2">
                        <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                        <div className="space-y-1.5 min-w-0 flex-1">
                          <p className="font-semibold">No module headings detected in the input</p>
                          <p className="whitespace-pre-line opacity-90">{parseDiagnostics.hint}</p>
                          {parseDiagnostics.rawPreview && (
                            <details className="pt-1">
                              <summary className="cursor-pointer font-medium underline">Preview what the parser received</summary>
                              <pre className="mt-1.5 p-2 rounded border text-[11px] whitespace-pre-wrap max-h-28 overflow-y-auto" style={{ background: T.surface, borderColor: T.border, color: T.textSecondary }}>
                                {parseDiagnostics.rawPreview}
                              </pre>
                            </details>
                          )}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Hours Validation Banner — shown ONLY once modules exist */}
                  {modules.length > 0 && hoursValidation && hoursValidation.status !== "empty" && (
                    <div
                      className="rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-3"
                      style={{
                        background: hoursValidation.valid && hoursConfirmed ? T.status.success.bg : T.status.warning.bg,
                        borderColor: hoursValidation.valid && hoursConfirmed ? T.status.success.border : T.status.warning.border,
                        color: hoursValidation.valid && hoursConfirmed ? T.status.success.text : T.status.warning.text,
                      }}
                    >
                      <div className="flex items-start gap-2 text-xs">
                        {hoursValidation.valid && hoursConfirmed ? (
                          <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5" />
                        ) : (
                          <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                        )}
                        <div>
                          <p className="font-semibold">
                            {hoursValidation.error || hoursValidation.message}
                          </p>
                          <p className="opacity-85 mt-0.5">
                            Current sum: <strong>{totalCurrentHours} hrs</strong> · Required: <strong>{targetHours} hrs</strong>
                          </p>
                        </div>
                      </div>
                      {(!hoursValidation.valid || !hoursConfirmed) && hoursValidation.proposed_modules?.length > 0 && (
                        <Button
                          type="button"
                          size="sm"
                          onClick={handleApplyProportionalFix}
                          style={{ background: T.accent, color: T.textOnAccent }}
                        >
                          <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
                          {hoursValidation.status === "proposed"
                            ? "Confirm Proposed Hours"
                            : `Apply & Confirm Proportional Fix (${targetHours} hrs)`}
                        </Button>
                      )}
                    </div>
                  )}

                  {/* Editable Parsed Modules Preview Table */}
                  {modules.length > 0 && (
                    <div className="rounded-xl border overflow-hidden" style={{ borderColor: T.divider, background: T.subCardBg }}>
                      <div className="px-3.5 py-2 border-b flex items-center justify-between text-xs font-semibold" style={{ borderColor: T.divider, color: T.textPrimary }}>
                        <span>Detected Modules Preview ({modules.length}) — click any cell to edit</span>
                        <span style={{ color: T.textSecondary }}>
                          Total Hours: <strong>{totalCurrentHours}</strong>{targetHours > 0 ? ` / ${targetHours}` : ""}
                        </span>
                      </div>
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs border-collapse">
                          <thead>
                            <tr style={{ background: T.surfaceSunken, color: T.textMuted }}>
                              <th className="text-left px-3 py-2 w-14">No.</th>
                              <th className="text-left px-3 py-2 w-1/4">Module Title</th>
                              <th className="text-left px-3 py-2">Topics / Content</th>
                              <th className="text-left px-3 py-2 w-28">Hours</th>
                              <th className="w-10 px-2 py-2"></th>
                            </tr>
                          </thead>
                          <tbody className="divide-y" style={{ borderColor: T.divider }}>
                            {modules.map((m, idx) => (
                              <tr key={idx} className="align-top">
                                <td className="px-3 py-2 font-semibold" style={{ color: T.textPrimary }}>
                                  {m.module_no}
                                </td>
                                <td className="px-3 py-2 space-y-1">
                                  <Input
                                    value={m.title}
                                    onChange={(e) => updateModuleField(idx, "title", e.target.value)}
                                    style={INPUT_STYLE}
                                  />
                                  <Input
                                    placeholder="Optional self-learning topic"
                                    value={m.self_learning_topics || ""}
                                    onChange={(e) => updateModuleField(idx, "self_learning_topics", e.target.value)}
                                    style={{ ...INPUT_STYLE, fontSize: "11px" }}
                                  />
                                </td>
                                <td className="px-3 py-2 space-y-1">
                                  <textarea
                                    rows={2}
                                    value={m.content}
                                    onChange={(e) => {
                                      const val = e.target.value;
                                      updateModuleFields(idx, {
                                        content: val,
                                        topics: val.split(/[,\n;]+/).map((s) => s.trim()).filter(Boolean),
                                      });
                                    }}
                                    className="w-full rounded-lg border p-2 text-xs outline-none"
                                    style={INPUT_STYLE}
                                  />
                                  <p className="text-[10px]" style={{ color: T.textMuted }}>
                                    {(m.topics?.length || 0)} topic(s) detected
                                  </p>
                                </td>
                                <td className="px-3 py-2 space-y-1">
                                  <Input
                                    type="number"
                                    value={m.hours ?? ""}
                                    onChange={(e) =>
                                      updateModuleField(idx, "hours", e.target.value === "" ? null : Number(e.target.value))
                                    }
                                    style={INPUT_STYLE}
                                  />
                                  {m.hours_status && (
                                    <span
                                      className="inline-block text-[10px] px-1.5 py-0.5 rounded"
                                      style={{
                                        background: m.hours_status === "confirmed" ? T.status.success.bg : T.status.warning.bg,
                                        color: m.hours_status === "confirmed" ? T.status.success.text : T.status.warning.text,
                                      }}
                                    >
                                      {m.hours_status}
                                    </span>
                                  )}
                                </td>
                                <td className="px-2 py-2 text-right">
                                  <button
                                    type="button"
                                    onClick={() => removeModule(idx)}
                                    className="p-1.5 rounded hover:opacity-80"
                                    style={{ color: T.textMuted, background: "transparent" }}
                                    title="Remove module"
                                  >
                                    <Trash2 className="w-4 h-4" />
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>

                {/* 2c. Optional Books, Online Resources, Practicals */}
                <div className="rounded-2xl border p-5 space-y-4" style={{ ...T.cardStyle }}>
                  <h2 className="text-sm font-bold uppercase tracking-wider" style={{ color: T.textAccent }}>
                    Step 3 — Optional Books, Online Resources &amp; Practicals
                  </h2>
                  <p className="text-xs" style={{ color: T.textSecondary }}>
                    Books are verified against Open Library / Crossref and online links against HTTP 200. Unverifiable entries are dropped so you can review or add them manually.
                  </p>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <Label className="mb-1 block" style={LABEL_STYLE}>Textbooks (one per line)</Label>
                      <textarea
                        rows={3}
                        placeholder="Author, Title, Edition, Publisher"
                        value={textbooksText}
                        onChange={(e) => setTextbooksText(e.target.value)}
                        className="w-full rounded-lg border p-2.5 text-xs outline-none"
                        style={INPUT_STYLE}
                      />
                    </div>
                    <div>
                      <Label className="mb-1 block" style={LABEL_STYLE}>Reference Books (one per line)</Label>
                      <textarea
                        rows={3}
                        placeholder="Author, Title, Edition, Publisher"
                        value={refBooksText}
                        onChange={(e) => setRefBooksText(e.target.value)}
                        className="w-full rounded-lg border p-2.5 text-xs outline-none"
                        style={INPUT_STYLE}
                      />
                    </div>
                  </div>

                  {/* Online Links */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <Label style={LABEL_STYLE}>Online Reference Material</Label>
                      <button
                        type="button"
                        onClick={() => setOnlineRefs((prev) => [...prev, { title: "", url: "" }])}
                        className="text-xs font-medium inline-flex items-center gap-1"
                        style={{ color: T.textAccent, background: "transparent" }}
                      >
                        <Plus className="w-3.5 h-3.5" /> Add Link
                      </button>
                    </div>
                    {onlineRefs.map((r, i) => (
                      <div key={i} className="grid grid-cols-12 gap-2">
                        <Input
                          className="col-span-5"
                          placeholder="Resource Title"
                          value={r.title}
                          onChange={(e) =>
                            setOnlineRefs((prev) => prev.map((it, idx) => (idx === i ? { ...it, title: e.target.value } : it)))
                          }
                          style={INPUT_STYLE}
                        />
                        <Input
                          className="col-span-6"
                          placeholder="https://..."
                          value={r.url}
                          onChange={(e) =>
                            setOnlineRefs((prev) => prev.map((it, idx) => (idx === i ? { ...it, url: e.target.value } : it)))
                          }
                          style={INPUT_STYLE}
                        />
                        <button
                          type="button"
                          onClick={() => setOnlineRefs((prev) => prev.filter((_, idx) => idx !== i))}
                          className="col-span-1 flex items-center justify-center"
                          style={{ color: T.textMuted, background: "transparent" }}
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    ))}
                  </div>

                  {/* Suggested Practicals (when paired lab exists or manually added) */}
                  {(confirmedFacts?.paired_lab_course || practicals.length > 0) && (
                    <div className="space-y-2 pt-2 border-t" style={{ borderColor: T.divider }}>
                      <div className="flex items-center justify-between">
                        <Label style={LABEL_STYLE}>
                          Suggested List of Practicals
                          {confirmedFacts?.paired_lab_course
                            ? ` (${confirmedFacts.paired_lab_course.code})`
                            : ""}
                        </Label>
                        <button
                          type="button"
                          onClick={() =>
                            setPracticals((prev) => [...prev, { sr_no: prev.length + 1, title: "" }])
                          }
                          className="text-xs font-medium inline-flex items-center gap-1"
                          style={{ color: T.textAccent, background: "transparent" }}
                        >
                          <Plus className="w-3.5 h-3.5" /> Add Practical
                        </button>
                      </div>
                      {practicals.map((p, i) => (
                        <div key={i} className="flex items-center gap-2">
                          <span className="text-xs font-mono w-6" style={{ color: T.textMuted }}>
                            {i + 1}.
                          </span>
                          <Input
                            placeholder="Experiment / Practical title"
                            value={p.title}
                            onChange={(e) =>
                              setPracticals((prev) =>
                                prev.map((it, idx) => (idx === i ? { ...it, title: e.target.value } : it))
                              )
                            }
                            style={INPUT_STYLE}
                          />
                          <button
                            type="button"
                            onClick={() => setPracticals((prev) => prev.filter((_, idx) => idx !== i))}
                            style={{ color: T.textMuted, background: "transparent" }}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="w-64">
                    <Label className="mb-1 block" style={LABEL_STYLE}>K-S-A Mapping</Label>
                    <Input value={ksaMapping} onChange={(e) => setKsaMapping(e.target.value)} style={INPUT_STYLE} />
                  </div>
                </div>

                {/* Async Job Progress Bar + Live Streamed Section Status + Cancel */}
                {activeJob && (activeJob.status === "queued" || activeJob.status === "generating") && (
                  <div
                    className="rounded-2xl border p-5 space-y-3"
                    style={{ background: T.status.info.bg, borderColor: T.accentBorder }}
                  >
                    <div className="flex items-center justify-between gap-3 text-xs font-semibold" style={{ color: T.textPrimary }}>
                      <span className="flex items-center gap-2">
                        <Loader2 className="w-4 h-4 animate-spin" style={{ color: T.accent }} />
                        {activeJob.current_message}
                      </span>
                      <div className="flex items-center gap-2.5">
                        <span>{activeJob.progress}%</span>
                        <button
                          type="button"
                          onClick={() => void handleCancelGenerationJob()}
                          className="px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer"
                          style={{ background: T.surface, color: T.textSecondary, borderColor: T.border }}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                    <div className="w-full h-2 rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                      <div
                        className="h-full transition-all duration-300"
                        style={{ width: `${activeJob.progress}%`, background: T.accent }}
                      />
                    </div>
                    {activeJob.sections_ready && activeJob.sections_ready.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        <span className="text-[11px]" style={{ color: T.textSecondary }}>Ready:</span>
                        {activeJob.sections_ready.map((sec) => (
                          <span
                            key={sec}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border"
                            style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}
                          >
                            <CheckCircle2 className="w-3 h-3" /> {sec.replace(/_/g, " ")}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Generate CTA */}
                <div className="flex flex-col items-center gap-2 pb-6">
                  <Button
                    type="button"
                    disabled={!canStartGeneration || startingJob || activeJob?.status === "generating"}
                    onClick={() => void handleStartGeneration()}
                    className="px-10 py-2.5 rounded-xl font-semibold"
                    style={{
                      background: canStartGeneration ? T.accent : T.surfaceSunken,
                      color: canStartGeneration ? T.textOnAccent : T.textMuted,
                      border: `1px solid ${canStartGeneration ? T.accentBorder : T.border}`,
                    }}
                  >
                    {startingJob ? (
                      <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    ) : (
                      <Sparkles className="w-4 h-4 mr-2" />
                    )}
                    Generate Detailed Syllabus
                  </Button>
                  {!canStartGeneration && (
                    <p className="text-xs" style={{ color: T.textSecondary }}>
                      {!confirmedFacts?.confirmed
                        ? "Confirm the Extracted Facts card in Step 1 to unlock generation."
                        : modules.length === 0
                        ? "Parse or add syllabus modules in Step 2."
                        : `Confirm module hours totaling ${targetHours} hrs (${theoryHoursPerWeek} × 15) in Step 2.`}
                    </p>
                  )}
                </div>
              </>
            )}

            {/* ==================== IMPORT EXISTING DOCX ==================== */}
            {activeTab === "import" && (
              <div className="rounded-2xl border p-8 text-center space-y-4" style={{ ...T.cardStyle }}>
                <FileUp className="w-10 h-10 mx-auto" style={{ color: T.accent }} />
                <div className="space-y-1">
                  <h2 className="text-lg font-semibold" style={{ color: T.textPrimary }}>
                    Upload an Existing Detailed Syllabus (.docx)
                  </h2>
                  <p className="text-xs max-w-xl mx-auto" style={{ color: T.textSecondary }}>
                    Parses header fields, COs, modules &amp; hours, CO→LO→PI rows, textbooks/references/links, and annexure into Studio JSON.
                    Automatically recomputes CO-PO &amp; CO-PSO matrices from the LO-PI tags and warns whenever they differ from the tables inside the document.
                  </p>
                </div>
                <div>
                  <input
                    ref={importInputRef}
                    type="file"
                    accept=".docx"
                    className="hidden"
                    onChange={handleImportExistingDocx}
                  />
                  <Button
                    type="button"
                    disabled={importingDocx}
                    onClick={() => importInputRef.current?.click()}
                    style={{ background: T.accent, color: T.textOnAccent }}
                  >
                    {importingDocx ? (
                      <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    ) : (
                      <Upload className="w-4 h-4 mr-2" />
                    )}
                    {importingDocx ? "Parsing & Auditing Matrices..." : "Choose Detailed Syllabus (.docx)"}
                  </Button>
                </div>
              </div>
            )}

            {/* ==================== SAVED VERSIONS LIBRARY ==================== */}
            {activeTab === "library" && (
              <div className="rounded-2xl border p-5 space-y-4" style={{ ...T.cardStyle }}>
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-bold uppercase tracking-wider" style={{ color: T.textAccent }}>
                    Versioned Detailed Syllabi
                  </h2>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void loadLibrary(selectedCourseId || undefined)}
                    style={{ borderColor: T.border, color: T.textSecondary }}
                  >
                    <RefreshCw className="w-3.5 h-3.5 mr-1" /> Refresh
                  </Button>
                </div>

                {loadingLibrary ? (
                  <div className="py-10 flex justify-center">
                    <Loader2 className="w-5 h-5 animate-spin" style={{ color: T.accent }} />
                  </div>
                ) : library.length === 0 ? (
                  <p className="text-xs py-8 text-center" style={{ color: T.textMuted }}>
                    No Detailed Syllabi saved yet. Create one or import an existing .docx.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {library.map((item) => (
                      <div
                        key={item.id}
                        className="rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-3"
                        style={{ background: T.subCardBg, borderColor: T.divider }}
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                              {item.title}
                            </span>
                            <span
                              className="text-[11px] font-mono px-2 py-0.5 rounded-md border"
                              style={{ background: T.inputBg, borderColor: T.border, color: T.textAccent }}
                            >
                              v{item.version}
                            </span>
                            <span
                              className="text-[11px] font-semibold px-2 py-0.5 rounded-full border"
                              style={{
                                background: item.status === "Approved" ? T.status.success.bg : T.status.warning.bg,
                                color: item.status === "Approved" ? T.status.success.text : T.status.warning.text,
                                borderColor: item.status === "Approved" ? T.status.success.border : T.status.warning.border,
                              }}
                            >
                              {item.status === "Approved" ? "Approved (Frozen)" : item.status}
                            </span>
                            <span className="text-[11px]" style={{ color: T.textMuted }}>
                              {item.source_type}
                            </span>
                          </div>
                          <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                            {item.module_count} modules · {item.lo_count} LOs
                          </p>
                        </div>

                        <div className="flex items-center gap-2">
                          <Button
                            type="button"
                            size="sm"
                            onClick={() => void openRecordInWorkspace(item.id)}
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            Open Studio
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              void detailedSyllabusApi.downloadDocx(
                                item.id,
                                `${item.course_code || "Course"}_v${item.version}_Detailed_Syllabus.docx`
                              )
                            }
                            style={{ borderColor: T.border, color: T.textSecondary }}
                          >
                            <Download className="w-3.5 h-3.5" />
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* ==================== STUDIO REVIEW & EDIT WORKSPACE ==================== */}
            {activeTab === "workspace" && activeRecord && (
              <div className="space-y-4">
                {/* Workspace Top Header + Version Switcher + Freeze/Download */}
                <div
                  className="rounded-2xl border p-4 flex flex-wrap items-center justify-between gap-3"
                  style={{ ...T.cardStyle }}
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold" style={{ color: T.textPrimary }}>
                        {activeRecord.title}
                      </h2>
                      <span
                        className="text-xs font-mono px-2 py-0.5 rounded-md border"
                        style={{ background: T.inputBg, borderColor: T.border, color: T.textAccent }}
                      >
                        v{activeRecord.version}
                      </span>
                      {activeRecord.status === "Approved" ? (
                        <span
                          className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-0.5 rounded-full border"
                          style={{
                            background: T.status.success.bg,
                            color: T.status.success.text,
                            borderColor: T.status.success.border,
                          }}
                        >
                          <Lock className="w-3 h-3" /> Approved &amp; Frozen
                        </span>
                      ) : (
                        <span
                          className="text-xs font-semibold px-2.5 py-0.5 rounded-full border"
                          style={{
                            background: T.status.warning.bg,
                            color: T.status.warning.text,
                            borderColor: T.status.warning.border,
                          }}
                        >
                          Draft
                        </span>
                      )}
                    </div>
                    {activeRecord.versions && activeRecord.versions.length > 1 && (
                      <div className="flex items-center gap-1.5 text-xs" style={{ color: T.textSecondary }}>
                        <span>Versions:</span>
                        {activeRecord.versions.map((v) => (
                          <button
                            key={v.id}
                            type="button"
                            onClick={() => void openRecordInWorkspace(v.id)}
                            className="px-2 py-0.5 rounded border text-[11px] font-mono"
                            style={{
                              background: v.id === activeRecord.id ? T.accent : T.surfaceSunken,
                              color: v.id === activeRecord.id ? T.textOnAccent : T.textSecondary,
                              borderColor: v.id === activeRecord.id ? T.accentBorder : T.border,
                            }}
                          >
                            v{v.version} ({v.status})
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      disabled={approvingVersion || activeRecord.status === "Approved"}
                      onClick={() => void handleApproveAndFreeze()}
                      style={{
                        background: activeRecord.status === "Approved" ? T.surfaceSunken : T.status.success.bg,
                        color: activeRecord.status === "Approved" ? T.textMuted : T.status.success.text,
                        border: `1px solid ${activeRecord.status === "Approved" ? T.border : T.status.success.border}`,
                      }}
                    >
                      {approvingVersion ? (
                        <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                      ) : (
                        <ShieldCheck className="w-3.5 h-3.5 mr-1.5" />
                      )}
                      {activeRecord.status === "Approved" ? "Version Frozen" : "Approve & Freeze"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={downloadingDocx}
                      onClick={() => void handleDownloadDocx()}
                      style={{ background: T.accent, color: T.textOnAccent }}
                    >
                      {downloadingDocx ? (
                        <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                      ) : (
                        <Download className="w-3.5 h-3.5 mr-1.5" />
                      )}
                      Download DOCX
                    </Button>
                  </div>
                </div>

                {/* Import Audit Warnings Banner (for imported .docx files) */}
                {activeRecord.content?.import_audit?.warnings?.length > 0 && (
                  <div
                    className="rounded-xl border p-4 space-y-1.5"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <div className="flex items-center gap-2 text-xs font-semibold">
                      <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                      Import Audit ({activeRecord.content.import_audit.lo_count} LOs parsed ·{" "}
                      {activeRecord.content.import_audit.matrix_diffs?.length ?? 0} matrix discrepancy warning(s))
                    </div>
                    <ul className="list-disc pl-5 text-xs space-y-0.5 max-h-36 overflow-y-auto">
                      {activeRecord.content.import_audit.warnings.map((w: string, i: number) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Section Tabs */}
                <div className="flex flex-wrap gap-1.5">
                  {WORKSPACE_SECTIONS.map((sec) => {
                    const active = activeSection === sec.key;
                    const appr = isSectionApproved(sec.key);
                    return (
                      <button
                        key={sec.key}
                        type="button"
                        onClick={() => setActiveSection(sec.key)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-all"
                        style={{
                          background: active ? T.accent : T.inputBg,
                          color: active ? T.textOnAccent : T.textSecondary,
                          borderColor: active ? T.accentBorder : T.border,
                        }}
                      >
                        {sec.label}
                        {appr && <CheckCircle2 className="w-3 h-3" />}
                      </button>
                    );
                  })}
                </div>

                {/* Active Section Editor Card */}
                <div className="rounded-2xl border p-5 space-y-4" style={{ ...T.cardStyle }}>
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b" style={{ borderColor: T.divider }}>
                    <h3 className="text-sm font-bold" style={{ color: T.textPrimary }}>
                      {WORKSPACE_SECTIONS.find((s) => s.key === activeSection)?.label}
                    </h3>
                    <div className="flex flex-wrap items-center gap-2">
                      {WORKSPACE_SECTIONS.find((s) => s.key === activeSection)?.regenerable && (
                        <>
                          <Input
                            placeholder="Optional regeneration instruction..."
                            value={regenInstruction}
                            onChange={(e) => setRegenInstruction(e.target.value)}
                            className="w-56 h-8 text-xs"
                            style={INPUT_STYLE}
                          />
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={sectionRegening}
                            onClick={() => void handleRegenerateSection(activeSection)}
                            style={{ borderColor: T.border, color: T.textAccent }}
                          >
                            {sectionRegening ? (
                              <Loader2 className="w-3.5 h-3.5 mr-1 animate-spin" />
                            ) : (
                              <RefreshCw className="w-3.5 h-3.5 mr-1" />
                            )}
                            Regenerate
                          </Button>
                        </>
                      )}
                      {activeRecord.status !== "Approved" && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => void handleApproveSection(activeSection)}
                          style={{
                            borderColor: T.status.success.border,
                            color: T.status.success.text,
                            background: T.status.success.bg,
                          }}
                        >
                          <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                          {isSectionApproved(activeSection) ? "Approved" : "Approve Section"}
                        </Button>
                      )}
                    </div>
                  </div>

                  {/* HEADER & CONFIRMED SCHEME */}
                  {activeSection === "header" && (
                    <div className="space-y-4 text-xs">
                      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                        {[
                          ["Course Name", activeRecord.content?.header?.course_name],
                          ["Course Code", activeRecord.content?.header?.course_code],
                          ["Vertical / Sub-Vertical", activeRecord.content?.header?.vertical],
                          ["Recommended Semester", activeRecord.content?.header?.recommended_semester],
                          ["K-S-A Mapping", activeRecord.content?.header?.ksa_mapping],
                          ["Pre-requisite Required", activeRecord.content?.header?.prerequisites],
                          ["Pre-requisite For", activeRecord.content?.header?.prerequisite_for],
                        ].map(([k, v]) => (
                          <div key={String(k)} className="rounded-lg border p-2.5" style={{ background: T.subCardBg, borderColor: T.divider }}>
                            <p className="text-[10px] uppercase font-semibold" style={{ color: T.textMuted }}>{k}</p>
                            <p className="font-medium mt-0.5" style={{ color: T.textPrimary }}>
                              {String(v || (String(k).toLowerCase().includes("requisite") ? "None" : "--"))}
                            </p>
                          </div>
                        ))}
                      </div>
                      <div className="rounded-lg border p-3" style={{ background: T.subCardBg, borderColor: T.divider }}>
                        <p className="font-semibold mb-1.5" style={{ color: T.textPrimary }}>
                          Locked Course Scheme &amp; Assessment (from Confirmed Programme Structure Facts)
                        </p>
                        <pre className="text-[11px] overflow-x-auto" style={{ color: T.textSecondary }}>
                          {JSON.stringify(
                            {
                              course: activeRecord.content?.confirmed_structure_facts?.course,
                              paired_lab_course: activeRecord.content?.confirmed_structure_facts?.paired_lab_course,
                              assessment: activeRecord.content?.confirmed_structure_facts?.assessment,
                            },
                            null,
                            2
                          )}
                        </pre>
                      </div>
                    </div>
                  )}

                  {/* PREAMBLE */}
                  {activeSection === "preamble" && (
                    <div className="space-y-3">
                      <textarea
                        rows={5}
                        value={draftPreamble}
                        onChange={(e) => setDraftPreamble(e.target.value)}
                        className="w-full rounded-lg border p-3 text-sm outline-none"
                        style={INPUT_STYLE}
                      />
                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() => void handleSaveWorkspaceSection("preamble", draftPreamble)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save Preamble
                      </Button>
                    </div>
                  )}

                  {/* OBJECTIVES */}
                  {activeSection === "objectives" && (
                    <div className="space-y-3">
                      {draftObjectives.map((obj, i) => (
                        <div key={i} className="flex items-center gap-2">
                          <span className="text-xs font-mono w-6" style={{ color: T.textMuted }}>{i + 1}.</span>
                          <Input
                            value={obj}
                            onChange={(e) =>
                              setDraftObjectives((prev) => prev.map((x, idx) => (idx === i ? e.target.value : x)))
                            }
                            style={INPUT_STYLE}
                          />
                        </div>
                      ))}
                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() => void handleSaveWorkspaceSection("objectives", draftObjectives)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save Objectives
                      </Button>
                    </div>
                  )}

                  {/* COURSE OUTCOMES */}
                  {activeSection === "course_outcomes" && (
                    <div className="space-y-3">
                      {draftCOs.map((co, i) => (
                        <div key={i} className="grid grid-cols-12 gap-2 items-center">
                          <Input className="col-span-2" value={co.co_id} readOnly style={INPUT_STYLE} />
                          <Input
                            className="col-span-7"
                            value={co.statement}
                            onChange={(e) =>
                              setDraftCOs((prev) => prev.map((x, idx) => (idx === i ? { ...x, statement: e.target.value } : x)))
                            }
                            style={INPUT_STYLE}
                          />
                          <Input
                            className="col-span-3"
                            value={co.blooms_level}
                            onChange={(e) =>
                              setDraftCOs((prev) => prev.map((x, idx) => (idx === i ? { ...x, blooms_level: e.target.value } : x)))
                            }
                            style={INPUT_STYLE}
                          />
                        </div>
                      ))}
                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() => void handleSaveWorkspaceSection("course_outcomes", draftCOs)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save Course Outcomes &amp; Recompute Matrices
                      </Button>
                    </div>
                  )}

                  {/* MODULES */}
                  {activeSection === "modules" && (
                    <div className="space-y-3">
                      {draftModules.map((m, i) => (
                        <div key={i} className="rounded-xl border p-3 space-y-2" style={{ background: T.subCardBg, borderColor: T.divider }}>
                          <div className="grid grid-cols-12 gap-2">
                            <Input className="col-span-1" value={m.module_no} readOnly style={INPUT_STYLE} />
                            <Input
                              className="col-span-7"
                              value={m.title}
                              onChange={(e) =>
                                setDraftModules((prev) => prev.map((x, idx) => (idx === i ? { ...x, title: e.target.value } : x)))
                              }
                              style={INPUT_STYLE}
                            />
                            <Input
                              className="col-span-2"
                              type="number"
                              value={m.hours ?? 0}
                              onChange={(e) =>
                                setDraftModules((prev) => prev.map((x, idx) => (idx === i ? { ...x, hours: Number(e.target.value) } : x)))
                              }
                              style={INPUT_STYLE}
                            />
                            <Input
                              className="col-span-2"
                              placeholder="CO1"
                              value={(m.mapped_cos || []).join(", ")}
                              onChange={(e) =>
                                setDraftModules((prev) =>
                                  prev.map((x, idx) =>
                                    idx === i
                                      ? { ...x, mapped_cos: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) }
                                      : x
                                  )
                                )
                              }
                              style={INPUT_STYLE}
                            />
                          </div>
                          <textarea
                            rows={2}
                            value={m.content}
                            onChange={(e) =>
                              setDraftModules((prev) => prev.map((x, idx) => (idx === i ? { ...x, content: e.target.value } : x)))
                            }
                            className="w-full rounded-lg border p-2 text-xs outline-none"
                            style={INPUT_STYLE}
                          />
                          <Input
                            placeholder="Self-Learning Topics"
                            value={m.self_learning_topics || ""}
                            onChange={(e) =>
                              setDraftModules((prev) =>
                                prev.map((x, idx) => (idx === i ? { ...x, self_learning_topics: e.target.value } : x))
                              )
                            }
                            style={INPUT_STYLE}
                          />
                        </div>
                      ))}
                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() => void handleSaveWorkspaceSection("modules", draftModules)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save Modules
                      </Button>
                    </div>
                  )}

                  {/* LEARNING OUTCOMES & PIs */}
                  {activeSection === "learning_outcomes" && (
                    <div className="space-y-3">
                      <p className="text-xs" style={{ color: T.textSecondary }}>
                        {draftLOs.length} Learning Outcomes — edit statement, official PI codes (comma-separated), or PSO tags; saving recomputes all matrices deterministically.
                      </p>
                      <div className="max-h-96 overflow-y-auto space-y-2 pr-1">
                        {draftLOs.map((lo, i) => (
                          <div key={lo.id || i} className="grid grid-cols-12 gap-2 items-center">
                            <span className="col-span-1 text-xs font-mono font-semibold" style={{ color: T.textAccent }}>
                              {lo.id}
                            </span>
                            <Input
                              className="col-span-7"
                              value={lo.text || ""}
                              onChange={(e) =>
                                setDraftLOs((prev) => prev.map((x, idx) => (idx === i ? { ...x, text: e.target.value } : x)))
                              }
                              style={INPUT_STYLE}
                            />
                            <Input
                              className="col-span-2"
                              placeholder="PI e.g. 1.4.2"
                              value={(lo.pi_ids || lo.pi_tags || []).join(", ")}
                              onChange={(e) => {
                                const pis = e.target.value.split(",").map((s) => s.trim()).filter(Boolean);
                                setDraftLOs((prev) =>
                                  prev.map((x, idx) => (idx === i ? { ...x, pi_ids: pis, pi_tags: pis } : x))
                                );
                              }}
                              style={INPUT_STYLE}
                            />
                            <Input
                              className="col-span-2"
                              placeholder="PSO1"
                              value={(lo.pso_ids || lo.pso_tags || []).join(", ")}
                              onChange={(e) => {
                                const psos = e.target.value.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean);
                                setDraftLOs((prev) =>
                                  prev.map((x, idx) => (idx === i ? { ...x, pso_ids: psos, pso_tags: psos } : x))
                                );
                              }}
                              style={INPUT_STYLE}
                            />
                          </div>
                        ))}
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() => void handleSaveWorkspaceSection("learning_outcomes", draftLOs)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save LOs &amp; Recompute Matrices
                      </Button>
                    </div>
                  )}

                  {/* MATRICES (CO-PO 12 cols + CO-PSO 3 cols, derived by compute_mappings) */}
                  {activeSection === "matrices" && (
                    <div className="space-y-5 text-xs">
                      <p style={{ color: T.textSecondary }}>
                        Computed deterministically by <code>compute_mappings</code> (denominator N ={" "}
                        <strong>{activeRecord.content?.matrices?.denominator ?? 0}</strong> LOs, zero LLM math).
                      </p>
                      <div className="overflow-x-auto">
                        <h4 className="font-semibold mb-2" style={{ color: T.textPrimary }}>CO to PO Mapping</h4>
                        <table className="w-full border-collapse text-center">
                          <thead>
                            <tr style={{ background: T.subCardBg }}>
                              <th className="border p-1.5" style={{ borderColor: T.divider }}>CO</th>
                              {Array.from({ length: 12 }, (_, idx) => (
                                <th key={idx} className="border p-1.5" style={{ borderColor: T.divider }}>
                                  PO{idx + 1}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {(activeRecord.content?.matrices?.co_keys || []).map((co: string) => (
                              <tr key={co}>
                                <td className="border p-1.5 font-semibold" style={{ borderColor: T.divider }}>{co}</td>
                                {Array.from({ length: 12 }, (_, idx) => {
                                  const val = activeRecord.content?.matrices?.co_po?.[co]?.[`PO${idx + 1}`] || "";
                                  return (
                                    <td key={idx} className="border p-1.5 font-mono" style={{ borderColor: T.divider }}>
                                      {val || "—"}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>

                      <div className="overflow-x-auto max-w-md">
                        <h4 className="font-semibold mb-2" style={{ color: T.textPrimary }}>CO to PSO Mapping (3 PSOs)</h4>
                        <table className="w-full border-collapse text-center">
                          <thead>
                            <tr style={{ background: T.subCardBg }}>
                              <th className="border p-1.5" style={{ borderColor: T.divider }}>CO</th>
                              <th className="border p-1.5" style={{ borderColor: T.divider }}>PSO 1</th>
                              <th className="border p-1.5" style={{ borderColor: T.divider }}>PSO 2</th>
                              <th className="border p-1.5" style={{ borderColor: T.divider }}>PSO 3</th>
                            </tr>
                          </thead>
                          <tbody>
                            {(activeRecord.content?.matrices?.co_keys || []).map((co: string) => (
                              <tr key={co}>
                                <td className="border p-1.5 font-semibold" style={{ borderColor: T.divider }}>{co}</td>
                                {[1, 2, 3].map((n) => {
                                  const val = activeRecord.content?.matrices?.co_pso?.[co]?.[`PSO${n}`] || "";
                                  return (
                                    <td key={n} className="border p-1.5 font-mono" style={{ borderColor: T.divider }}>
                                      {val || "—"}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {/* ANNEXURE ASSESSMENT CRITERIA */}
                  {activeSection === "assessment_criteria" && (
                    <div className="space-y-3">
                      {draftAnnexure.map((row, i) => (
                        <div key={i} className="rounded-xl border p-3 space-y-2" style={{ background: T.subCardBg, borderColor: T.divider }}>
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold" style={{ color: T.textAccent }}>
                              Module {row.module_no || i + 1}
                            </span>
                            <Input
                              className="w-48 h-7 text-xs"
                              value={row.evaluated_in || "ISA/MSE/ESE"}
                              onChange={(e) =>
                                setDraftAnnexure((prev) =>
                                  prev.map((x, idx) => (idx === i ? { ...x, evaluated_in: e.target.value } : x))
                                )
                              }
                              style={INPUT_STYLE}
                            />
                          </div>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            <textarea
                              rows={4}
                              value={row.lo || ""}
                              onChange={(e) =>
                                setDraftAnnexure((prev) => prev.map((x, idx) => (idx === i ? { ...x, lo: e.target.value } : x)))
                              }
                              className="w-full rounded-lg border p-2 text-xs outline-none"
                              style={INPUT_STYLE}
                            />
                            <textarea
                              rows={4}
                              value={row.criteria || ""}
                              onChange={(e) =>
                                setDraftAnnexure((prev) =>
                                  prev.map((x, idx) => (idx === i ? { ...x, criteria: e.target.value } : x))
                                )
                              }
                              className="w-full rounded-lg border p-2 text-xs outline-none"
                              style={INPUT_STYLE}
                            />
                          </div>
                        </div>
                      ))}
                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() => void handleSaveWorkspaceSection("assessment_criteria", draftAnnexure)}
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save Annexure
                      </Button>
                    </div>
                  )}

                  {/* RESOURCES (BOOKS & ONLINE LINKS) */}
                  {activeSection === "resources" && (
                    <div className="space-y-4">
                      {activeRecord.content?.verification_pending && (
                        <div
                          className="rounded-xl border p-3 text-xs"
                          style={{
                            background: T.status.info.bg,
                            borderColor: T.accentBorder,
                            color: T.textPrimary,
                          }}
                        >
                          Resource verification hit the 25s limit; showing verified subset while remaining candidates finish checking in the background.
                        </div>
                      )}
                      {activeRecord.content?.dropped_resources?.length > 0 && (
                        <div
                          className="rounded-xl border p-3 text-xs space-y-1"
                          style={{
                            background: T.status.warning.bg,
                            borderColor: T.status.warning.border,
                            color: T.status.warning.text,
                          }}
                        >
                          <p className="font-semibold">
                            Dropped unverifiable resources (optional manual review):
                          </p>
                          <ul className="list-disc pl-5">
                            {activeRecord.content.dropped_resources.map((d: any, i: number) => (
                              <li key={i}>
                                <strong>{d.entry}</strong> — {d.reason}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div>
                          <Label className="mb-1 block" style={LABEL_STYLE}>
                            Textbooks
                          </Label>
                          <textarea
                            rows={4}
                            value={draftTextbooks}
                            onChange={(e) => setDraftTextbooks(e.target.value)}
                            placeholder="Optional: Textbooks (one per line)"
                            className="w-full rounded-lg border p-2.5 text-xs outline-none"
                            style={INPUT_STYLE}
                          />
                        </div>
                        <div>
                          <Label className="mb-1 block" style={LABEL_STYLE}>
                            Reference Books
                          </Label>
                          <textarea
                            rows={4}
                            value={draftRefBooks}
                            onChange={(e) => setDraftRefBooks(e.target.value)}
                            placeholder="Optional: Reference Books (one per line)"
                            className="w-full rounded-lg border p-2.5 text-xs outline-none"
                            style={INPUT_STYLE}
                          />
                        </div>
                      </div>

                      <div className="space-y-2">
                        <div className="flex items-center justify-between">
                          <Label style={LABEL_STYLE}>
                            Online Reference Material
                          </Label>
                          <button
                            type="button"
                            onClick={() => setDraftOnlineRefs((prev) => [...prev, { title: "", url: "" }])}
                            className="text-xs font-medium inline-flex items-center gap-1"
                            style={{ color: T.textAccent, background: "transparent" }}
                          >
                            <Plus className="w-3.5 h-3.5" /> Add Link
                          </button>
                        </div>
                        {draftOnlineRefs.map((r, i) => (
                          <div key={i} className="grid grid-cols-12 gap-2 items-center">
                            <Input
                              className="col-span-5"
                              value={r.title}
                              onChange={(e) =>
                                setDraftOnlineRefs((prev) =>
                                  prev.map((x, idx) => (idx === i ? { ...x, title: e.target.value } : x))
                                )
                              }
                              style={INPUT_STYLE}
                            />
                            <Input
                              className="col-span-5"
                              value={r.url}
                              onChange={(e) =>
                                setDraftOnlineRefs((prev) =>
                                  prev.map((x, idx) => (idx === i ? { ...x, url: e.target.value } : x))
                                )
                              }
                              style={INPUT_STYLE}
                            />
                            <a
                              href={r.url}
                              target="_blank"
                              rel="noreferrer"
                              className="col-span-1 flex justify-center"
                              style={{ color: T.accent }}
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                            </a>
                            <button
                              type="button"
                              onClick={() => setDraftOnlineRefs((prev) => prev.filter((_, idx) => idx !== i))}
                              className="col-span-1 flex justify-center"
                              style={{ color: T.textMuted, background: "transparent" }}
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>

                      <Button
                        type="button"
                        size="sm"
                        disabled={sectionSaving}
                        onClick={() =>
                          void handleSaveWorkspaceSection("resources", {
                            textbooks: draftTextbooks.split("\n").map((s) => s.trim()).filter(Boolean),
                            reference_books: draftRefBooks.split("\n").map((s) => s.trim()).filter(Boolean),
                            online_references: draftOnlineRefs.filter((r) => r.url.trim()),
                          })
                        }
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        <Save className="w-3.5 h-3.5 mr-1.5" /> Save Resources
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
