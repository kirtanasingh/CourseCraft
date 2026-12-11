import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  BookOpen,
  Briefcase,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Clock,
  Code2,
  Download,
  Edit3,
  ExternalLink,
  Eye,
  FileArchive,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  GitBranch,
  Info,
  Layers,
  Loader2,
  Minus,
  Pencil,
  Plus,
  Presentation,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { useTheme } from "../context/ThemeContext";
import {
  assignmentsApi,
  courseApi,
  type AssignmentBatchDetail,
  type AssignmentBatchListItem,
  type AssignmentItemPreview,
  type AssignmentJobStatus,
  type CourseAssignmentSummary,
  type CourseListItem,
  type PersonalisationBankResponse,
} from "../lib/api";

const MAX_BATCH_STUDENTS = 1000;
const AUTO_MODULE_VALUE = "Let CourseCraft choose";

const DEFAULT_ASSIGNMENT_TYPES = [
  { id: "written", label: "Written assignment", short_description: "Graded questions across conceptual, numerical, or applied prompts.", unit_name: "question", unit_plural: "questions", question_based: true, allowed_styles: ["theory", "numerical", "derivation", "real_world", "application", "thought_provoking"], count_range: [1, 15] as [number, number], default_count: 5, supports_group_mode: false, default_duration: "1 week from date of issue" },
  { id: "mini_project", label: "Mini project / coding task", short_description: "Hands-on software build, reproducible experiment, and concise write-up.", unit_name: "part", unit_plural: "parts", question_based: true, allowed_styles: ["theory", "numerical", "derivation", "real_world", "application", "thought_provoking"], count_range: [1, 15] as [number, number], default_count: 5, supports_group_mode: true, default_duration: "2 weeks from date of issue" },
  { id: "case_study", label: "Case study", short_description: "Deep analysis of a realistic technical scenario with decision criteria.", unit_name: "part", unit_plural: "parts", question_based: true, allowed_styles: ["theory", "numerical", "real_world", "application", "thought_provoking"], count_range: [1, 15] as [number, number], default_count: 5, supports_group_mode: true, default_duration: "2 weeks from date of issue" },
  { id: "research_paper", label: "Research paper / literature review", short_description: "Structured comparative survey and critical synthesis across citations.", unit_name: "section", unit_plural: "sections", question_based: false, allowed_styles: [] as string[], count_range: [4, 8] as [number, number], default_count: 5, supports_group_mode: true, default_duration: "2 weeks from date of issue" },
  { id: "presentation", label: "Presentation", short_description: "Timed slide deck and oral walkthrough with structured talking points.", unit_name: "section", unit_plural: "sections", question_based: false, allowed_styles: [] as string[], count_range: [4, 7] as [number, number], default_count: 5, supports_group_mode: true, default_duration: "1 week from date of issue" },
  { id: "poster", label: "Poster", short_description: "Single-page visual poster on A3 or A2 canvas organised into zones.", unit_name: "zone", unit_plural: "zones", question_based: false, allowed_styles: [] as string[], count_range: [4, 6] as [number, number], default_count: 5, supports_group_mode: true, default_duration: "1 week from date of issue" },
  { id: "concept_map", label: "Concept / mind map", short_description: "Color-coded visual map connecting topics, sub-nodes, and cross-links.", unit_name: "branch", unit_plural: "branches", question_based: false, allowed_styles: [] as string[], count_range: [4, 7] as [number, number], default_count: 6, supports_group_mode: false, default_duration: "1 week from date of issue" },
  { id: "other", label: "Other", short_description: "Custom format described in your own one-line note.", unit_name: "part", unit_plural: "parts", question_based: false, allowed_styles: [] as string[], count_range: [2, 10] as [number, number], default_count: 5, supports_group_mode: true, default_duration: "1 week from date of issue" },
  { id: "auto", label: "Let CourseCraft choose", short_description: "Picks the format that best fits your syllabus outcomes.", unit_name: "part", unit_plural: "parts", question_based: false, allowed_styles: [] as string[], count_range: [4, 7] as [number, number], default_count: 5, supports_group_mode: false, default_duration: "1 week from date of issue" },
];

const DEFAULT_QUESTION_STYLES = [
  { key: "theory", label: "Theory / Conceptual", weight: 1.0 },
  { key: "numerical", label: "Numerical / Calculation", weight: 1.25 },
  { key: "derivation", label: "Derivation / Proof", weight: 1.3 },
  { key: "real_world", label: "Real-World Scenario", weight: 1.1 },
  { key: "application", label: "Application-Based", weight: 1.15 },
  { key: "thought_provoking", label: "Thought-Provoking / GATE", weight: 1.2 },
];

function autoDistributeMarks(count: number, total: number, styleSeq: string[], weightsMap: Record<string, number>): number[] {
  const n = Math.max(1, count);
  const tot = Math.max(n, Math.round(total || n));
  const weights = Array.from({ length: n }, (_, i) => weightsMap[styleSeq[i] || "theory"] ?? 1.0);
  const wSum = weights.reduce((a, b) => a + b, 0) || n;
  const alloc = weights.map((w) => Math.max(1, Math.floor(tot * (w / wSum))));
  let rem = tot - alloc.reduce((a, b) => a + b, 0);
  const order = weights.map((w, i) => ({ w, i })).sort((a, b) => b.w - a.w).map((x) => x.i);
  let idx = 0;
  while (rem > 0) {
    alloc[order[idx % n]] += 1;
    rem -= 1;
    idx += 1;
  }
  while (rem < 0) {
    let changed = false;
    for (let k = order.length - 1; k >= 0 && rem < 0; k -= 1) {
      if (alloc[order[k]] > 1) {
        alloc[order[k]] -= 1;
        rem += 1;
        changed = true;
      }
    }
    if (!changed) break;
  }
  return alloc;
}

const SIMPLE_PROGRESS_STEPS: Array<{ key: string; label: string }> = [
  { key: "designing", label: "Planning the assignment" },
  { key: "allocating", label: "Giving each student a different version" },
  { key: "writing_assignments", label: "Writing the assignments" },
  { key: "checking_quality", label: "Checking quality" },
  { key: "preparing_downloads", label: "Preparing downloads" },
];

interface DivisionDraftRow {
  key: string;
  division_name: string;
  student_count: string;
}

function formatBytesLabel(bytes?: number | null): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes) || bytes <= 0) return "Ready on demand";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatShortDate(iso?: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}

function mapJobStepToIndex(step?: string | null): number {
  switch (step) {
    case "queued":
    case "analysing_syllabus":
    case "designing":
      return 0;
    case "allocating":
    case "validating":
      return 1;
    case "writing_assignments":
      return 2;
    case "checking_quality":
      return 3;
    case "exporting":
    case "preparing_downloads":
    case "complete":
      return 4;
    default:
      return 0;
  }
}

function getFriendlyStatusLabel(
  status: string,
  contentProgress?: Record<string, unknown> | null,
  totalStudents?: number | null
): string {
  const ready = Number(contentProgress?.ready ?? 0);
  const att = Number(contentProgress?.needs_attention ?? 0);
  const failed = Number(contentProgress?.failed ?? 0);
  const total = Number(contentProgress?.total ?? totalStudents ?? 0);
  const needFix = att + failed;

  switch (status) {
    case "allocation_ready":
      return `Balanced versions ready (${totalStudents ?? 0} students)`;
    case "assignments_ready":
      return `${total || ready} assignments ready`;
    case "assignments_partial":
      return total > 0
        ? `${ready} ready, ${needFix} need${needFix === 1 ? "s" : ""} a quick fix`
        : "Some assignments need a quick fix";
    case "content_failed":
    case "allocation_failed":
    case "design_failed":
      return "Needs attention";
    case "designing":
    case "allocating":
    case "writing_assignments":
      return "In progress…";
    default:
      return "Draft saved";
  }
}

function friendlyCheckName(rawName: string): { title: string; summaryPrefix?: string } {
  switch (rawName) {
    case "completeness_and_mapping":
      return { title: "Every student covered" };
    case "uniqueness":
      return { title: "Distinct student combinations" };
    case "dimension_balance":
      return { title: "Balanced topics & choices" };
    case "tier_fairness":
      return { title: "Even difficulty across classes" };
    case "marks_and_rubric":
      return { title: "Marks & grading table" };
    case "co_and_syllabus_coverage":
      return { title: "Course outcomes & module topics" };
    case "neighbor_diversity":
      return { title: "Nearby students get different tasks" };
    case "schema_and_design_parity":
      return { title: "Complete structure & marks" };
    case "tuple_fidelity":
      return { title: "Every assigned detail included" };
    case "coherence":
      return { title: "Sensible combination pairings" };
    case "coherence_of_use":
      return { title: "Natural, consistent wording" };
    case "content_uniqueness":
      return { title: "Distinct wording across students" };
    case "workload_equivalence":
      return { title: "Even student workload" };
    case "duration_feasibility":
      return { title: "Fits deadline budget" };
    case "grounding_and_no_fabrication":
      return { title: "Grounded in course syllabus only" };
    default:
      return { title: "Quality check" };
  }
}

function sanitizeFriendlyMessage(msg: string): string {
  return String(msg || "")
    .replace(/tuple/gi, "version")
    .replace(/Jaccard/gi, "overlap")
    .replace(/allocation/gi, "distribution")
    .replace(/allocator/gi, "planner")
    .replace(/difficulty tier skew/gi, "difficulty balance")
    .replace(/\btier\b/gi, "difficulty level")
    .replace(/\btolerance\b/gi, "limit")
    .replace(/\bdeviation\b/gi, "spread")
    .replace(/\bseed\b/gi, "attempt")
    .replace(/Phase\s*\d+[a-z]?/gi, "");
}

function estimateGenerationTime(totalStudents: number): string {
  if (!Number.isFinite(totalStudents) || totalStudents <= 0) return "—";
  if (totalStudents <= 10) return "~15–30 sec";
  if (totalStudents <= 40) return "~30–60 sec";
  if (totalStudents <= 80) return "~1–2 min";
  if (totalStudents <= 160) return "~3–6 min";
  return `~${Math.max(7, Math.round((totalStudents / 160) * 5))} min`;
}

function renderTypeChipIcon(typeId: string) {
  const cls = "h-3.5 w-3.5 shrink-0";
  switch (typeId) {
    case "written":
      return <FileText className={cls} />;
    case "mini_project":
      return <Code2 className={cls} />;
    case "case_study":
      return <Briefcase className={cls} />;
    case "research_paper":
      return <BookOpen className={cls} />;
    case "presentation":
      return <Presentation className={cls} />;
    case "poster":
      return <Layers className={cls} />;
    case "concept_map":
      return <GitBranch className={cls} />;
    case "other":
      return <Pencil className={cls} />;
    default:
      return <Sparkles className={cls} />;
  }
}

