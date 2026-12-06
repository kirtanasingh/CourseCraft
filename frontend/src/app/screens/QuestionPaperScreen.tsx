import React, { useState, useEffect, useRef } from "react";
import { useSearchParams } from "react-router";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { SavedPapersTable } from "../components/SavedPapersTable";
import {
  FileQuestion,
  Upload,
  BookOpen,
  FileText,
  Trash2,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  Download,
  Save,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Edit2,
  FileCheck,
  Loader2,
  Plus,
  RefreshCw,
  ArrowRight,
  ArrowLeft,
  Layers,
  FileUp,
  AlertCircle,
  HelpCircle,
  X,
  Sliders,
  Check,
  Info,
  RotateCcw,
  Search,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import {
  coursesApi,
  questionPaperApi,
  structureApi,
  ReferenceMaterialItem,
  QuestionItem,
  AnalysisJobResponse,
  AnalysisSummary,
  AnalysisSummaryModule,
} from "../lib/api";

type WorkflowStage = "upload" | "details" | "weightage" | "skeleton" | "questions";

interface UploadedFileItem {
  id: string;
  material_id?: string;
  file?: File;
  name: string;
  size: number;
  type: string;
  status: "queued" | "extracting" | "ocr" | "analyzing" | "complete" | "ready" | "partial" | "failed" | "error" | "stalled" | "cancelled";
  progress: number;
  scanned_pages?: number[];
  error_message?: string;
  total_items?: number;
  processed_items?: number;
  eta_seconds?: number | null;
  stage_message?: string | null;
  partial_modules?: any[];
  analysis_details?: {
    pages_read?: number;
    text_layer_pages?: number;
    ocr_pages?: number;
    unreadable_pages?: number;
    chars_extracted?: number;
    chunks_count?: number;
    detected_modules?: any[];
  };
}

interface PaperDetails {
  exam_type: string;
  subject: string;
  course_code: string;
  semester: string;
  department: string;
  exam_date: string;
  duration: string;
  total_marks: number;
}

interface ModuleConfigItem {
  id: string;
  name: string;
  target_marks: number;
  topics: string[];
}

interface SubQuestionConfigItem {
  sub_letter: string;
  marks: number;
  module_id: string;
  module_no?: string;
  module?: string;
  topic?: string;
  question_type?: string;
  custom_question_type?: string;
  co_mapped?: string;
  bloom_level?: string;
  category?: string;
}

interface QuestionConfigItem {
  question_number: number;
  attempt_rule: "attempt_all" | "solve_any";
  num_attempt?: number;
  choice_rule?: string;
  marks_per_subquestion?: number;
  sub_questions: SubQuestionConfigItem[];
}

const MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024; // 50 MB
const MAX_FILES_COUNT = 10;
const ALLOWED_EXTS = [".pdf", ".pptx", ".ppt"];

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function QuestionPaperScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const [courses, setCourses] = useState<any[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>(searchParams.get("course") || "");

  // Workflow Stage
  const [currentStage, setCurrentStage] = useState<WorkflowStage>("upload");
  const [sessionId, setSessionId] = useState<string>(() => crypto.randomUUID());

  // Stage 1: Upload state
  const [fileList, setFileList] = useState<UploadedFileItem[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisProgress, setAnalysisProgress] = useState(0);
  const [analysisMessage, setAnalysisMessage] = useState("");
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [jobStalled, setJobStalled] = useState(false);
  const [jobCancelled, setJobCancelled] = useState(false);
  const [canContinuePartial, setCanContinuePartial] = useState(false);
  const [jobEtaSeconds, setJobEtaSeconds] = useState<number | null>(null);
  const pollingRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Stage 1 Analysis Results
  const [analysisSummary, setAnalysisSummary] = useState<AnalysisSummary | null>(null);
  const [modulesConfirmed, setModulesConfirmed] = useState<boolean>(false);

  // Stage 2: Paper Details
  const [paperDetails, setPaperDetails] = useState<PaperDetails>({
    exam_type: "MSE-2",
    subject: "Distributed Cloud Systems",
    course_code: "CS701",
    semester: "VII",
    department: "INFT",
    exam_date: "05/10/2026",
    duration: "45 min",
    total_marks: 20,
  });
  const [detailsError, setDetailsError] = useState<string | null>(null);
  const [autoFilledFields, setAutoFilledFields] = useState<Record<string, boolean>>({});
  const [examDefaults, setExamDefaults] = useState<Record<string, { total_marks: number; duration: string }>>({
    "MSE-1": { total_marks: 20, duration: "45 min" },
    "MSE-2": { total_marks: 20, duration: "45 min" },
    "ESE": { total_marks: 60, duration: "2 hours" },
    "ISE": { total_marks: 20, duration: "45 min" },
    "Re-exam": { total_marks: 60, duration: "2 hours" },
  });
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupMessage, setLookupMessage] = useState<string | null>(null);
  const [topicMismatch, setTopicMismatch] = useState<{
    mismatch: boolean;
    severity: string;
    message: string;
    detected_subject_hint: string;
  } | null>(null);

  // Stage 3: Modules & Weightage
  const [modulesConfig, setModulesConfig] = useState<ModuleConfigItem[]>([
    { id: "1", name: "Module 1: Cloud Architecture Fundamentals", target_marks: 10, topics: ["Virtualization Models", "Hypervisors", "Containerization"] },
    { id: "2", name: "Module 2: Distributed Consensus & Coordination", target_marks: 10, topics: ["Paxos", "Raft Consensus", "Vector Clocks"] },
  ]);

  // Stage 4: Skeleton Builder & Question Mapping
  const [questionsConfig, setQuestionsConfig] = useState<QuestionConfigItem[]>([
    {
      question_number: 1,
      attempt_rule: "solve_any",
      num_attempt: 2,
      choice_rule: "Solve any two (5 marks each)",
      marks_per_subquestion: 5,
      sub_questions: [
        { sub_letter: "A", marks: 5, module_id: "1", topic: "Virtualization Models", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
        { sub_letter: "B", marks: 5, module_id: "1", topic: "Hypervisors", co_mapped: "CO1", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
        { sub_letter: "C", marks: 5, module_id: "2", topic: "Paxos", co_mapped: "CO2", bloom_level: "Apply", category: "30% GATE / Thought Provoking" },
      ],
    },
    {
      question_number: 2,
      attempt_rule: "solve_any",
      num_attempt: 1,
      choice_rule: "Solve any one (10 marks each)",
      marks_per_subquestion: 10,
      sub_questions: [
        { sub_letter: "A", marks: 10, module_id: "2", topic: "Raft Consensus", co_mapped: "CO2", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
        { sub_letter: "B", marks: 10, module_id: "2", topic: "Vector Clocks", co_mapped: "CO2", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
      ],
    },
  ]);
  const [savingSettings, setSavingSettings] = useState(false);

  // Stage 5: Generated Questions & Export
  const [activePaperId, setActivePaperId] = useState<string | null>(null);
  const [savedPapers, setSavedPapers] = useState<any[]>([]);
  const [loadingPapers, setLoadingPapers] = useState(false);
  const [bundleExportTarget, setBundleExportTarget] = useState<string | null>(null);
  const [auditExportTarget, setAuditExportTarget] = useState<string | null>(null);
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [paperStatus, setPaperStatus] = useState<string>("draft");
  const [generating, setGenerating] = useState(false);
  const [generationJobId, setGenerationJobId] = useState<string | null>(null);
  const [generationProgress, setGenerationProgress] = useState<number>(0);
  const [generationMessage, setGenerationMessage] = useState<string>("");
  const [generationStepLabel, setGenerationStepLabel] = useState<string>("");
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [moduleQuestionTypes, setModuleQuestionTypes] = useState<Record<string, string[]>>({});
  const inFlightModuleTypesRef = useRef<Set<string>>(new Set());
  const [regeneratingQuestionId, setRegeneratingQuestionId] = useState<string | null>(null);
  const [approvingQuestionId, setApprovingQuestionId] = useState<string | null>(null);
  const [approvingAll, setApprovingAll] = useState<boolean>(false);
  const [expandedAnswer, setExpandedAnswer] = useState<Record<string, boolean>>({});
  const [editingQuestionId, setEditingQuestionId] = useState<string | null>(null);
  const [editText, setEditText] = useState<string>("");
  const generationPollingRef = useRef<any>(null);

  // Modals & Invalidation
  const [invalidationModal, setInvalidationModal] = useState<{
    isOpen: boolean;
    title: string;
    message: string;
    affectedItems: string[];
    onConfirm: () => void;
  }>({
    isOpen: false,
    title: "",
    message: "",
    affectedItems: [],
    onConfirm: () => {},
  });

  const [weightageWarningModal, setWeightageWarningModal] = useState<{
    isOpen: boolean;
    targetVsActual: Array<{
      module_id: string;
      module_name: string;
      target_marks: number;
      actual_marks: number;
      deviation_pct: number;
    }>;
    approvedOverride: boolean;
  }>({
    isOpen: false,
    targetVsActual: [],
    approvedOverride: false,
  });

  const [downloadModal, setDownloadModal] = useState<{
    isOpen: boolean;
    unapprovedSlots: string[];
  }>({
    isOpen: false,
    unapprovedSlots: [],
  });

  // Course outcome choices from syllabus
  const [courseOutcomes, setCourseOutcomes] = useState<string[]>(["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"]);

  // Load courses on mount
  useEffect(() => {
    coursesApi.list().then((res) => {
      setCourses(res);
      if (!selectedCourseId && res.length > 0) setSelectedCourseId(res[0].id);
    }).catch(console.error);
  }, []);

  const toDateInputValue = (raw: string): string => {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
    const dmy = s.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
    if (dmy) return `${dmy[3]}-${dmy[2]}-${dmy[1]}`;
    return "";
  };

  const fromDateInputValue = (iso: string): string => {
    const m = String(iso || "").trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
    return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
  };

  const runTopicMismatchCheck = async (courseId: string, summaryOverride?: AnalysisSummary | null) => {
    if (!courseId) return;
    try {
      const summary = summaryOverride ?? analysisSummary;
      const uploadedTopics: string[] = [];
      const uploadedFilenames: string[] = fileList.map((f) => f.name).filter(Boolean);
      if (summary?.modules) {
        summary.modules.forEach((m) => {
          if (m.title) uploadedTopics.push(m.title);
          (m.topics || []).forEach((t) => uploadedTopics.push(t));
        });
      }
      const res = await questionPaperApi.checkTopicMismatch(courseId, {
        session_id: sessionId,
        uploaded_topics: uploadedTopics,
        uploaded_filenames: uploadedFilenames,
      });
      setTopicMismatch(res?.mismatch ? res : null);
    } catch {
      setTopicMismatch(null);
    }
  };

  const applyCourseAutofill = async (courseId: string, examType = paperDetails.exam_type) => {
    if (!courseId) return;
    try {
      const info = await questionPaperApi.getAutofillDetails(courseId, examType);
      if (info.exam_defaults) {
        setExamDefaults(info.exam_defaults);
      }
      setPaperDetails((prev) => ({
        ...prev,
        subject: info.subject || prev.subject,
        course_code: info.course_code || prev.course_code,
        semester: info.semester || prev.semester,
        department: user?.department || info.department || prev.department,
        total_marks: info.total_marks || prev.total_marks,
        duration: info.duration || prev.duration,
      }));
      setAutoFilledFields({
        subject: Boolean(info.subject),
        course_code: Boolean(info.course_code),
        semester: Boolean(info.semester),
        department: Boolean(user?.department || info.department),
        total_marks: true,
        duration: true,
      });
      setLookupMessage(null);
    } catch {
      const currentCourse = courses.find((c) => c.id === courseId);
      if (currentCourse) {
        setPaperDetails((prev) => ({
          ...prev,
          subject: currentCourse.course_name || prev.subject,
          course_code: currentCourse.course_code || currentCourse.code || prev.course_code,
          semester: currentCourse.semester || prev.semester,
          department: user?.department || currentCourse.department || currentCourse.program || prev.department,
        }));
        setAutoFilledFields({
          subject: Boolean(currentCourse.course_name),
          course_code: Boolean(currentCourse.course_code || currentCourse.code),
          semester: Boolean(currentCourse.semester),
          department: Boolean(user?.department || currentCourse.department || currentCourse.program),
        });
      }
    }
  };

  const handleLookupCodeInStructure = async () => {
    const code = (paperDetails.course_code || "").trim();
    if (!code) {
      toast.error("Enter a course code first");
      return;
    }
    setLookupLoading(true);
    setLookupMessage(null);
    try {
      const res = await structureApi.lookupByCode(code);
      if (res.found && res.course) {
        if (res.exam_defaults) setExamDefaults(res.exam_defaults);
        const ex = res.exam_defaults?.[paperDetails.exam_type];
        setPaperDetails((prev) => ({
          ...prev,
          subject: res.course?.title || prev.subject,
          course_code: res.course?.code || code.toUpperCase(),
          semester: res.course?.preferred_semester != null ? String(res.course.preferred_semester) : prev.semester,
          department: user?.department || prev.department,
          total_marks: ex?.total_marks ?? prev.total_marks,
          duration: ex?.duration ?? prev.duration,
        }));
        setAutoFilledFields({
          subject: Boolean(res.course.title),
          course_code: true,
          semester: res.course.preferred_semester != null,
          department: Boolean(user?.department),
          total_marks: Boolean(ex?.total_marks),
          duration: Boolean(ex?.duration),
        });
        setLookupMessage(`Filled from cached Programme Structure (${res.course.code}: ${res.course.title}).`);
        toast.success(`Matched ${res.course.code} in structure index`);
      } else {
        setLookupMessage("No matching course in cached Programme Structure index; manual entry kept.");
      }
    } catch (err: any) {
      setLookupMessage("Lookup unavailable; manual entry kept.");
    } finally {
      setLookupLoading(false);
    }
  };

  // When selectedCourseId changes, load draft, active paper & saved papers list
  useEffect(() => {
    if (!selectedCourseId) return;
    setSearchParams({ course: selectedCourseId });
    setActivePaperId(null);
    void applyCourseAutofill(selectedCourseId, paperDetails.exam_type);
    loadCoursePaper();
    loadSavedPapersList();
    loadWorkflowDraft();
    void runTopicMismatchCheck(selectedCourseId);
  }, [selectedCourseId, courses]);

  // Clean up polling on unmount
  useEffect(() => {
    return () => {
      if (pollingRef.current) clearInterval(pollingRef.current);
      if (generationPollingRef.current) clearTimeout(generationPollingRef.current);
    };
  }, []);

  const fetchQuestionTypesForModule = async (moduleId: string, moduleName?: string) => {
    if (!selectedCourseId || !moduleId || moduleQuestionTypes[moduleId]) return;
    const inflightKey = `${selectedCourseId}:${moduleId}:${moduleName || ""}`;
    if (inFlightModuleTypesRef.current.has(inflightKey)) return;
    inFlightModuleTypesRef.current.add(inflightKey);
    try {
      const res = await questionPaperApi.getModuleQuestionTypes(
        selectedCourseId,
        moduleId,
        moduleName,
        sessionId
      );
      if (res?.question_types) {
        setModuleQuestionTypes((prev) => ({
          ...prev,
          [moduleId]: res.question_types,
        }));
      }
    } catch (err) {
      console.warn("Could not load question types for module", moduleId, err);
    } finally {
      inFlightModuleTypesRef.current.delete(inflightKey);
    }
  };

  useEffect(() => {
    if (currentStage === "skeleton" && selectedCourseId && modulesConfig.length > 0) {
      modulesConfig.forEach((m) => {
        if (m.id && !moduleQuestionTypes[m.id]) {
          fetchQuestionTypesForModule(m.id, m.name);
        }
      });
    }
  }, [currentStage, selectedCourseId, modulesConfig]);

  const applyLoadedPaper = (p: any) => {
    if (!p) return;
    if (p.id) setActivePaperId(p.id);
    if (p.structure_settings?.paper_details) {
      setPaperDetails((prev) => ({ ...prev, ...p.structure_settings.paper_details }));
    } else {
      setPaperDetails((prev) => ({
        ...prev,
        exam_type: p.exam_type || prev.exam_type,
        exam_date: p.exam_date || prev.exam_date,
        duration: p.duration || prev.duration,
        total_marks: p.total_marks || prev.total_marks,
      }));
    }
    if (p.structure_settings?.modules_config?.length > 0) {
      setModulesConfig(p.structure_settings.modules_config);
    }
    if (p.structure_settings?.questions_config?.length > 0) {
      const firstModId = p.structure_settings?.modules_config?.[0]?.id || "1";
      const normalized = p.structure_settings.questions_config.map((q: any) => ({
        ...q,
        attempt_rule: q.attempt_rule || (q.choice_rule?.toLowerCase().includes("any") || q.choice_rule?.toLowerCase().includes("either") ? "solve_any" : "attempt_all"),
        sub_questions: (q.sub_questions || []).map((sq: any) => ({
          ...sq,
          marks: Number(sq.marks) || 0,
          module_id: String(sq.module_id || sq.module_no || sq.module || firstModId),
        })),
      }));
      setQuestionsConfig(normalized);
    }
    if (p.questions?.length > 0) {
      setQuestions(p.questions);
      setPaperStatus(p.status || "generated");
    } else {
      setQuestions([]);
      setPaperStatus(p.status || "draft");
    }
  };

  const loadSavedPapersList = async () => {
    if (!selectedCourseId) return;
    setLoadingPapers(true);
    try {
      const list = await questionPaperApi.listSavedPapers(selectedCourseId);
      setSavedPapers(Array.isArray(list) ? list : []);
    } catch (e) {
      console.error("Error loading saved papers list:", e);
    } finally {
      setLoadingPapers(false);
    }
  };

  const handleOpenSavedPaper = async (paperId: string) => {
    try {
      const p = await questionPaperApi.getPaperById(paperId);
      applyLoadedPaper(p);
      setCurrentStage("questions");
      toast.success(`Loaded ${p.title || "paper"} (v${p.version || 1})`);
    } catch (err: any) {
      toast.error("Could not load paper", { description: err.message });
    }
  };

  // Load existing saved paper
  const loadCoursePaper = async () => {
    try {
      const p = await questionPaperApi.getPaper(selectedCourseId, paperDetails.exam_type);
      if (p) {
        applyLoadedPaper(p);
      }
    } catch (e) {
      console.error("Error loading paper:", e);
    }
  };

  // Load persisted workflow draft
  const loadWorkflowDraft = async () => {
    try {
      const draft = await questionPaperApi.getWorkflowDraft(selectedCourseId);
      if (draft && draft.exists) {
        if (draft.session_id) setSessionId(draft.session_id);
        if (draft.uploaded_files && draft.uploaded_files.length > 0) {
          setFileList(
            draft.uploaded_files.map((f: any) => ({
              id: f.id,
              name: f.filename || f.name,
              size: f.file_size || 0,
              type: f.file_type || "textbook",
              status: "complete",
              progress: 100,
            }))
          );
        }
        if (draft.analysis_summary?.modules?.length) {
          setAnalysisSummary(draft.analysis_summary);
          setModulesConfirmed(true);
        } else if (draft.uploaded_files && draft.uploaded_files.length > 0) {
          setModulesConfirmed(true);
        }
        if (draft.blueprint_config) {
          const bp = draft.blueprint_config;
          if (bp.paper_details) {
            setPaperDetails((prev) => ({ ...prev, ...bp.paper_details }));
          } else {
            setPaperDetails((prev) => ({
              ...prev,
              exam_type: bp.exam_type || prev.exam_type,
              exam_date: bp.exam_date || prev.exam_date,
              duration: bp.duration || prev.duration,
              total_marks: bp.total_marks || prev.total_marks,
            }));
          }
          if (bp.modules_config?.length > 0) {
            setModulesConfig(bp.modules_config);
          }
          if (bp.questions_config?.length > 0) {
            const firstModId = bp.modules_config?.[0]?.id || "1";
            const normalized = bp.questions_config.map((q: any) => ({
              ...q,
              attempt_rule: q.attempt_rule || (q.choice_rule?.toLowerCase().includes("any") || q.choice_rule?.toLowerCase().includes("either") ? "solve_any" : "attempt_all"),
              sub_questions: (q.sub_questions || []).map((sq: any) => ({
                ...sq,
                marks: Number(sq.marks) || 0,
                module_id: String(sq.module_id || sq.module_no || sq.module || firstModId),
              })),
            }));
            setQuestionsConfig(normalized);
          }
        }
        if (draft.current_stage) {
          // Map legacy stages if necessary
          let st = draft.current_stage as WorkflowStage;
          if ((st as any) === "summary") st = "weightage";
          if ((st as any) === "blueprint") st = "skeleton";
          setCurrentStage(st);
        }
      }
    } catch (e) {
      console.error("Error loading workflow draft:", e);
    }
  };

  // Persist workflow draft helper
  const persistDraft = async (stage: WorkflowStage, summaryOverride?: any) => {
    if (!selectedCourseId) return;
    try {
      await questionPaperApi.saveWorkflowDraft(selectedCourseId, {
        current_stage: stage,
        session_id: sessionId,
        uploaded_files: fileList.map((f) => ({
          id: f.id,
          filename: f.name,
          file_type: f.type,
          file_size: f.size,
        })),
        analysis_summary: summaryOverride || analysisSummary,
        blueprint_config: {
          paper_details: paperDetails,
          modules_config: modulesConfig,
          questions_config: questionsConfig,
          exam_type: paperDetails.exam_type,
          exam_date: paperDetails.exam_date,
          duration: paperDetails.duration,
          total_marks: paperDetails.total_marks,
        },
      });
    } catch (e) {
      console.error("Could not persist draft:", e);
    }
  };

  // File validation and addition
  const handleFilesSelected = (newFiles: FileList | null) => {
    if (!newFiles || newFiles.length === 0) return;
    setUploadError(null);

    const incoming: UploadedFileItem[] = [];
    const existingCount = fileList.length;

    if (existingCount + newFiles.length > MAX_FILES_COUNT) {
      setUploadError(`Maximum ${MAX_FILES_COUNT} files allowed. You already have ${existingCount} file(s).`);
      toast.error(`Maximum ${MAX_FILES_COUNT} files allowed per upload session.`);
      return;
    }

    for (let i = 0; i < newFiles.length; i++) {
      const f = newFiles[i];
      const ext = "." + f.name.split(".").pop()?.toLowerCase();

      // Validate file extension
      if (!ALLOWED_EXTS.includes(ext)) {
        setUploadError(`File '${f.name}' has unsupported format. Only PDF and PPT/PPTX files are allowed.`);
        toast.error(`Unsupported format: ${f.name}`);
        return;
      }

      // Validate file size (50 MB)
      if (f.size > MAX_FILE_SIZE_BYTES) {
        setUploadError(`File '${f.name}' exceeds the 50 MB limit (${formatFileSize(f.size)}).`);
        toast.error(`File too large: ${f.name} exceeds 50 MB.`);
        return;
      }

      incoming.push({
        id: crypto.randomUUID(),
        file: f,
        name: f.name,
        size: f.size,
        type: ext === ".pdf" ? "textbook" : "slides",
        status: "queued",
        progress: 0,
      });
    }

    setFileList((prev) => [...prev, ...incoming]);
    toast.success(`Added ${incoming.length} file(s). Click 'Start Analysis' to process.`);
  };

  const handleRemoveFile = (id: string) => {
    setFileList((prev) => prev.filter((f) => f.id !== id));
    setUploadError(null);
  };

  // Trigger background analysis job
  const handleStartAnalysis = async () => {
    if (!selectedCourseId || fileList.length === 0) return;

    const filesToUpload = fileList.filter((f) => f.file).map((f) => f.file as File);
    if (filesToUpload.length === 0 && fileList.every((f) => f.status === "complete" || f.status === "ready" || f.status === "partial")) {
      toast.info("All files are already analyzed.");
      return;
    }

    setModulesConfirmed(false);
    setAnalyzing(true);
    setJobStalled(false);
    setJobCancelled(false);
    setCanContinuePartial(false);
    setJobEtaSeconds(null);
    setAnalysisProgress(2);
    setAnalysisMessage("Uploading reference materials to analysis queue...");
    setUploadError(null);

    try {
      const res = await questionPaperApi.analyzeMaterials(selectedCourseId, filesToUpload, sessionId);
      setActiveJobId(res.job_id);
      toast.success("Analysis started in background");
      startPollingJob(res.job_id);
    } catch (err: any) {
      setAnalyzing(false);
      const errMsg = err?.message || "Failed to initiate background analysis.";
      setUploadError(errMsg);
      setFileList((prev) => prev.map((pf) => ({ ...pf, status: "failed", error_message: errMsg })));
      toast.error("Analysis initiation failed", { description: errMsg });
    }
  };

  const applyCompletedSummary = (summary?: AnalysisSummary | null) => {
    if (!summary) return;
    setAnalysisSummary(summary);
    if (summary.modules?.length > 0) {
      const detectedMods: ModuleConfigItem[] = summary.modules.map((m, idx) => ({
        id: String(m.module_number || idx + 1),
        name: m.title || `Module ${m.module_number || idx + 1}`,
        target_marks: 0,
        topics: m.topics || [],
      }));
      const count = detectedMods.length;
      const base = Math.floor(paperDetails.total_marks / count);
      const rem = paperDetails.total_marks % count;
      detectedMods.forEach((dm, i) => {
        dm.target_marks = base + (i < rem ? 1 : 0);
      });
      setModulesConfig(detectedMods);
    }
    persistDraft("upload", summary);
  };

  const handleCancelAnalysis = async () => {
    if (!activeJobId) return;
    try {
      if (pollingRef.current) clearInterval(pollingRef.current);
      const job = await questionPaperApi.cancelAnalysisJob(activeJobId);
      setAnalyzing(false);
      setJobStalled(false);
      setJobCancelled(true);
      setCanContinuePartial(Boolean(job.can_continue_partial));
      setAnalysisMessage(job.current_message || "Extraction cancelled.");
      setFileList((prev) =>
        prev.map((pf) => {
          const matched = job.files?.find((jf) => jf.filename === pf.name);
          return matched ? { ...pf, status: matched.status, stage_message: matched.stage_message } : { ...pf, status: "cancelled" };
        })
      );
      toast.info("Extraction cancelled.");
    } catch (err: any) {
      toast.error("Could not cancel job", { description: err?.message });
    }
  };

  const handleContinueWithPartial = async () => {
    if (!activeJobId) return;
    try {
      if (pollingRef.current) clearInterval(pollingRef.current);
      const job = await questionPaperApi.continuePartialAnalysisJob(activeJobId);
      setAnalyzing(false);
      setJobStalled(false);
      setJobCancelled(false);
      applyCompletedSummary(job.analysis_summary);
      setFileList((prev) =>
        prev.map((pf) => {
          const matched = job.files?.find((jf) => jf.filename === pf.name);
          if (!matched) return pf;
          return {
            ...pf,
            status: matched.status,
            progress: 100,
            scanned_pages: matched.scanned_pages,
            error_message: matched.error_message,
            total_items: matched.total_items,
            processed_items: matched.processed_items,
            analysis_details: matched.analysis_details || pf.analysis_details,
          };
        })
      );
      toast.success("Continuing with extracted pages.");
    } catch (err: any) {
      toast.error("Could not finalize partial pages", { description: err?.message });
    }
  };

  const handleRetryAnalysis = async (materialId?: string) => {
    setUploadError(null);
    setJobStalled(false);
    setJobCancelled(false);
    try {
      if (materialId) {
        const res = await questionPaperApi.retryMaterial(materialId);
        setModulesConfirmed(false);
        setAnalyzing(true);
        setActiveJobId(res.job_id);
        setAnalysisProgress(2);
        setAnalysisMessage("Retrying extraction...");
        toast.info("Retrying file extraction...");
        startPollingJob(res.job_id);
        return;
      }
      if (activeJobId) {
        const res = await questionPaperApi.retryAnalysisJob(activeJobId);
        setModulesConfirmed(false);
        setAnalyzing(true);
        setActiveJobId(res.job_id);
        setAnalysisProgress(2);
        setAnalysisMessage("Retrying extraction job...");
        toast.info("Retrying extraction job...");
        startPollingJob(res.job_id);
        return;
      }
      await handleStartAnalysis();
    } catch (err: any) {
      if (fileList.some((f) => f.file)) {
        await handleStartAnalysis();
        return;
      }
      const msg = err?.message || "Retry failed.";
      setUploadError(msg);
      toast.error("Retry failed", { description: msg });
    }
  };

  const startPollingJob = (jobId: string) => {
    if (pollingRef.current) clearInterval(pollingRef.current);

    pollingRef.current = setInterval(async () => {
      try {
        const job = await questionPaperApi.getJobStatus(jobId);
        setAnalysisProgress(job.progress);
        setAnalysisMessage(job.current_message || "Analyzing documents...");
        setJobEtaSeconds(job.eta_seconds ?? null);
        setCanContinuePartial(Boolean(job.can_continue_partial));
        setJobStalled(job.status === "stalled" || Boolean(job.stalled));

        if (job.files && job.files.length > 0) {
          setFileList((prev) =>
            prev.map((pf) => {
              const matched = job.files.find((jf) => jf.filename === pf.name || jf.file_id === pf.material_id);
              if (matched) {
                return {
                  ...pf,
                  id: matched.file_id || pf.id,
                  material_id: matched.file_id,
                  status: matched.status,
                  progress: matched.progress,
                  scanned_pages: matched.scanned_pages,
                  error_message: matched.error_message,
                  total_items: matched.total_items,
                  processed_items: matched.processed_items,
                  eta_seconds: matched.eta_seconds,
                  stage_message: matched.stage_message,
                  partial_modules: matched.partial_modules,
                  analysis_details: matched.analysis_details || pf.analysis_details,
                };
              }
              return pf;
            })
          );
        }

        if (job.status === "complete" || job.status === "partial" || (job.status as string) === "completed") {
          clearInterval(pollingRef.current!);
          setAnalyzing(false);
          setJobStalled(false);
          applyCompletedSummary(job.analysis_summary);

          if (job.status === "partial") {
            toast.warning("Analysis complete with warnings", {
              description: job.current_message || "Some pages could not be fully analyzed.",
            });
          } else {
            toast.success(job.current_message || "All reference materials analyzed successfully!");
          }
        } else if (job.status === "stalled") {
          clearInterval(pollingRef.current!);
          setAnalyzing(false);
          setJobStalled(true);
          const stallMsg = job.current_message || "No progress for 60s — extraction stalled. You can Retry or Cancel.";
          setUploadError(stallMsg);
          toast.warning("Extraction stalled", { description: stallMsg });
        } else if (job.status === "cancelled") {
          clearInterval(pollingRef.current!);
          setAnalyzing(false);
          setJobCancelled(true);
        } else if (job.status === "failed") {
          clearInterval(pollingRef.current!);
          setAnalyzing(false);
          const errorMsg =
            job.error ||
            (job.current_message && !job.current_message.toLowerCase().includes("successfully")
              ? job.current_message
              : "Document analysis failed.");
          setUploadError(errorMsg);
          toast.error("Analysis job failed", { description: errorMsg });
        }
      } catch (err: any) {
        clearInterval(pollingRef.current!);
        setAnalyzing(false);
        const errMsg = err?.message || "Error polling background analysis job";
        setUploadError(errMsg);
        toast.error("Polling error", { description: errMsg });
      }
    }, 1500);
  };

  const allFilesAnalyzed =
    fileList.length > 0 &&
    fileList.every((f) => f.status === "complete" || f.status === "ready" || f.status === "partial") &&
    !analyzing;

  const detectedModulesList =
    analysisSummary?.modules ||
    fileList.flatMap((f) => f.analysis_details?.detected_modules || []);
  const hasDetectedModules = detectedModulesList.length > 0;
  const canProceedToDetails = allFilesAnalyzed && (!hasDetectedModules || modulesConfirmed);

  const getDisabledReason = () => {
    if (fileList.length === 0) return "upload at least one question paper or syllabus file";
    if (analyzing) return `material analysis to complete (${analysisProgress}%)`;
    if (jobStalled) return "retry or cancel the stalled extraction job";
    if (fileList.some((f) => f.status === "failed" || f.status === "error")) return "retry or remove failed document extraction";
    if (fileList.some((f) => f.status !== "complete" && f.status !== "ready" && f.status !== "partial")) return "all files to finish extraction";
    if (hasDetectedModules && !modulesConfirmed) return "confirm detected modules";
    return "complete material analysis before proceeding";
  };

  // AI Suggest Initial Split for Weightage
  const handleSuggestSplit = () => {
    if (modulesConfig.length === 0) return;
    const count = modulesConfig.length;
    const base = Math.floor(paperDetails.total_marks / count);
    const rem = paperDetails.total_marks % count;
    const updated = modulesConfig.map((m, i) => ({
      ...m,
      target_marks: base + (i < rem ? 1 : 0),
    }));
    setModulesConfig(updated);
    toast.success(`Distributed ${paperDetails.total_marks} marks evenly across ${count} modules.`);
  };

  // Add a new module in Step 3
  const handleAddModule = () => {
    const nextNum = modulesConfig.length + 1;
    const newMod: ModuleConfigItem = {
      id: String(nextNum),
      name: `Module ${nextNum}: New Unit`,
      target_marks: 0,
      topics: [`Foundations of Module ${nextNum}`],
    };
    setModulesConfig([...modulesConfig, newMod]);
    toast.success(`Added Module ${nextNum}`);
  };

  // Delete module in Step 3 with invalidation check
  const handleDeleteModule = (modId: string) => {
    const targetMod = modulesConfig.find((m) => m.id === modId);
    if (!targetMod) return;

    // Check if any sub-questions in Step 4 are mapped to this module
    const affected: string[] = [];
    questionsConfig.forEach((q) => {
      q.sub_questions.forEach((sq) => {
        if (sq.module_id === modId || sq.module_id === targetMod.name) {
          affected.push(`Q${q.question_number}(${sq.sub_letter})`);
        }
      });
    });

    if (affected.length > 0) {
      setInvalidationModal({
        isOpen: true,
        title: "Module Deletion Invalidation Warning",
        message: `Removing '${targetMod.name}' will affect the following ${affected.length} sub-question(s) currently mapped to it:`,
        affectedItems: affected,
        onConfirm: () => {
          // Remove module and clear mapped sub-questions
          setModulesConfig((prev) => prev.filter((m) => m.id !== modId));
          setQuestionsConfig((prev) =>
            prev.map((q) => ({
              ...q,
              sub_questions: q.sub_questions.map((sq) =>
                sq.module_id === modId || sq.module_id === targetMod.name
                  ? { ...sq, module_id: "", topic: "" }
                  : sq
              ),
            }))
          );
          setInvalidationModal((prev) => ({ ...prev, isOpen: false }));
          toast.warning(`Deleted '${targetMod.name}' and cleared ${affected.length} question mapping(s).`);
        },
      });
    } else {
      setModulesConfig((prev) => prev.filter((m) => m.id !== modId));
      toast.info(`Removed '${targetMod.name}'`);
    }
  };

  // Preset Blueprint applier
  const applyPresetBlueprint = (preset: "mse20" | "mse30" | "ese60") => {
    if (preset === "mse20") {
      setPaperDetails((prev) => ({ ...prev, exam_type: "MSE-2", total_marks: 20, duration: "45 min" }));
      setQuestionsConfig([
        {
          question_number: 1,
          attempt_rule: "solve_any",
          num_attempt: 2,
          choice_rule: "Solve any two (5 marks each)",
          marks_per_subquestion: 5,
          sub_questions: [
            { sub_letter: "A", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
            { sub_letter: "B", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", marks: 5, module_id: modulesConfig[1]?.id || "2", co_mapped: "CO2", bloom_level: "Apply", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 2,
          attempt_rule: "solve_any",
          num_attempt: 1,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          sub_questions: [
            { sub_letter: "A", marks: 10, module_id: modulesConfig[1]?.id || "2", co_mapped: "CO2", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", marks: 10, module_id: modulesConfig[1]?.id || "2", co_mapped: "CO2", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied MSE-2 (20 Marks) blueprint");
    } else if (preset === "mse30") {
      setPaperDetails((prev) => ({ ...prev, exam_type: "MSE-1", total_marks: 30, duration: "60 min" }));
      setQuestionsConfig([
        {
          question_number: 1,
          attempt_rule: "solve_any",
          num_attempt: 2,
          choice_rule: "Solve any two (5 marks each)",
          marks_per_subquestion: 5,
          sub_questions: [
            { sub_letter: "A", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
            { sub_letter: "B", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", marks: 5, module_id: modulesConfig[1]?.id || "2", co_mapped: "CO2", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 2,
          attempt_rule: "solve_any",
          num_attempt: 2,
          choice_rule: "Solve any two (5 marks each)",
          marks_per_subquestion: 5,
          sub_questions: [
            { sub_letter: "A", marks: 5, module_id: modulesConfig[1]?.id || "2", co_mapped: "CO2", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", marks: 5, module_id: modulesConfig[2]?.id || "3", co_mapped: "CO3", bloom_level: "Analyze", category: "30% From Assignments" },
            { sub_letter: "C", marks: 5, module_id: modulesConfig[2]?.id || "3", co_mapped: "CO3", bloom_level: "Evaluate", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 3,
          attempt_rule: "solve_any",
          num_attempt: 1,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          sub_questions: [
            { sub_letter: "A", marks: 10, module_id: modulesConfig[2]?.id || "3", co_mapped: "CO3", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", marks: 10, module_id: modulesConfig[3]?.id || "4", co_mapped: "CO4", bloom_level: "Create", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied MSE (30 Marks) blueprint");
    } else {
      setPaperDetails((prev) => ({ ...prev, exam_type: "ESE", total_marks: 60, duration: "120 min" }));
      setQuestionsConfig([
        {
          question_number: 1,
          attempt_rule: "solve_any",
          num_attempt: 2,
          choice_rule: "Solve any two of three (5 marks each)",
          marks_per_subquestion: 5,
          sub_questions: [
            { sub_letter: "A", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
            { sub_letter: "B", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", marks: 5, module_id: modulesConfig[0]?.id || "1", co_mapped: "CO1", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 2,
          attempt_rule: "attempt_all",
          choice_rule: "Answer question (10 marks)",
          marks_per_subquestion: 10,
          sub_questions: [
            { sub_letter: "A", marks: 10, module_id: modulesConfig[1]?.id || "2", co_mapped: "CO2", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
          ],
        },
        {
          question_number: 3,
          attempt_rule: "attempt_all",
          choice_rule: "Answer both questions (5 marks each)",
          marks_per_subquestion: 5,
          sub_questions: [
            { sub_letter: "A", marks: 5, module_id: modulesConfig[2]?.id || "3", co_mapped: "CO3", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", marks: 5, module_id: modulesConfig[2]?.id || "3", co_mapped: "CO3", bloom_level: "Evaluate", category: "30% From Assignments" },
          ],
        },
        {
          question_number: 4,
          attempt_rule: "attempt_all",
          choice_rule: "Answer both questions (10 marks each)",
          marks_per_subquestion: 10,
          sub_questions: [
            { sub_letter: "A", marks: 10, module_id: modulesConfig[3]?.id || "4", co_mapped: "CO4", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", marks: 10, module_id: modulesConfig[3]?.id || "4", co_mapped: "CO4", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 5,
          attempt_rule: "attempt_all",
          choice_rule: "Answer question (10 marks)",
          marks_per_subquestion: 10,
          sub_questions: [
            { sub_letter: "A", marks: 10, module_id: modulesConfig[4]?.id || "5", co_mapped: "CO5", bloom_level: "Create", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied ESE (60 Marks) blueprint");
    }
  };

  const addMajorQuestion = () => {
    const nextQNum = questionsConfig.length + 1;
    const newQ: QuestionConfigItem = {
      question_number: nextQNum,
      attempt_rule: "attempt_all",
      choice_rule: "Answer all sub-questions (10 marks total)",
      marks_per_subquestion: 10,
      sub_questions: [
        {
          sub_letter: "A",
          marks: 10,
          module_id: modulesConfig[0]?.id || "1",
          topic: modulesConfig[0]?.topics[0] || "",
          co_mapped: `CO${Math.min(nextQNum, 6)}`,
          bloom_level: "Apply",
          category: "40% Other than Assignments & Advanced",
        },
      ],
    };
    setQuestionsConfig([...questionsConfig, newQ]);
    toast.success(`Added Question ${nextQNum}`);
  };

  const removeMajorQuestion = (qIndex: number) => {
    if (questionsConfig.length <= 1) {
      toast.error("Question paper must have at least one question.");
      return;
    }
    const updated = questionsConfig
      .filter((_, idx) => idx !== qIndex)
      .map((q, idx) => ({ ...q, question_number: idx + 1 }));
    setQuestionsConfig(updated);
    toast.info(`Removed question and re-indexed remaining questions.`);
  };

  const addSubQuestion = (qIndex: number) => {
    const q = questionsConfig[qIndex];
    const nextLetter = String.fromCharCode(65 + q.sub_questions.length);
    const parentMod = q.sub_questions[0]?.module_id || modulesConfig[0]?.id || "1";
    const modObj = modulesConfig.find((m) => m.id === parentMod);

    const newSq: SubQuestionConfigItem = {
      sub_letter: nextLetter,
      marks: q.sub_questions[0]?.marks || 5,
      module_id: parentMod,
      topic: modObj?.topics[0] || "",
      co_mapped: q.sub_questions[0]?.co_mapped || `CO${q.question_number}`,
      bloom_level: "Apply",
      category: "40% Other than Assignments & Advanced",
    };
    const updated = [...questionsConfig];
    updated[qIndex].sub_questions.push(newSq);
    setQuestionsConfig(updated);
  };

  const removeSubQuestion = (qIndex: number, sIndex: number) => {
    const q = questionsConfig[qIndex];
    if (q.sub_questions.length <= 1) {
      toast.error("Each question must contain at least one sub-question.");
      return;
    }
    const updated = [...questionsConfig];
    updated[qIndex].sub_questions = q.sub_questions
      .filter((_, idx) => idx !== sIndex)
      .map((sq, idx) => ({ ...sq, sub_letter: String.fromCharCode(65 + idx) }));

    if (updated[qIndex].num_attempt && updated[qIndex].num_attempt! > updated[qIndex].sub_questions.length) {
      updated[qIndex].num_attempt = updated[qIndex].sub_questions.length;
    }
    setQuestionsConfig(updated);
  };

  // Computations
  const totalMarks = Number(paperDetails.total_marks) || 20;

  const runningWeightageTotal = modulesConfig.reduce((acc, m) => acc + (Number(m.target_marks) || 0), 0);
  const isWeightageBalanced = runningWeightageTotal === totalMarks;

  const computedAttemptedMarks = questionsConfig.reduce((total, q) => {
    const marksArr = q.sub_questions.map((sq) => Number(sq.marks) || 0);
    if (q.attempt_rule === "solve_any") {
      const sorted = [...marksArr].sort((a, b) => b - a);
      const n = Math.min(q.num_attempt || 1, sorted.length);
      return total + sorted.slice(0, n).reduce((acc, m) => acc + m, 0);
    }
    return total + marksArr.reduce((acc, m) => acc + m, 0);
  }, 0);

  const isMarksBalanced = computedAttemptedMarks === totalMarks;

  // Module actual marks calculation
  const computeModuleActualMarks = () => {
    const actualMap: Record<string, number> = {};
    questionsConfig.forEach((q) => {
      const subMarks = q.sub_questions.map((sq) => Number(sq.marks) || 0);
      const qOffered = subMarks.reduce((a, b) => a + b, 0);
      let qAttempted = qOffered;
      if (q.attempt_rule === "solve_any") {
        const sorted = [...subMarks].sort((a, b) => b - a);
        const n = Math.min(q.num_attempt || 1, sorted.length);
        qAttempted = sorted.slice(0, n).reduce((a, b) => a + b, 0);
      }
      q.sub_questions.forEach((sq) => {
        const modId = sq.module_id || "unknown";
        const sqM = Number(sq.marks) || 0;
        const share = qOffered > 0 ? qAttempted * (sqM / qOffered) : 0;
        actualMap[modId] = (actualMap[modId] || 0) + share;
      });
    });
    return actualMap;
  };

  const actualMap = computeModuleActualMarks();
  const targetVsActual = modulesConfig.map((m) => {
    const actual = Math.round((actualMap[m.id] || 0) * 10) / 10;
    const target = Number(m.target_marks) || 0;
    const diff = Math.abs(actual - target);
    const devPct = target > 0 ? Math.round((diff / target) * 1000) / 10 : (actual > 0 ? 100 : 0);
    return {
      module_id: m.id,
      module_name: m.name,
      target_marks: target,
      actual_marks: actual,
      deviation_pct: devPct,
    };
  });

  const hasWeightageWarning = targetVsActual.some((r) => r.deviation_pct > 10.0);

  // Validate blocking rules
  const getBlockingErrors = (): string[] => {
    const errs: string[] = [];
    if (computedAttemptedMarks !== totalMarks) {
      errs.push(`Paper attempted marks (${computedAttemptedMarks}) do not match total marks of the paper (${totalMarks}).`);
    }
    if (!questionsConfig || questionsConfig.length === 0) {
      errs.push("Question paper skeleton cannot be empty. Please add at least one question.");
    }
    questionsConfig.forEach((q, qIdx) => {
      const qNum = q.question_number || qIdx + 1;
      if (!q.sub_questions || q.sub_questions.length === 0) {
        errs.push(`Question ${qNum} has no sub-questions.`);
      } else {
        q.sub_questions.forEach((sq, sIdx) => {
          const subLetter = sq.sub_letter || String.fromCharCode(65 + sIdx);
          if (!sq.marks || Number(sq.marks) <= 0) {
            errs.push(`Sub-question Q${qNum}(${subLetter}) must have valid marks (> 0).`);
          }
          if (!sq.module_id || String(sq.module_id).trim() === "") {
            errs.push(`Sub-question Q${qNum}(${subLetter}) has no assigned module.`);
          }
        });
      }
    });
    modulesConfig.forEach((m) => {
      const mapped = questionsConfig.some((q) =>
        q.sub_questions?.some((sq) => String(sq.module_id) === String(m.id))
      );
      if (!mapped) {
        errs.push(`Module '${m.name}' has no questions mapped to it in the skeleton. Every confirmed module must be covered.`);
      }
    });
    return errs;
  };

  const blockingErrors = getBlockingErrors();

  const handleSaveSettings = async () => {
    if (!selectedCourseId) return;
    setSavingSettings(true);
    try {
      const cleanQuestions = questionsConfig.map((q) => ({
        ...q,
        attempt_rule: q.attempt_rule || (q.choice_rule?.toLowerCase().includes("any") || q.choice_rule?.toLowerCase().includes("either") ? "solve_any" : "attempt_all"),
        sub_questions: (q.sub_questions || []).map((sq) => ({
          ...sq,
          marks: Number(sq.marks) || 0,
          module_id: String(sq.module_id || sq.module_no || sq.module || modulesConfig[0]?.id || "1"),
          module_no: String(sq.module_id || sq.module_no || sq.module || modulesConfig[0]?.id || "1"),
        })),
      }));

      const payload = {
        exam_type: paperDetails.exam_type,
        exam_date: paperDetails.exam_date,
        duration: paperDetails.duration,
        total_marks: paperDetails.total_marks,
        paper_details: paperDetails,
        modules_config: modulesConfig,
        structure_settings: {
          total_marks: paperDetails.total_marks,
          paper_details: paperDetails,
          modules_config: modulesConfig,
          questions_config: cleanQuestions,
        },
      };
      const res = await questionPaperApi.saveSettings(selectedCourseId, payload);
      await persistDraft("skeleton");
      if (res.validation?.warnings?.length > 0) {
        toast.warning("Settings saved with notice", { description: res.validation.warnings[0] });
      } else {
        toast.success("Exam structure & mappings saved successfully");
      }
    } catch (err: any) {
      toast.error("Save failed", { description: err.message });
    } finally {
      setSavingSettings(false);
    }
  };

  const handleGenerate = async (overrideWarning = false) => {
    if (!selectedCourseId) return;

    // Check blocking errors
    const errs = getBlockingErrors();
    if (errs.length > 0) {
      toast.error("Cannot generate paper with blocking errors", {
        description: errs[0],
      });
      return;
    }

    // Check warning rule
    if (hasWeightageWarning && !overrideWarning) {
      setWeightageWarningModal({
        isOpen: true,
        targetVsActual,
        approvedOverride: false,
      });
      return;
    }

    setGenerating(true);
    setGenerationError(null);
    setGenerationProgress(4);
    setGenerationStepLabel("Starting generation job...");
    setGenerationMessage("Initializing question paper generation job...");

    try {
      const cleanQuestions = questionsConfig.map((q) => ({
        ...q,
        attempt_rule: q.attempt_rule || (q.choice_rule?.toLowerCase().includes("any") || q.choice_rule?.toLowerCase().includes("either") ? "solve_any" : "attempt_all"),
        sub_questions: (q.sub_questions || []).map((sq) => ({
          ...sq,
          marks: Number(sq.marks) || 0,
          module_id: String(sq.module_id || sq.module_no || sq.module || modulesConfig[0]?.id || "1"),
          module_no: String(sq.module_id || sq.module_no || sq.module || modulesConfig[0]?.id || "1"),
        })),
      }));

      const payload = {
        exam_type: paperDetails.exam_type,
        exam_date: paperDetails.exam_date,
        duration: paperDetails.duration,
        total_marks: paperDetails.total_marks,
        session_id: sessionId,
        paper_details: paperDetails,
        modules_config: modulesConfig,
        override_weightage_warning: overrideWarning,
        structure_settings: {
          total_marks: paperDetails.total_marks,
          paper_details: paperDetails,
          modules_config: modulesConfig,
          questions_config: cleanQuestions,
        },
      };

      const jobStart = await questionPaperApi.startGenerationJob(selectedCourseId, payload);
      setGenerationJobId(jobStart.job_id);
      setWeightageWarningModal((prev) => ({ ...prev, isOpen: false }));

      if (generationPollingRef.current) clearTimeout(generationPollingRef.current);
      const jId = jobStart.job_id;
      let consecutiveErrors = 0;

      const pollGeneration = async () => {
        try {
          const pollRes = await questionPaperApi.getGenerationJobStatus(jId);
          consecutiveErrors = 0;
          setGenerationProgress(pollRes.progress || 0);
          if (pollRes.current_step_label) {
            setGenerationStepLabel(pollRes.current_step_label);
          } else if (pollRes.total_questions && pollRes.total_questions > 0) {
            setGenerationStepLabel(
              `Question ${Math.min((pollRes.completed_questions ?? 0) + 1, pollRes.total_questions)} of ${pollRes.total_questions}`
            );
          }
          setGenerationMessage(pollRes.current_message || "Generating verified questions...");

          if (pollRes.status === "complete") {
            generationPollingRef.current = null;
            if (pollRes.paper_id) setActivePaperId(pollRes.paper_id);
            setQuestions(pollRes.questions || []);
            setPaperStatus("generated");
            setGenerating(false);
            setCurrentStage("questions");
            await persistDraft("questions");
            void loadSavedPapersList();
            toast.success("Question paper generated and verified!");
            return;
          }
          if (pollRes.status === "failed") {
            generationPollingRef.current = null;
            const failMsg = pollRes.error || pollRes.current_message || "Verification checks failed.";
            setGenerating(false);
            setGenerationError(failMsg);
            toast.error("Generation failed", { description: failMsg });
            return;
          }
          generationPollingRef.current = window.setTimeout(() => void pollGeneration(), 1000);
        } catch (pollErr: any) {
          consecutiveErrors += 1;
          const errMsg = pollErr instanceof Error ? pollErr.message : "Unable to reach backend while polling job status.";
          console.error("Polling generation error", pollErr);
          if (consecutiveErrors >= 6) {
            generationPollingRef.current = null;
            setGenerating(false);
            setGenerationError(errMsg);
            toast.error("Lost connection to generation job", { description: errMsg });
            return;
          }
          setGenerationMessage(`Reconnecting to server (attempt ${consecutiveErrors}/6): ${errMsg}`);
          const delayMs = Math.min(6000, 1200 * Math.pow(1.5, consecutiveErrors - 1));
          generationPollingRef.current = window.setTimeout(() => void pollGeneration(), delayMs);
        }
      };

      generationPollingRef.current = window.setTimeout(() => void pollGeneration(), 600);
    } catch (err: any) {
      setGenerating(false);
      const detail = err.response?.data?.detail || err.data?.detail || err.detail;
      if (typeof detail === "object" && detail.requires_override_confirmation) {
        setWeightageWarningModal({
          isOpen: true,
          targetVsActual: detail.target_vs_actual || targetVsActual,
          approvedOverride: false,
        });
      } else {
        const errorDescription =
          typeof detail === "object" && Array.isArray(detail.errors) && detail.errors.length > 0
            ? detail.errors.join("\n")
            : err.message || "Question paper generation could not be started.";
        setGenerationError(errorDescription);
        toast.error("Generation failed", { description: errorDescription });
      }
    }
  };

  const handleRegenerateQuestion = async (qId: string) => {
    if (!selectedCourseId || !qId) return;
    setRegeneratingQuestionId(qId);
    try {
      const res = await questionPaperApi.regenerateQuestion(selectedCourseId, qId, {
        session_id: sessionId,
      });
      if (res?.status === "failed") {
        if (res?.question) {
          setQuestions((prev) =>
            prev.map((q) => (q.id === qId ? res.question : q))
          );
        }
        toast.error("Regenerate failed", {
          description: `${res.message || "Model failed to generate verified question"}; your previous version was kept.`,
        });
      } else if (res?.question) {
        setQuestions((prev) =>
          prev.map((q) => (q.id === qId ? res.question : q))
        );
        toast.success("Question regenerated with verified new formulation!");
      }
    } catch (err: any) {
      toast.error("Regeneration failed", { description: err.message });
    } finally {
      setRegeneratingQuestionId(null);
    }
  };

  const handleUndoQuestion = async (qId: string) => {
    if (!selectedCourseId || !qId) return;
    try {
      const res = await questionPaperApi.undoQuestion(selectedCourseId, qId);
      if (res?.question) {
        setQuestions((prev) =>
          prev.map((q) => (q.id === qId ? res.question : q))
        );
        toast.success("Reverted to previous version.");
      }
    } catch (err: any) {
      toast.error("Undo failed", { description: err.message });
    }
  };

  const handleApproveQuestion = async (qId: string) => {
    if (!selectedCourseId || !qId) return;
    const targetQ = questions.find((q) => q.id === qId);
    if (
      targetQ?.needs_faculty_edit ||
      targetQ?.question_text.includes("[Needs Faculty") ||
      targetQ?.question_text.toUpperCase().includes("INSUFFICIENT")
    ) {
      toast.error("Cannot approve flagged question", {
        description: "Please click 'Edit Question' to provide technical exam text before approving.",
      });
      return;
    }
    setApprovingQuestionId(qId);
    try {
      await questionPaperApi.approveQuestion(selectedCourseId, qId);
      setQuestions((prev) =>
        prev.map((q) =>
          q.id === qId
            ? { ...q, status: "approved", needs_faculty_edit: false, flag_reason: "" }
            : q
        )
      );
      toast.success("Question approved!");
    } catch (err: any) {
      toast.error("Failed to approve question", { description: err.message });
    } finally {
      setApprovingQuestionId(null);
    }
  };

  const handleApproveAll = async () => {
    if (!selectedCourseId) return;
    setApprovingAll(true);
    try {
      const res = await questionPaperApi.approveAllQuestions(selectedCourseId);
      setQuestions((prev) =>
        prev.map((q) => {
          const isFlagged =
            q.needs_faculty_edit ||
            q.status === "flagged" ||
            q.question_text.includes("[Needs Faculty") ||
            q.question_text.toUpperCase().includes("INSUFFICIENT");
          return !isFlagged
            ? { ...q, status: "approved", needs_faculty_edit: false, flag_reason: "" }
            : q;
        })
      );
      if (res.skipped_flagged_count > 0) {
        toast.warning("Approved verified questions", {
          description: `Approved ${res.approved_count} questions. Skipped ${res.skipped_flagged_count} flagged question(s) that require faculty edit.`,
        });
      } else {
        toast.success(`All ${res.approved_count} questions approved!`);
      }
    } catch (err: any) {
      toast.error("Failed to approve all questions", { description: err.message });
    } finally {
      setApprovingAll(false);
    }
  };

  const handleSaveEdit = async (qId: string) => {
    if (!selectedCourseId || !editText.trim()) return;
    try {
      await questionPaperApi.updateQuestion(selectedCourseId, qId, {
        question_text: editText.trim(),
        status: "approved",
        needs_faculty_edit: false,
        flag_reason: "",
      });
      setQuestions((prev) =>
        prev.map((q) =>
          q.id === qId
            ? {
                ...q,
                question_text: editText.trim(),
                status: "approved",
                needs_faculty_edit: false,
                flag_reason: "",
              }
            : q
        )
      );
      setEditingQuestionId(null);
      setEditText("");
      toast.success("Question updated and approved!");
    } catch (err: any) {
      toast.error("Update failed", { description: err.message });
    }
  };

  const handleDuplicatePaper = async (paperId: string) => {
    try {
      const res = await questionPaperApi.duplicatePaper(paperId);
      await loadSavedPapersList();
      toast.success(`Created duplicate v${res.version}: ${res.title}`);
    } catch (err: any) {
      toast.error("Duplicate failed", { description: err.message });
    }
  };

  const handleDeletePaper = async (paperId: string) => {
    try {
      await questionPaperApi.deletePaper(paperId);
      if (activePaperId === paperId) {
        setActivePaperId(null);
        setQuestions([]);
      }
      await loadSavedPapersList();
      toast.success("Saved paper deleted");
    } catch (err: any) {
      toast.error("Delete failed", { description: err.message });
    }
  };

  const handleFinalize = async () => {
    if (!selectedCourseId) return;
    try {
      const res = await questionPaperApi.finalize(activePaperId || selectedCourseId);
      setPaperStatus("finalized");
      void loadSavedPapersList();
      toast.success("Question paper finalized and audit fed!", {
        description: `${res.audit_summary.total_questions} questions aligned to audit checklist.`,
      });
    } catch (err: any) {
      toast.error("Finalize failed", { description: err.message });
    }
  };

  const handleDownloadAudit = async (paperId?: string) => {
    if (!selectedCourseId) return;
    const targetKey = paperId || "active";
    setAuditExportTarget(targetKey);
    try {
      await questionPaperApi.downloadAuditDocx(selectedCourseId, paperId, paperDetails.exam_type);
      toast.success("Live Question Paper Audit DOCX downloaded");
    } catch (err: any) {
      toast.error("Audit download failed", { description: err.message });
    } finally {
      setAuditExportTarget(null);
    }
  };

  const handleDownloadPaperAndAudit = async (paperId?: string) => {
    if (!selectedCourseId) return;
    const targetKey = paperId || "active";
    setBundleExportTarget(targetKey);
    try {
      const job = await questionPaperApi.downloadPaperAndAuditZip({
        courseId: selectedCourseId,
        paperId,
        examType: paperDetails.exam_type,
      });
      toast.success("Paper + Audit ZIP downloaded", {
        description: `${job.paper_filename} + ${job.audit_filename}`,
      });
      void loadSavedPapersList();
    } catch (err: any) {
      toast.error("Paper + Audit download failed", { description: err.message });
    } finally {
      setBundleExportTarget(null);
    }
  };

  const handleDownload = async (paperId?: string) => {
    if (!selectedCourseId) return;
    if (paperId) {
      try {
        await questionPaperApi.downloadSpecificPaperDocx(paperId, true);
        toast.success("Question Paper DOCX downloaded successfully");
        void loadSavedPapersList();
      } catch (err: any) {
        toast.error("Download failed", { description: err.message });
      }
      return;
    }

    const unapproved = questions.filter(
      (q) =>
        q.needs_faculty_edit ||
        q.status === "flagged" ||
        q.question_text.includes("[Needs Faculty") ||
        q.question_text.toUpperCase().includes("INSUFFICIENT") ||
        q.status !== "approved"
    );

    if (unapproved.length > 0) {
      setDownloadModal({
        isOpen: true,
        unapprovedSlots: unapproved.map((q) => `Q${q.question_number}(${q.sub_letter})`),
      });
      return;
    }

    try {
      await questionPaperApi.downloadDocx(selectedCourseId, false, activePaperId || undefined);
      toast.success("Question Paper DOCX downloaded successfully");
      setDownloadModal({ isOpen: false, unapprovedSlots: [] });
      void loadSavedPapersList();
    } catch (err: any) {
      toast.error("Download failed", { description: err.message });
    }
  };

  return (
    <>
      <Toaster />

      {/* Invalidation Confirmation Modal */}
      {invalidationModal.isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="max-w-md w-full rounded-2xl p-6 border shadow-2xl space-y-4" style={{ background: T.surfaceRaised, borderColor: T.border, color: T.text }}>
            <div className="flex items-start gap-3" style={{ color: T.status.warning.text }}>
              <AlertTriangle className="w-6 h-6 shrink-0 mt-0.5" />
              <div>
                <h3 className="font-bold text-base" style={{ color: T.text }}>{invalidationModal.title}</h3>
                <p className="text-xs mt-1" style={{ color: T.textSecondary }}>{invalidationModal.message}</p>
              </div>
            </div>

            <div className="p-3 rounded-xl border text-xs max-h-32 overflow-y-auto space-y-1" style={{ background: T.surfaceSunken, borderColor: T.border }}>
              <span className="font-semibold uppercase tracking-wider block" style={{ color: T.textMuted }}>Affected Items:</span>
              <div className="flex flex-wrap gap-1.5 mt-1">
                {invalidationModal.affectedItems.map((item, idx) => (
                  <span key={idx} className="px-2 py-0.5 rounded font-mono font-medium" style={{ background: T.status.danger.bg, color: T.status.danger.text, border: `1px solid ${T.status.danger.border}` }}>
                    {item}
                  </span>
                ))}
              </div>
            </div>

            <p className="text-xs" style={{ color: T.textMuted }}>
              Discarding this module will require you to re-assign these sub-questions in the Skeleton step.
            </p>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                onClick={() => setInvalidationModal((prev) => ({ ...prev, isOpen: false }))}
                className="px-4 py-2 rounded-xl text-xs font-semibold border transition-colors"
                style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
              >
                Cancel / Keep Module
              </button>
              <button
                onClick={invalidationModal.onConfirm}
                className="px-4 py-2 rounded-xl text-xs font-semibold text-white shadow-sm"
                style={{ background: "#DC2626" }}
              >
                Confirm & Remove
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Weightage Warning & Target vs Actual Modal */}
      {weightageWarningModal.isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="max-w-xl w-full rounded-2xl p-6 border shadow-2xl space-y-4" style={{ background: T.surfaceRaised, borderColor: T.border, color: T.text }}>
            <div className="flex items-start gap-3" style={{ color: T.status.warning.text }}>
              <AlertTriangle className="w-6 h-6 shrink-0 mt-0.5" />
              <div>
                <h3 className="font-bold text-base" style={{ color: T.text }}>Module Weightage Deviation Notice</h3>
                <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                  The actual question marks in your skeleton deviate by more than 10% from the module weightage targets set in Step 3.
                </p>
              </div>
            </div>

            <div className="border rounded-xl overflow-hidden text-xs" style={{ borderColor: T.border }}>
              <table className="w-full text-left">
                <thead className="uppercase tracking-wider font-semibold border-b" style={{ background: T.surfaceSunken, color: T.textMuted, borderColor: T.border }}>
                  <tr>
                    <th className="p-2.5">Module</th>
                    <th className="p-2.5 text-center">Target Marks</th>
                    <th className="p-2.5 text-center">Actual Marks</th>
                    <th className="p-2.5 text-right">Deviation</th>
                  </tr>
                </thead>
                <tbody className="divide-y" style={{ borderColor: T.border }}>
                  {weightageWarningModal.targetVsActual.map((r, i) => (
                    <tr key={i} style={{ background: r.deviation_pct > 10.0 ? (T.isDark ? "rgba(245, 158, 11, 0.08)" : "#FFFBEB") : "transparent" }}>
                      <td className="p-2.5 font-medium truncate max-w-[180px]" style={{ color: T.text }}>{r.module_name}</td>
                      <td className="p-2.5 text-center font-mono" style={{ color: T.textSecondary }}>{r.target_marks}M</td>
                      <td className="p-2.5 text-center font-mono font-bold" style={{ color: T.text }}>{r.actual_marks}M</td>
                      <td className="p-2.5 text-right font-mono font-semibold">
                        <span
                          className="px-2 py-0.5 rounded text-xs"
                          style={{
                            color: r.deviation_pct > 10.0 ? T.status.warning.text : T.status.success.text,
                            background: r.deviation_pct > 10.0 ? T.status.warning.bg : T.status.success.bg,
                            border: `1px solid ${r.deviation_pct > 10.0 ? T.status.warning.border : T.status.success.border}`,
                          }}
                        >
                          {r.deviation_pct > 10.0 ? `⚠️ ${r.deviation_pct}%` : `${r.deviation_pct}%`}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center gap-2.5 p-3 rounded-xl border" style={{ background: T.surfaceSunken, borderColor: T.border }}>
              <input
                type="checkbox"
                id="approve-deviation"
                checked={weightageWarningModal.approvedOverride}
                onChange={(e) =>
                  setWeightageWarningModal((prev) => ({ ...prev, approvedOverride: e.target.checked }))
                }
                className="rounded border text-indigo-600 focus:ring-indigo-500 w-4 h-4"
              />
              <label htmlFor="approve-deviation" className="text-xs font-semibold cursor-pointer" style={{ color: T.text }}>
                I understand and confirm that I want to proceed with this module weightage deviation.
              </label>
            </div>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                onClick={() => setWeightageWarningModal((prev) => ({ ...prev, isOpen: false }))}
                className="px-4 py-2 rounded-xl text-xs font-semibold border transition-colors"
                style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
              >
                Back to Adjust Skeleton
              </button>
              <button
                disabled={!weightageWarningModal.approvedOverride || generating}
                onClick={() => handleGenerate(true)}
                className="px-5 py-2.5 rounded-xl text-xs font-semibold flex items-center gap-2 shadow-sm transition-opacity"
                style={{
                  background: (!weightageWarningModal.approvedOverride || generating) ? (T.isDark ? "#2D3167" : "#CBD5E1") : T.accent,
                  color: (!weightageWarningModal.approvedOverride || generating) ? T.textMuted : T.textOnAccent,
                  cursor: (!weightageWarningModal.approvedOverride || generating) ? "not-allowed" : "pointer",
                }}
              >
                {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                Confirm & Generate Questions
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Download Confirmation / Block Modal */}
      {downloadModal.isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="max-w-md w-full rounded-2xl p-6 border shadow-2xl space-y-4" style={{ background: T.surfaceRaised, borderColor: T.border, color: T.text }}>
            <div className="flex items-start gap-3" style={{ color: T.status.warning.text }}>
              <AlertTriangle className="w-6 h-6 shrink-0 mt-0.5" />
              <div>
                <h3 className="font-semibold text-base" style={{ color: T.text }}>Unapproved / Flagged Questions</h3>
                <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                  Your question paper contains <span className="font-bold" style={{ color: T.status.warning.text }}>{downloadModal.unapprovedSlots.length}</span> question(s) that are flagged or unapproved:
                </p>
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {downloadModal.unapprovedSlots.map((slot) => (
                    <span key={slot} className="px-2 py-0.5 rounded font-mono text-xs font-semibold" style={{ background: T.status.warning.bg, color: T.status.warning.text, border: `1px solid ${T.status.warning.border}` }}>
                      {slot}
                    </span>
                  ))}
                </div>
                <p className="text-xs mt-2" style={{ color: T.textMuted }}>
                  Standard university guidelines require all exam questions to be reviewed and approved before DOCX export.
                </p>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t" style={{ borderColor: T.border }}>
              <button
                onClick={() => setDownloadModal({ isOpen: false, unapprovedSlots: [] })}
                className="px-4 py-2 rounded-xl text-xs font-semibold transition-colors shadow-sm"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Resolve Flagged Questions
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="h-full flex flex-col overflow-auto p-8" style={{ background: T.pageBg, color: T.textPrimary }}>
        <div className="max-w-6xl mx-auto w-full space-y-6">

          {/* Header Bar */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-6 rounded-2xl" style={{ ...CARD, borderColor: T.border }}>
            <div>
              <div className="flex items-center gap-2">
                <FileQuestion className="w-7 h-7 text-indigo-500" />
                <h1 className="text-2xl font-bold tracking-tight" style={{ color: T.text }}>Question Paper Studio</h1>
              </div>
              <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                Grounded VIT-format examination question paper generator with reference material indexing and audit alignment.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <label className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textMuted }}>Course:</label>
              <select
                value={selectedCourseId}
                onChange={(e) => setSelectedCourseId(e.target.value)}
                className="px-3 py-2 rounded-lg text-sm font-medium border"
                style={{
                  colorScheme: T.isDark ? "dark" : "light",
                  backgroundColor: T.inputBg,
                  borderColor: T.border,
                  color: T.text,
                }}
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id} style={{ backgroundColor: T.surface, color: T.text }}>
                    {c.course_name} ({c.code || "IT"})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* 5-Step Stepper Navigation */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 p-2 rounded-2xl border text-xs font-medium" style={{ ...CARD, borderColor: T.border }}>
            {[
              { key: "upload", step: "1", title: "Upload & Analyze", icon: FileUp },
              { key: "details", step: "2", title: "Paper Details", icon: Sliders },
              { key: "weightage", step: "3", title: "Module Weightage", icon: Layers },
              { key: "skeleton", step: "4", title: "Skeleton & Mapping", icon: CheckSquare },
              { key: "questions", step: "5", title: "Review & Export", icon: FileText },
            ].map((st) => {
              const Icon = st.icon;
              const isActive = currentStage === st.key;
              const stageOrder = ["upload", "details", "weightage", "skeleton", "questions"];
              const currentIndex = stageOrder.indexOf(currentStage);
              const stepIndex = stageOrder.indexOf(st.key);
              const isPast = stepIndex <= currentIndex;

              return (
                <button
                  key={st.key}
                  onClick={() => {
                    if (st.key === "upload") {
                      setCurrentStage("upload");
                    } else if (st.key === "details" && allFilesAnalyzed) {
                      setCurrentStage("details");
                    } else if (st.key === "weightage" || st.key === "skeleton" || st.key === "questions") {
                      const code = (paperDetails.course_code || "").trim();
                      const exam = (paperDetails.exam_type || "").trim();
                      if (!code || !exam) {
                        const missing = [];
                        if (!code) missing.push("Course Code");
                        if (!exam) missing.push("Exam Type");
                        const msg = `Please enter ${missing.join(" and ")} in Paper Details before proceeding.`;
                        setDetailsError(msg);
                        setCurrentStage("details");
                        toast.error("Required fields missing", { description: msg });
                        return;
                      }
                      if (st.key === "weightage" && allFilesAnalyzed) setCurrentStage("weightage");
                      else if (st.key === "skeleton") setCurrentStage("skeleton");
                      else if (st.key === "questions" && questions.length > 0) setCurrentStage("questions");
                    }
                  }}
                  className="flex items-center gap-2 p-3 rounded-xl transition-all"
                  style={{
                    background: isActive ? T.accent : (isPast ? (T.isDark ? "rgba(255,255,255,0.04)" : "rgba(0,0,0,0.03)") : "transparent"),
                    color: isActive ? T.textOnAccent : (isPast ? T.text : T.textMuted),
                    fontWeight: isActive ? 600 : 500,
                    cursor: (isPast || (st.key === "skeleton" && allFilesAnalyzed)) ? "pointer" : "default",
                  }}
                >
                  <span
                    className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold shrink-0"
                    style={{
                      background: isActive ? "#FFFFFF" : T.surfaceSunken,
                      color: isActive ? T.accent : T.textSecondary,
                      border: isActive ? "none" : `1px solid ${T.border}`,
                    }}
                  >
                    {st.step}
                  </span>
                  <Icon className="w-4 h-4 hidden sm:inline shrink-0" />
                  <span className="truncate">{st.title}</span>
                </button>
              );
            })}
          </div>

          {/* Saved Question Papers Table */}
          <SavedPapersTable
            papers={savedPapers}
            loading={loadingPapers}
            activePaperId={activePaperId}
            bundleExportTarget={bundleExportTarget}
            auditExportTarget={auditExportTarget}
            onOpen={(id) => void handleOpenSavedPaper(id)}
            onDownloadPaper={(id) => void handleDownload(id)}
            onDownloadAudit={(id) => void handleDownloadAudit(id)}
            onDownloadPaperAndAudit={(id) => void handleDownloadPaperAndAudit(id)}
            onDuplicate={(id) => void handleDuplicatePaper(id)}
            onDelete={(id) => handleDeletePaper(id)}
          />

          {/* ================= STEP 1: DOCUMENT UPLOAD & ANALYSIS ================= */}
          {currentStage === "upload" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD, borderColor: T.border }}>
                <div>
                  <h2 className="text-xl font-bold flex items-center gap-2" style={{ color: T.text }}>
                    <FileUp className="w-6 h-6 text-indigo-500" />
                    Reference Materials Upload
                  </h2>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                    Upload textbook PDFs or lecture slide decks (PPT/PPTX). Exam questions will be grounded strictly in your uploaded materials.
                  </p>
                </div>

                {uploadError && (
                  <div className="p-4 rounded-xl border text-sm flex items-start gap-3" style={{ background: T.status.danger.bg, borderColor: T.status.danger.border, color: T.status.danger.text }}>
                    <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
                    <div>
                      <p className="font-semibold">Upload Validation Notice</p>
                      <p className="mt-0.5">{uploadError}</p>
                    </div>
                  </div>
                )}

                <div
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    handleFilesSelected(e.dataTransfer.files);
                  }}
                  className="border-2 border-dashed rounded-2xl p-8 text-center transition-all cursor-pointer hover:border-indigo-500"
                  style={{ borderColor: T.border }}
                  onClick={() => document.getElementById("file-upload-input")?.click()}
                >
                  <input
                    id="file-upload-input"
                    type="file"
                    multiple
                    accept=".pdf,.pptx,.ppt"
                    className="hidden"
                    onChange={(e) => handleFilesSelected(e.target.files)}
                  />
                  <Upload className="w-10 h-10 text-indigo-500 mx-auto mb-3" />
                  <p className="text-base font-semibold" style={{ color: T.text }}>Drop PDF or PPT/PPTX files here, or browse</p>
                  <p className="text-xs mt-1" style={{ color: T.textMuted }}>
                    Supports multiple files up to 10 files, maximum 50 MB each.
                  </p>
                </div>

                {fileList.length > 0 && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider" style={{ color: T.textMuted }}>
                      <span>Selected Files ({fileList.length}/10)</span>
                      <span>Status</span>
                    </div>

                    <div className="divide-y rounded-xl border overflow-hidden" style={{ borderColor: T.border }}>
                      {fileList.map((item) => (
                        <div key={item.id} className="p-4 space-y-3" style={{ background: T.surfaceSunken }}>
                          <div className="flex items-center justify-between gap-4">
                            <div className="flex items-center gap-3 min-w-0">
                              <BookOpen className="w-5 h-5 text-indigo-500 shrink-0" />
                              <div className="min-w-0">
                                <p className="text-sm font-medium truncate" style={{ color: T.text }}>{item.name}</p>
                                <p className="text-xs" style={{ color: T.textMuted }}>
                                  {formatFileSize(item.size)} • {item.type === "slides" ? "Lecture Slides" : "Textbook"}
                                  {item.total_items ? ` • ${item.total_items} pages/slides` : ""}
                                </p>
                              </div>
                            </div>

                            <div className="flex items-center gap-2.5 shrink-0 flex-wrap justify-end">
                              {item.status === "queued" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border" style={{ background: T.surface, color: T.textMuted, borderColor: T.border }}>
                                  Queued
                                </span>
                              )}
                              {item.status === "extracting" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1.5" style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}>
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                  {item.total_items
                                    ? `Extracting ${item.processed_items ?? 0} of ${item.total_items} pages`
                                    : "Extracting..."}
                                  {item.eta_seconds && item.eta_seconds > 0 ? ` (${item.eta_seconds}s ETA)` : ""}
                                </span>
                              )}
                              {item.status === "ocr" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1.5" style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}>
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                  {item.total_items
                                    ? `OCR ${item.processed_items ?? 0} of ${item.total_items} pages`
                                    : "OCR..."}
                                  {item.eta_seconds && item.eta_seconds > 0 ? ` (${item.eta_seconds}s ETA)` : ""}
                                </span>
                              )}
                              {item.status === "analyzing" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1.5" style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}>
                                  <Loader2 className="w-3 h-3 animate-spin" /> Analyzing modules...
                                </span>
                              )}
                              {(item.status === "complete" || item.status === "ready") && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}>
                                  <CheckCircle2 className="w-3.5 h-3.5" /> Done
                                </span>
                              )}
                              {item.status === "partial" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                                  <AlertTriangle className="w-3.5 h-3.5" /> Partial ({item.scanned_pages?.length ?? 0} unreadable pgs)
                                </span>
                              )}
                              {item.status === "stalled" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                                  <AlertTriangle className="w-3.5 h-3.5" /> Stalled
                                </span>
                              )}
                              {item.status === "cancelled" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border" style={{ background: T.surface, color: T.textMuted, borderColor: T.border }}>
                                  Cancelled
                                </span>
                              )}
                              {(item.status === "failed" || item.status === "error") && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.danger.bg, color: T.status.danger.text, borderColor: T.status.danger.border }}>
                                  <AlertCircle className="w-3.5 h-3.5" /> Failed
                                </span>
                              )}

                              {(item.status === "failed" || item.status === "error" || item.status === "stalled" || item.status === "cancelled") && !analyzing && (
                                <button
                                  type="button"
                                  onClick={() => void handleRetryAnalysis(item.material_id)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer hover:opacity-90"
                                  style={{ background: T.surface, color: T.text, borderColor: T.border }}
                                >
                                  <RefreshCw className="w-3 h-3" /> Retry
                                </button>
                              )}

                              <button
                                onClick={() => handleRemoveFile(item.id)}
                                disabled={analyzing}
                                className="p-1.5 hover:text-red-400 transition-colors rounded-lg"
                                style={{ color: T.textMuted }}
                                title="Remove file"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </div>

                          {(item.status === "failed" || item.status === "error" || item.status === "stalled") && item.error_message && (
                            <div className="p-2.5 rounded-lg border text-xs flex items-start gap-2" style={{ background: T.status.danger.bg, borderColor: T.status.danger.border, color: T.status.danger.text }}>
                              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                              <span>{item.error_message}</span>
                            </div>
                          )}

                          {(item.status === "extracting" || item.status === "ocr" || item.status === "analyzing") && (
                            <div className="space-y-1">
                              <div className="flex items-center justify-between text-[11px]" style={{ color: T.textMuted }}>
                                <span>{item.stage_message || "Processing pages..."}</span>
                                <span className="font-mono">{item.progress}%</span>
                              </div>
                              <div className="w-full bg-slate-700/20 rounded-full h-1.5 overflow-hidden">
                                <div className="bg-indigo-500 h-1.5 rounded-full transition-all duration-300" style={{ width: `${item.progress}%` }} />
                              </div>
                            </div>
                          )}

                          {/* Live / final analysis details panel */}
                          {(item.status === "complete" ||
                            item.status === "ready" ||
                            item.status === "partial" ||
                            item.status === "ocr" ||
                            item.status === "extracting" ||
                            item.status === "analyzing" ||
                            (item.analysis_details?.pages_read ?? 0) > 0) && (
                            <div className="pt-3 border-t text-xs space-y-3" style={{ borderColor: T.border }}>
                              <div className="flex items-center justify-between font-semibold" style={{ color: T.textSecondary }}>
                                <span className="flex items-center gap-1.5 text-indigo-500 font-bold">
                                  <Sparkles className="w-3.5 h-3.5" /> Extraction & Analysis Details
                                </span>
                                <span className="font-mono" style={{ color: T.textMuted }}>
                                  {(item.analysis_details?.chars_extracted ?? 0).toLocaleString()} characters extracted
                                </span>
                              </div>

                              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                                <div className="p-2 rounded-lg border" style={{ background: T.surface, borderColor: T.border }}>
                                  <div className="text-[10px] uppercase font-medium" style={{ color: T.textMuted }}>Pages Read</div>
                                  <div className="text-sm font-bold mt-0.5" style={{ color: T.text }}>
                                    {item.analysis_details?.pages_read ?? item.processed_items ?? 0}
                                    {item.total_items ? ` / ${item.total_items}` : ""}
                                  </div>
                                </div>
                                <div className="p-2 rounded-lg border" style={{ background: T.surface, borderColor: T.border }}>
                                  <div className="text-[10px] uppercase font-medium" style={{ color: T.status.success.text }}>Text Layer</div>
                                  <div className="text-sm font-bold mt-0.5" style={{ color: T.status.success.text }}>{item.analysis_details?.text_layer_pages ?? 0} pgs</div>
                                </div>
                                <div className="p-2 rounded-lg border" style={{ background: T.surface, borderColor: T.border }}>
                                  <div className="text-[10px] uppercase font-medium" style={{ color: T.status.info.text }}>OCR'd</div>
                                  <div className="text-sm font-bold mt-0.5" style={{ color: T.status.info.text }}>{item.analysis_details?.ocr_pages ?? 0} pgs</div>
                                </div>
                                <div className="p-2 rounded-lg border" style={{ background: T.surface, borderColor: T.border }}>
                                  <div className="text-[10px] uppercase font-medium" style={{ color: T.status.warning.text }}>Unreadable</div>
                                  <div className="text-sm font-bold mt-0.5" style={{ color: T.status.warning.text }}>{item.analysis_details?.unreadable_pages ?? item.scanned_pages?.length ?? 0} pgs</div>
                                </div>
                              </div>

                              <div className="flex items-center gap-4 text-[11px]" style={{ color: T.textMuted }}>
                                <span><strong style={{ color: T.textSecondary }}>Chunks Created:</strong> {item.analysis_details?.chunks_count ?? 0}</span>
                                <span><strong style={{ color: T.textSecondary }}>Format:</strong> {item.name.toLowerCase().endsWith('.pdf') ? 'PDF' : 'Presentation'}</span>
                              </div>

                              {/* Detected modules & grounded topics — Confirm Modules strictly hidden while extraction/analysis runs */}
                              {((item.analysis_details?.detected_modules || item.partial_modules || analysisSummary?.modules)?.length ?? 0) > 0 && (
                                <div className="space-y-2 pt-1">
                                  <div className="flex items-center justify-between text-[11px] font-semibold" style={{ color: T.textSecondary }}>
                                    <span>
                                      {!analyzing && (item.status === "complete" || item.status === "ready" || item.status === "partial")
                                        ? "Detected Modules & Topics with Source Pages:"
                                        : "Detected Modules Preview (extraction running):"}
                                    </span>
                                    {!analyzing && (item.status === "complete" || item.status === "ready" || item.status === "partial") && (
                                      !modulesConfirmed ? (
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setModulesConfirmed(true);
                                            toast.success("Detected modules confirmed!");
                                          }}
                                          className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md text-xs font-semibold border transition-all cursor-pointer"
                                          style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}
                                        >
                                          <Check className="w-3.5 h-3.5" /> Confirm Modules
                                        </button>
                                      ) : (
                                        <span className="inline-flex items-center gap-1 text-[11px] font-medium" style={{ color: T.status.success.text }}>
                                          <CheckCircle2 className="w-3.5 h-3.5" /> Confirmed
                                        </span>
                                      )
                                    )}
                                  </div>
                                  <div className="space-y-2">
                                    {(item.analysis_details?.detected_modules || item.partial_modules || analysisSummary?.modules || []).map((m: any, mIdx: number) => (
                                      <div key={mIdx} className="p-2.5 rounded-lg border space-y-1.5" style={{ background: T.surface, borderColor: T.border }}>
                                        <div className="flex items-center justify-between text-xs font-semibold" style={{ color: T.text }}>
                                          <span>{m.title || `Module ${m.module_number || mIdx + 1}`}</span>
                                          {m.content_types?.length > 0 && (
                                            <span className="text-[10px] font-normal" style={{ color: T.textMuted }}>
                                              Types: {m.content_types.slice(0, 3).join(", ")}
                                            </span>
                                          )}
                                        </div>
                                        <div className="flex flex-wrap gap-1.5">
                                          {(m.detailed_topics || m.topics || []).map((top: any, tIdx: number) => {
                                            const tName = typeof top === "string" ? top : top.name;
                                            const tPages = typeof top === "object" && top.pages?.length ? `pp. ${top.pages.join(", ")}` : null;
                                            return (
                                              <span key={tIdx} className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] border" style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}>
                                                <span>{tName}</span>
                                                {tPages && (
                                                  <span className="text-[10px] px-1 py-0.2 rounded font-mono" style={{ background: T.surfaceSunken, color: T.textSecondary }}>
                                                    {tPages}
                                                  </span>
                                                )}
                                              </span>
                                            );
                                          })}
                                        </div>
                                      </div>
                                    ))}
                                  </div>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {analyzing && (
                  <div className="p-4 rounded-xl border border-indigo-500/30 bg-indigo-500/5 space-y-2">
                    <div className="flex items-center justify-between gap-3 text-xs font-medium">
                      <span className="flex items-center gap-2 min-w-0 truncate">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-500 shrink-0" />
                        <span className="truncate">{analysisMessage}</span>
                      </span>
                      <div className="flex items-center gap-2 shrink-0">
                        {jobEtaSeconds !== null && jobEtaSeconds > 0 && (
                          <span className="text-[11px]" style={{ color: T.textMuted }}>ETA ~{jobEtaSeconds}s</span>
                        )}
                        <span className="font-mono text-indigo-400">{analysisProgress}%</span>
                      </div>
                    </div>
                    <div className="w-full bg-slate-700/30 rounded-full h-2 overflow-hidden">
                      <div
                        className="bg-indigo-600 h-2 rounded-full transition-all duration-300"
                        style={{ width: `${analysisProgress}%` }}
                      />
                    </div>
                    <div className="flex items-center justify-end gap-2 pt-1">
                      {canContinuePartial && (
                        <button
                          type="button"
                          onClick={() => void handleContinueWithPartial()}
                          className="px-3 py-1 rounded-lg text-xs font-semibold border cursor-pointer"
                          style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}
                        >
                          Continue with Pages Read So Far
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void handleCancelAnalysis()}
                        className="px-3 py-1 rounded-lg text-xs font-semibold border cursor-pointer"
                        style={{ background: T.surface, color: T.textSecondary, borderColor: T.border }}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                <div className="flex flex-col gap-2 pt-4 border-t" style={{ borderColor: T.divider }}>
                  <div className="flex items-center justify-between flex-wrap gap-3">
                    <div className="flex items-center gap-2">
                      <button
                        onClick={handleStartAnalysis}
                        disabled={analyzing || fileList.length === 0}
                        className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2 shadow-sm transition-all"
                      >
                        {analyzing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                        {analyzing ? "Analyzing Documents..." : "Start Material Analysis"}
                      </button>
                      {!analyzing && (jobStalled || jobCancelled || fileList.some((f) => f.status === "failed" || f.status === "error")) && (
                        <button
                          type="button"
                          onClick={() => void handleRetryAnalysis()}
                          className="px-4 py-2.5 rounded-xl text-sm font-semibold border flex items-center gap-2 cursor-pointer"
                          style={{ background: T.surface, color: T.text, borderColor: T.border }}
                        >
                          <RefreshCw className="w-4 h-4" /> Retry
                        </button>
                      )}
                      {!analyzing && (jobStalled || jobCancelled) && canContinuePartial && !allFilesAnalyzed && (
                        <button
                          type="button"
                          onClick={() => void handleContinueWithPartial()}
                          className="px-4 py-2.5 rounded-xl text-sm font-semibold border flex items-center gap-2 cursor-pointer"
                          style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}
                        >
                          Continue with Pages Read So Far
                        </button>
                      )}
                    </div>

                    {!analyzing && fileList.some((f) => f.status === "partial") && (
                      <div
                        className="rounded-lg border px-3 py-2 text-xs flex items-center gap-2"
                        style={{ background: T.status.warning.bg, borderColor: T.status.warning.border, color: T.status.warning.text }}
                      >
                        <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                        <span>
                          Partial extraction notice: Modules and question generation are based on the pages read so far; unread/unreadable pages were omitted.
                        </span>
                      </div>
                    )}

                    <div className="flex items-center gap-3">
                      {!analyzing && allFilesAnalyzed && hasDetectedModules && !modulesConfirmed && (
                        <button
                          type="button"
                          onClick={() => {
                            setModulesConfirmed(true);
                            toast.success(`Confirmed ${detectedModulesList.length} detected modules! You can now proceed.`);
                          }}
                          className="px-4 py-2.5 rounded-xl text-sm font-semibold text-emerald-300 bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 flex items-center gap-2 shadow-sm transition-all animate-pulse cursor-pointer"
                        >
                          <Check className="w-4 h-4 text-emerald-400" />
                          Confirm Modules ({detectedModulesList.length})
                        </button>
                      )}

                      {allFilesAnalyzed && hasDetectedModules && modulesConfirmed && (
                        <span className="text-xs text-emerald-400 font-medium flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20">
                          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                          Modules Confirmed ({detectedModulesList.length})
                        </span>
                      )}

                      <button
                        onClick={() => {
                          setCurrentStage("details");
                          persistDraft("details");
                        }}
                        disabled={!canProceedToDetails}
                        className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2 shadow-sm transition-all cursor-pointer disabled:cursor-not-allowed"
                      >
                        Next: Paper Details <ArrowRight className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  {!canProceedToDetails && (
                    <div className="flex items-center justify-end gap-1.5 text-xs text-amber-400 font-medium pt-1">
                      <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
                      <span>Waiting for: {getDisabledReason()}</span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* ================= STEP 2: PAPER DETAILS ================= */}
          {currentStage === "details" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD, borderColor: T.border }}>
                <div>
                  <h2 className="text-xl font-bold flex items-center gap-2" style={{ color: T.text }}>
                    <Sliders className="w-6 h-6 text-indigo-500" />
                    Step 2: Examination Paper Details
                  </h2>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                    These parameters populate the formal header of the VIT Question Paper document and establish the total marks used for all blueprint validations.
                  </p>
                </div>

                {detailsError && (
                  <div
                    className="p-3.5 rounded-xl border flex items-center gap-2.5 text-xs font-semibold"
                    style={{
                      background: T.status.danger.bg,
                      borderColor: T.status.danger.border,
                      color: T.status.danger.text,
                    }}
                  >
                    <AlertCircle className="w-4 h-4 shrink-0" />
                    <span>{detailsError}</span>
                  </div>
                )}

                <div className="p-4 rounded-xl border space-y-2" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <label className="text-xs font-bold uppercase tracking-wider" style={{ color: T.textMuted }}>
                      Autofill from Course Record (Confirmed Structure / Approved Detailed Syllabus)
                    </label>
                    <button
                      type="button"
                      onClick={() => void applyCourseAutofill(selectedCourseId, paperDetails.exam_type)}
                      className="text-xs font-semibold underline cursor-pointer self-start sm:self-auto"
                      style={{ color: T.textAccent }}
                    >
                      Re-sync from selected course
                    </button>
                  </div>
                  <select
                    aria-label="Course Autofill Selector"
                    value={selectedCourseId}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setSelectedCourseId(nextId);
                      void applyCourseAutofill(nextId, paperDetails.exam_type);
                    }}
                    className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                    style={{
                      colorScheme: T.isDark ? "dark" : "light",
                      backgroundColor: T.inputBg,
                      borderColor: T.border,
                      color: T.text,
                    }}
                  >
                    {[...courses]
                      .sort((a, b) => {
                        const aOk = a.confirmed_structure_facts || a.approved_detailed_syllabus_id ? 1 : 0;
                        const bOk = b.confirmed_structure_facts || b.approved_detailed_syllabus_id ? 1 : 0;
                        return bOk - aOk;
                      })
                      .map((c) => {
                        const tags: string[] = [];
                        if (c.confirmed_structure_facts) tags.push("Confirmed Structure");
                        if (c.approved_detailed_syllabus_id) tags.push("Approved DS");
                        const suffix = tags.length ? ` — ${tags.join(", ")}` : "";
                        return (
                          <option key={c.id} value={c.id} style={{ backgroundColor: T.surface, color: T.text }}>
                            {c.course_code ? `${c.course_code}: ` : ""}{c.course_name}{suffix}
                          </option>
                        );
                      })}
                  </select>
                </div>

                {topicMismatch?.mismatch && (
                  <div
                    role="alert"
                    className="p-3.5 rounded-xl border flex items-start gap-2.5 text-xs"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{topicMismatch.message}</span>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <label className="text-xs font-semibold" style={{ color: T.textSecondary }}>Subject / Course Name</label>
                      {autoFilledFields.subject && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold" style={{ background: T.status.info.bg, color: T.status.info.text }}>
                          auto-filled from course
                        </span>
                      )}
                    </div>
                    <input
                      type="text"
                      value={paperDetails.subject}
                      onChange={(e) => {
                        setAutoFilledFields((prev) => ({ ...prev, subject: false }));
                        setPaperDetails((prev) => ({ ...prev, subject: e.target.value }));
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                      placeholder="e.g. Machine Learning"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <label className="text-xs font-semibold" style={{ color: T.textSecondary }}>
                        Course Code <span style={{ color: T.status.danger.text }}>*</span>
                      </label>
                      {autoFilledFields.course_code && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold" style={{ background: T.status.info.bg, color: T.status.info.text }}>
                          auto-filled from course
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={paperDetails.course_code}
                        onChange={(e) => {
                          const val = e.target.value;
                          setAutoFilledFields((prev) => ({ ...prev, course_code: false }));
                          setPaperDetails((prev) => ({ ...prev, course_code: val }));
                          if (val.trim() && (paperDetails.exam_type || "").trim()) setDetailsError(null);
                        }}
                        className="w-full px-3 py-2 rounded-xl text-sm border font-medium font-mono"
                        style={{
                          borderColor: !paperDetails.course_code.trim() && detailsError ? T.status.danger.text : T.border,
                          background: T.inputBg,
                          color: T.text,
                        }}
                        placeholder="e.g. PCIT15T"
                      />
                      <button
                        type="button"
                        onClick={() => void handleLookupCodeInStructure()}
                        disabled={lookupLoading}
                        className="px-3 py-2 rounded-xl text-xs font-semibold border whitespace-nowrap inline-flex items-center gap-1 cursor-pointer"
                        style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
                        title="Look up course code in cached Programme Structure index"
                      >
                        {lookupLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                        Lookup
                      </button>
                    </div>
                    {lookupMessage && (
                      <p className="text-[11px] mt-1" style={{ color: T.textMuted }}>{lookupMessage}</p>
                    )}
                  </div>

                  <div>
                    <label className="block text-xs font-semibold mb-1" style={{ color: T.textSecondary }}>
                      Exam Type <span style={{ color: T.status.danger.text }}>*</span>
                    </label>
                    <select
                      value={paperDetails.exam_type}
                      onChange={(e) => {
                        const val = e.target.value;
                        const def = examDefaults[val];
                        setPaperDetails((prev) => ({
                          ...prev,
                          exam_type: val,
                          total_marks: def ? def.total_marks : prev.total_marks,
                          duration: def ? def.duration : prev.duration,
                        }));
                        if (def) {
                          setAutoFilledFields((prev) => ({ ...prev, total_marks: true, duration: true }));
                        }
                        if (val.trim() && (paperDetails.course_code || "").trim()) setDetailsError(null);
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                      style={{
                        colorScheme: T.isDark ? "dark" : "light",
                        backgroundColor: T.inputBg,
                        borderColor: !paperDetails.exam_type.trim() && detailsError ? T.status.danger.text : T.border,
                        color: T.text,
                      }}
                    >
                      <option value="MSE-1" style={{ backgroundColor: T.surface, color: T.text }}>MSE-1 (Mid Semester Assessment 1)</option>
                      <option value="MSE-2" style={{ backgroundColor: T.surface, color: T.text }}>MSE-2 (Mid Semester Assessment 2)</option>
                      <option value="ESE" style={{ backgroundColor: T.surface, color: T.text }}>ESE (End Semester Examination)</option>
                      <option value="ISE" style={{ backgroundColor: T.surface, color: T.text }}>ISE (In Semester Examination)</option>
                      <option value="Re-exam" style={{ backgroundColor: T.surface, color: T.text }}>Re-exam (Re-Examination)</option>
                    </select>
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <label className="text-xs font-semibold" style={{ color: T.textSecondary }}>Semester</label>
                      {autoFilledFields.semester && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold" style={{ background: T.status.info.bg, color: T.status.info.text }}>
                          auto-filled from course
                        </span>
                      )}
                    </div>
                    <input
                      type="text"
                      value={paperDetails.semester}
                      onChange={(e) => {
                        setAutoFilledFields((prev) => ({ ...prev, semester: false }));
                        setPaperDetails((prev) => ({ ...prev, semester: e.target.value }));
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                      placeholder="e.g. 5 or V"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <label className="text-xs font-semibold" style={{ color: T.textSecondary }}>Department</label>
                      {autoFilledFields.department && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold" style={{ background: T.status.info.bg, color: T.status.info.text }}>
                          auto-filled from course
                        </span>
                      )}
                    </div>
                    <input
                      type="text"
                      value={paperDetails.department}
                      onChange={(e) => {
                        setAutoFilledFields((prev) => ({ ...prev, department: false }));
                        setPaperDetails((prev) => ({ ...prev, department: e.target.value }));
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                      placeholder="e.g. Information Technology"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold mb-1" style={{ color: T.textSecondary }}>Examination Date</label>
                    <input
                      type="date"
                      value={toDateInputValue(paperDetails.exam_date)}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, exam_date: fromDateInputValue(e.target.value) }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                      style={{
                        colorScheme: T.isDark ? "dark" : "light",
                        borderColor: T.border,
                        background: T.inputBg,
                        color: T.text,
                      }}
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <label className="text-xs font-semibold" style={{ color: T.textSecondary }}>Duration</label>
                      {autoFilledFields.duration && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold" style={{ background: T.status.info.bg, color: T.status.info.text }}>
                          auto-filled from course
                        </span>
                      )}
                    </div>
                    <input
                      type="text"
                      value={paperDetails.duration}
                      onChange={(e) => {
                        setAutoFilledFields((prev) => ({ ...prev, duration: false }));
                        setPaperDetails((prev) => ({ ...prev, duration: e.target.value }));
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-medium"
                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                      placeholder="e.g. 45 min or 2 hours"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <label className="text-xs font-semibold" style={{ color: T.textSecondary }}>
                        Total Marks <span style={{ color: T.textAccent }}>(Governs validation)</span>
                      </label>
                      {autoFilledFields.total_marks && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold" style={{ background: T.status.info.bg, color: T.status.info.text }}>
                          auto-filled from course
                        </span>
                      )}
                    </div>
                    <input
                      type="number"
                      value={paperDetails.total_marks}
                      onChange={(e) => {
                        const newTotal = Number(e.target.value);
                        setAutoFilledFields((prev) => ({ ...prev, total_marks: false }));
                        setPaperDetails((prev) => ({ ...prev, total_marks: newTotal }));
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border font-bold"
                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                    />
                  </div>
                </div>

                <div className="p-4 rounded-xl border flex items-center gap-3 text-xs" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                  <Info className="w-5 h-5 shrink-0" style={{ color: T.accent }} />
                  <p style={{ color: T.textSecondary }}>
                    Header text preview in DOCX: <span className="font-semibold" style={{ color: T.text }}>Semester {paperDetails.semester} – {paperDetails.department} - {paperDetails.exam_type}</span> | Date: <span className="font-semibold" style={{ color: T.text }}>{paperDetails.exam_date}</span> | <span className="font-semibold" style={{ color: T.text }}>{paperDetails.total_marks} Marks/ {paperDetails.duration}</span>
                  </p>
                </div>

                {analysisSummary && analysisSummary.modules?.length > 0 && (
                  <div className="p-4 rounded-xl border space-y-2 text-xs" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                    <div className="flex items-center justify-between font-semibold" style={{ color: T.textSecondary }}>
                      <span className="flex items-center gap-1.5" style={{ color: T.status.success.text }}>
                        <CheckCircle2 className="w-4 h-4" />
                        Grounded Reference Content Detected ({analysisSummary.modules.length} Modules)
                      </span>
                      <span style={{ color: T.textMuted }}>
                        {analysisSummary.total_files} file(s) analyzed
                      </span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mt-2">
                      {analysisSummary.modules.map((m: any, idx: number) => (
                        <div key={idx} className="p-2.5 rounded-lg border" style={{ background: T.surface, borderColor: T.border }}>
                          <div className="font-semibold" style={{ color: T.text }}>{m.title || `Module ${m.module_number}`}</div>
                          <div className="text-[11px] mt-0.5 truncate" style={{ color: T.textMuted }}>
                            Topics: {(m.topics || []).slice(0, 4).join(", ")}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {topicMismatch?.mismatch && (
                  <div
                    role="alert"
                    className="p-3.5 rounded-xl border flex items-start gap-2.5 text-xs"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{topicMismatch.message}</span>
                  </div>
                )}

                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.border }}>
                  <button
                    onClick={() => setCurrentStage("upload")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 transition-colors"
                    style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Uploads
                  </button>

                  <button
                    onClick={() => {
                      const code = (paperDetails.course_code || "").trim();
                      const exam = (paperDetails.exam_type || "").trim();
                      if (!code || !exam) {
                        const missing = [];
                        if (!code) missing.push("Course Code");
                        if (!exam) missing.push("Exam Type");
                        const msg = `Please enter ${missing.join(" and ")} before proceeding. Both are required for Question Paper downloads.`;
                        setDetailsError(msg);
                        toast.error("Required fields missing", { description: msg });
                        return;
                      }
                      setDetailsError(null);
                      setCurrentStage("weightage");
                      persistDraft("weightage");
                    }}
                    className="px-5 py-2.5 rounded-xl text-sm font-semibold shadow-sm flex items-center gap-2"
                    style={{ background: T.accent, color: T.textOnAccent }}
                  >
                    Next: Module Weightage <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* ================= STEP 3: MODULE WEIGHTAGE ================= */}
          {currentStage === "weightage" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD, borderColor: T.border }}>
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <h2 className="text-xl font-bold flex items-center gap-2" style={{ color: T.text }}>
                      <Layers className="w-6 h-6 text-indigo-500" />
                      Step 3: Module Weightage Distribution
                    </h2>
                    <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                      Manage curriculum modules detected from your materials or add units manually. Allocate target marks per module.
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      onClick={handleSuggestSplit}
                      className="px-3.5 py-1.5 rounded-xl text-xs font-semibold shadow-sm flex items-center gap-1.5"
                      style={{ background: T.accent, color: T.textOnAccent }}
                    >
                      <Sparkles className="w-3.5 h-3.5" /> AI Suggest Split
                    </button>
                    <button
                      onClick={handleAddModule}
                      className="px-3.5 py-1.5 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition-colors"
                      style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
                    >
                      <Plus className="w-3.5 h-3.5" /> Add Module
                    </button>
                  </div>
                </div>

                {/* Modules Table */}
                <div className="space-y-3">
                  {modulesConfig.map((mod, idx) => (
                    <div key={mod.id} className="p-4 rounded-xl border flex flex-col md:flex-row md:items-center justify-between gap-4" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                      <div className="flex-1 space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="px-2 py-0.5 rounded text-xs font-bold border" style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}>
                            Unit {idx + 1}
                          </span>
                          <input
                            type="text"
                            value={mod.name}
                            onChange={(e) => {
                              const updated = [...modulesConfig];
                              updated[idx].name = e.target.value;
                              setModulesConfig(updated);
                            }}
                            className="text-sm font-semibold bg-transparent border-b border-transparent hover:border-slate-400 focus:border-indigo-500 px-1 py-0.5 outline-none w-full max-w-lg"
                            style={{ color: T.text }}
                          />
                        </div>

                        {mod.topics?.length > 0 && (
                          <div className="flex flex-wrap gap-1 mt-1 text-xs">
                            {mod.topics.slice(0, 5).map((t, tIdx) => (
                              <span key={tIdx} className="px-2 py-0.5 rounded border" style={{ background: T.surface, color: T.textSecondary, borderColor: T.border }}>
                                {t}
                              </span>
                            ))}
                            {mod.topics.length > 5 && (
                              <span className="px-2 py-0.5 rounded border" style={{ background: T.surface, color: T.textMuted, borderColor: T.border }}>
                                +{mod.topics.length - 5} more
                              </span>
                            )}
                          </div>
                        )}
                      </div>

                      <div className="flex items-center gap-4 shrink-0">
                        <div className="flex items-center gap-2">
                          <label className="text-xs font-semibold" style={{ color: T.textMuted }}>Target Marks:</label>
                          <input
                            type="number"
                            value={mod.target_marks}
                            onChange={(e) => {
                              const updated = [...modulesConfig];
                              updated[idx].target_marks = Number(e.target.value);
                              setModulesConfig(updated);
                            }}
                            className="w-16 px-2 py-1 text-xs rounded-lg border text-center font-bold font-mono"
                            style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                          />
                        </div>

                        <button
                          onClick={() => handleDeleteModule(mod.id)}
                          className="p-1.5 hover:text-red-400 transition-colors rounded-lg"
                          style={{ color: T.textMuted }}
                          title="Delete module"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Running Total Counter */}
                <div className="p-4 rounded-xl border flex items-center justify-between" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                  <div className="flex items-center gap-3">
                    <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textMuted }}>Weightage Allocation Total:</span>
                    <span className="text-sm font-bold font-mono" style={{ color: isWeightageBalanced ? T.status.success.text : T.status.warning.text }}>
                      {runningWeightageTotal} / {totalMarks} Marks
                    </span>
                  </div>

                  <div>
                    {isWeightageBalanced ? (
                      <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1.5" style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}>
                        <CheckCircle2 className="w-3.5 h-3.5" /> Balanced
                      </span>
                    ) : (
                      <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1.5" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                        <AlertTriangle className="w-3.5 h-3.5" /> Difference: {totalMarks - runningWeightageTotal} Marks
                      </span>
                    )}
                  </div>
                </div>

                {topicMismatch?.mismatch && (
                  <div
                    role="alert"
                    className="p-3.5 rounded-xl border flex items-start gap-2.5 text-xs"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{topicMismatch.message}</span>
                  </div>
                )}

                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.border }}>
                  <button
                    onClick={() => setCurrentStage("details")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 transition-colors"
                    style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Paper Details
                  </button>

                  <button
                    onClick={() => {
                      setCurrentStage("skeleton");
                      persistDraft("skeleton");
                    }}
                    className="px-5 py-2.5 rounded-xl text-sm font-semibold shadow-sm flex items-center gap-2"
                    style={{ background: T.accent, color: T.textOnAccent }}
                  >
                    Next: Skeleton Builder <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* ================= STEP 4: SKELETON BUILDER & SUB-QUESTION MAPPING ================= */}
          {currentStage === "skeleton" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD, borderColor: T.border }}>
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <h2 className="text-xl font-bold flex items-center gap-2" style={{ color: T.text }}>
                      <CheckSquare className="w-6 h-6 text-indigo-500" />
                      Step 4: Skeleton Builder & Mapping
                    </h2>
                    <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                      Construct question structure, configure choice rules, and map each sub-question independently to modules, topics, COs, and Bloom levels.
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => applyPresetBlueprint("mse20")}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors"
                      style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}
                    >
                      MSE 20M
                    </button>
                    <button
                      onClick={() => applyPresetBlueprint("mse30")}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors"
                      style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}
                    >
                      MSE 30M
                    </button>
                    <button
                      onClick={() => applyPresetBlueprint("ese60")}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors"
                      style={{ background: T.status.info.bg, color: T.status.info.text, borderColor: T.status.info.border }}
                    >
                      ESE 60M
                    </button>
                  </div>
                </div>

                {/* Major Questions and Sub-questions */}
                <div className="space-y-5">
                  {questionsConfig.map((q, qIdx) => {
                    const qAttemptedMarks = (() => {
                      const marksArr = q.sub_questions.map((sq) => Number(sq.marks) || 0);
                      if (q.attempt_rule === "solve_any") {
                        const sorted = [...marksArr].sort((a, b) => b - a);
                        const n = Math.min(q.num_attempt || 1, sorted.length);
                        return sorted.slice(0, n).reduce((a, b) => a + b, 0);
                      }
                      return marksArr.reduce((a, b) => a + b, 0);
                    })();

                    return (
                      <div key={qIdx} className="p-5 rounded-2xl border space-y-4" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b pb-3" style={{ borderColor: T.border }}>
                          <div className="flex items-center gap-3">
                            <span className="font-bold text-sm" style={{ color: T.textAccent }}>Question {q.question_number}</span>
                            <span className="text-xs font-mono font-semibold" style={{ color: T.textMuted }}>
                              (Attempted: {qAttemptedMarks} Marks)
                            </span>
                          </div>

                          <div className="flex items-center gap-3 text-xs">
                            <label style={{ color: T.textMuted }}>Attempt Rule:</label>
                            <select
                              value={q.attempt_rule}
                              onChange={(e) => {
                                const updated = [...questionsConfig];
                                updated[qIdx].attempt_rule = e.target.value as "attempt_all" | "solve_any";
                                if (e.target.value === "solve_any" && !updated[qIdx].num_attempt) {
                                  updated[qIdx].num_attempt = Math.max(1, updated[qIdx].sub_questions.length - 1);
                                }
                                setQuestionsConfig(updated);
                              }}
                              className="px-2 py-1 text-xs rounded-lg border font-medium"
                              style={{
                                colorScheme: T.isDark ? "dark" : "light",
                                backgroundColor: T.inputBg,
                                borderColor: T.border,
                                color: T.text,
                              }}
                            >
                              <option value="attempt_all" style={{ backgroundColor: T.surface, color: T.text }}>Attempt all</option>
                              <option value="solve_any" style={{ backgroundColor: T.surface, color: T.text }}>Solve any N of M</option>
                            </select>

                            {q.attempt_rule === "solve_any" && (
                              <div className="flex items-center gap-1.5">
                                <label style={{ color: T.textMuted }}>Solve Any:</label>
                                <input
                                  type="number"
                                  min={1}
                                  max={q.sub_questions.length}
                                  value={q.num_attempt || 1}
                                  onChange={(e) => {
                                    const updated = [...questionsConfig];
                                    updated[qIdx].num_attempt = Number(e.target.value);
                                    setQuestionsConfig(updated);
                                  }}
                                  className="w-12 px-1.5 py-1 text-xs rounded border text-center font-bold"
                                  style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                                />
                                <span style={{ color: T.textMuted }}>of {q.sub_questions.length}</span>
                              </div>
                            )}

                            <input
                              type="text"
                              value={q.choice_rule || ""}
                              onChange={(e) => {
                                const updated = [...questionsConfig];
                                updated[qIdx].choice_rule = e.target.value;
                                setQuestionsConfig(updated);
                              }}
                              className="px-2 py-1 text-xs rounded border w-48 font-medium"
                              style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                              placeholder="Choice rule caption"
                            />

                            <button
                              onClick={() => removeMajorQuestion(qIdx)}
                              className="p-1 hover:text-red-400 transition-colors"
                              style={{ color: T.textMuted }}
                              title="Remove Question"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>

                        {/* Sub-questions rows */}
                        <div className="space-y-2">
                          <div className="grid grid-cols-12 gap-2 text-xs font-semibold uppercase tracking-wider px-2" style={{ color: T.textMuted }}>
                            <span className="col-span-1 text-center">Sub</span>
                            <span className="col-span-1 text-center">Marks</span>
                            <span className="col-span-2">Module</span>
                            <span className="col-span-2">Topic</span>
                            <span className="col-span-2">Question Type</span>
                            <span className="col-span-2">CO Mapped</span>
                            <span className="col-span-1">Bloom</span>
                            <span className="col-span-1 text-center">Action</span>
                          </div>

                          {q.sub_questions.map((sq, sIdx) => {
                            const selectedMod = modulesConfig.find((m) => m.id === sq.module_id);
                            const availableTopics = selectedMod?.topics || [];
                            const availableTypes = (sq.module_id && moduleQuestionTypes[sq.module_id]) || [
                              "Theory / Conceptual",
                              "Short Answer",
                              "Numerical / Calculation",
                              "Derivation / Proof",
                              "Diagram / Architecture",
                              "Case Study / Application",
                              "Custom",
                            ];

                            return (
                              <div key={sIdx} className="grid grid-cols-12 gap-2 items-center p-2.5 rounded-xl text-xs border" style={{ borderColor: T.border, background: T.surface }}>
                                <span className="col-span-1 font-bold text-center" style={{ color: T.textAccent }}>{sq.sub_letter}</span>

                                <div className="col-span-1">
                                  <input
                                    type="number"
                                    value={sq.marks}
                                    onChange={(e) => {
                                      const updated = [...questionsConfig];
                                      updated[qIdx].sub_questions[sIdx].marks = Number(e.target.value);
                                      setQuestionsConfig(updated);
                                    }}
                                    className="w-full px-1.5 py-1 text-xs rounded border text-center font-bold font-mono"
                                    style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                                  />
                                </div>

                                <div className="col-span-2">
                                  <select
                                    value={sq.module_id}
                                    onChange={(e) => {
                                      const updated = [...questionsConfig];
                                      const newModId = e.target.value;
                                      updated[qIdx].sub_questions[sIdx].module_id = newModId;
                                      const modObj = modulesConfig.find((m) => m.id === newModId);
                                      updated[qIdx].sub_questions[sIdx].topic = modObj?.topics[0] || "";
                                      setQuestionsConfig(updated);
                                      if (newModId && !moduleQuestionTypes[newModId]) {
                                        fetchQuestionTypesForModule(newModId, modObj?.name);
                                      }
                                    }}
                                    className="w-full px-2 py-1 rounded-lg border text-xs font-medium"
                                    style={{
                                      colorScheme: T.isDark ? "dark" : "light",
                                      backgroundColor: T.inputBg,
                                      borderColor: T.border,
                                      color: T.text,
                                    }}
                                  >
                                    <option value="" style={{ backgroundColor: T.surface, color: T.text }}>-- Select Module --</option>
                                    {modulesConfig.map((m) => (
                                      <option key={m.id} value={m.id} style={{ backgroundColor: T.surface, color: T.text }}>
                                        {m.name}
                                      </option>
                                    ))}
                                  </select>
                                </div>

                                <div className="col-span-2">
                                  {availableTopics.length > 0 ? (
                                    <select
                                      value={sq.topic || ""}
                                      onChange={(e) => {
                                        const updated = [...questionsConfig];
                                        updated[qIdx].sub_questions[sIdx].topic = e.target.value;
                                        setQuestionsConfig(updated);
                                      }}
                                      className="w-full px-2 py-1 rounded-lg border text-xs font-medium"
                                      style={{
                                        colorScheme: T.isDark ? "dark" : "light",
                                        backgroundColor: T.inputBg,
                                        borderColor: T.border,
                                        color: T.text,
                                      }}
                                    >
                                      <option value="" style={{ backgroundColor: T.surface, color: T.text }}>-- Choose Topic --</option>
                                      {availableTopics.map((top, tIdx) => (
                                        <option key={tIdx} value={top} style={{ backgroundColor: T.surface, color: T.text }}>
                                          {top}
                                        </option>
                                      ))}
                                    </select>
                                  ) : (
                                    <input
                                      type="text"
                                      value={sq.topic || ""}
                                      onChange={(e) => {
                                        const updated = [...questionsConfig];
                                        updated[qIdx].sub_questions[sIdx].topic = e.target.value;
                                        setQuestionsConfig(updated);
                                      }}
                                      placeholder="Type subtopic"
                                      className="w-full px-2 py-1 rounded-lg border text-xs"
                                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                                    />
                                  )}
                                </div>

                                <div className="col-span-2 space-y-1">
                                  <select
                                    value={sq.question_type || ""}
                                    onChange={(e) => {
                                      const updated = [...questionsConfig];
                                      updated[qIdx].sub_questions[sIdx].question_type = e.target.value;
                                      setQuestionsConfig(updated);
                                    }}
                                    className="w-full px-2 py-1 rounded-lg border text-xs font-medium"
                                    style={{
                                      colorScheme: T.isDark ? "dark" : "light",
                                      backgroundColor: T.inputBg,
                                      borderColor: T.border,
                                      color: T.text,
                                    }}
                                  >
                                    <option value="" style={{ backgroundColor: T.surface, color: T.text }}>-- Select Type --</option>
                                    {availableTypes.map((t, tIdx) => (
                                      <option key={tIdx} value={t} style={{ backgroundColor: T.surface, color: T.text }}>
                                        {t}
                                      </option>
                                    ))}
                                  </select>
                                  {sq.question_type === "Custom" && (
                                    <input
                                      type="text"
                                      placeholder="Custom style..."
                                      value={sq.custom_question_type || ""}
                                      onChange={(e) => {
                                        const updated = [...questionsConfig];
                                        updated[qIdx].sub_questions[sIdx].custom_question_type = e.target.value;
                                        setQuestionsConfig(updated);
                                      }}
                                      className="w-full px-1.5 py-0.5 rounded border text-[11px]"
                                      style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                                    />
                                  )}
                                </div>

                                <div className="col-span-2">
                                  <input
                                    type="text"
                                    value={sq.co_mapped || ""}
                                    onChange={(e) => {
                                      const updated = [...questionsConfig];
                                      updated[qIdx].sub_questions[sIdx].co_mapped = e.target.value;
                                      setQuestionsConfig(updated);
                                    }}
                                    list="co-options"
                                    placeholder="e.g. CO1"
                                    className="w-full px-2 py-1 rounded-lg border text-xs font-mono font-medium"
                                    style={{ borderColor: T.border, background: T.inputBg, color: T.text }}
                                  />
                                  <datalist id="co-options">
                                    {courseOutcomes.map((co) => (
                                      <option key={co} value={co} />
                                    ))}
                                  </datalist>
                                </div>

                                <div className="col-span-1">
                                  <select
                                    value={sq.bloom_level || ""}
                                    onChange={(e) => {
                                      const updated = [...questionsConfig];
                                      updated[qIdx].sub_questions[sIdx].bloom_level = e.target.value;
                                      setQuestionsConfig(updated);
                                    }}
                                    className="w-full px-1 py-1 rounded-lg border text-xs font-medium"
                                    style={{
                                      colorScheme: T.isDark ? "dark" : "light",
                                      backgroundColor: T.inputBg,
                                      borderColor: T.border,
                                      color: T.text,
                                    }}
                                  >
                                    <option value="" style={{ backgroundColor: T.surface, color: T.text }}>--</option>
                                    <option value="Understand" style={{ backgroundColor: T.surface, color: T.text }}>Understand</option>
                                    <option value="Apply" style={{ backgroundColor: T.surface, color: T.text }}>Apply</option>
                                    <option value="Analyze" style={{ backgroundColor: T.surface, color: T.text }}>Analyze</option>
                                    <option value="Evaluate" style={{ backgroundColor: T.surface, color: T.text }}>Evaluate</option>
                                    <option value="Create" style={{ backgroundColor: T.surface, color: T.text }}>Create</option>
                                  </select>
                                </div>

                                <div className="col-span-1 text-center">
                                  <button
                                    onClick={() => removeSubQuestion(qIdx, sIdx)}
                                    className="p-1 hover:text-red-400 transition-colors"
                                    style={{ color: T.textMuted }}
                                    title="Delete sub-question"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              </div>
                            );
                          })}

                          <button
                            onClick={() => addSubQuestion(qIdx)}
                            className="text-xs font-semibold flex items-center gap-1 mt-2"
                            style={{ color: T.textAccent }}
                          >
                            <Plus className="w-3.5 h-3.5" /> Add Sub-question option
                          </button>
                        </div>
                      </div>
                    );
                  })}

                  <button
                    onClick={addMajorQuestion}
                    className="w-full py-3 rounded-2xl border border-dashed text-xs font-semibold flex items-center justify-center gap-2 transition-all hover:opacity-90"
                    style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                  >
                    <Plus className="w-4 h-4" /> Add Major Question
                  </button>
                </div>

                {/* Validation and Balance Bar */}
                <div className="p-4 rounded-xl border space-y-3" style={{ borderColor: T.border, background: T.surfaceSunken }}>
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: T.textMuted }}>Attempted Marks:</span>
                      <span className="text-base font-bold font-mono" style={{ color: isMarksBalanced ? T.status.success.text : T.status.warning.text }}>
                        {computedAttemptedMarks} / {totalMarks} Marks
                      </span>
                      {isMarksBalanced ? (
                        <span className="px-2 py-0.5 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.success.bg, color: T.status.success.text, borderColor: T.status.success.border }}>
                          <CheckCircle2 className="w-3 h-3" /> Balanced
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                          <AlertTriangle className="w-3 h-3" /> Mismatch ({totalMarks - computedAttemptedMarks} Marks)
                        </span>
                      )}
                    </div>

                    <div>
                      {hasWeightageWarning && (
                        <span className="px-2.5 py-1 rounded-full text-xs font-medium border flex items-center gap-1" style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}>
                          <AlertTriangle className="w-3.5 h-3.5" /> Weightage deviation &gt;10% detected
                        </span>
                      )}
                    </div>
                  </div>

                  {blockingErrors.length > 0 && (
                    <div className="p-3 rounded-xl border text-xs space-y-1" style={{ background: T.status.danger.bg, borderColor: T.status.danger.border, color: T.status.danger.text }}>
                      <span className="font-semibold flex items-center gap-1.5" style={{ color: T.status.danger.text }}>
                        <AlertCircle className="w-4 h-4" /> Blocking Validation Issues:
                      </span>
                      <ul className="list-disc list-inside space-y-0.5">
                        {blockingErrors.map((err, i) => (
                          <li key={i}>{err}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>

                {generating && (
                  <div className="p-4 rounded-2xl border space-y-2.5" style={{ background: T.status.info.bg, borderColor: T.status.info.border }}>
                    <div className="flex items-center justify-between text-xs gap-2">
                      <span className="font-semibold flex items-center gap-2 min-w-0" style={{ color: T.status.info.text }}>
                        <Loader2 className="w-4 h-4 animate-spin flex-shrink-0" />
                        <span className="truncate">{generationStepLabel || generationMessage || "Running Planner + Generator + Verifier pipeline..."}</span>
                      </span>
                      <span className="font-bold font-mono flex-shrink-0" style={{ color: T.status.info.text }}>{generationProgress}%</span>
                    </div>
                    <div className="w-full rounded-full h-2 overflow-hidden" style={{ background: T.surfaceSunken }}>
                      <div
                        className="bg-indigo-600 h-2 rounded-full transition-all duration-300"
                        style={{ width: `${Math.max(5, generationProgress)}%` }}
                      />
                    </div>
                    <p className="text-[11px]" style={{ color: T.textMuted }}>
                      {generationMessage || "Generating questions scoped strictly to uploaded course materials with Jaccard uniqueness checks, term grounding, and zero cross-domain leakage."}
                    </p>
                  </div>
                )}

                {!generating && generationError && (
                  <div
                    role="alert"
                    className="p-4 rounded-2xl border flex items-center justify-between gap-3 text-xs"
                    style={{ background: T.status.danger.bg, borderColor: T.status.danger.border, color: T.status.danger.text }}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <AlertCircle className="w-4 h-4 flex-shrink-0" />
                      <span className="break-words">{generationError}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleGenerate(true)}
                      className="px-3 py-1.5 rounded-lg font-semibold border flex-shrink-0"
                      style={{ borderColor: T.status.danger.border, background: T.cardBg, color: T.text }}
                    >
                      Retry
                    </button>
                  </div>
                )}

                {topicMismatch?.mismatch && (
                  <div
                    role="alert"
                    className="p-3.5 rounded-xl border flex items-start gap-2.5 text-xs"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{topicMismatch.message}</span>
                  </div>
                )}

                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.border }}>
                  <button
                    onClick={() => setCurrentStage("weightage")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 transition-colors"
                    style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Weightage
                  </button>

                  <div className="flex items-center gap-3">
                    <button
                      onClick={handleSaveSettings}
                      disabled={savingSettings}
                      className="px-4 py-2.5 rounded-xl text-sm font-semibold border flex items-center gap-2 transition-colors"
                      style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
                    >
                      {savingSettings ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                      Save Draft
                    </button>

                    <button
                      onClick={() => handleGenerate(false)}
                      disabled={generating || blockingErrors.length > 0}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold flex items-center gap-2 shadow-sm transition-opacity"
                      style={{
                        background: (generating || blockingErrors.length > 0) ? (T.isDark ? "#2D3167" : "#CBD5E1") : T.accent,
                        color: (generating || blockingErrors.length > 0) ? T.textMuted : T.textOnAccent,
                        cursor: (generating || blockingErrors.length > 0) ? "not-allowed" : "pointer",
                      }}
                    >
                      {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                      {generating ? `Generating (${generationProgress}%)...` : "Generate Questions"}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ================= STEP 5: REVIEW, QUESTIONS & EXPORT ================= */}
          {currentStage === "questions" && (
            <div className="space-y-6">
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-6 rounded-2xl" style={{ ...CARD }}>
                <div>
                  <h2 className="text-xl font-bold flex items-center gap-2" style={{ color: T.text }}>
                    <FileText className="w-6 h-6" style={{ color: T.accent }} />
                    Step 5: Review Questions & VIT Export
                  </h2>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                    Review grounded questions mirroring your skeleton blueprint. Inline edit, regenerate individual slots, or approve.
                  </p>
                </div>

                <div className="flex items-center flex-wrap gap-2.5">
                  <button
                    onClick={handleApproveAll}
                    disabled={approvingAll || questions.length === 0}
                    className="px-3.5 py-2 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition-all shadow-sm"
                    style={{
                      background: T.status.success.bg,
                      color: T.status.success.text,
                      borderColor: T.status.success.border,
                      opacity: (approvingAll || questions.length === 0) ? 0.6 : 1,
                      cursor: (approvingAll || questions.length === 0) ? "not-allowed" : "pointer",
                    }}
                  >
                    {approvingAll ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
                    Approve All
                  </button>

                  <button
                    onClick={() => void handleDownload()}
                    disabled={questions.length === 0}
                    className="px-4 py-2 rounded-xl text-xs font-semibold border flex items-center gap-1.5 shadow-sm transition-opacity"
                    style={{
                      background: questions.length === 0 ? T.surfaceSunken : T.surfaceRaised,
                      color: questions.length === 0 ? T.textMuted : T.text,
                      borderColor: T.border,
                      cursor: questions.length === 0 ? "not-allowed" : "pointer",
                    }}
                  >
                    <Download className="w-3.5 h-3.5" /> Download paper
                  </button>

                  <button
                    onClick={() => void handleDownloadAudit(activePaperId || undefined)}
                    disabled={questions.length === 0 || auditExportTarget !== null}
                    className="px-4 py-2 rounded-xl text-xs font-semibold border flex items-center gap-1.5 shadow-sm transition-opacity"
                    style={{
                      background: questions.length === 0 ? T.surfaceSunken : T.surfaceRaised,
                      color: questions.length === 0 ? T.textMuted : T.text,
                      borderColor: T.border,
                      cursor: questions.length === 0 ? "not-allowed" : "pointer",
                    }}
                  >
                    {auditExportTarget ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileCheck className="w-3.5 h-3.5" />}
                    Download Audit
                  </button>

                  <button
                    onClick={() => void handleDownloadPaperAndAudit(activePaperId || undefined)}
                    disabled={questions.length === 0 || bundleExportTarget !== null}
                    className="px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 shadow-sm transition-opacity"
                    style={{
                      background: questions.length === 0 ? T.surfaceSunken : T.accent,
                      color: questions.length === 0 ? T.textMuted : T.textOnAccent,
                      cursor: questions.length === 0 ? "not-allowed" : "pointer",
                    }}
                  >
                    {bundleExportTarget ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                    Download Paper + Audit
                  </button>

                  <button
                    onClick={handleFinalize}
                    disabled={questions.length === 0}
                    className="px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 shadow-sm transition-opacity"
                    style={{
                      background: questions.length === 0 ? T.surfaceSunken : "#047857",
                      color: questions.length === 0 ? T.textMuted : "#FFFFFF",
                      cursor: questions.length === 0 ? "not-allowed" : "pointer",
                    }}
                  >
                    <CheckSquare className="w-3.5 h-3.5" /> Finalize to Audit
                  </button>
                </div>
              </div>

              {questions.length === 0 ? (
                <div className="p-12 text-center rounded-2xl" style={{ ...CARD }}>
                  <FileText className="w-10 h-10 mx-auto mb-3" style={{ color: T.textMuted }} />
                  <p className="text-base font-semibold" style={{ color: T.text }}>No questions generated yet</p>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>Configure your paper blueprint in Step 4 and click 'Generate Questions'.</p>
                  <button
                    onClick={() => setCurrentStage("skeleton")}
                    className="mt-4 px-4 py-2 rounded-lg text-sm font-medium shadow-sm"
                    style={{ background: T.accent, color: T.textOnAccent }}
                  >
                    Go to Skeleton Builder
                  </button>
                </div>
              ) : (
                <div className="space-y-6">
                  {(() => {
                    const grouped: Record<number, QuestionItem[]> = {};
                    questions.forEach((q) => {
                      const qNum = q.question_number || 1;
                      if (!grouped[qNum]) grouped[qNum] = [];
                      grouped[qNum].push(q);
                    });

                    return Object.entries(grouped).map(([qNumStr, subList]) => {
                      const qNum = Number(qNumStr);
                      const choiceCaption = subList[0]?.choice_rule || `Question ${qNum}`;

                      return (
                        <div
                          key={qNum}
                          className="p-6 rounded-2xl space-y-4 border"
                          style={{ ...CARD, borderColor: T.border }}
                        >
                          <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: T.border }}>
                            <div className="flex items-center gap-2.5">
                              <span className="font-extrabold text-base" style={{ color: T.textAccent }}>
                                Question {qNum}
                              </span>
                              <span
                                className="text-xs px-2.5 py-0.5 rounded-md font-semibold border"
                                style={{
                                  background: T.status.info.bg,
                                  color: T.status.info.text,
                                  borderColor: T.status.info.border,
                                }}
                              >
                                {choiceCaption}
                              </span>
                            </div>
                            <span className="text-xs font-medium" style={{ color: T.textSecondary }}>
                              {subList.length} sub-question option{subList.length > 1 ? "s" : ""}
                            </span>
                          </div>

                          <div className="space-y-4">
                            {subList.map((q) => {
                              const isExpanded = !!expandedAnswer[q.id];
                              const isEditing = editingQuestionId === q.id;
                              const isRegenerating = regeneratingQuestionId === q.id;
                              const isApproving = approvingQuestionId === q.id;
                              const isFlagged = q.status === "flagged" || q.needs_faculty_edit;
                              const isApproved = q.status === "approved";

                              return (
                                <div
                                  key={q.id}
                                  className="p-5 rounded-xl space-y-3.5 border transition-all"
                                  style={{
                                    borderColor: isFlagged ? T.status.warning.border : T.border,
                                    background: isFlagged
                                      ? (T.isDark ? "rgba(245, 158, 11, 0.08)" : "#FFFBEB")
                                      : (T.isDark ? "rgba(255, 255, 255, 0.02)" : T.surface),
                                    color: T.text,
                                  }}
                                >
                                  {/* Sub-question metadata row */}
                                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 text-xs border-b pb-2.5" style={{ borderColor: T.border }}>
                                    <div className="flex items-center flex-wrap gap-2">
                                      <span className="font-bold text-sm" style={{ color: T.textAccent }}>
                                        Q{q.question_number}.{q.sub_letter}
                                      </span>
                                      <span
                                        className="px-2 py-0.5 rounded font-medium border"
                                        style={{ background: T.surfaceSunken, color: T.text, borderColor: T.border }}
                                      >
                                        Module {q.module_no}
                                      </span>
                                      {q.subtopic && (
                                        <span
                                          className="px-2 py-0.5 rounded font-medium max-w-xs truncate border"
                                          style={{ background: T.surfaceSunken, color: T.textSecondary, borderColor: T.border }}
                                          title={q.subtopic}
                                        >
                                          {q.subtopic}
                                        </span>
                                      )}
                                      <span
                                        className="px-2 py-0.5 rounded font-medium border"
                                        style={{
                                          background: T.isDark ? "rgba(168, 85, 247, 0.15)" : "#F3E8FF",
                                          color: T.isDark ? "#D8B4FE" : "#6B21A8",
                                          borderColor: T.isDark ? "rgba(168, 85, 247, 0.3)" : "#E9D5FF",
                                        }}
                                      >
                                        {q.question_type || q.archetype || "Conceptual"}
                                      </span>
                                      <span
                                        className="px-2 py-0.5 rounded font-medium border"
                                        style={{
                                          background: T.status.info.bg,
                                          color: T.status.info.text,
                                          borderColor: T.status.info.border,
                                        }}
                                      >
                                        {q.co_mapped}
                                      </span>
                                      <span
                                        className="px-2 py-0.5 rounded font-medium border"
                                        style={{
                                          background: T.status.warning.bg,
                                          color: T.status.warning.text,
                                          borderColor: T.status.warning.border,
                                        }}
                                      >
                                        {q.bloom_level}
                                      </span>
                                      <span className="font-bold px-2 py-0.5 rounded border" style={{ background: T.surfaceSunken, color: T.text, borderColor: T.border }}>
                                        {q.marks} Marks
                                      </span>
                                    </div>

                                    {/* Verification / Approval status badge */}
                                    <div>
                                      {isApproved ? (
                                        <span
                                          className="px-2.5 py-1 rounded-full text-xs font-semibold border flex items-center gap-1.5"
                                          style={{
                                            background: T.status.success.bg,
                                            color: T.status.success.text,
                                            borderColor: T.status.success.border,
                                          }}
                                        >
                                          <CheckCircle2 className="w-3.5 h-3.5" /> Approved
                                        </span>
                                      ) : isFlagged ? (
                                        <span
                                          className="px-2.5 py-1 rounded-full text-xs font-semibold border flex items-center gap-1.5"
                                          style={{
                                            background: T.status.warning.bg,
                                            color: T.status.warning.text,
                                            borderColor: T.status.warning.border,
                                          }}
                                        >
                                          <AlertTriangle className="w-3.5 h-3.5" /> Needs Faculty Edit
                                        </span>
                                      ) : (
                                        <span
                                          className="px-2.5 py-1 rounded-full text-xs font-semibold border flex items-center gap-1.5"
                                          style={{
                                            background: T.status.info.bg,
                                            color: T.status.info.text,
                                            borderColor: T.status.info.border,
                                          }}
                                        >
                                          <FileCheck className="w-3.5 h-3.5" /> Grounded & Verified
                                        </span>
                                      )}
                                    </div>
                                  </div>

                                  {/* Flag reason notice if ungrounded or failed verification */}
                                  {isFlagged && (
                                    <div
                                      className="p-3 rounded-xl border text-xs flex items-start gap-2"
                                      style={{
                                        background: T.status.warning.bg,
                                        borderColor: T.status.warning.border,
                                        color: T.status.warning.text,
                                      }}
                                    >
                                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                                      <div>
                                        <span className="font-bold">Verification Check Notice: </span>
                                        {q.flag_reason || "Source content insufficient or verification check flagged for faculty review."}
                                      </div>
                                    </div>
                                  )}

                                  {/* Regenerate error notice if previous version kept */}
                                  {q.regenerate_error && (
                                    <div
                                      className="p-3 rounded-xl border text-xs flex items-start gap-2"
                                      style={{
                                        background: T.status.warning.bg,
                                        borderColor: T.status.warning.border,
                                        color: T.status.warning.text,
                                      }}
                                    >
                                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                                      <div>
                                        <span className="font-bold">Regenerate Notice: </span>
                                        Regenerate failed: {q.regenerate_error}; your previous version was kept.
                                      </div>
                                    </div>
                                  )}

                                  {/* Question content */}
                                  {isEditing ? (
                                    <div className="space-y-2">
                                      <textarea
                                        value={editText}
                                        onChange={(e) => setEditText(e.target.value)}
                                        rows={4}
                                        className="w-full p-3 rounded-lg border text-sm leading-relaxed"
                                        style={{
                                          background: T.inputBg,
                                          borderColor: T.border,
                                          color: T.text,
                                        }}
                                      />
                                      <div className="flex justify-end gap-2">
                                        <button
                                          onClick={() => setEditingQuestionId(null)}
                                          className="px-3 py-1 rounded text-xs border font-medium transition-colors"
                                          style={{
                                            borderColor: T.border,
                                            background: T.surfaceSunken,
                                            color: T.textSecondary,
                                          }}
                                        >
                                          Cancel
                                        </button>
                                        <button
                                          onClick={() => handleSaveEdit(q.id)}
                                          className="px-3 py-1 rounded text-xs font-semibold shadow-sm transition-opacity"
                                          style={{
                                            background: T.accent,
                                            color: T.textOnAccent,
                                          }}
                                        >
                                          Save & Approve
                                        </button>
                                      </div>
                                    </div>
                                  ) : (
                                    <p className="text-sm leading-relaxed whitespace-pre-wrap" style={{ color: T.text }}>
                                      {q.question_text}
                                    </p>
                                  )}

                                  {/* Bottom info & controls */}
                                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 pt-2 text-xs border-t" style={{ borderColor: T.border, color: T.textSecondary }}>
                                    <div>
                                      {q.source_file && (
                                        <span>
                                          Grounding: <strong style={{ color: T.text }}>{q.source_file}</strong> (p. {q.source_page || 1})
                                        </span>
                                      )}
                                    </div>

                                    <div className="flex items-center gap-2">
                                      <button
                                        onClick={() => {
                                          setEditingQuestionId(q.id);
                                          setEditText(q.question_text);
                                        }}
                                        className="px-2.5 py-1 rounded-lg border flex items-center gap-1 font-medium transition-colors"
                                        style={{
                                          borderColor: T.border,
                                          background: T.surfaceSunken,
                                          color: T.text,
                                        }}
                                        title="Inline edit text"
                                      >
                                        <Edit2 className="w-3 h-3" /> Edit
                                      </button>

                                      <button
                                        onClick={() => handleRegenerateQuestion(q.id)}
                                        disabled={isRegenerating}
                                        className="px-2.5 py-1 rounded-lg border flex items-center gap-1 font-medium transition-colors"
                                        style={{
                                          borderColor: T.border,
                                          background: T.surfaceSunken,
                                          color: T.textAccent,
                                          opacity: isRegenerating ? 0.6 : 1,
                                          cursor: isRegenerating ? "not-allowed" : "pointer",
                                        }}
                                        title="Regenerate question keeping slot properties"
                                      >
                                        {isRegenerating ? (
                                          <Loader2 className="w-3 h-3 animate-spin" />
                                        ) : (
                                          <RefreshCw className="w-3 h-3" />
                                        )}
                                        {isRegenerating ? "Regenerating..." : "Regenerate"}
                                      </button>

                                      {Array.isArray(q.versions) && q.versions.length > 0 && (
                                        <button
                                          onClick={() => handleUndoQuestion(q.id)}
                                          className="px-2.5 py-1 rounded-lg border flex items-center gap-1 font-medium transition-colors"
                                          style={{
                                            borderColor: T.border,
                                            background: T.surfaceSunken,
                                            color: T.text,
                                          }}
                                          title={`Revert to previous version (${q.versions.length} available)`}
                                        >
                                          <RotateCcw className="w-3 h-3" /> Undo ({q.versions.length})
                                        </button>
                                      )}

                                      {!isApproved && (
                                        <button
                                          onClick={() => handleApproveQuestion(q.id)}
                                          disabled={isApproving}
                                          className="px-2.5 py-1 rounded-lg border flex items-center gap-1 font-medium transition-colors"
                                          style={{
                                            background: T.status.success.bg,
                                            borderColor: T.status.success.border,
                                            color: T.status.success.text,
                                            opacity: isApproving ? 0.6 : 1,
                                            cursor: isApproving ? "not-allowed" : "pointer",
                                          }}
                                          title="Approve this question"
                                        >
                                          {isApproving ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
                                          Approve
                                        </button>
                                      )}

                                      <button
                                        onClick={() => setExpandedAnswer((prev) => ({ ...prev, [q.id]: !isExpanded }))}
                                        className="flex items-center gap-1 ml-1 font-medium transition-colors cursor-pointer"
                                        style={{ color: T.textAccent }}
                                      >
                                        {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                                        Model Answer
                                      </button>
                                    </div>
                                  </div>

                                  {isExpanded && q.model_answer_outline && (
                                    <div className="p-4 rounded-xl text-xs space-y-1.5 border" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                                      <p className="font-semibold" style={{ color: T.text }}>Model Answer & Evaluation Rubric:</p>
                                      <pre className="font-sans whitespace-pre-wrap leading-relaxed" style={{ color: T.textSecondary }}>
                                        {q.model_answer_outline}
                                      </pre>
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      );
                    });
                  })()}
                </div>
              )}

              {/* Navigation Back */}
              <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.border }}>
                <button
                  onClick={() => setCurrentStage("skeleton")}
                  className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 transition-colors"
                  style={{ borderColor: T.border, background: T.surfaceSunken, color: T.text }}
                >
                  <ArrowLeft className="w-4 h-4" /> Back to Skeleton Builder
                </button>

                <button
                  onClick={() => {
                    setCurrentStage("upload");
                    persistDraft("upload");
                  }}
                  className="px-4 py-2 rounded-xl text-sm font-semibold flex items-center gap-1.5 transition-colors"
                  style={{ color: T.textSecondary }}
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Start New Upload
                </button>
              </div>
            </div>
          )}

        </div>
      </div>
    </>
  );
}