export function AssignmentGeneratorScreen() {
  const T = useTheme();
  const scrollRootRef = useRef<HTMLDivElement | null>(null);
  const previousMenuRef = useRef<HTMLDivElement | null>(null);

  // Step 1-3 Form State
  const [courses, setCourses] = useState<CourseListItem[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>("");
  const [courseInfo, setCourseInfo] = useState<CourseAssignmentSummary | null>(null);
  const [loadingCourses, setLoadingCourses] = useState(true);
  const [loadingCourseInfo, setLoadingCourseInfo] = useState(false);

  // Step 2: Assignment Type (default = Written assignment)
  const [selectedTypeId, setSelectedTypeId] = useState<string>("written");
  const [otherDescription, setOtherDescription] = useState<string>("");

  // Step 3: Coverage (Auto module vs inline split module/topic panel)
  const [coverageMode, setCoverageMode] = useState<"auto" | "custom">("auto");
  const [coverageExpanded, setCoverageExpanded] = useState(false);
  const [selectedModNums, setSelectedModNums] = useState<number[]>([]);
  const [activeTopicModNum, setActiveTopicModNum] = useState<number | null>(null);
  const [selectedTopicSet, setSelectedTopicSet] = useState<Record<string, boolean>>({});

  // Step 4: Customise (optional, conditional by type)
  const [customiseOpen, setCustomiseOpen] = useState(false);
  const [questionCount, setQuestionCount] = useState<number>(5);
  const [styleMixAuto, setStyleMixAuto] = useState<boolean>(true);
  const [styleCounts, setStyleCounts] = useState<Record<string, number>>({});
  const [customQuestionMarks, setCustomQuestionMarks] = useState<number[] | null>(null);
  const [paperPages, setPaperPages] = useState<number>(4);
  const [paperMinRefs, setPaperMinRefs] = useState<number>(6);
  const [presMinutes, setPresMinutes] = useState<number>(10);
  const [presMaxSlides, setPresMaxSlides] = useState<number>(12);
  const [posterSize, setPosterSize] = useState<"A3" | "A2">("A2");
  const [workMode, setWorkMode] = useState<"Individual" | "Pair" | "Group">("Individual");
  const [groupSize, setGroupSize] = useState<number>(3);

  const [selectedModule, setSelectedModule] = useState<string>(AUTO_MODULE_VALUE);
  const [divisions, setDivisions] = useState<DivisionDraftRow[]>([
    { key: "div-1", division_name: "Div 1", student_count: "60" },
  ]);

  // Common optional details (title, marks, duration, optional dates)
  const [detailsFormOpen, setDetailsFormOpen] = useState(false);
  const [titleOverride, setTitleOverride] = useState("");
  const [titleEditedManually, setTitleEditedManually] = useState(false);
  const [totalMarks, setTotalMarks] = useState("");
  const [duration, setDuration] = useState("1 week from date of issue");
  const [issueDate, setIssueDate] = useState("");
  const [deadlineDate, setDeadlineDate] = useState("");

  // Batches & Current Active Result State (NEVER auto-opened on mount)
  const [batches, setBatches] = useState<AssignmentBatchListItem[]>([]);
  const [activeBatch, setActiveBatch] = useState<AssignmentBatchDetail | null>(null);
  const [editingForm, setEditingForm] = useState(false);
  const [previousOpen, setPreviousOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [loadingBatchDetail, setLoadingBatchDetail] = useState(false);

  // Unified Job Progress State
  const [jobStatus, setJobStatus] = useState<AssignmentJobStatus | null>(null);
  const pollTimerRef = useRef<number | null>(null);

  // Collapsed Results Details & Checks Section
  const [checksOpen, setChecksOpen] = useState(false);

  // Paginated Student Table inside "Details and checks"
  const [bankData, setBankData] = useState<PersonalisationBankResponse | null>(null);
  const [bankLoading, setBankLoading] = useState(false);
  const [bankPage, setBankPage] = useState(1);
  const [bankDivision, setBankDivision] = useState("");
  const [bankSearchInput, setBankSearchInput] = useState("");
  const [bankSearch, setBankSearch] = useState("");
  const [regeneratingItemId, setRegeneratingItemId] = useState<string | null>(null);

  // Per-student Preview Drawer (via Portal)
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<AssignmentItemPreview | null>(null);

  // Download spinners
  const [downloadingSheet, setDownloadingSheet] = useState(false);
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const [downloadingDivIdx, setDownloadingDivIdx] = useState<number | null>(null);
  const [downloadingItemDocxId, setDownloadingItemDocxId] = useState<string | null>(null);
  const [downloadingItemPdfId, setDownloadingItemPdfId] = useState<string | null>(null);

  const stopPolling = () => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  };

  useEffect(() => () => stopPolling(), []);

  useEffect(() => {
    if (!previousOpen) return;
    const onDocDown = (e: MouseEvent) => {
      if (previousMenuRef.current && !previousMenuRef.current.contains(e.target as Node)) {
        setPreviousOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPreviousOpen(false);
    };
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [previousOpen]);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setBankPage(1);
      setBankSearch(bankSearchInput);
    }, 250);
    return () => window.clearTimeout(t);
  }, [bankSearchInput]);

  const fetchBank = async (
    batchId: string,
    page = bankPage,
    div = bankDivision,
    srch = bankSearch
  ) => {
    setBankLoading(true);
    try {
      const res = await assignmentsApi.getBank(batchId, {
        page,
        page_size: 25,
        division: div || undefined,
        search: srch || undefined,
      });
      setBankData(res);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load the student table.");
    } finally {
      setBankLoading(false);
    }
  };

  useEffect(() => {
    if (!activeBatch?.id) {
      setBankData(null);
      return;
    }
    if (
      activeBatch.status === "allocation_ready" ||
      activeBatch.status === "writing_assignments" ||
      activeBatch.status === "assignments_ready" ||
      activeBatch.status === "assignments_partial" ||
      activeBatch.status === "content_failed"
    ) {
      void fetchBank(activeBatch.id, bankPage, bankDivision, bankSearch);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeBatch?.id, activeBatch?.status, activeBatch?.design_version, bankPage, bankDivision, bankSearch]);

  const loadInitialData = async () => {
    setLoadingCourses(true);
    try {
      const [courseList, batchList] = await Promise.all([
        courseApi.list(),
        assignmentsApi.listBatches().catch(() => [] as AssignmentBatchListItem[]),
      ]);
      setCourses(courseList);
      setBatches(batchList);
      if (courseList.length > 0 && !selectedCourseId) {
        setSelectedCourseId(courseList[0].id);
      }
      // Deliberately do NOT auto-open batchList[0] so a fresh visit never shows a stale/wrong batch!
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load courses.");
    } finally {
      setLoadingCourses(false);
    }
  };

  useEffect(() => {
    void loadInitialData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedCourseId) {
      setCourseInfo(null);
      return;
    }
    let cancelled = false;
    setLoadingCourseInfo(true);
    assignmentsApi
      .getCourseInfo(selectedCourseId)
      .then((info) => {
        if (cancelled) return;
        setCourseInfo(info);
        setSelectedModule(AUTO_MODULE_VALUE);
        setCoverageMode("auto");
        setCoverageExpanded(false);
        setSelectedModNums([]);
        setActiveTopicModNum(null);
        setSelectedTopicSet({});
        setTitleEditedManually(false);
        setTitleOverride(info.course_name ? `Assignment on ${info.course_name}` : "");
        setDuration(info.suggested_duration || "1 week from date of issue");
        setTotalMarks(
          info.default_total_marks !== null && info.default_total_marks !== undefined
            ? String(info.default_total_marks)
            : ""
        );
      })
      .catch((err) => {
        if (!cancelled) {
          setCourseInfo(null);
          toast.error(err instanceof Error ? err.message : "Could not load course details.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingCourseInfo(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedCourseId]);

  const handleModuleChange = (val: string) => {
    setSelectedModule(val);
    if (!titleEditedManually && courseInfo) {
      if (val === AUTO_MODULE_VALUE) {
        setTitleOverride(courseInfo.course_name ? `Assignment on ${courseInfo.course_name}` : "");
      } else {
        const cleanMod = val.replace(/^Module\s*\d+\s*:\s*/i, "").trim();
        setTitleOverride(cleanMod ? `Assignment on ${cleanMod}` : `Assignment on ${courseInfo.course_name}`);
      }
    }
  };

  const divisionValidation = useMemo(() => {
    const errors: string[] = [];
    const seen = new Set<string>();
    let total = 0;

    if (divisions.length === 0) {
      errors.push("Add at least one class.");
    }
    divisions.forEach((row, idx) => {
      const cleanName = row.division_name.trim().replace(/\s+/g, " ");
      if (!cleanName) {
        errors.push(`Class ${idx + 1}: enter a class name.`);
      } else if (seen.has(cleanName.toLowerCase())) {
        errors.push(`Duplicate class name "${cleanName}".`);
      } else {
        seen.add(cleanName.toLowerCase());
      }
      const parsed = Number(row.student_count);
      if (!Number.isInteger(parsed) || parsed < 1) {
        errors.push(`${cleanName || `Class ${idx + 1}`}: enter at least 1 student.`);
      } else {
        total += parsed;
      }
    });
    if (total > MAX_BATCH_STUDENTS) {
      errors.push(`Total students (${total}) exceeds the ${MAX_BATCH_STUDENTS}-student batch limit.`);
    }
    return {
      isValid: errors.length === 0 && total >= 1 && total <= MAX_BATCH_STUDENTS,
      totalStudents: total,
      errors,
    };
  }, [divisions]);

  const largeClassWarning = divisionValidation.totalStudents >= 300;

  const startJobPolling = (batchId: string) => {
    stopPolling();
    const tick = async () => {
      try {
        const st = await assignmentsApi.getJobStatus(batchId);
        setJobStatus(st);
        if (st.status === "complete" || st.status === "failed") {
          stopPolling();
          const [detail, batchList] = await Promise.all([
            assignmentsApi.getBatch(batchId, false),
            assignmentsApi.listBatches().catch(() => batches),
          ]);
          setActiveBatch((prev) => (prev && prev.id !== batchId ? prev : detail));
          setBatches(batchList);
          setBankPage(1);
          void fetchBank(batchId, 1, bankDivision, bankSearch);
          if (st.status === "complete") {
            if (detail.status === "assignments_ready") {
              toast.success(`${detail.total_students} assignments ready for download.`);
            } else if (detail.status === "assignments_partial") {
              toast.warning(getFriendlyStatusLabel(detail.status, detail.content_progress, detail.total_students));
            }
          } else {
            toast.error(
              st.user_message || "We couldn't finish creating the assignments. Click Try again to continue."
            );
          }
        }
      } catch {
        // Keep polling across temporary hiccups
      }
    };
    void tick();
    pollTimerRef.current = window.setInterval(() => {
      void tick();
    }, 1500);
  };

  const handleAddDivision = () => {
    const nextNum = divisions.length + 1;
    setDivisions((prev) => [
      ...prev,
      { key: `div-${Date.now()}-${nextNum}`, division_name: `Div ${nextNum}`, student_count: "50" },
    ]);
  };

  const handleRemoveDivision = (key: string) => {
    if (divisions.length <= 1) return;
    setDivisions((prev) => prev.filter((r) => r.key !== key));
  };

  const handleDivisionChange = (key: string, field: "division_name" | "student_count", value: string) => {
    setDivisions((prev) => prev.map((r) => (r.key === key ? { ...r, [field]: value } : r)));
  };

  const typeOptions = useMemo(() => {
    const serverTypes = courseInfo?.assignment_types;
    if (serverTypes && serverTypes.length > 0) {
      return [
        ...serverTypes,
        DEFAULT_ASSIGNMENT_TYPES[DEFAULT_ASSIGNMENT_TYPES.length - 1],
      ];
    }
    return DEFAULT_ASSIGNMENT_TYPES;
  }, [courseInfo]);

  const activeTypeSpec = useMemo(
    () => typeOptions.find((t) => t.id === selectedTypeId) ?? DEFAULT_ASSIGNMENT_TYPES[0],
    [typeOptions, selectedTypeId]
  );

  const styleCatalog = useMemo(
    () => (courseInfo?.question_styles && courseInfo.question_styles.length > 0 ? courseInfo.question_styles : DEFAULT_QUESTION_STYLES),
    [courseInfo]
  );

  const styleWeightMap = useMemo(() => {
    const m: Record<string, number> = {};
    styleCatalog.forEach((s) => {
      m[s.key] = s.weight;
    });
    return m;
  }, [styleCatalog]);

  const allowedStyles = useMemo(() => {
    const allowedSet = new Set(activeTypeSpec.allowed_styles || []);
    return styleCatalog.filter((s) => allowedSet.size === 0 || allowedSet.has(s.key));
  }, [activeTypeSpec, styleCatalog]);

  const selectedTopicsList = useMemo(() => {
    if (coverageMode === "auto" || !courseInfo) return [] as string[];
    const list: string[] = [];
    for (const m of courseInfo.modules) {
      const num = Number(m.module_number ?? 0);
      if (!selectedModNums.includes(num)) continue;
      for (const t of m.topics ?? []) {
        if (selectedTopicSet[t] !== false) list.push(t);
      }
    }
    return list;
  }, [coverageMode, courseInfo, selectedModNums, selectedTopicSet]);

  const totalTopicsInSelectedModules = useMemo(() => {
    if (coverageMode === "auto" || !courseInfo) return 0;
    return courseInfo.modules
      .filter((m) => selectedModNums.includes(Number(m.module_number ?? 0)))
      .reduce((acc, m) => acc + (m.topics?.length ?? 0), 0);
  }, [coverageMode, courseInfo, selectedModNums]);

  const derivedCosList = useMemo(() => {
    if (!courseInfo) return [] as string[];
    if (coverageMode === "auto") return courseInfo.co_codes || [];
    const cos = new Set<string>();
    courseInfo.modules.forEach((m) => {
      if (selectedModNums.includes(Number(m.module_number ?? 0))) {
        (m.co_mapping ?? []).forEach((co) => cos.add(co));
      }
    });
    return cos.size > 0 ? Array.from(cos) : courseInfo.co_codes;
  }, [coverageMode, courseInfo, selectedModNums]);

  const broadScopeWarning = useMemo(() => {
    if (coverageMode !== "custom") return null;
    if (selectedModNums.length >= 3 || selectedTopicsList.length >= 12) {
      return `Wide coverage selected (${selectedModNums.length} modules, ${selectedTopicsList.length} topics). Narrowing to 1 module keeps workload realistic, or increase duration cleanly.`;
    }
    return null;
  }, [coverageMode, selectedModNums, selectedTopicsList]);

  const styleCountsTotal = useMemo(
    () => allowedStyles.reduce((acc, s) => acc + (Number(styleCounts[s.key]) || 0), 0),
    [allowedStyles, styleCounts]
  );

  const stylePlanStatus = useMemo(() => {
    if (!activeTypeSpec.question_based || styleMixAuto) {
      return { valid: true, diff: 0, message: "" };
    }
    const diff = questionCount - styleCountsTotal;
    if (diff === 0) {
      return { valid: true, diff: 0, message: `All ${questionCount} assigned` };
    }
    if (diff > 0) {
      return { valid: false, diff, message: `${diff} left to assign` };
    }
    return { valid: false, diff, message: `${Math.abs(diff)} too many — remove ${Math.abs(diff)} or increase count` };
  }, [activeTypeSpec.question_based, styleMixAuto, questionCount, styleCountsTotal]);

  const expandedStyleSeq = useMemo(() => {
    if (!activeTypeSpec.question_based) return [] as string[];
    if (styleMixAuto || styleCountsTotal === 0) {
      const pool = allowedStyles.map((s) => s.key);
      return Array.from({ length: questionCount }, (_, i) => pool[i % Math.max(1, pool.length)] || "theory");
    }
    const seq: string[] = [];
    allowedStyles.forEach((s) => {
      const cnt = Number(styleCounts[s.key]) || 0;
      for (let i = 0; i < cnt; i += 1) seq.push(s.key);
    });
    return seq.slice(0, questionCount);
  }, [activeTypeSpec.question_based, styleMixAuto, styleCountsTotal, allowedStyles, questionCount, styleCounts]);

  const numericTotalMarks = useMemo(() => {
    const n = Number(totalMarks);
    return Number.isFinite(n) && n >= 1 ? Math.round(n) : courseInfo?.default_total_marks || 15;
  }, [totalMarks, courseInfo]);

  const effectiveQuestionMarks = useMemo(() => {
    if (!activeTypeSpec.question_based) return [] as number[];
    if (customQuestionMarks && customQuestionMarks.length === questionCount) {
      return customQuestionMarks;
    }
    return autoDistributeMarks(questionCount, numericTotalMarks, expandedStyleSeq, styleWeightMap);
  }, [activeTypeSpec.question_based, customQuestionMarks, questionCount, numericTotalMarks, expandedStyleSeq, styleWeightMap]);

  const questionMarksValid = useMemo(() => {
    if (!activeTypeSpec.question_based || !customQuestionMarks) return true;
    if (effectiveQuestionMarks.length !== questionCount) return false;
    return effectiveQuestionMarks.reduce((a, b) => a + (Number(b) || 0), 0) === numericTotalMarks;
  }, [activeTypeSpec.question_based, customQuestionMarks, effectiveQuestionMarks, questionCount, numericTotalMarks]);

  const handleSelectType = (typeId: string) => {
    setSelectedTypeId(typeId);
    const spec = typeOptions.find((t) => t.id === typeId);
    if (spec) {
      if (spec.default_duration) setDuration(spec.default_duration);
      if (spec.question_based) {
        setQuestionCount(spec.default_count || 5);
        setCustomQuestionMarks(null);
      }
      if (!spec.supports_group_mode) {
        setWorkMode("Individual");
      }
    }
  };

  const handleToggleModule = (modNum: number) => {
    if (!courseInfo) return;
    setCoverageMode("custom");
    setCustomQuestionMarks(null);
    const modObj = courseInfo.modules.find((m) => Number(m.module_number ?? 0) === modNum);
    setSelectedModNums((prev) => {
      const exists = prev.includes(modNum);
      if (exists) {
        const filtered = prev.filter((n) => n !== modNum);
        setActiveTopicModNum((cur) => (cur === modNum ? (filtered[0] ?? null) : cur));
        return filtered;
      }
      const next = [...prev, modNum].sort((a, b) => a - b);
      setActiveTopicModNum(modNum);
      // Tick all topics inside newly added module by default
      if (modObj?.topics) {
        setSelectedTopicSet((ts) => {
          const updated = { ...ts };
          modObj.topics?.forEach((t) => {
            if (updated[t] === undefined) updated[t] = true;
          });
          return updated;
        });
      }
      return next;
    });
  };

  const handleEnableCustomCoverage = () => {
    setCoverageMode("custom");
    setCoverageExpanded(true);
    if (courseInfo && selectedModNums.length === 0 && courseInfo.modules.length > 0) {
      const firstMod = courseInfo.modules[0];
      const mNum = Number(firstMod.module_number ?? 1);
      setSelectedModNums([mNum]);
      setActiveTopicModNum(mNum);
      const ts: Record<string, boolean> = {};
      (firstMod.topics ?? []).forEach((t) => {
        ts[t] = true;
      });
      setSelectedTopicSet(ts);
    } else if (selectedModNums.length > 0 && activeTopicModNum === null) {
      setActiveTopicModNum(selectedModNums[0]);
    }
  };

  const handleModuleTopicsBulk = (modNum: number, checked: boolean) => {
    const modObj = courseInfo?.modules.find((m) => Number(m.module_number ?? 0) === modNum);
    if (!modObj?.topics) return;
    setSelectedTopicSet((prev) => {
      const next = { ...prev };
      modObj.topics?.forEach((t) => {
        next[t] = checked;
      });
      return next;
    });
  };

  const handleCreateAssignments = async () => {
    if (!selectedCourseId || !divisionValidation.isValid || !stylePlanStatus.valid || !questionMarksValid) return;
    if (selectedTypeId === "other" && !otherDescription.trim()) {
      toast.error("Please write one short line describing your custom assignment format.");
      return;
    }
    if (coverageMode === "custom" && (selectedModNums.length === 0 || (totalTopicsInSelectedModules > 0 && selectedTopicsList.length === 0))) {
      toast.error("Select at least one module topic or switch back to Let CourseCraft choose.");
      return;
    }

    stopPolling();
    // Immediately clear any previously viewed batch so stale data can NEVER appear
    setActiveBatch(null);
    setBankData(null);
    setChecksOpen(false);
    setPreviewOpen(false);
    setPreviewData(null);
    setJobStatus(null);
    setSubmitting(true);

    try {
      const parsedMarks = totalMarks.trim() ? Number(totalMarks) : undefined;
      const isGroup = Boolean(activeTypeSpec.supports_group_mode && workMode !== "Individual");
      const effGroupSize = workMode === "Pair" ? 2 : isGroup ? groupSize : 1;

      const typeOptsPayload: Record<string, unknown> = {};
      if (selectedTypeId === "other") typeOptsPayload.other_description = otherDescription.trim();
      if (selectedTypeId === "research_paper") {
        typeOptsPayload.length_pages = paperPages;
        typeOptsPayload.min_references = paperMinRefs;
      } else if (selectedTypeId === "presentation") {
        typeOptsPayload.duration_minutes = presMinutes;
        typeOptsPayload.max_slides = presMaxSlides;
      } else if (selectedTypeId === "poster") {
        typeOptsPayload.poster_size = posterSize;
      }
      if (isGroup) typeOptsPayload.group_size = effGroupSize;

      const scopeLabel =
        coverageMode === "auto"
          ? AUTO_MODULE_VALUE
          : courseInfo?.modules
              .filter((m) => selectedModNums.includes(Number(m.module_number ?? 0)))
              .map((m) => `Module ${m.module_number}: ${m.title}`)
              .join(", ") || AUTO_MODULE_VALUE;

      const filteredStyleMix: Record<string, number> = {};
      if (activeTypeSpec.question_based && !styleMixAuto) {
        allowedStyles.forEach((s) => {
          const c = Number(styleCounts[s.key]) || 0;
          if (c > 0) filteredStyleMix[s.key] = c;
        });
      }

      const created = await assignmentsApi.createBatch({
        course_id: selectedCourseId,
        divisions: divisions.map((d) => ({
          division_name: d.division_name.trim().replace(/\s+/g, " "),
          student_count: Number(d.student_count),
        })),
        title: titleOverride.trim() || undefined,
        assignment_type: selectedTypeId === "auto" ? "Let CourseCraft choose" : activeTypeSpec.label,
        module_scope: scopeLabel,
        selected_modules: coverageMode === "custom" ? selectedModNums : undefined,
        selected_topics: coverageMode === "custom" && selectedTopicsList.length > 0 ? selectedTopicsList : undefined,
        question_count: activeTypeSpec.question_based ? questionCount : undefined,
        style_mix: activeTypeSpec.question_based && !styleMixAuto ? filteredStyleMix : undefined,
        style_mix_auto: activeTypeSpec.question_based ? styleMixAuto : undefined,
        question_marks: activeTypeSpec.question_based && customQuestionMarks ? effectiveQuestionMarks : undefined,
        mode: workMode === "Pair" ? "Pair" : isGroup ? `Group of ${effGroupSize}` : "Individual",
        group_mode: isGroup,
        group_size: isGroup ? effGroupSize : undefined,
        total_marks: parsedMarks && Number.isFinite(parsedMarks) ? parsedMarks : undefined,
        duration: duration.trim() || undefined,
        issue_date: issueDate.trim() || undefined,
        deadline_date: deadlineDate.trim() || undefined,
        type_options: Object.keys(typeOptsPayload).length > 0 ? typeOptsPayload : undefined,
      });

      const updatedList = await assignmentsApi.listBatches();
      setBatches(updatedList);
      setActiveBatch(created);
      setEditingForm(false);
      setPreviousOpen(false);
      setBankPage(1);
      setBankDivision("");
      setBankSearchInput("");
      setBankSearch("");

      const started = await assignmentsApi.runAll(created.id, { confirm_invalidate: false });
      setJobStatus(started);
      startJobPolling(created.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not start assignment creation.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleFixNow = async () => {
    if (!activeBatch) return;
    try {
      const st = await assignmentsApi.regenerateFailed(activeBatch.id);
      setJobStatus(st);
      startJobPolling(activeBatch.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not run quick fix.");
    }
  };

  const handleRetryBatch = async (targetBatchId?: string) => {
    const bid = targetBatchId || activeBatch?.id;
    if (!bid) return;
    stopPolling();
    setPreviousOpen(false);
    setEditingForm(false);
    try {
      if (!activeBatch || activeBatch.id !== bid) {
        const detail = await assignmentsApi.getBatch(bid, false);
        setActiveBatch(detail);
      }
      const st = await assignmentsApi.retryBatch(bid, { continue_pipeline: false });
      setJobStatus(st);
      startJobPolling(bid);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not restart assignment creation.");
    }
  };

  const handleGenerateDownloadsFromReady = async () => {
    if (!activeBatch) return;
    try {
      const st = await assignmentsApi.generateContent(activeBatch.id, { include_design_and_allocate: false });
      setJobStatus(st);
      startJobPolling(activeBatch.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not finish preparing student files.");
    }
  };

  const handleOpenBatch = async (batchId: string) => {
    stopPolling();
    setPreviousOpen(false);
    setEditingForm(false);
    setLoadingBatchDetail(true);
    setChecksOpen(false);
    setPreviewOpen(false);
    setPreviewData(null);
    try {
      const detail = await assignmentsApi.getBatch(batchId, false);
      setActiveBatch(detail);
      setBankPage(1);
      setBankDivision("");
      setBankSearchInput("");
      setBankSearch("");
      if (
        detail.status === "designing" ||
        detail.status === "allocating" ||
        detail.status === "writing_assignments"
      ) {
        startJobPolling(detail.id);
      } else {
        setJobStatus(null);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not open assignment.");
    } finally {
      setLoadingBatchDetail(false);
    }
  };

  const handleDeleteBatch = async (batchId: string) => {
    try {
      await assignmentsApi.deleteBatch(batchId);
      setBatches((prev) => prev.filter((b) => b.id !== batchId));
      if (activeBatch?.id === batchId) {
        stopPolling();
        setActiveBatch(null);
        setEditingForm(false);
        setBankData(null);
        setJobStatus(null);
      }
      toast.success("Assignment deleted.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete assignment.");
    }
  };

  const openStudentPreview = async (itemId: string, version?: number) => {
    if (!activeBatch) return;
    setPreviewOpen(true);
    setPreviewLoading(true);
    try {
      const data = await assignmentsApi.getItemPreview(activeBatch.id, itemId, version);
      setPreviewData(data);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load student preview.");
      setPreviewOpen(false);
    } finally {
      setPreviewLoading(false);
    }
  };

  const closeStudentPreview = () => {
    setPreviewOpen(false);
    window.requestAnimationFrame(() => {
      scrollRootRef.current?.focus({ preventScroll: true });
    });
  };

  const handleRegenerateSingleStudent = async (itemId: string) => {
    if (!activeBatch) return;
    setRegeneratingItemId(itemId);
    try {
      await assignmentsApi.regenerateStudent(activeBatch.id, itemId, "content_only");
      toast.success("Rewrote assignment for this student.");
      await Promise.all([
        fetchBank(activeBatch.id, bankPage, bankDivision, bankSearch),
        assignmentsApi.getBatch(activeBatch.id, false).then(setActiveBatch),
      ]);
      if (previewOpen && previewData?.item_id === itemId) {
        const refreshed = await assignmentsApi.getItemPreview(activeBatch.id, itemId);
        setPreviewData(refreshed);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not rewrite this student's assignment.");
    } finally {
      setRegeneratingItemId(null);
    }
  };

  const handleDownloadSheet = async () => {
    if (!activeBatch) return;
    setDownloadingSheet(true);
    try {
      await assignmentsApi.downloadSheet(activeBatch.id, {
        fallbackName:
          activeBatch.export_metadata?.sheet_download_name ||
          `${activeBatch.course_code || "Course"}_Assignment_Sheet.docx`,
      });
      toast.success("Downloaded Assignment Sheet (Word).");
      const refreshed = await assignmentsApi.getBatch(activeBatch.id, false).catch(() => null);
      if (refreshed) setActiveBatch(refreshed);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download Assignment Sheet.");
    } finally {
      setDownloadingSheet(false);
    }
  };

  const handleDownloadZip = async (divisionIndex?: number) => {
    if (!activeBatch) return;
    const isPartial = activeBatch.status === "assignments_partial";
    if (divisionIndex) setDownloadingDivIdx(divisionIndex);
    else setDownloadingZip(true);
    try {
      const divName = divisionIndex
        ? `${activeBatch.course_code || "Course"}_Division_${divisionIndex}_Assignments${isPartial ? "_Partial" : ""}.zip`
        : activeBatch.export_metadata?.zip_filename ||
          `${activeBatch.course_code || "Course"}_Assignment_Batch${isPartial ? "_Partial" : ""}.zip`;
      await assignmentsApi.downloadZip(activeBatch.id, {
        partial: isPartial,
        divisionIndex,
        fallbackName: divName,
      });
      toast.success(divisionIndex ? `Downloaded Class ${divisionIndex} ZIP.` : "Downloaded student sheets (ZIP).");
      const refreshed = await assignmentsApi.getBatch(activeBatch.id, false).catch(() => null);
      if (refreshed) setActiveBatch(refreshed);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student ZIP.");
    } finally {
      if (divisionIndex) setDownloadingDivIdx(null);
      else setDownloadingZip(false);
    }
  };

  const handleDownloadExcel = async () => {
    if (!activeBatch) return;
    const isPartial = activeBatch.status === "assignments_partial";
    setDownloadingExcel(true);
    try {
      await assignmentsApi.downloadExcel(activeBatch.id, {
        partial: isPartial,
        fallbackName:
          activeBatch.export_metadata?.excel_filename ||
          `${activeBatch.course_code || "Course"}_Personalisation_Bank.xlsx`,
      });
      toast.success("Downloaded student table (Excel).");
      const refreshed = await assignmentsApi.getBatch(activeBatch.id, false).catch(() => null);
      if (refreshed) setActiveBatch(refreshed);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student Excel.");
    } finally {
      setDownloadingExcel(false);
    }
  };

  const handleDownloadStudentDocx = async (itemId: string, sid: string, version?: number) => {
    if (!activeBatch) return;
    setDownloadingItemDocxId(itemId);
    try {
      const safeSid = sid.replace(/[^A-Za-z0-9]+/g, "_");
      await assignmentsApi.downloadItemDocx(activeBatch.id, itemId, {
        version,
        fallbackName: `${safeSid}_Assignment.docx`,
      });
      toast.success(`Downloaded Word sheet for ${sid}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not download student Word file.");
    } finally {
      setDownloadingItemDocxId(null);
    }
  };

  const handleDownloadStudentPdf = async (itemId: string, sid: string, version?: number) => {
    if (!activeBatch) return;
    setDownloadingItemPdfId(itemId);
    try {
      const safeSid = sid.replace(/[^A-Za-z0-9]+/g, "_");
      await assignmentsApi.downloadItemPdf(activeBatch.id, itemId, {
        version,
        fallbackName: `${safeSid}_Assignment.pdf`,
      });
      toast.success(`Downloaded PDF for ${sid}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not convert this file to PDF.");
    } finally {
      setDownloadingItemPdfId(null);
    }
  };

  const isRunningJob = Boolean(
    activeBatch &&
      (jobStatus?.status === "queued" ||
        jobStatus?.status === "running" ||
        activeBatch.status === "designing" ||
        activeBatch.status === "allocating" ||
        activeBatch.status === "writing_assignments")
  );

  const isFinished = Boolean(
    activeBatch &&
      (activeBatch.status === "assignments_ready" || activeBatch.status === "assignments_partial")
  );
  const isAllocationReady = Boolean(activeBatch && activeBatch.status === "allocation_ready");
  const isPartialBatch = activeBatch?.status === "assignments_partial";
  const isFailedBatch = Boolean(
    activeBatch &&
      (activeBatch.status === "design_failed" ||
        activeBatch.status === "allocation_failed" ||
        activeBatch.status === "content_failed")
  );

  const designJson = activeBatch?.design_json ?? null;
  const contentValidation = activeBatch?.content_validation_report ?? null;
  const designValidation = activeBatch?.validation_report ?? null;
  const exportValidation = activeBatch?.export_validation_report ?? null;
  const exportMeta = activeBatch?.export_metadata ?? null;

  const readyCount = Number((activeBatch?.content_progress as Record<string, unknown> | null)?.ready ?? activeBatch?.total_students ?? 0);
  const totalCount = Number((activeBatch?.content_progress as Record<string, unknown> | null)?.total ?? activeBatch?.total_students ?? 0);
  const needFixCount = Math.max(0, totalCount - readyCount);

  const currentStepIdx = jobStatus ? mapJobStepToIndex(jobStatus.step) : 0;
  const hasResultView = Boolean(activeBatch && !editingForm);
  const canCreate = Boolean(
    !submitting &&
      !isRunningJob &&
      selectedCourseId &&
      divisionValidation.isValid &&
      stylePlanStatus.valid &&
      questionMarksValid &&
      !(selectedTypeId === "other" && !otherDescription.trim()) &&
      !(coverageMode === "custom" && (selectedModNums.length === 0 || (totalTopicsInSelectedModules > 0 && selectedTopicsList.length === 0))) &&
      (courseInfo?.modules_count ?? 0) > 0
  );

  const selectedCourseObj = useMemo(
    () => courses.find((c) => c.id === selectedCourseId) ?? null,
    [courses, selectedCourseId]
  );

  const defaultModuleObj = courseInfo?.modules?.[0] ?? null;
  const effectiveActiveTopicModNum = useMemo(() => {
    if (activeTopicModNum !== null && selectedModNums.includes(activeTopicModNum)) {
      return activeTopicModNum;
    }
    return selectedModNums[0] ?? null;
  }, [activeTopicModNum, selectedModNums]);

  const coverageOneLineLabel = useMemo(() => {
    if (coverageMode === "auto") {
      if (defaultModuleObj) {
        return `Module ${defaultModuleObj.module_number ?? 1} chosen for you`;
      }
      return "Focused module chosen for you";
    }
    if (selectedModNums.length === 0) return "No modules selected";
    const modPrefix =
      selectedModNums.length === 1
        ? `Module ${selectedModNums[0]}`
        : `${selectedModNums.length} modules (${selectedModNums.map((n) => `M${n}`).join(", ")})`;
    if (totalTopicsInSelectedModules > 0) {
      return `${modPrefix} · ${selectedTopicsList.length} of ${totalTopicsInSelectedModules} topics`;
    }
    return modPrefix;
  }, [coverageMode, defaultModuleObj, selectedModNums, selectedTopicsList.length, totalTopicsInSelectedModules]);

  const activeModeLabel = useMemo(() => {
    if (!activeTypeSpec.supports_group_mode || workMode === "Individual") return null;
    if (workMode === "Pair") return "Pairs (2)";
    return `Groups of ${groupSize}`;
  }, [activeTypeSpec.supports_group_mode, workMode, groupSize]);

  const typeSummaryExtras = useMemo(() => {
    const parts: string[] = [];
    if (selectedTypeId === "research_paper") parts.push(`${paperPages}p · ${paperMinRefs}+ refs`);
    if (selectedTypeId === "presentation") parts.push(`${presMinutes} min · max ${presMaxSlides} slides`);
    if (selectedTypeId === "poster") parts.push(`${posterSize} poster`);
    if (activeModeLabel) parts.push(activeModeLabel);
    return parts.join(" · ");
  }, [selectedTypeId, paperPages, paperMinRefs, presMinutes, presMaxSlides, posterSize, activeModeLabel]);

  const collapsedBarModuleText = useMemo(() => {
    const scope = designJson?.scope?.module_scope || activeBatch?.module_scope || "Focused module";
    return scope.length > 36 ? `${scope.slice(0, 34)}…` : scope;
  }, [designJson?.scope?.module_scope, activeBatch?.module_scope]);

  const collapsedBarCountText = useMemo(() => {
    if (!designJson) return null;
    const qLen = designJson.questions?.length || designJson.requirements?.length || 0;
    if (!qLen) return null;
    return `${qLen} ${designJson.question_based ? "questions" : "parts"}`;
  }, [designJson]);

  const createBtnBlockedReason = useMemo(() => {
    if (!selectedCourseId) return "Choose a course first.";
    if ((courseInfo?.modules_count ?? 0) === 0) return "Add modules in Detailed Syllabus first.";
    if (selectedTypeId === "other" && !otherDescription.trim()) return "Describe your custom assignment format.";
    if (coverageMode === "custom" && (selectedModNums.length === 0 || (totalTopicsInSelectedModules > 0 && selectedTopicsList.length === 0))) {
      return "Pick at least one module and topic.";
    }
    if (!stylePlanStatus.valid) return stylePlanStatus.message;
    if (!questionMarksValid) return `Question marks must sum to ${numericTotalMarks}.`;
    if (!divisionValidation.isValid) return divisionValidation.errors[0] || "Check class counts.";
    return null;
  }, [
    selectedCourseId,
    courseInfo?.modules_count,
    selectedTypeId,
    otherDescription,
    coverageMode,
    selectedModNums.length,
    totalTopicsInSelectedModules,
    selectedTopicsList.length,
    stylePlanStatus,
    questionMarksValid,
    numericTotalMarks,
    divisionValidation,
  ]);

  return (
    <div
      ref={scrollRootRef}
      tabIndex={-1}
      data-testid="assignments-scroll-root"
      className="h-full cc-page-scroll outline-none"
    >
      <div className={`cc-page-container space-y-3.5 ${!hasResultView ? "pb-24 lg:pb-8" : "pb-12"}`}>
        <Toaster position="top-right" richColors />

        {/* Compact Top Header Bar */}
        <header
          className="rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-3"
          style={{
            background: T.cardBg,
            borderColor: T.cardBorder,
            boxShadow: T.cardShadow,
          }}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <div
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
              style={{ background: T.status.info.bg, color: T.textAccent }}
            >
              <FileSpreadsheet className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                <h1 className="text-base sm:text-lg font-semibold tracking-tight" style={{ color: T.text }}>
                  Assignments
                </h1>
                <p className="text-xs truncate" style={{ color: T.textSecondary }}>
                  Unique personalised student sheets, ready-to-share Word &amp; Excel exports.
                </p>
              </div>
            </div>
          </div>

          <div
            className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium shrink-0"
            style={{
              background: T.status.success.bg,
              color: T.status.success.text,
              borderColor: T.status.success.border,
            }}
          >
            <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
            <span>Student names &amp; Roll Nos stay blank until filled</span>
          </div>
        </header>

        {/* POST-CREATE / OPENED RESULT VIEW: Collapsed 1-line summary bar + Full-width progress & results */}
        {hasResultView && activeBatch && (
          <div className="space-y-4 cc-fade-in">
            <div
              data-testid="collapsed-form-bar"
              className="rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2.5"
              style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
            >
              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs min-w-0" style={{ color: T.textSecondary }}>
                <span className="font-semibold" style={{ color: T.text }}>
                  {activeBatch.course_code || activeBatch.course_name}
                </span>
                <span aria-hidden="true">•</span>
                <span>{activeBatch.assignment_type || "Assignment"}</span>
                <span aria-hidden="true">•</span>
                <span>{collapsedBarModuleText}</span>
                {collapsedBarCountText && (
                  <>
                    <span aria-hidden="true">•</span>
                    <span>{collapsedBarCountText}</span>
                  </>
                )}
                <span aria-hidden="true">•</span>
                <span>{activeBatch.total_students} {activeBatch.mode && activeBatch.mode !== "Individual" ? "slots" : "students"}</span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  data-testid="edit-form-btn"
                  disabled={isRunningJob}
                  onClick={() => setEditingForm(true)}
                  className="h-7 px-2.5 text-xs cc-pressable"
                  aria-label="Edit assignment settings"
                >
                  <Edit3 className="h-3.5 w-3.5 mr-1" />
                  Edit
                </Button>
              </div>
            </div>

            {loadingBatchDetail && (
              <div
                className="rounded-2xl border p-8 flex items-center justify-center gap-3 text-sm"
                style={{ background: T.cardBg, borderColor: T.cardBorder, color: T.textSecondary }}
              >
                <Loader2 className="h-5 w-5 animate-spin" style={{ color: T.textAccent }} />
                Opening assignment…
              </div>
            )}

            {/* Full-width Progress Card */}
            {isRunningJob && (
              <div
                data-testid="generation-progress-card"
                className="rounded-2xl border p-5 sm:p-6 space-y-4 cc-slide-up"
                style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-base font-semibold truncate" style={{ color: T.text }}>
                      {activeBatch.title}
                    </h2>
                    <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                      {sanitizeFriendlyMessage(jobStatus?.current_message || "Preparing assignments…")}
                    </p>
                  </div>
                  <span
                    className="rounded-full px-3 py-1 text-xs font-semibold border shrink-0"
                    style={{
                      background: T.status.info.bg,
                      color: T.status.info.text,
                      borderColor: T.status.info.border,
                    }}
                  >
                    {Math.max(5, Math.min(100, Number(jobStatus?.progress ?? 10)))}%
                  </span>
                </div>

                <div className="h-2.5 w-full rounded-full overflow-hidden" style={{ background: T.surfaceSunken }}>
                  <div
                    className="h-full rounded-full cc-progress-fill"
                    style={{
                      width: `${Math.max(5, Math.min(100, Number(jobStatus?.progress ?? 10)))}%`,
                      background: T.accent,
                    }}
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
                  {SIMPLE_PROGRESS_STEPS.map((st, idx) => {
                    const isDone = idx < currentStepIdx;
                    const isCur = idx === currentStepIdx;
                    return (
                      <div
                        key={st.key}
                        className="rounded-xl border p-2.5 text-xs flex items-center gap-2"
                        style={{
                          background: isDone ? T.status.success.bg : isCur ? T.status.info.bg : T.surfaceSunken,
                          borderColor: isDone ? T.status.success.border : isCur ? T.status.info.border : T.border,
                          color: isDone ? T.status.success.text : isCur ? T.status.info.text : T.textMuted,
                        }}
                      >
                        {isDone ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                        ) : isCur ? (
                          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
                        ) : (
                          <Clock className="h-3.5 w-3.5 shrink-0" />
                        )}
                        <span className="font-medium leading-tight">{st.label}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Failure Notice */}
            {isFailedBatch && !isRunningJob && (
              <div
                data-testid="assignment-failure-banner"
                className="rounded-2xl border p-5 space-y-3"
                style={{
                  background: T.status.danger.bg,
                  borderColor: T.status.danger.border,
                  color: T.status.danger.text,
                }}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="h-5 w-5 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <h2 className="text-sm font-semibold">We hit a problem creating this assignment</h2>
                      <p data-testid="failure-user-message" className="text-xs">
                        {activeBatch.user_message ||
                          "We couldn't balance the difficulty evenly across all students. Click Try again to assign a fresh balanced set."}
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <Button
                      type="button"
                      size="sm"
                      data-testid="try-again-btn"
                      onClick={() => void handleRetryBatch(activeBatch.id)}
                      className="cc-pressable"
                      style={{ background: T.accent, color: T.textOnAccent }}
                    >
                      <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
                      Try again
                    </Button>
                    <Button type="button" size="sm" variant="outline" onClick={() => setEditingForm(true)}>
                      Edit options
                    </Button>
                  </div>
                </div>
              </div>
            )}

            {/* Full-width Result Panel */}
            {!isRunningJob && !loadingBatchDetail && (isFinished || isAllocationReady || designJson) && (
              <div data-testid="assignment-result-panel" className="space-y-4 cc-slide-up">
                {/* Status Banner & Chosen Module */}
                <div
                  className="rounded-2xl border p-4 sm:p-5 space-y-3"
                  style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <h2 className="text-base font-semibold" style={{ color: T.text }}>
                        {activeBatch.title}
                      </h2>
                      <p className="text-xs" style={{ color: T.textMuted }}>
                        {activeBatch.course_code} — {activeBatch.course_name} • {activeBatch.total_marks} marks • {activeBatch.duration}
                      </p>
                    </div>

                    {(isFinished || isAllocationReady) && (
                      <div className="flex flex-wrap items-center gap-2">
                        <div
                          data-testid="result-status-pill"
                          className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold"
                          style={{
                            background: isPartialBatch ? T.status.warning.bg : T.status.success.bg,
                            color: isPartialBatch ? T.status.warning.text : T.status.success.text,
                            borderColor: isPartialBatch ? T.status.warning.border : T.status.success.border,
                          }}
                        >
                          {isPartialBatch ? <AlertTriangle className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                          <span>{getFriendlyStatusLabel(activeBatch.status, activeBatch.content_progress, activeBatch.total_students)}</span>
                        </div>

                        {isAllocationReady && (
                          <Button
                            type="button"
                            size="sm"
                            data-testid="finish-downloads-btn"
                            onClick={() => void handleGenerateDownloadsFromReady()}
                            className="cc-pressable"
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            Prepare Word &amp; ZIP files
                          </Button>
                        )}

                        {isPartialBatch && (
                          <Button
                            type="button"
                            size="sm"
                            data-testid="fix-now-btn"
                            onClick={() => void handleFixNow()}
                            className="cc-pressable"
                            style={{ background: T.accent, color: T.textOnAccent }}
                          >
                            <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
                            Fix now ({needFixCount})
                          </Button>
                        )}
                      </div>
                    )}
                  </div>

                  {(designJson?.scope?.module_scope || designJson?.scope?.module_choice_reason) && (
                    <div
                      data-testid="chosen-module-banner"
                      className="rounded-xl border p-3 text-xs space-y-0.5"
                      style={{
                        background: T.status.info.bg,
                        borderColor: T.status.info.border,
                        color: T.status.info.text,
                      }}
                    >
                      <div className="font-semibold">
                        Focused coverage: {designJson.scope?.module_scope || activeBatch.module_scope}
                        {designJson.scope?.cos_covered?.length ? ` (${designJson.scope.cos_covered.join(", ")})` : ""}
                      </div>
                      {designJson.scope?.module_choice_reason && (
                        <div style={{ color: T.textSecondary }}>{designJson.scope.module_choice_reason}</div>
                      )}
                    </div>
                  )}
                </div>

                {/* Three Download Cards in ONE Row on Desktop */}
                <div data-testid="downloads-card" className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div
                    data-testid="download-sheet-card"
                    className="rounded-2xl border p-5 flex flex-col justify-between gap-4 cc-card-hover"
                    style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                  >
                    <div className="space-y-2">
                      <div
                        className="flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: T.status.info.bg, color: T.textAccent }}
                      >
                        <FileText className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                          Assignment sheet (Word)
                        </h3>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          Class handout with instructions, marking table, and all {activeBatch.total_students} student rows.
                        </p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="text-[11px]" style={{ color: T.textMuted }}>
                        Size: {formatBytesLabel(exportMeta?.sheet_size_bytes)}
                      </div>
                      <Button
                        type="button"
                        data-testid="download-sheet-btn"
                        disabled={!designJson || downloadingSheet}
                        onClick={() => void handleDownloadSheet()}
                        className="w-full cc-pressable"
                        style={{ background: T.accent, color: T.textOnAccent }}
                      >
                        {downloadingSheet ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" /> : <Download className="h-4 w-4 mr-1.5" />}
                        Download sheet
                      </Button>
                    </div>
                  </div>

                  <div
                    data-testid="download-zip-card"
                    className="rounded-2xl border p-5 flex flex-col justify-between gap-4 cc-card-hover"
                    style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                  >
                    <div className="space-y-2">
                      <div
                        className="flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: T.status.success.bg, color: T.status.success.text }}
                      >
                        <FileArchive className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                          Individual student sheets (ZIP)
                        </h3>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          {isPartialBatch
                            ? `${readyCount} ready student Word sheets + MANIFEST.txt`
                            : `All ${activeBatch.total_students} individual student Word sheets sorted by class.`}
                        </p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="text-[11px]" style={{ color: T.textMuted }}>
                        Size: {formatBytesLabel(exportMeta?.zip_size_bytes)}
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        data-testid="download-zip-btn"
                        disabled={!isFinished || downloadingZip}
                        onClick={() => void handleDownloadZip()}
                        className="w-full cc-pressable"
                      >
                        {downloadingZip ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" /> : <Download className="h-4 w-4 mr-1.5" />}
                        {isPartialBatch ? "Download ready ZIP" : "Download ZIP"}
                      </Button>

                      {activeBatch.divisions.length > 1 && isFinished && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {activeBatch.divisions.map((d) => (
                            <Button
                              key={d.id}
                              type="button"
                              size="sm"
                              variant="ghost"
                              disabled={downloadingDivIdx === d.division_index}
                              onClick={() => void handleDownloadZip(d.division_index)}
                              className="h-6 px-2 text-[11px]"
                            >
                              {downloadingDivIdx === d.division_index ? (
                                <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                              ) : (
                                <Download className="h-3 w-3 mr-1" />
                              )}
                              {d.division_name} ({d.student_count})
                            </Button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  <div
                    data-testid="download-excel-card"
                    className="rounded-2xl border p-5 flex flex-col justify-between gap-4 cc-card-hover"
                    style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                  >
                    <div className="space-y-2">
                      <div
                        className="flex h-10 w-10 items-center justify-center rounded-xl"
                        style={{ background: T.status.warning.bg, color: T.status.warning.text }}
                      >
                        <FileSpreadsheet className="h-5 w-5" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold" style={{ color: T.text }}>
                          Student table (Excel)
                        </h3>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          3-sheet workbook with Roll No and Name columns left blank for your class list.
                        </p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="text-[11px]" style={{ color: T.textMuted }}>
                        Size: {formatBytesLabel(exportMeta?.excel_size_bytes)}
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        data-testid="download-excel-btn"
                        disabled={!isFinished || downloadingExcel}
                        onClick={() => void handleDownloadExcel()}
                        className="w-full cc-pressable"
                      >
                        {downloadingExcel ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" /> : <Download className="h-4 w-4 mr-1.5" />}
                        Download Excel
                      </Button>
                    </div>
                  </div>
                </div>

                {/* Collapsed Details and Checks */}
                <div
                  className="rounded-2xl border overflow-hidden"
                  style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
                >
                  <button
                    type="button"
                    data-testid="details-and-checks-toggle"
                    aria-expanded={checksOpen}
                    onClick={() => setChecksOpen((v) => !v)}
                    className="flex w-full items-center justify-between px-5 py-4 text-left focus-visible:outline-none focus-visible:ring-2"
                  >
                    <div>
                      <span className="text-sm font-semibold" style={{ color: T.text }}>
                        Details and checks
                      </span>
                      <span className="block text-xs mt-0.5" style={{ color: T.textMuted }}>
                        Assignment structure, marking criteria, quality checks, and individual student previews
                      </span>
                    </div>
                    {checksOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </button>

                  {checksOpen && (
                    <div data-testid="details-and-checks-body" className="border-t p-5 space-y-6" style={{ borderColor: T.border }}>
                      {designJson && (
                        <div className="space-y-3">
                          <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                            Assignment structure &amp; grading table ({designJson.total_marks} marks)
                          </h3>
                          {designJson.learning_intent && (
                            <p className="text-xs italic" style={{ color: T.textSecondary }}>
                              {designJson.learning_intent}
                            </p>
                          )}
                          <div className="space-y-2">
                            {(designJson.requirements ?? []).map((req, ri) => (
                              <div
                                key={`${req.name}-${ri}`}
                                className="rounded-xl border p-3 text-xs space-y-1"
                                style={{ background: T.inputBg, borderColor: T.border }}
                              >
                                <div className="flex items-center justify-between font-semibold" style={{ color: T.text }}>
                                  <span>
                                    {ri + 1}. {req.name}
                                  </span>
                                  <span>{req.marks} marks</span>
                                </div>
                                <p style={{ color: T.textSecondary }}>{req.description}</p>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {(contentValidation?.checks?.length || designValidation?.checks?.length || exportValidation) && (
                        <div className="space-y-3 border-t pt-5" style={{ borderColor: T.border }}>
                          <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                            Quality &amp; fairness checks
                          </h3>
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                            {[...(designValidation?.checks ?? []), ...(contentValidation?.checks ?? [])].map((chk, ci) => {
                              const ok = chk.status === "pass";
                              const friendly = friendlyCheckName(chk.name);
                              return (
                                <div
                                  key={`${chk.name}-${ci}`}
                                  className="rounded-xl border p-3 text-xs space-y-0.5"
                                  style={{
                                    background: ok ? T.status.success.bg : T.status.warning.bg,
                                    borderColor: ok ? T.status.success.border : T.status.warning.border,
                                    color: ok ? T.status.success.text : T.status.warning.text,
                                  }}
                                >
                                  <div className="font-semibold flex items-center gap-1.5">
                                    {ok ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
                                    <span>{friendly.title}</span>
                                  </div>
                                  <p className="text-[11px]">{sanitizeFriendlyMessage(chk.message)}</p>
                                </div>
                              );
                            })}
                            {exportValidation && (
                              <div
                                className="rounded-xl border p-3 text-xs space-y-0.5"
                                style={{
                                  background: exportValidation.valid ? T.status.success.bg : T.status.warning.bg,
                                  borderColor: exportValidation.valid ? T.status.success.border : T.status.warning.border,
                                  color: exportValidation.valid ? T.status.success.text : T.status.warning.text,
                                }}
                              >
                                <div className="font-semibold flex items-center gap-1.5">
                                  <CheckCircle2 className="h-3.5 w-3.5" />
                                  <span>Download package verified</span>
                                </div>
                                <p className="text-[11px]">
                                  Checked {exportValidation.checked_docx_count}/{exportValidation.total_cohort_count} Word sheets and Excel rows cleanly.
                                </p>
                              </div>
                            )}
                          </div>
                        </div>
                      )}

                      {(activeBatch.technical_detail || activeBatch.error) && (
                        <div
                          data-testid="technical-detail-box"
                          className="rounded-xl border p-3 text-xs space-y-1"
                          style={{ background: T.surfaceSunken, borderColor: T.border }}
                        >
                          <div className="font-semibold" style={{ color: T.textSecondary }}>
                            Technical diagnostic note ({activeBatch.error_code || "LOG"})
                          </div>
                          <p className="font-mono text-[11px] break-words" style={{ color: T.textMuted }}>
                            {activeBatch.technical_detail || activeBatch.error}
                          </p>
                        </div>
                      )}

                      <div className="space-y-3 border-t pt-5" style={{ borderColor: T.border }}>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                            Student sheets ({bankData?.total_students ?? activeBatch.total_students})
                          </h3>
                          <div className="flex flex-wrap items-center gap-2">
                            {activeBatch.divisions.length > 1 && (
                              <select
                                aria-label="Filter student sheets by class"
                                value={bankDivision}
                                onChange={(e) => {
                                  setBankPage(1);
                                  setBankDivision(e.target.value);
                                }}
                                className="rounded-lg border px-2.5 py-1.5 text-xs"
                                style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.text }}
                              >
                                <option value="">All classes</option>
                                {activeBatch.divisions.map((d) => (
                                  <option key={d.id} value={d.division_name}>
                                    {d.division_name}
                                  </option>
                                ))}
                              </select>
                            )}
                            <div className="relative">
                              <Search className="h-3.5 w-3.5 absolute left-2.5 top-2.5" style={{ color: T.textMuted }} />
                              <Input
                                value={bankSearchInput}
                                onChange={(e) => setBankSearchInput(e.target.value)}
                                placeholder="Search student or topic…"
                                aria-label="Search student or topic"
                                className="h-8 pl-8 text-xs w-48"
                              />
                            </div>
                          </div>
                        </div>

                        {bankLoading ? (
                          <div className="flex items-center gap-2 py-6 justify-center text-xs" style={{ color: T.textMuted }}>
                            <Loader2 className="h-4 w-4 animate-spin" />
                            Loading student rows…
                          </div>
                        ) : !bankData || bankData.rows.length === 0 ? (
                          <div className="text-xs py-4 text-center" style={{ color: T.textMuted }}>
                            No matching students found.
                          </div>
                        ) : (
                          <>
                            <div className="overflow-x-auto rounded-xl border" style={{ borderColor: T.border }}>
                              <table className="w-full text-left text-xs border-collapse">
                                <thead>
                                  <tr style={{ background: T.surfaceSunken, color: T.textSecondary }}>
                                    <th className="px-3 py-2 font-semibold">Student</th>
                                    <th className="px-3 py-2 font-semibold">Assigned focus</th>
                                    <th className="px-3 py-2 font-semibold text-right">Actions</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {bankData.rows.map((row, ridx) => {
                                    const dimEntries = Object.entries(row.tuple_values || {});
                                    return (
                                      <tr key={row.item_id} className="border-t" style={{ borderColor: T.border }}>
                                        <td className="px-3 py-2 font-medium whitespace-nowrap" style={{ color: T.text }}>
                                          <div>{row.student_identifier}</div>
                                          <div className="text-[10px]" style={{ color: T.textMuted }}>
                                            {row.status === "ready" ? `Ready • v${row.current_version}` : "Needs quick fix"}
                                          </div>
                                        </td>
                                        <td className="px-3 py-2" style={{ color: T.textSecondary }}>
                                          <div className="flex flex-wrap gap-1">
                                            {dimEntries.map(([dk, dv]) => (
                                              <span
                                                key={dk}
                                                className="rounded-md border px-1.5 py-0.5 text-[11px]"
                                                style={{ background: T.inputBg, borderColor: T.border }}
                                              >
                                                <strong>{dk}:</strong> {dv}
                                              </span>
                                            ))}
                                          </div>
                                        </td>
                                        <td className="px-3 py-2 text-right whitespace-nowrap">
                                          <div className="inline-flex items-center gap-1">
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="outline"
                                              data-testid={`preview-row-${ridx}`}
                                              disabled={!row.has_content}
                                              onClick={() => void openStudentPreview(row.item_id, row.current_version)}
                                            >
                                              <Eye className="h-3.5 w-3.5 mr-1" />
                                              Preview
                                            </Button>
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="ghost"
                                              disabled={!row.has_content || downloadingItemDocxId === row.item_id}
                                              onClick={() =>
                                                void handleDownloadStudentDocx(
                                                  row.item_id,
                                                  row.student_identifier,
                                                  row.current_version
                                                )
                                              }
                                              aria-label={`Download Word sheet for ${row.student_identifier}`}
                                              title="Download student Word sheet"
                                            >
                                              <Download className="h-3.5 w-3.5" />
                                            </Button>
                                          </div>
                                        </td>
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                            </div>

                            <div className="flex items-center justify-between text-xs pt-1" style={{ color: T.textMuted }}>
                              <span>
                                Page {bankData.page} of {Math.max(1, bankData.total_pages)}
                              </span>
                              <div className="flex items-center gap-1.5">
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  aria-label="Previous page"
                                  disabled={bankData.page <= 1}
                                  onClick={() => setBankPage((p) => Math.max(1, p - 1))}
                                >
                                  <ChevronLeft className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  aria-label="Next page"
                                  disabled={bankData.page >= bankData.total_pages}
                                  onClick={() => setBankPage((p) => p + 1)}
                                >
                                  <ChevronRight className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            </div>
                          </>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* BEFORE CREATING (or while Editing): Two columns on Desktop (~2/3 compact form + ~1/3 sticky live summary card) */}
        {!hasResultView && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 items-start">
            {/* Left Column (~2/3): Compact Form */}
            <div className="lg:col-span-8 min-w-0">
              <div
                className="rounded-xl border p-4 space-y-3"
                style={{ background: T.cardBg, borderColor: T.cardBorder, boxShadow: T.cardShadow }}
              >
                {/* Row 1: Course Dropdown + Previous Assignments Popover Button */}
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Label
                      htmlFor="assignment-course-select"
                      className="text-xs font-semibold flex items-center gap-1.5 shrink-0"
                      style={{ color: T.text }}
                    >
                      <BookOpen className="h-3.5 w-3.5" style={{ color: T.textAccent }} />
                      Course
                    </Label>

                    {loadingCourses ? (
                      <div className="flex flex-1 items-center gap-2 py-1.5 text-xs" style={{ color: T.textMuted }}>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        Loading your courses…
                      </div>
                    ) : courses.length === 0 ? (
                      <div
                        className="flex-1 rounded-lg border px-2.5 py-1.5 text-xs"
                        style={{
                          background: T.status.warning.bg,
                          color: T.status.warning.text,
                          borderColor: T.status.warning.border,
                        }}
                      >
                        Create a course first from <strong>New Course</strong> or <strong>Detailed Syllabus</strong>.
                      </div>
                    ) : (
                      <select
                        id="assignment-course-select"
                        value={selectedCourseId}
                        onChange={(e) => setSelectedCourseId(e.target.value)}
                        disabled={submitting || isRunningJob}
                        className="flex-1 min-w-0 h-9 rounded-lg border px-2.5 text-sm outline-none focus-visible:ring-2 transition-colors"
                        style={{
                          background: T.inputBg,
                          borderColor: T.inputBorder,
                          color: T.text,
                        }}
                      >
                        {courses.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.course_code} — {c.course_name} (Sem {c.semester})
                          </option>
                        ))}
                      </select>
                    )}

                    {/* Previous Assignments Popover Dropdown */}
                    <div ref={previousMenuRef} className="relative shrink-0">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        data-testid="previous-assignments-trigger"
                        aria-expanded={previousOpen}
                        aria-haspopup="dialog"
                        onClick={() => setPreviousOpen((v) => !v)}
                        className="h-9 px-2.5 text-xs gap-1.5 cc-pressable"
                      >
                        <FolderOpen className="h-3.5 w-3.5" style={{ color: T.textAccent }} />
                        <span>Previous assignments ({batches.length})</span>
                        <ChevronDown className="h-3.5 w-3.5" />
                      </Button>

                      {previousOpen && (
                        <div
                          role="dialog"
                          aria-label="Previous assignments"
                          data-testid="previous-assignments-list"
                          className="absolute right-0 top-full mt-1.5 z-40 w-[min(92vw,460px)] rounded-xl border p-2.5 shadow-lg cc-scale-in space-y-2"
                          style={{
                            background: T.surfaceRaised,
                            borderColor: T.cardBorder,
                            boxShadow: T.cardShadow,
                          }}
                        >
                          <div className="flex items-center justify-between px-1">
                            <span className="text-xs font-semibold" style={{ color: T.text }}>
                              Saved assignments ({batches.length})
                            </span>
                            <button
                              type="button"
                              aria-label="Close previous assignments list"
                              onClick={() => setPreviousOpen(false)}
                              className="rounded p-1 focus-visible:outline-none focus-visible:ring-2"
                              style={{ color: T.textMuted }}
                            >
                              <X className="h-3.5 w-3.5" />
                            </button>
                          </div>

                          {batches.length === 0 ? (
                            <p className="text-xs py-4 text-center" style={{ color: T.textMuted }}>
                              No saved assignments yet. Create one using the form.
                            </p>
                          ) : (
                            <div className="space-y-1.5 max-h-72 overflow-y-auto pr-0.5">
                              {batches.map((b, idx) => {
                                const isActive = activeBatch?.id === b.id;
                                const friendlySt = getFriendlyStatusLabel(b.status, undefined, b.total_students);
                                const isReadyRow = b.status === "assignments_ready";
                                const isPartRow = b.status === "assignments_partial";
                                return (
                                  <div
                                    key={b.id}
                                    data-testid={`previous-batch-${idx}`}
                                    className="rounded-lg border p-2.5 flex items-center justify-between gap-2 transition-colors"
                                    style={{
                                      background: isActive ? T.status.info.bg : T.inputBg,
                                      borderColor: isActive ? T.status.info.border : T.border,
                                    }}
                                  >
                                    <div className="min-w-0 flex-1 space-y-0.5">
                                      <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                                        {b.title}
                                      </div>
                                      <div className="text-[11px] flex flex-wrap items-center gap-x-1.5 gap-y-0.5" style={{ color: T.textMuted }}>
                                        <span>{b.course_code || b.course_name}</span>
                                        <span>•</span>
                                        <span>{b.total_students} students</span>
                                        {b.created_at && (
                                          <>
                                            <span>•</span>
                                            <span>{formatShortDate(b.created_at)}</span>
                                          </>
                                        )}
                                      </div>
                                    </div>

                                    <div className="flex items-center gap-1 shrink-0">
                                      <span
                                        className="rounded-full px-2 py-0.5 text-[10px] font-medium border"
                                        style={{
                                          background: isReadyRow ? T.status.success.bg : isPartRow ? T.status.warning.bg : T.surfaceSunken,
                                          color: isReadyRow ? T.status.success.text : isPartRow ? T.status.warning.text : T.textSecondary,
                                          borderColor: isReadyRow ? T.status.success.border : isPartRow ? T.status.warning.border : T.border,
                                        }}
                                      >
                                        {isReadyRow ? "Ready" : isPartRow ? "Needs fix" : friendlySt}
                                      </span>
                                      {(b.status === "allocation_failed" || b.status === "content_failed" || b.status === "design_failed") && (
                                        <Button
                                          type="button"
                                          size="sm"
                                          variant="outline"
                                          data-testid={`retry-batch-${idx}`}
                                          onClick={() => void handleRetryBatch(b.id)}
                                          className="h-7 px-2 text-xs"
                                        >
                                          Try again
                                        </Button>
                                      )}
                                      <Button
                                        type="button"
                                        size="sm"
                                        variant="outline"
                                        data-testid={`open-batch-${idx}`}
                                        onClick={() => void handleOpenBatch(b.id)}
                                        className="h-7 px-2 text-xs"
                                      >
                                        Open
                                      </Button>
                                      <Button
                                        type="button"
                                        size="icon"
                                        variant="ghost"
                                        data-testid={`delete-batch-${idx}`}
                                        onClick={() => void handleDeleteBatch(b.id)}
                                        aria-label={`Delete ${b.title}`}
                                        title="Delete assignment"
                                        className="h-7 w-7"
                                      >
                                        <Trash2 className="h-3.5 w-3.5" />
                                      </Button>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  </div>

                  {loadingCourseInfo && (
                    <div className="flex items-center gap-1.5 text-[11px]" style={{ color: T.textMuted }}>
                      <Loader2 className="h-3 w-3 animate-spin" />
                      <span>Loading syllabus details…</span>
                    </div>
                  )}

                  {courseInfo && courseInfo.modules_count === 0 && (
                    <div
                      className="rounded-lg border px-2.5 py-2 text-xs flex items-center gap-2"
                      style={{
                        background: T.status.warning.bg,
                        borderColor: T.status.warning.border,
                        color: T.status.warning.text,
                      }}
                    >
                      <Info className="h-3.5 w-3.5 shrink-0" />
                      <span>Add modules in Detailed Syllabus first so assignments stay grounded in your syllabus.</span>
                    </div>
                  )}
                </div>

                {/* Row 2: What kind of assignment? Compact Wrapping Chips + 1-line description below */}
                <div className="space-y-1.5 border-t pt-3" style={{ borderColor: T.border }}>
                  <Label className="text-xs font-semibold block" style={{ color: T.text }}>
                    What kind of assignment?
                  </Label>
                  <div
                    role="radiogroup"
                    aria-label="Assignment type"
                    data-testid="assignment-type-cards"
                    className="flex flex-wrap gap-1.5"
                  >
                    {typeOptions.map((tp) => {
                      const isSel = selectedTypeId === tp.id;
                      const shortChipName =
                        tp.id === "mini_project"
                          ? "Mini project"
                          : tp.id === "research_paper"
                          ? "Research paper"
                          : tp.id === "concept_map"
                          ? "Concept map"
                          : tp.label;
                      return (
                        <button
                          key={tp.id}
                          type="button"
                          role="radio"
                          aria-checked={isSel}
                          aria-label={tp.label}
                          title={tp.label}
                          data-testid={`type-card-${tp.id}`}
                          disabled={submitting || isRunningJob}
                          onClick={() => handleSelectType(tp.id)}
                          className="cc-chip-animate inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2"
                          style={{
                            background: isSel ? T.status.info.bg : T.inputBg,
                            borderColor: isSel ? T.accent : T.inputBorder,
                            color: isSel ? T.textAccent : T.text,
                          }}
                        >
                          {renderTypeChipIcon(tp.id)}
                          <span>{shortChipName}</span>
                        </button>
                      );
                    })}
                  </div>

                  <p className="text-xs" data-testid="selected-type-description" style={{ color: T.textMuted }}>
                    {activeTypeSpec.short_description}
                  </p>

                  {selectedTypeId === "other" && (
                    <div className="pt-1 flex items-center gap-2">
                      <Label htmlFor="other-type-description" className="text-xs shrink-0" style={{ color: T.textSecondary }}>
                        Format brief
                      </Label>
                      <Input
                        id="other-type-description"
                        data-testid="other-type-description-input"
                        value={otherDescription}
                        onChange={(e) => setOtherDescription(e.target.value)}
                        placeholder="e.g. Annotated code walk-through with error logs"
                        className="h-8 text-xs flex-1"
                      />
                    </div>
                  )}
                </div>

                {/* Row 3: What should it cover? (1-line default + inline split module/topic panel when Change clicked) */}
                <div className="space-y-2 border-t pt-3" style={{ borderColor: T.border }}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                      <span className="text-xs font-semibold shrink-0" style={{ color: T.text }}>
                        What should it cover?
                      </span>
                      <span className="text-xs truncate" data-testid="coverage-summary-text" style={{ color: T.textSecondary }}>
                        {coverageOneLineLabel}
                      </span>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {coverageMode === "custom" && (
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          data-testid="coverage-auto-btn"
                          disabled={submitting || isRunningJob}
                          onClick={() => {
                            setCoverageMode("auto");
                            setCoverageExpanded(false);
                            handleModuleChange(AUTO_MODULE_VALUE);
                          }}
                          className="h-7 px-2 text-xs"
                        >
                          Reset auto
                        </Button>
                      )}
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        data-testid="coverage-custom-btn"
                        aria-expanded={coverageExpanded}
                        disabled={!courseInfo || courseInfo.modules_count === 0 || submitting || isRunningJob}
                        onClick={() => {
                          if (!coverageExpanded) {
                            handleEnableCustomCoverage();
                          } else {
                            setCoverageExpanded(false);
                          }
                        }}
                        className="h-7 px-2.5 text-xs"
                      >
                        {coverageExpanded ? "Done" : "Change"}
                      </Button>
                    </div>
                  </div>

                  {coverageExpanded && (
                    <div
                      data-testid="coverage-modules-panel"
                      className="rounded-xl border p-3 space-y-2.5 cc-fade-in"
                      style={{ background: T.surfaceSunken, borderColor: T.border }}
                    >
                      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                        {/* Left: Module list */}
                        <div className="md:col-span-5 space-y-1">
                          <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: T.textMuted }}>
                            Modules
                          </div>
                          <div className="space-y-1 max-h-44 overflow-y-auto pr-0.5">
                            {(courseInfo?.modules ?? []).map((m, idx) => {
                              const mNum = Number(m.module_number ?? idx + 1);
                              const activeM = selectedModNums.includes(mNum);
                              const isViewingTopics = effectiveActiveTopicModNum === mNum;
                              return (
                                <button
                                  key={`mod-chip-${mNum}`}
                                  type="button"
                                  role="checkbox"
                                  aria-checked={activeM}
                                  data-testid={`module-chip-${mNum}`}
                                  onClick={() => handleToggleModule(mNum)}
                                  className="w-full flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs text-left transition-colors focus-visible:outline-none focus-visible:ring-2"
                                  style={{
                                    background: activeM ? T.status.info.bg : T.cardBg,
                                    borderColor: isViewingTopics ? T.accent : activeM ? T.status.info.border : T.border,
                                    color: activeM ? T.textAccent : T.text,
                                  }}
                                >
                                  <span className="truncate font-medium">
                                    Mod {mNum}: {m.title}
                                  </span>
                                  {activeM && <Check className="h-3.5 w-3.5 shrink-0" />}
                                </button>
                              );
                            })}
                          </div>
                        </div>

                        {/* Right: Topics of the selected module(s) */}
                        <div className="md:col-span-7 space-y-2">
                          {selectedModNums.length === 0 ? (
                            <p className="text-xs py-6 text-center" style={{ color: T.textMuted }}>
                              Select a module on the left to pick its topics.
                            </p>
                          ) : (
                            selectedModNums.map((mNum) => {
                              const modObj = courseInfo?.modules.find((m) => Number(m.module_number ?? 0) === mNum);
                              const modTopics = modObj?.topics ?? [];
                              if (!modObj || modTopics.length === 0) return null;
                              const checkedCount = modTopics.filter((t) => selectedTopicSet[t] !== false).length;
                              return (
                                <div key={`topics-box-${mNum}`} data-testid={`module-topics-${mNum}`} className="space-y-1.5">
                                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                    <span className="font-semibold" style={{ color: T.text }}>
                                      Mod {mNum} · {checkedCount} of {modTopics.length} topics
                                    </span>
                                    <div className="flex items-center gap-2.5">
                                      <button
                                        type="button"
                                        data-testid={`topics-all-${mNum}`}
                                        onClick={() => handleModuleTopicsBulk(mNum, true)}
                                        className="underline text-[11px] focus-visible:outline-none focus-visible:ring-2 rounded"
                                        style={{ color: T.textAccent }}
                                      >
                                        Select all
                                      </button>
                                      <button
                                        type="button"
                                        data-testid={`topics-clear-${mNum}`}
                                        onClick={() => handleModuleTopicsBulk(mNum, false)}
                                        className="underline text-[11px] focus-visible:outline-none focus-visible:ring-2 rounded"
                                        style={{ color: T.textMuted }}
                                      >
                                        Clear
                                      </button>
                                    </div>
                                  </div>
                                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 max-h-36 overflow-y-auto pr-0.5">
                                    {modTopics.map((topicName, tIdx) => {
                                      const isChk = selectedTopicSet[topicName] !== false;
                                      return (
                                        <label
                                          key={`t-${mNum}-${tIdx}`}
                                          className="flex items-center gap-2 text-xs cursor-pointer rounded-lg px-2 py-1 border"
                                          style={{
                                            background: isChk ? T.cardBg : "transparent",
                                            borderColor: isChk ? T.border : "transparent",
                                            color: T.text,
                                          }}
                                        >
                                          <input
                                            type="checkbox"
                                            data-testid={`topic-checkbox-${mNum}-${tIdx}`}
                                            checked={isChk}
                                            onChange={(e) =>
                                              setSelectedTopicSet((prev) => ({ ...prev, [topicName]: e.target.checked }))
                                            }
                                          />
                                          <span className="truncate">{topicName}</span>
                                        </label>
                                      );
                                    })}
                                  </div>
                                </div>
                              );
                            })
                          )}
                        </div>
                      </div>

                      {broadScopeWarning && (
                        <div
                          data-testid="broad-scope-warning"
                          className="rounded-lg border p-2 text-xs flex flex-wrap items-center justify-between gap-2"
                          style={{
                            background: T.status.warning.bg,
                            borderColor: T.status.warning.border,
                            color: T.status.warning.text,
                          }}
                        >
                          <div className="flex items-center gap-2 min-w-0 flex-1">
                            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                            <span>{broadScopeWarning}</span>
                          </div>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              const firstM = selectedModNums[0] ?? 1;
                              setSelectedModNums([firstM]);
                              setActiveTopicModNum(firstM);
                            }}
                            className="h-7 text-xs shrink-0"
                          >
                            Make it shorter
                          </Button>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* Row 4: Type options — inline compact row(s) */}
                {(activeTypeSpec.question_based ||
                  selectedTypeId === "research_paper" ||
                  selectedTypeId === "presentation" ||
                  selectedTypeId === "poster" ||
                  activeTypeSpec.supports_group_mode) && (
                  <div className="space-y-2 border-t pt-3" style={{ borderColor: T.border }} data-testid="customise-section">
                    {activeTypeSpec.question_based && (
                      <div className="space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="flex items-center gap-2.5">
                            <span className="text-xs font-semibold" style={{ color: T.text }}>
                              Number of {activeTypeSpec.unit_plural}
                            </span>
                            <div
                              className="inline-flex items-center rounded-lg border px-1 py-0.5 gap-1"
                              style={{ background: T.surfaceSunken, borderColor: T.border }}
                            >
                              <Button
                                type="button"
                                size="icon"
                                variant="ghost"
                                aria-label={`Decrease number of ${activeTypeSpec.unit_plural}`}
                                data-testid="qcount-minus-btn"
                                className="h-6 w-6"
                                disabled={questionCount <= (activeTypeSpec.count_range?.[0] ?? 1) || submitting}
                                onClick={() => {
                                  const next = Math.max(activeTypeSpec.count_range?.[0] ?? 1, questionCount - 1);
                                  setQuestionCount(next);
                                  setCustomQuestionMarks(null);
                                }}
                              >
                                <Minus className="h-3 w-3" />
                              </Button>
                              <span
                                data-testid="qcount-value"
                                className="w-6 text-center text-xs font-bold tabular-nums"
                                style={{ color: T.text }}
                              >
                                {questionCount}
                              </span>
                              <Button
                                type="button"
                                size="icon"
                                variant="ghost"
                                aria-label={`Increase number of ${activeTypeSpec.unit_plural}`}
                                data-testid="qcount-plus-btn"
                                className="h-6 w-6"
                                disabled={questionCount >= (activeTypeSpec.count_range?.[1] ?? 15) || submitting}
                                onClick={() => {
                                  const next = Math.min(activeTypeSpec.count_range?.[1] ?? 15, questionCount + 1);
                                  setQuestionCount(next);
                                  setCustomQuestionMarks(null);
                                }}
                              >
                                <Plus className="h-3 w-3" />
                              </Button>
                            </div>
                          </div>

                          <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer" style={{ color: T.textSecondary }}>
                            <input
                              type="checkbox"
                              data-testid="style-mix-auto-checkbox"
                              checked={styleMixAuto}
                              onChange={(e) => {
                                setStyleMixAuto(e.target.checked);
                                setCustomQuestionMarks(null);
                              }}
                            />
                            <span>Let CourseCraft decide the mix</span>
                          </label>
                        </div>

                        {!styleMixAuto && (
                          <div className="space-y-1.5 cc-fade-in" data-testid="style-chips-panel">
                            <div
                              role="group"
                              aria-label="Question style counts"
                              className="flex flex-wrap items-center gap-1.5"
                            >
                              {allowedStyles.map((st) => {
                                const cnt = Number(styleCounts[st.key]) || 0;
                                const shortStyleName =
                                  st.key === "theory"
                                    ? "Theory"
                                    : st.key === "numerical"
                                    ? "Numerical"
                                    : st.key === "derivation"
                                    ? "Derivation"
                                    : st.key === "real_world"
                                    ? "Real-World"
                                    : st.key === "application"
                                    ? "Application"
                                    : "Thought / GATE";
                                return (
                                  <div
                                    key={st.key}
                                    className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs"
                                    style={{
                                      background: cnt > 0 ? T.status.info.bg : T.surfaceSunken,
                                      borderColor: cnt > 0 ? T.accent : T.border,
                                      color: cnt > 0 ? T.textAccent : T.text,
                                    }}
                                  >
                                    <span className="font-medium pr-0.5" title={st.label}>
                                      {shortStyleName}
                                    </span>
                                    <button
                                      type="button"
                                      data-testid={`style-minus-${st.key}`}
                                      aria-label={`Decrease ${st.label}`}
                                      disabled={cnt <= 0}
                                      onClick={() => {
                                        setStyleCounts((prev) => ({ ...prev, [st.key]: Math.max(0, (prev[st.key] || 0) - 1) }));
                                        setCustomQuestionMarks(null);
                                      }}
                                      className="h-5 w-5 inline-flex items-center justify-center rounded focus-visible:outline-none focus-visible:ring-2"
                                      style={{ color: cnt <= 0 ? T.textMuted : T.text }}
                                    >
                                      <Minus className="h-3 w-3" />
                                    </button>
                                    <span
                                      data-testid={`style-count-${st.key}`}
                                      className="w-4 text-center font-bold tabular-nums"
                                    >
                                      {cnt}
                                    </span>
                                    <button
                                      type="button"
                                      data-testid={`style-plus-${st.key}`}
                                      aria-label={`Increase ${st.label}`}
                                      disabled={styleCountsTotal >= questionCount + 3}
                                      onClick={() => {
                                        setStyleCounts((prev) => ({ ...prev, [st.key]: (prev[st.key] || 0) + 1 }));
                                        setCustomQuestionMarks(null);
                                      }}
                                      className="h-5 w-5 inline-flex items-center justify-center rounded focus-visible:outline-none focus-visible:ring-2"
                                      style={{ color: styleCountsTotal >= questionCount + 3 ? T.textMuted : T.text }}
                                    >
                                      <Plus className="h-3 w-3" />
                                    </button>
                                  </div>
                                );
                              })}

                              <span
                                data-testid="style-mix-status"
                                aria-live="polite"
                                className="rounded-lg border px-2.5 py-1 text-xs font-semibold"
                                style={{
                                  background: stylePlanStatus.valid
                                    ? T.status.success.bg
                                    : stylePlanStatus.diff > 0
                                    ? T.status.warning.bg
                                    : T.status.danger.bg,
                                  color: stylePlanStatus.valid
                                    ? T.status.success.text
                                    : stylePlanStatus.diff > 0
                                    ? T.status.warning.text
                                    : T.status.danger.text,
                                  borderColor: stylePlanStatus.valid
                                    ? T.status.success.border
                                    : stylePlanStatus.diff > 0
                                    ? T.status.warning.border
                                    : T.status.danger.border,
                                }}
                              >
                                {stylePlanStatus.message}
                              </span>
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Non-question type options + Group mode in one compact row */}
                    {(selectedTypeId === "research_paper" ||
                      selectedTypeId === "presentation" ||
                      selectedTypeId === "poster" ||
                      activeTypeSpec.supports_group_mode) && (
                      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                        {selectedTypeId === "research_paper" && (
                          <div className="flex flex-wrap items-center gap-3" data-testid="type-opts-research_paper">
                            <label htmlFor="paper-pages-input" className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textSecondary }}>
                              <span className="font-medium" style={{ color: T.text }}>Pages</span>
                              <Input
                                id="paper-pages-input"
                                type="number"
                                min={2}
                                max={25}
                                value={paperPages}
                                onChange={(e) => setPaperPages(Math.max(2, Number(e.target.value) || 4))}
                                className="h-7 w-16 text-xs text-center"
                              />
                            </label>
                            <label htmlFor="paper-refs-input" className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textSecondary }}>
                              <span className="font-medium" style={{ color: T.text }}>Min references</span>
                              <Input
                                id="paper-refs-input"
                                type="number"
                                min={2}
                                max={30}
                                value={paperMinRefs}
                                onChange={(e) => setPaperMinRefs(Math.max(2, Number(e.target.value) || 6))}
                                className="h-7 w-16 text-xs text-center"
                              />
                            </label>
                          </div>
                        )}

                        {selectedTypeId === "presentation" && (
                          <div className="flex flex-wrap items-center gap-3" data-testid="type-opts-presentation">
                            <label htmlFor="pres-mins-input" className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textSecondary }}>
                              <span className="font-medium" style={{ color: T.text }}>Duration (min)</span>
                              <Input
                                id="pres-mins-input"
                                type="number"
                                min={3}
                                max={60}
                                value={presMinutes}
                                onChange={(e) => setPresMinutes(Math.max(3, Number(e.target.value) || 10))}
                                className="h-7 w-16 text-xs text-center"
                              />
                            </label>
                            <label htmlFor="pres-slides-input" className="inline-flex items-center gap-1.5 text-xs" style={{ color: T.textSecondary }}>
                              <span className="font-medium" style={{ color: T.text }}>Max slides</span>
                              <Input
                                id="pres-slides-input"
                                type="number"
                                min={3}
                                max={40}
                                value={presMaxSlides}
                                onChange={(e) => setPresMaxSlides(Math.max(3, Number(e.target.value) || 12))}
                                className="h-7 w-16 text-xs text-center"
                              />
                            </label>
                          </div>
                        )}

                        {selectedTypeId === "poster" && (
                          <div className="inline-flex items-center gap-2 text-xs" data-testid="type-opts-poster">
                            <span className="font-medium" style={{ color: T.text }}>Poster size</span>
                            {(["A3", "A2"] as const).map((sz) => (
                              <button
                                key={sz}
                                type="button"
                                aria-pressed={posterSize === sz}
                                data-testid={`poster-size-${sz}`}
                                onClick={() => setPosterSize(sz)}
                                className="rounded-lg border px-2.5 py-1 text-xs font-semibold focus-visible:outline-none focus-visible:ring-2"
                                style={{
                                  background: posterSize === sz ? T.status.info.bg : T.inputBg,
                                  borderColor: posterSize === sz ? T.accent : T.inputBorder,
                                  color: posterSize === sz ? T.textAccent : T.text,
                                }}
                              >
                                {sz}
                              </button>
                            ))}
                          </div>
                        )}

                        {activeTypeSpec.supports_group_mode && (
                          <div className="inline-flex flex-wrap items-center gap-1.5 text-xs">
                            <span className="font-medium pr-1" style={{ color: T.textSecondary }}>Work mode</span>
                            {(selectedTypeId === "research_paper" ? (["Individual", "Pair"] as const) : (["Individual", "Pair", "Group"] as const)).map((wm) => (
                              <button
                                key={wm}
                                type="button"
                                aria-pressed={workMode === wm}
                                data-testid={`work-mode-${wm.toLowerCase()}`}
                                onClick={() => setWorkMode(wm)}
                                className="rounded-lg border px-2 py-1 text-xs font-medium focus-visible:outline-none focus-visible:ring-2"
                                style={{
                                  background: workMode === wm ? T.status.info.bg : T.inputBg,
                                  borderColor: workMode === wm ? T.accent : T.border,
                                  color: workMode === wm ? T.textAccent : T.text,
                                }}
                              >
                                {wm}
                              </button>
                            ))}
                            {workMode === "Group" && (
                              <Input
                                type="number"
                                aria-label="Students per group"
                                min={2}
                                max={8}
                                value={groupSize}
                                onChange={(e) => setGroupSize(Math.max(2, Math.min(8, Number(e.target.value) || 3)))}
                                className="w-12 h-7 text-xs text-center"
                              />
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {/* Row 5: Classes inline row */}
                <div className="space-y-2 border-t pt-3" style={{ borderColor: T.border }}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold flex items-center gap-1.5" style={{ color: T.text }}>
                      <Users className="h-3.5 w-3.5" style={{ color: T.textAccent }} />
                      Classes
                    </span>
                    <span
                      data-testid="classes-total-badge"
                      className="rounded-full border px-2 py-0.5 text-[11px] font-medium"
                      style={{
                        background: divisionValidation.isValid ? T.status.info.bg : T.status.danger.bg,
                        color: divisionValidation.isValid ? T.status.info.text : T.status.danger.text,
                        borderColor: divisionValidation.isValid ? T.status.info.border : T.status.danger.border,
                      }}
                    >
                      Total: {divisionValidation.totalStudents} students
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {divisions.map((row, idx) => (
                      <div
                        key={row.key}
                        data-testid={`class-chip-${idx}`}
                        className="group inline-flex items-center gap-1 rounded-lg border px-2 py-1 focus-within:ring-2"
                        style={{ background: T.surfaceSunken, borderColor: T.border }}
                      >
                        <input
                          id={`div-name-${idx}`}
                          aria-label={`Class ${idx + 1} name`}
                          value={row.division_name}
                          disabled={submitting || isRunningJob}
                          onChange={(e) => handleDivisionChange(row.key, "division_name", e.target.value)}
                          placeholder="Div 1"
                          className="w-14 bg-transparent text-xs font-medium outline-none"
                          style={{ color: T.text }}
                        />
                        <input
                          id={`div-count-${idx}`}
                          aria-label={`Class ${idx + 1} students`}
                          type="number"
                          min={1}
                          max={MAX_BATCH_STUDENTS}
                          value={row.student_count}
                          disabled={submitting || isRunningJob}
                          onChange={(e) => handleDivisionChange(row.key, "student_count", e.target.value)}
                          placeholder="60"
                          className="w-14 rounded border px-1.5 py-0.5 text-xs text-center font-semibold outline-none tabular-nums"
                          style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.text }}
                        />
                        {divisions.length > 1 && (
                          <button
                            type="button"
                            disabled={submitting || isRunningJob}
                            onClick={() => handleRemoveDivision(row.key)}
                            aria-label={`Remove ${row.division_name || `Class ${idx + 1}`}`}
                            title="Remove class"
                            className="h-5 w-5 inline-flex items-center justify-center rounded opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 transition-opacity"
                            style={{ color: T.textMuted }}
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    ))}

                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="add-class-btn"
                      disabled={submitting || isRunningJob}
                      onClick={handleAddDivision}
                      className="h-8 px-2.5 text-xs cc-pressable"
                    >
                      <Plus className="h-3.5 w-3.5 mr-1" />
                      Add
                    </Button>
                  </div>

                  {!divisionValidation.isValid && (
                    <div
                      className="rounded-lg border px-2.5 py-1.5 text-xs space-y-0.5"
                      style={{
                        background: T.status.danger.bg,
                        borderColor: T.status.danger.border,
                        color: T.status.danger.text,
                      }}
                    >
                      {divisionValidation.errors.map((e, i) => (
                        <div key={i}>{e}</div>
                      ))}
                    </div>
                  )}

                  {largeClassWarning && divisionValidation.isValid && (
                    <div
                      data-testid="preflight-quota-warning"
                      className="rounded-lg border px-2.5 py-1.5 text-xs flex items-center gap-2"
                      style={{
                        background: T.status.warning.bg,
                        borderColor: T.status.warning.border,
                        color: T.status.warning.text,
                      }}
                    >
                      <Clock className="h-3.5 w-3.5 shrink-0" />
                      <span>
                        Large group ({divisionValidation.totalStudents} students): writing runs steadily in the background.
                      </span>
                    </div>
                  )}
                </div>

                {/* Row 6: Small Collapsed "More options" */}
                <div className="border-t pt-2.5" style={{ borderColor: T.border }}>
                  <button
                    type="button"
                    data-testid="customise-toggle-btn"
                    aria-expanded={detailsFormOpen}
                    onClick={() => setDetailsFormOpen((v) => !v)}
                    className="flex w-full items-center justify-between text-xs font-medium rounded-lg py-0.5 focus-visible:outline-none focus-visible:ring-2"
                    style={{ color: T.textSecondary }}
                  >
                    <span className="inline-flex items-center gap-2 min-w-0">
                      <span className="font-semibold whitespace-nowrap" style={{ color: T.text }}>More options</span>
                      <span className="truncate" style={{ color: T.textMuted }}>
                        ({numericTotalMarks} marks · {duration} · title &amp; dates)
                      </span>
                    </span>
                    {detailsFormOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                  </button>

                  {detailsFormOpen && (
                    <div className="space-y-3 pt-3 cc-fade-in" data-testid="more-options-panel">
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                        <div className="sm:col-span-2 space-y-1">
                          <Label htmlFor="assignment-title-input" className="text-xs" style={{ color: T.textSecondary }}>
                            Title (optional)
                          </Label>
                          <Input
                            id="assignment-title-input"
                            value={titleOverride}
                            onChange={(e) => {
                              setTitleEditedManually(true);
                              setTitleOverride(e.target.value);
                            }}
                            placeholder="Assignment on <chosen module>"
                            className="h-8 text-xs"
                          />
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="assignment-marks-input" className="text-xs" style={{ color: T.textSecondary }}>
                            Total marks
                          </Label>
                          <Input
                            id="assignment-marks-input"
                            type="number"
                            min={1}
                            max={200}
                            value={totalMarks}
                            onChange={(e) => {
                              setTotalMarks(e.target.value);
                              setCustomQuestionMarks(null);
                            }}
                            placeholder="15"
                            className="h-8 text-xs"
                          />
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                        <div className="space-y-1">
                          <Label htmlFor="assignment-duration-input" className="text-xs" style={{ color: T.textSecondary }}>
                            Time to complete
                          </Label>
                          <Input
                            id="assignment-duration-input"
                            value={duration}
                            onChange={(e) => setDuration(e.target.value)}
                            placeholder="1 week from date of issue"
                            className="h-8 text-xs"
                          />
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="assignment-issue-date" className="text-xs" style={{ color: T.textSecondary }}>
                            Issue date (optional)
                          </Label>
                          <Input
                            id="assignment-issue-date"
                            type="date"
                            value={issueDate}
                            onChange={(e) => setIssueDate(e.target.value)}
                            className="h-8 text-xs"
                          />
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="assignment-deadline-date" className="text-xs" style={{ color: T.textSecondary }}>
                            Deadline date (optional)
                          </Label>
                          <Input
                            id="assignment-deadline-date"
                            type="date"
                            value={deadlineDate}
                            onChange={(e) => setDeadlineDate(e.target.value)}
                            className="h-8 text-xs"
                          />
                        </div>
                      </div>

                      {activeTypeSpec.question_based && (
                        <div className="pt-1 space-y-1.5">
                          <div className="flex items-center justify-between text-[11px]" style={{ color: T.textSecondary }}>
                            <span>
                              Marks per {activeTypeSpec.unit_name} (sum: {effectiveQuestionMarks.reduce((a, b) => a + (Number(b) || 0), 0)}/{numericTotalMarks})
                            </span>
                            {!questionMarksValid && (
                              <span style={{ color: T.status.danger.text }}>Must sum to {numericTotalMarks}</span>
                            )}
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {effectiveQuestionMarks.map((mVal, qi) => (
                              <label key={`qm-${qi}`} className="flex items-center gap-1 text-[11px]" style={{ color: T.textMuted }}>
                                <span>Q{qi + 1}:</span>
                                <input
                                  type="number"
                                  aria-label={`Marks for item ${qi + 1}`}
                                  min={1}
                                  max={100}
                                  value={mVal}
                                  onChange={(e) => {
                                    const arr = [...effectiveQuestionMarks];
                                    arr[qi] = Math.max(1, Number(e.target.value) || 1);
                                    setCustomQuestionMarks(arr);
                                  }}
                                  className="w-12 rounded border px-1.5 py-0.5 text-xs text-center"
                                  style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.text }}
                                />
                              </label>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Right Column (~1/3 Sticky on Desktop) -> Fixed Bottom Bar on Phone (390x844) */}
            <aside
              data-testid="assignment-summary-card"
              aria-label="Assignment summary"
              className="fixed inset-x-0 bottom-0 z-30 border-t lg:static lg:inset-auto lg:z-auto lg:border-t-0 lg:col-span-4 lg:sticky lg:top-4 min-w-0"
              style={{
                background: T.surfaceRaised,
                borderColor: T.cardBorder,
              }}
            >
              <div
                className="px-3.5 py-2.5 lg:rounded-xl lg:border lg:p-4 lg:space-y-3"
                style={{
                  background: T.surfaceRaised,
                  borderColor: T.cardBorder,
                  boxShadow: T.cardShadow,
                }}
              >
                {/* Desktop Full Summary */}
                <div className="hidden lg:block space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="text-sm font-semibold" style={{ color: T.text }}>
                      Your assignment
                    </h2>
                    {activeBatch && editingForm && (
                      <button
                        type="button"
                        data-testid="back-to-results-btn"
                        onClick={() => setEditingForm(false)}
                        className="text-xs underline focus-visible:outline-none focus-visible:ring-2 rounded"
                        style={{ color: T.textAccent }}
                      >
                        Back to results
                      </button>
                    )}
                  </div>

                  <dl className="space-y-2 text-xs">
                    <div className="flex items-start justify-between gap-2">
                      <dt style={{ color: T.textMuted }}>Course</dt>
                      <dd className="font-medium text-right truncate max-w-[65%]" style={{ color: T.text }}>
                        {selectedCourseObj ? `${selectedCourseObj.course_code} — ${selectedCourseObj.course_name}` : "—"}
                      </dd>
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <dt style={{ color: T.textMuted }}>Type</dt>
                      <dd className="font-medium text-right" style={{ color: T.text }}>
                        {activeTypeSpec.label}
                        {typeSummaryExtras ? <span className="block text-[11px]" style={{ color: T.textMuted }}>{typeSummaryExtras}</span> : null}
                      </dd>
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <dt style={{ color: T.textMuted }}>Coverage</dt>
                      <dd className="font-medium text-right max-w-[65%]" style={{ color: T.text }}>
                        {coverageOneLineLabel}
                      </dd>
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <dt style={{ color: T.textMuted }}>
                        {activeTypeSpec.question_based ? "Structure" : "Marks"}
                      </dt>
                      <dd className="font-medium text-right" style={{ color: T.text }}>
                        {activeTypeSpec.question_based
                          ? `${questionCount} ${activeTypeSpec.unit_plural} · ${numericTotalMarks} marks`
                          : `${numericTotalMarks} marks`}
                      </dd>
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <dt style={{ color: T.textMuted }}>Students</dt>
                      <dd className="font-medium text-right" style={{ color: T.text }}>
                        {divisionValidation.totalStudents} ({divisions.length} {divisions.length === 1 ? "class" : "classes"})
                      </dd>
                    </div>
                    <div className="flex items-start justify-between gap-2">
                      <dt style={{ color: T.textMuted }}>Est. time</dt>
                      <dd className="font-medium text-right" style={{ color: T.text }}>
                        {estimateGenerationTime(divisionValidation.totalStudents)}
                      </dd>
                    </div>
                  </dl>

                  {derivedCosList.length > 0 && (
                    <div className="pt-1 border-t space-y-1" style={{ borderColor: T.border }}>
                      <div className="text-[11px] font-medium" style={{ color: T.textMuted }}>
                        Outcomes covered
                      </div>
                      <div className="flex flex-wrap gap-1" data-testid="summary-outcomes-chips">
                        {derivedCosList.map((co) => (
                          <span
                            key={co}
                            className="rounded-md border px-1.5 py-0.5 text-[11px] font-medium"
                            style={{
                              background: T.status.info.bg,
                              color: T.status.info.text,
                              borderColor: T.status.info.border,
                            }}
                          >
                            {co}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {createBtnBlockedReason && (
                    <div
                      className="rounded-lg border px-2.5 py-1.5 text-[11px]"
                      style={{
                        background: T.status.warning.bg,
                        borderColor: T.status.warning.border,
                        color: T.status.warning.text,
                      }}
                    >
                      {createBtnBlockedReason}
                    </div>
                  )}
                </div>

                {/* Mobile Compact Fixed Footer Row + Shared Primary Button */}
                <div className="flex items-center justify-between gap-3 lg:block">
                  <div className="min-w-0 lg:hidden">
                    <div className="text-xs font-semibold truncate" style={{ color: T.text }}>
                      {selectedCourseObj?.course_code || "Course"} · {activeTypeSpec.label}
                    </div>
                    <div className="text-[11px] truncate" style={{ color: T.textMuted }}>
                      {divisionValidation.totalStudents} students · {activeTypeSpec.question_based ? `${questionCount}Q · ` : ""}{numericTotalMarks} marks · {estimateGenerationTime(divisionValidation.totalStudents)}
                    </div>
                  </div>

                  <Button
                    type="button"
                    data-testid="create-assignments-btn"
                    disabled={!canCreate}
                    onClick={() => void handleCreateAssignments()}
                    className="h-10 px-4 lg:w-full text-xs sm:text-sm font-semibold shrink-0 cc-pressable"
                    style={{
                      background: T.accent,
                      color: T.textOnAccent,
                    }}
                  >
                    {submitting ? (
                      <>
                        <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                        Starting…
                      </>
                    ) : (
                      <>
                        <Sparkles className="h-4 w-4 mr-1.5" />
                        Create assignments
                      </>
                    )}
                  </Button>
                </div>
              </div>
            </aside>
          </div>
        )}
      </div>

      {/* Portal Student Preview Drawer (avoids transform-ancestor scroll/fixed traps) */}
      {previewOpen &&
        createPortal(
          <div
            data-testid="student-preview-drawer"
            className="fixed inset-0 z-50 flex justify-end backdrop-blur-xs bg-foreground/25 cc-fade-in"
            onClick={(e) => {
              if (e.target === e.currentTarget) closeStudentPreview();
            }}
          >
            <div
              className="h-full w-full max-w-2xl overflow-y-auto border-l flex flex-col cc-scale-in"
              style={{ background: T.cardBg, borderColor: T.cardBorder, color: T.text }}
            >
              <div
                className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b px-5 py-4"
                style={{ background: T.cardBg, borderColor: T.border }}
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium" style={{ color: T.textAccent }}>
                    {previewData?.division_name} • {previewData?.student_identifier}
                  </div>
                  <h2 className="text-sm font-semibold truncate" style={{ color: T.text }}>
                    {previewData?.content?.common?.title || activeBatch?.title || "Student assignment"}
                  </h2>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  data-testid="drawer-close-btn"
                  onClick={closeStudentPreview}
                  aria-label="Close preview"
                >
                  <X className="h-4 w-4" />
                </Button>

                {previewData && (
                  <div className="w-full flex flex-wrap items-center gap-2 pt-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-rewrite-btn"
                      disabled={regeneratingItemId === previewData.item_id}
                      onClick={() => void handleRegenerateSingleStudent(previewData.item_id)}
                    >
                      {regeneratingItemId === previewData.item_id ? (
                        <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                      ) : (
                        <RefreshCw className="h-3.5 w-3.5 mr-1" />
                      )}
                      Rewrite this assignment
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-download-docx"
                      disabled={!previewData.content || downloadingItemDocxId === previewData.item_id}
                      onClick={() =>
                        void handleDownloadStudentDocx(
                          previewData.item_id,
                          previewData.student_identifier,
                          previewData.selected_version
                        )
                      }
                    >
                      {downloadingItemDocxId === previewData.item_id ? (
                        <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                      ) : (
                        <Download className="h-3.5 w-3.5 mr-1" />
                      )}
                      Download Word
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      data-testid="drawer-download-pdf"
                      disabled={!previewData.content || downloadingItemPdfId === previewData.item_id}
                      onClick={() =>
                        void handleDownloadStudentPdf(
                          previewData.item_id,
                          previewData.student_identifier,
                          previewData.selected_version
                        )
                      }
                    >
                      {downloadingItemPdfId === previewData.item_id ? (
                        <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                      ) : (
                        <FileText className="h-3.5 w-3.5 mr-1" />
                      )}
                      Download PDF
                    </Button>
                  </div>
                )}
              </div>

              <div className="p-6 space-y-5 text-xs leading-relaxed">
                {previewLoading ? (
                  <div className="flex items-center justify-center gap-2 py-12" style={{ color: T.textMuted }}>
                    <Loader2 className="h-5 w-5 animate-spin" />
                    Loading student sheet…
                  </div>
                ) : !previewData?.content ? (
                  <div className="py-8 text-center" style={{ color: T.textMuted }}>
                    No content available yet for this student.
                  </div>
                ) : (
                  <>
                    <div className="rounded-xl border p-4 space-y-2" style={{ background: T.inputBg, borderColor: T.border }}>
                      <div className="font-semibold" style={{ color: T.text }}>
                        Your assigned focus
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {(previewData.content.personal.personalised_parameters ?? []).map((p) => (
                          <div key={p.dimension} className="rounded-lg border px-2.5 py-1.5" style={{ borderColor: T.border }}>
                            <div className="text-[10px] font-semibold" style={{ color: T.textMuted }}>
                              {p.dimension}
                            </div>
                            <div className="font-medium" style={{ color: T.text }}>
                              {p.value}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                        Problem context
                      </h3>
                      <p style={{ color: T.text }}>{previewData.content.personal.scenario}</p>
                    </div>

                    <div className="space-y-3">
                      <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                        Tasks ({previewData.content.common.total_marks} marks)
                      </h3>
                      {previewData.content.personal.tasks.map((t, ti) => (
                        <div key={`${t.requirement_name}-${ti}`} className="rounded-xl border p-3.5 space-y-1.5" style={{ borderColor: T.border }}>
                          <div className="flex items-center justify-between font-semibold" style={{ color: T.text }}>
                            <span>
                              {ti + 1}. {t.requirement_name}
                            </span>
                            <span>{t.marks} marks</span>
                          </div>
                          <p style={{ color: T.textSecondary }}>{t.task_text}</p>
                          {t.sub_questions?.length > 0 && (
                            <ul className="list-disc pl-5 space-y-0.5" style={{ color: T.textMuted }}>
                              {t.sub_questions.map((sq, si) => (
                                <li key={si}>{sq}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ))}
                    </div>

                    {previewData.content.common.verified_references?.length > 0 && (
                      <div className="space-y-1.5 border-t pt-4" style={{ borderColor: T.border }}>
                        <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textSecondary }}>
                          Course references
                        </h3>
                        {previewData.content.common.verified_references.map((ref, ri) => (
                          <div key={ri} className="flex items-center gap-1.5" style={{ color: T.textSecondary }}>
                            <span>{ri + 1}. {ref.title}</span>
                            {ref.url && (
                              <a href={ref.url} target="_blank" rel="noreferrer" className="inline-flex items-center underline" style={{ color: T.textAccent }}>
                                <ExternalLink className="h-3 w-3 ml-1" />
                              </a>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
