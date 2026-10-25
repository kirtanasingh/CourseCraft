import React, { useState, useEffect, useRef } from "react";
import { useSearchParams } from "react-router";
import { useTheme } from "../context/ThemeContext";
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
  Info,
  Check,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import {
  coursesApi,
  questionPaperApi,
  ReferenceMaterialItem,
  QuestionItem,
  AnalysisJobResponse,
  AnalysisSummary,
  AnalysisSummaryModule,
} from "../lib/api";

type WorkflowStage = "upload" | "details" | "weightage" | "skeleton" | "questions";

interface UploadedFileItem {
  id: string;
  file?: File;
  name: string;
  size: number;
  type: string;
  status: "queued" | "extracting" | "analyzing" | "complete" | "ready" | "partial" | "error";
  progress: number;
  scanned_pages?: number[];
  error_message?: string;
  total_items?: number;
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
  const pollingRef = useRef<NodeJS.Timeout | null>(null);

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
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [paperStatus, setPaperStatus] = useState<string>("draft");
  const [generating, setGenerating] = useState(false);
  const [generationJobId, setGenerationJobId] = useState<string | null>(null);
  const [generationProgress, setGenerationProgress] = useState<number>(0);
  const [generationMessage, setGenerationMessage] = useState<string>("");
  const [moduleQuestionTypes, setModuleQuestionTypes] = useState<Record<string, string[]>>({});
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

  // When selectedCourseId changes, load draft & paper
  useEffect(() => {
    if (!selectedCourseId) return;
    setSearchParams({ course: selectedCourseId });
    loadCoursePaper();
    loadWorkflowDraft();

    const currentCourse = courses.find((c) => c.id === selectedCourseId);
    if (currentCourse) {
      setPaperDetails((prev) => ({
        ...prev,
        subject: currentCourse.course_name || prev.subject,
        course_code: currentCourse.course_code || currentCourse.code || prev.course_code,
        semester: currentCourse.semester || prev.semester,
        department: currentCourse.program || prev.department,
      }));
    }
  }, [selectedCourseId, courses]);

  // Clean up polling on unmount
  useEffect(() => {
    return () => {
      if (pollingRef.current) clearInterval(pollingRef.current);
      if (generationPollingRef.current) clearInterval(generationPollingRef.current);
    };
  }, []);

  const fetchQuestionTypesForModule = async (moduleId: string, moduleName?: string) => {
    if (!selectedCourseId || !moduleId || moduleQuestionTypes[moduleId]) return;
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

  // Load existing saved paper
  const loadCoursePaper = async () => {
    try {
      const p = await questionPaperApi.getPaper(selectedCourseId, paperDetails.exam_type);
      if (p) {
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
        }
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
    setAnalysisProgress(5);
    setAnalysisMessage("Uploading reference materials to analysis queue...");
    setUploadError(null);

    try {
      const res = await questionPaperApi.analyzeMaterials(selectedCourseId, filesToUpload, sessionId);
      setActiveJobId(res.job_id);
      toast.success("Analysis started in background");
      startPollingJob(res.job_id);
    } catch (err: any) {
      setAnalyzing(false);
      setUploadError(err.message || "Failed to initiate background analysis.");
      toast.error("Analysis initiation failed", { description: err.message });
    }
  };

  const startPollingJob = (jobId: string) => {
    if (pollingRef.current) clearInterval(pollingRef.current);

    pollingRef.current = setInterval(async () => {
      try {
        const job = await questionPaperApi.getJobStatus(jobId);
        setAnalysisProgress(job.progress);
        setAnalysisMessage(job.current_message || "Analyzing documents...");

        // Update file statuses
        if (job.files && job.files.length > 0) {
          setFileList((prev) =>
            prev.map((pf) => {
              const matched = job.files.find((jf) => jf.filename === pf.name);
              if (matched) {
                  return {
                    ...pf,
                    status: matched.status,
                    progress: matched.progress,
                    scanned_pages: matched.scanned_pages,
                    error_message: matched.error_message,
                    total_items: matched.total_items,
                    analysis_details: (matched as any).analysis_details,
                  };
              }
              return pf;
            })
          );
        }

        if (job.status === "complete" || job.status === "partial") {
          clearInterval(pollingRef.current!);
          setAnalyzing(false);

          if (job.analysis_summary) {
            setAnalysisSummary(job.analysis_summary);
            // Prepopulate module configuration if detected from analysis
            if (job.analysis_summary.modules?.length > 0) {
              const detectedMods: ModuleConfigItem[] = job.analysis_summary.modules.map((m, idx) => ({
                id: String(m.module_number || idx + 1),
                name: m.title || `Module ${m.module_number || idx + 1}`,
                target_marks: 0,
                topics: m.topics || [],
              }));
              // Distribute total marks
              const count = detectedMods.length;
              const base = Math.floor(paperDetails.total_marks / count);
              const rem = paperDetails.total_marks % count;
              detectedMods.forEach((dm, i) => {
                dm.target_marks = base + (i < rem ? 1 : 0);
              });
              setModulesConfig(detectedMods);
            }
            persistDraft("upload", job.analysis_summary);
          }

          if (job.status === "partial") {
            toast.warning("Analysis complete with warnings", {
              description: "Some pages are scanned images and could not be analyzed.",
            });
          } else {
            toast.success("All files analyzed successfully!");
          }
        } else if (job.status === "failed") {
          clearInterval(pollingRef.current!);
          setAnalyzing(false);
          setUploadError(job.error || job.current_message || "Document analysis failed.");
          toast.error("Analysis job failed", { description: job.error || job.current_message });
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
    if (fileList.some((f) => f.status === "error")) return "resolve document extraction errors";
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
    setGenerationProgress(5);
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

      if (generationPollingRef.current) clearInterval(generationPollingRef.current);
      const jId = jobStart.job_id;

      generationPollingRef.current = setInterval(async () => {
        try {
          const pollRes = await questionPaperApi.getGenerationJobStatus(jId);
          setGenerationProgress(pollRes.progress || 0);
          setGenerationMessage(pollRes.current_message || "Generating verified questions...");

          if (pollRes.status === "complete") {
            if (generationPollingRef.current) clearInterval(generationPollingRef.current);
            setQuestions(pollRes.questions || []);
            setPaperStatus("generated");
            setGenerating(false);
            setCurrentStage("questions");
            await persistDraft("questions");
            setWeightageWarningModal((prev) => ({ ...prev, isOpen: false }));
            toast.success("Question paper generated and verified!");
          } else if (pollRes.status === "failed") {
            if (generationPollingRef.current) clearInterval(generationPollingRef.current);
            setGenerating(false);
            toast.error("Generation failed", {
              description: pollRes.error || pollRes.current_message || "Verification checks failed.",
            });
          }
        } catch (pollErr: any) {
          console.error("Polling generation error", pollErr);
        }
      }, 1000);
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
            : err.message || "Question paper validation failed.";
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
      if (res?.question) {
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

  const handleFinalize = async () => {
    if (!selectedCourseId) return;
    try {
      const res = await questionPaperApi.finalize(selectedCourseId);
      setPaperStatus("finalized");
      toast.success("Question paper finalized and audit fed!", {
        description: `${res.audit_summary.total_questions} questions aligned to audit checklist.`,
      });
    } catch (err: any) {
      toast.error("Finalize failed", { description: err.message });
    }
  };

  const handleDownload = async (allowBlanks: boolean = false) => {
    if (!selectedCourseId) return;
    const unapproved = questions.filter(
      (q) =>
        q.needs_faculty_edit ||
        q.question_text.includes("[Needs Faculty") ||
        q.question_text.toUpperCase().includes("INSUFFICIENT") ||
        q.status !== "approved"
    );

    if (unapproved.length > 0 && !allowBlanks) {
      setDownloadModal({
        isOpen: true,
        unapprovedSlots: unapproved.map((q) => `Q${q.question_number}(${q.sub_letter})`),
      });
      return;
    }

    try {
      await questionPaperApi.downloadDocx(selectedCourseId, allowBlanks);
      toast.success("Question Paper DOCX downloaded successfully");
      setDownloadModal({ isOpen: false, unapprovedSlots: [] });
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
          <div className="max-w-md w-full rounded-2xl p-6 border shadow-2xl space-y-4" style={{ ...CARD, borderColor: T.divider }}>
            <div className="flex items-start gap-3 text-amber-400">
              <AlertTriangle className="w-6 h-6 shrink-0 mt-0.5" />
              <div>
                <h3 className="font-bold text-base text-white">{invalidationModal.title}</h3>
                <p className="text-xs text-slate-300 mt-1">{invalidationModal.message}</p>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-slate-500/10 border text-xs max-h-32 overflow-y-auto space-y-1" style={{ borderColor: T.divider }}>
              <span className="font-semibold text-slate-400 uppercase tracking-wider block">Affected Items:</span>
              <div className="flex flex-wrap gap-1.5 mt-1">
                {invalidationModal.affectedItems.map((item, idx) => (
                  <span key={idx} className="px-2 py-0.5 rounded bg-red-500/20 text-red-300 font-mono font-medium">
                    {item}
                  </span>
                ))}
              </div>
            </div>

            <p className="text-xs text-slate-400">
              Discarding this module will require you to re-assign these sub-questions in the Skeleton step.
            </p>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                onClick={() => setInvalidationModal((prev) => ({ ...prev, isOpen: false }))}
                className="px-4 py-2 rounded-xl text-xs font-semibold border hover:bg-slate-500/10"
                style={{ borderColor: T.divider }}
              >
                Cancel / Keep Module
              </button>
              <button
                onClick={invalidationModal.onConfirm}
                className="px-4 py-2 rounded-xl text-xs font-semibold bg-red-600 hover:bg-red-700 text-white"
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
          <div className="max-w-xl w-full rounded-2xl p-6 border shadow-2xl space-y-4" style={{ ...CARD, borderColor: T.divider }}>
            <div className="flex items-start gap-3 text-amber-400">
              <AlertTriangle className="w-6 h-6 shrink-0 mt-0.5" />
              <div>
                <h3 className="font-bold text-base text-white">Module Weightage Deviation Notice</h3>
                <p className="text-xs text-slate-300 mt-1">
                  The actual question marks in your skeleton deviate by more than 10% from the module weightage targets set in Step 3.
                </p>
              </div>
            </div>

            <div className="border rounded-xl overflow-hidden text-xs" style={{ borderColor: T.divider }}>
              <table className="w-full text-left">
                <thead className="bg-slate-500/10 uppercase tracking-wider font-semibold text-slate-400 border-b" style={{ borderColor: T.divider }}>
                  <tr>
                    <th className="p-2.5">Module</th>
                    <th className="p-2.5 text-center">Target Marks</th>
                    <th className="p-2.5 text-center">Actual Marks</th>
                    <th className="p-2.5 text-right">Deviation</th>
                  </tr>
                </thead>
                <tbody className="divide-y" style={{ borderColor: T.divider }}>
                  {weightageWarningModal.targetVsActual.map((r, i) => (
                    <tr key={i} className={r.deviation_pct > 10.0 ? "bg-amber-500/5" : ""}>
                      <td className="p-2.5 font-medium truncate max-w-[180px]">{r.module_name}</td>
                      <td className="p-2.5 text-center font-mono">{r.target_marks}M</td>
                      <td className="p-2.5 text-center font-mono font-bold">{r.actual_marks}M</td>
                      <td className="p-2.5 text-right font-mono font-semibold">
                        <span className={r.deviation_pct > 10.0 ? "text-amber-400" : "text-emerald-400"}>
                          {r.deviation_pct > 10.0 ? `⚠️ ${r.deviation_pct}%` : `${r.deviation_pct}%`}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center gap-2 p-3 rounded-xl bg-slate-500/5 border" style={{ borderColor: T.divider }}>
              <input
                type="checkbox"
                id="approve-deviation"
                checked={weightageWarningModal.approvedOverride}
                onChange={(e) =>
                  setWeightageWarningModal((prev) => ({ ...prev, approvedOverride: e.target.checked }))
                }
                className="rounded border text-indigo-600 focus:ring-indigo-500"
              />
              <label htmlFor="approve-deviation" className="text-xs text-slate-300 font-medium cursor-pointer">
                I understand and confirm that I want to proceed with this module weightage deviation.
              </label>
            </div>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                onClick={() => setWeightageWarningModal((prev) => ({ ...prev, isOpen: false }))}
                className="px-4 py-2 rounded-xl text-xs font-semibold border hover:bg-slate-500/10"
                style={{ borderColor: T.divider }}
              >
                Back to Adjust Skeleton
              </button>
              <button
                disabled={!weightageWarningModal.approvedOverride || generating}
                onClick={() => handleGenerate(true)}
                className="px-5 py-2.5 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white flex items-center gap-2"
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
          <div className="max-w-md w-full rounded-2xl p-6 border shadow-2xl space-y-4" style={{ ...CARD, borderColor: T.divider }}>
            <div className="flex items-start gap-3 text-amber-400">
              <AlertTriangle className="w-6 h-6 shrink-0 mt-0.5" />
              <div>
                <h3 className="font-semibold text-white text-base">Unapproved / Flagged Questions</h3>
                <p className="text-xs text-slate-300 mt-1">
                  Your question paper contains <span className="font-bold text-amber-400">{downloadModal.unapprovedSlots.length}</span> question(s) that are flagged or unapproved:
                </p>
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {downloadModal.unapprovedSlots.map((slot) => (
                    <span key={slot} className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 font-mono text-xs font-semibold">
                      {slot}
                    </span>
                  ))}
                </div>
                <p className="text-xs text-slate-400 mt-2">
                  Standard university guidelines require all exam questions to be reviewed and approved before DOCX export.
                </p>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t" style={{ borderColor: T.divider }}>
              <button
                onClick={() => setDownloadModal({ isOpen: false, unapprovedSlots: [] })}
                className="px-4 py-2 rounded-xl text-xs font-medium text-slate-300 hover:bg-slate-800 transition-colors"
              >
                Cancel & Edit Questions
              </button>
              <button
                onClick={() => handleDownload(true)}
                className="px-4 py-2 rounded-xl text-xs font-semibold text-white bg-amber-600 hover:bg-amber-700 transition-colors"
              >
                Download Anyway
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="h-full flex flex-col overflow-auto p-8" style={{ background: T.pageBg, color: T.textPrimary }}>
        <div className="max-w-6xl mx-auto w-full space-y-6">

          {/* Header Bar */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-6 rounded-2xl" style={{ ...CARD }}>
            <div>
              <div className="flex items-center gap-2">
                <FileQuestion className="w-7 h-7 text-indigo-500" />
                <h1 className="text-2xl font-bold tracking-tight">Question Paper Studio</h1>
              </div>
              <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                Grounded VIT-format examination question paper generator with reference material indexing and audit alignment.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">Course:</label>
              <select
                value={selectedCourseId}
                onChange={(e) => setSelectedCourseId(e.target.value)}
                className="px-3 py-2 rounded-lg text-sm font-medium border"
                style={{ background: T.inputBg || "transparent", borderColor: T.divider, color: T.textPrimary }}
              >
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.course_name} ({c.code || "IT"})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* 5-Step Stepper Navigation */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 p-2 rounded-2xl border text-xs font-medium" style={{ ...CARD, borderColor: T.divider }}>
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
                    if (st.key === "upload") setCurrentStage("upload");
                    else if (st.key === "details" && allFilesAnalyzed) setCurrentStage("details");
                    else if (st.key === "weightage" && allFilesAnalyzed) setCurrentStage("weightage");
                    else if (st.key === "skeleton") setCurrentStage("skeleton");
                    else if (st.key === "questions" && questions.length > 0) setCurrentStage("questions");
                  }}
                  className={`flex items-center gap-2 p-3 rounded-xl transition-all ${
                    isActive
                      ? "bg-indigo-600 text-white shadow-md font-semibold"
                      : isPast
                      ? "hover:bg-slate-500/10 text-slate-300"
                      : "opacity-40 cursor-not-allowed text-slate-500"
                  }`}
                >
                  <span className={`w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold ${isActive ? "bg-white text-indigo-600" : "bg-slate-600 text-white"}`}>
                    {st.step}
                  </span>
                  <Icon className="w-4 h-4 hidden sm:inline" />
                  <span className="truncate">{st.title}</span>
                </button>
              );
            })}
          </div>

          {/* ================= STEP 1: DOCUMENT UPLOAD & ANALYSIS ================= */}
          {currentStage === "upload" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD }}>
                <div>
                  <h2 className="text-xl font-bold flex items-center gap-2">
                    <FileUp className="w-6 h-6 text-indigo-500" />
                    Reference Materials Upload
                  </h2>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                    Upload textbook PDFs or lecture slide decks (PPT/PPTX). Exam questions will be grounded strictly in your uploaded materials.
                  </p>
                </div>

                {uploadError && (
                  <div className="p-4 rounded-xl border border-red-500/30 bg-red-500/10 text-red-400 text-sm flex items-start gap-3">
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
                  style={{ borderColor: T.divider }}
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
                  <p className="text-base font-semibold">Drop PDF or PPT/PPTX files here, or browse</p>
                  <p className="text-xs text-slate-400 mt-1">
                    Supports multiple files up to 10 files, maximum 50 MB each.
                  </p>
                </div>

                {fileList.length > 0 && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                      <span>Selected Files ({fileList.length}/10)</span>
                      <span>Status</span>
                    </div>

                    <div className="divide-y rounded-xl border overflow-hidden" style={{ borderColor: T.divider }}>
                      {fileList.map((item) => (
                        <div key={item.id} className="p-4 space-y-3" style={{ background: T.inputBg || "transparent" }}>
                          <div className="flex items-center justify-between gap-4">
                            <div className="flex items-center gap-3 min-w-0">
                              <BookOpen className="w-5 h-5 text-indigo-500 shrink-0" />
                              <div className="min-w-0">
                                <p className="text-sm font-medium truncate">{item.name}</p>
                                <p className="text-xs text-slate-400">
                                  {formatFileSize(item.size)} • {item.type === "slides" ? "Lecture Slides" : "Textbook"}
                                  {item.total_items ? ` • ${item.total_items} pages/slides` : ""}
                                </p>
                              </div>
                            </div>

                            <div className="flex items-center gap-3 shrink-0">
                              {item.status === "queued" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-slate-500/10 text-slate-400">
                                  Ready to analyze
                                </span>
                              )}
                              {item.status === "extracting" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-indigo-500/10 text-indigo-400 flex items-center gap-1.5">
                                  <Loader2 className="w-3 h-3 animate-spin" /> Extracting...
                                </span>
                              )}
                              {(item.status === "complete" || item.status === "ready") && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 flex items-center gap-1">
                                  <CheckCircle2 className="w-3.5 h-3.5" /> Analyzed
                                </span>
                              )}
                              {item.status === "partial" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-amber-500/10 text-amber-400 flex items-center gap-1">
                                  <AlertTriangle className="w-3.5 h-3.5" /> Partial ({item.scanned_pages?.length} scanned pgs)
                                </span>
                              )}
                              {item.status === "error" && (
                                <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-red-500/10 text-red-400 flex items-center gap-1">
                                  <AlertCircle className="w-3.5 h-3.5" /> {item.error_message || "Error"}
                                </span>
                              )}

                              <button
                                onClick={() => handleRemoveFile(item.id)}
                                disabled={analyzing}
                                className="p-1.5 hover:text-red-400 transition-colors rounded-lg text-slate-400"
                                title="Remove file"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </div>

                          {/* Analysis details panel */}
                          {(item.status === "complete" || item.status === "ready" || item.status === "partial" || item.analysis_details) && (
                            <div className="pt-3 border-t border-slate-700/30 text-xs space-y-3">
                              <div className="flex items-center justify-between font-semibold text-slate-300">
                                <span className="flex items-center gap-1.5 text-indigo-400">
                                  <Sparkles className="w-3.5 h-3.5" /> Analysis Details
                                </span>
                                <span className="text-slate-400 font-mono">
                                  {(item.analysis_details?.chars_extracted ?? 0).toLocaleString()} characters extracted
                                </span>
                              </div>

                              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                                <div className="p-2 rounded-lg bg-slate-800/40 border border-slate-700/40">
                                  <div className="text-[10px] uppercase text-slate-400 font-medium">Pages Read</div>
                                  <div className="text-sm font-bold text-white mt-0.5">{item.analysis_details?.pages_read ?? item.total_items ?? 0}</div>
                                </div>
                                <div className="p-2 rounded-lg bg-slate-800/40 border border-slate-700/40">
                                  <div className="text-[10px] uppercase text-emerald-400 font-medium">Text Layer</div>
                                  <div className="text-sm font-bold text-emerald-300 mt-0.5">{item.analysis_details?.text_layer_pages ?? 0} pgs</div>
                                </div>
                                <div className="p-2 rounded-lg bg-slate-800/40 border border-slate-700/40">
                                  <div className="text-[10px] uppercase text-indigo-400 font-medium">OCR'd</div>
                                  <div className="text-sm font-bold text-indigo-300 mt-0.5">{item.analysis_details?.ocr_pages ?? 0} pgs</div>
                                </div>
                                <div className="p-2 rounded-lg bg-slate-800/40 border border-slate-700/40">
                                  <div className="text-[10px] uppercase text-amber-400 font-medium">Unreadable</div>
                                  <div className="text-sm font-bold text-amber-300 mt-0.5">{item.analysis_details?.unreadable_pages ?? item.scanned_pages?.length ?? 0} pgs</div>
                                </div>
                              </div>

                              <div className="flex items-center gap-4 text-[11px] text-slate-400">
                                <span><strong>Chunks Created:</strong> {item.analysis_details?.chunks_count ?? 0}</span>
                                <span><strong>Format:</strong> {item.name.toLowerCase().endsWith('.pdf') ? 'PDF' : 'Presentation'}</span>
                              </div>

                              {/* Detected modules & grounded topics with page numbers */}
                              {((item.analysis_details?.detected_modules || analysisSummary?.modules)?.length ?? 0) > 0 && (
                                <div className="space-y-2 pt-1">
                                  <div className="flex items-center justify-between text-[11px] font-semibold text-slate-300">
                                    <span>Detected Modules & Topics with Source Pages:</span>
                                    {!modulesConfirmed ? (
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setModulesConfirmed(true);
                                          toast.success("Detected modules confirmed!");
                                        }}
                                        className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md text-xs font-semibold text-emerald-300 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 transition-all cursor-pointer"
                                      >
                                        <Check className="w-3.5 h-3.5 text-emerald-400" /> Confirm Modules
                                      </button>
                                    ) : (
                                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-400">
                                        <CheckCircle2 className="w-3.5 h-3.5" /> Confirmed
                                      </span>
                                    )}
                                  </div>
                                  <div className="space-y-2">
                                    {(item.analysis_details?.detected_modules || analysisSummary?.modules || []).map((m: any, mIdx: number) => (
                                      <div key={mIdx} className="p-2.5 rounded-lg bg-slate-900/50 border border-slate-700/30 space-y-1.5">
                                        <div className="flex items-center justify-between text-xs font-semibold text-indigo-300">
                                          <span>{m.title || `Module ${m.module_number || mIdx + 1}`}</span>
                                          {m.content_types?.length > 0 && (
                                            <span className="text-[10px] font-normal text-slate-400">
                                              Types: {m.content_types.slice(0, 3).join(", ")}
                                            </span>
                                          )}
                                        </div>
                                        <div className="flex flex-wrap gap-1.5">
                                          {(m.detailed_topics || m.topics || []).map((top: any, tIdx: number) => {
                                            const tName = typeof top === "string" ? top : top.name;
                                            const tPages = typeof top === "object" && top.pages?.length ? `pp. ${top.pages.join(", ")}` : null;
                                            return (
                                              <span key={tIdx} className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-indigo-500/10 border border-indigo-500/20 text-indigo-300 text-[11px]">
                                                <span>{tName}</span>
                                                {tPages && (
                                                  <span className="text-[10px] px-1 py-0.2 rounded bg-indigo-500/20 text-indigo-200 font-mono">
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
                    <div className="flex items-center justify-between text-xs font-medium">
                      <span className="flex items-center gap-2">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
                        {analysisMessage}
                      </span>
                      <span className="font-mono text-indigo-400">{analysisProgress}%</span>
                    </div>
                    <div className="w-full bg-slate-700/30 rounded-full h-2 overflow-hidden">
                      <div
                        className="bg-indigo-600 h-2 rounded-full transition-all duration-300"
                        style={{ width: `${analysisProgress}%` }}
                      />
                    </div>
                  </div>
                )}

                <div className="flex flex-col gap-2 pt-4 border-t" style={{ borderColor: T.divider }}>
                  <div className="flex items-center justify-between">
                    <button
                      onClick={handleStartAnalysis}
                      disabled={analyzing || fileList.length === 0}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2 shadow-sm transition-all"
                    >
                      {analyzing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                      {analyzing ? "Analyzing Documents..." : "Start Material Analysis"}
                    </button>

                    <div className="flex items-center gap-3">
                      {allFilesAnalyzed && hasDetectedModules && !modulesConfirmed && (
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
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD }}>
                <div>
                  <h2 className="text-xl font-bold flex items-center gap-2">
                    <Sliders className="w-6 h-6 text-indigo-500" />
                    Step 2: Examination Paper Details
                  </h2>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                    These parameters populate the formal header of the VIT Question Paper document and establish the total marks used for all blueprint validations.
                  </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Subject / Course Name</label>
                    <input
                      type="text"
                      value={paperDetails.subject}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, subject: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium"
                      style={{ borderColor: T.divider }}
                      placeholder="e.g. Distributed Cloud Systems"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Course Code</label>
                    <input
                      type="text"
                      value={paperDetails.course_code}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, course_code: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium font-mono"
                      style={{ borderColor: T.divider }}
                      placeholder="e.g. CS701"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Exam Type</label>
                    <select
                      value={paperDetails.exam_type}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, exam_type: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium"
                      style={{ borderColor: T.divider }}
                    >
                      <option value="MSE-1">MSE-1 (Mid Semester Assessment 1)</option>
                      <option value="MSE-2">MSE-2 (Mid Semester Assessment 2)</option>
                      <option value="ESE">ESE (End Semester Examination)</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Semester</label>
                    <input
                      type="text"
                      value={paperDetails.semester}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, semester: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium"
                      style={{ borderColor: T.divider }}
                      placeholder="e.g. VII"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Department</label>
                    <input
                      type="text"
                      value={paperDetails.department}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, department: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium"
                      style={{ borderColor: T.divider }}
                      placeholder="e.g. INFT"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Examination Date</label>
                    <input
                      type="text"
                      value={paperDetails.exam_date}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, exam_date: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium"
                      style={{ borderColor: T.divider }}
                      placeholder="e.g. 05/10/2026"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Duration</label>
                    <input
                      type="text"
                      value={paperDetails.duration}
                      onChange={(e) => setPaperDetails((prev) => ({ ...prev, duration: e.target.value }))}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-medium"
                      style={{ borderColor: T.divider }}
                      placeholder="e.g. 45 min or 2 hours"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">
                      Total Marks <span className="text-indigo-400">(Governs all paper validation)</span>
                    </label>
                    <input
                      type="number"
                      value={paperDetails.total_marks}
                      onChange={(e) => {
                        const newTotal = Number(e.target.value);
                        setPaperDetails((prev) => ({ ...prev, total_marks: newTotal }));
                      }}
                      className="w-full px-3 py-2 rounded-xl text-sm border bg-transparent font-bold text-indigo-400"
                      style={{ borderColor: T.divider }}
                    />
                  </div>
                </div>

                <div className="p-4 rounded-xl border flex items-center gap-3 text-xs bg-indigo-500/5" style={{ borderColor: T.divider }}>
                  <Info className="w-5 h-5 text-indigo-400 shrink-0" />
                  <p className="text-slate-300">
                    Header text preview in DOCX: <span className="font-semibold text-white">Semester {paperDetails.semester} – {paperDetails.department} - {paperDetails.exam_type}</span> | Date: <span className="font-semibold text-white">{paperDetails.exam_date}</span> | <span className="font-semibold text-white">{paperDetails.total_marks} Marks/ {paperDetails.duration}</span>
                  </p>
                </div>

                {analysisSummary && analysisSummary.modules?.length > 0 && (
                  <div className="p-4 rounded-xl border border-indigo-500/20 bg-indigo-500/5 space-y-2 text-xs">
                    <div className="flex items-center justify-between font-semibold text-indigo-300">
                      <span className="flex items-center gap-1.5">
                        <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                        Grounded Reference Content Detected ({analysisSummary.modules.length} Modules)
                      </span>
                      <span className="text-slate-400">
                        {analysisSummary.total_files} file(s) analyzed
                      </span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mt-2">
                      {analysisSummary.modules.map((m: any, idx: number) => (
                        <div key={idx} className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/30">
                          <div className="font-semibold text-slate-200">{m.title || `Module ${m.module_number}`}</div>
                          <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                            Topics: {(m.topics || []).slice(0, 4).join(", ")}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                  <button
                    onClick={() => setCurrentStage("upload")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                    style={{ borderColor: T.divider }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Uploads
                  </button>

                  <button
                    onClick={() => {
                      setCurrentStage("weightage");
                      persistDraft("weightage");
                    }}
                    className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 flex items-center gap-2 shadow-sm"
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
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD }}>
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <h2 className="text-xl font-bold flex items-center gap-2">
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
                      className="px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-indigo-600 text-white hover:bg-indigo-700 flex items-center gap-1.5 shadow-sm"
                    >
                      <Sparkles className="w-3.5 h-3.5" /> AI Suggest Split
                    </button>
                    <button
                      onClick={handleAddModule}
                      className="px-3.5 py-1.5 rounded-xl text-xs font-semibold border hover:bg-slate-500/10 flex items-center gap-1.5"
                      style={{ borderColor: T.divider }}
                    >
                      <Plus className="w-3.5 h-3.5" /> Add Module
                    </button>
                  </div>
                </div>

                {/* Modules Table */}
                <div className="space-y-3">
                  {modulesConfig.map((mod, idx) => (
                    <div key={mod.id} className="p-4 rounded-xl border flex flex-col md:flex-row md:items-center justify-between gap-4" style={{ borderColor: T.divider, background: T.inputBg || "transparent" }}>
                      <div className="flex-1 space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="px-2 py-0.5 rounded text-xs font-bold bg-indigo-500/10 text-indigo-400">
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
                            className="text-sm font-semibold bg-transparent border-b border-transparent hover:border-slate-500 focus:border-indigo-500 px-1 py-0.5 outline-none w-full max-w-lg"
                          />
                        </div>

                        {mod.topics?.length > 0 && (
                          <div className="flex flex-wrap gap-1 mt-1 text-xs text-slate-400">
                            {mod.topics.slice(0, 5).map((t, tIdx) => (
                              <span key={tIdx} className="px-2 py-0.5 rounded bg-slate-500/10 text-slate-300">
                                {t}
                              </span>
                            ))}
                            {mod.topics.length > 5 && (
                              <span className="px-2 py-0.5 rounded bg-slate-500/10 text-slate-400">
                                +{mod.topics.length - 5} more
                              </span>
                            )}
                          </div>
                        )}
                      </div>

                      <div className="flex items-center gap-4 shrink-0">
                        <div className="flex items-center gap-2">
                          <label className="text-xs font-semibold text-slate-400">Target Marks:</label>
                          <input
                            type="number"
                            value={mod.target_marks}
                            onChange={(e) => {
                              const updated = [...modulesConfig];
                              updated[idx].target_marks = Number(e.target.value);
                              setModulesConfig(updated);
                            }}
                            className="w-16 px-2 py-1 text-xs rounded-lg border bg-transparent text-center font-bold font-mono"
                            style={{ borderColor: T.divider }}
                          />
                        </div>

                        <button
                          onClick={() => handleDeleteModule(mod.id)}
                          className="p-1.5 text-slate-400 hover:text-red-400 transition-colors rounded-lg"
                          title="Delete module"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Running Total Counter */}
                <div className="p-4 rounded-xl border flex items-center justify-between" style={{ borderColor: T.divider, background: T.inputBg || "transparent" }}>
                  <div className="flex items-center gap-3">
                    <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Weightage Allocation Total:</span>
                    <span className={`text-sm font-bold font-mono ${isWeightageBalanced ? "text-emerald-400" : "text-amber-400"}`}>
                      {runningWeightageTotal} / {totalMarks} Marks
                    </span>
                  </div>

                  <div>
                    {isWeightageBalanced ? (
                      <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 flex items-center gap-1.5">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Balanced
                      </span>
                    ) : (
                      <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-amber-500/10 text-amber-400 flex items-center gap-1.5">
                        <AlertTriangle className="w-3.5 h-3.5" /> Difference: {totalMarks - runningWeightageTotal} Marks
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                  <button
                    onClick={() => setCurrentStage("details")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                    style={{ borderColor: T.divider }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Paper Details
                  </button>

                  <button
                    onClick={() => {
                      setCurrentStage("skeleton");
                      persistDraft("skeleton");
                    }}
                    className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 flex items-center gap-2 shadow-sm"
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
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD }}>
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <h2 className="text-xl font-bold flex items-center gap-2">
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
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 hover:bg-indigo-500/20"
                    >
                      MSE 20M
                    </button>
                    <button
                      onClick={() => applyPresetBlueprint("mse30")}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 hover:bg-indigo-500/20"
                    >
                      MSE 30M
                    </button>
                    <button
                      onClick={() => applyPresetBlueprint("ese60")}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 hover:bg-indigo-500/20"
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
                      <div key={qIdx} className="p-5 rounded-2xl border space-y-4" style={{ borderColor: T.divider }}>
                        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b pb-3" style={{ borderColor: T.divider }}>
                          <div className="flex items-center gap-3">
                            <span className="font-bold text-sm text-indigo-400">Question {q.question_number}</span>
                            <span className="text-xs font-mono font-semibold text-slate-400">
                              (Attempted: {qAttemptedMarks} Marks)
                            </span>
                          </div>

                          <div className="flex items-center gap-3 text-xs">
                            <label className="text-slate-400">Attempt Rule:</label>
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
                              className="px-2 py-1 text-xs rounded-lg border bg-transparent font-medium"
                              style={{ borderColor: T.divider }}
                            >
                              <option value="attempt_all">Attempt all</option>
                              <option value="solve_any">Solve any N of M</option>
                            </select>

                            {q.attempt_rule === "solve_any" && (
                              <div className="flex items-center gap-1.5">
                                <label className="text-slate-400">Solve Any:</label>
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
                                  className="w-12 px-1.5 py-1 text-xs rounded border bg-transparent text-center font-bold"
                                  style={{ borderColor: T.divider }}
                                />
                                <span className="text-slate-400">of {q.sub_questions.length}</span>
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
                              className="px-2 py-1 text-xs rounded border bg-transparent w-48"
                              style={{ borderColor: T.divider }}
                              placeholder="Choice rule caption"
                            />

                            <button
                              onClick={() => removeMajorQuestion(qIdx)}
                              className="text-slate-400 hover:text-red-400 p-1"
                              title="Remove Question"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>

                        {/* Sub-questions rows */}
                        <div className="space-y-2">
                          <div className="grid grid-cols-12 gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400 px-2">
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
                              <div key={sIdx} className="grid grid-cols-12 gap-2 items-center p-2.5 rounded-xl bg-slate-500/5 text-xs border" style={{ borderColor: T.divider }}>
                                <span className="col-span-1 font-bold text-center text-indigo-400">{sq.sub_letter}</span>

                                <div className="col-span-1">
                                  <input
                                    type="number"
                                    value={sq.marks}
                                    onChange={(e) => {
                                      const updated = [...questionsConfig];
                                      updated[qIdx].sub_questions[sIdx].marks = Number(e.target.value);
                                      setQuestionsConfig(updated);
                                    }}
                                    className="w-full px-1.5 py-1 text-xs rounded border bg-transparent text-center font-bold font-mono"
                                    style={{ borderColor: T.divider }}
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
                                    className="w-full px-2 py-1 rounded-lg border bg-transparent text-xs"
                                    style={{ borderColor: T.divider }}
                                  >
                                    <option value="">-- Select Module --</option>
                                    {modulesConfig.map((m) => (
                                      <option key={m.id} value={m.id}>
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
                                      className="w-full px-2 py-1 rounded-lg border bg-transparent text-xs"
                                      style={{ borderColor: T.divider }}
                                    >
                                      <option value="">-- Choose Topic --</option>
                                      {availableTopics.map((top, tIdx) => (
                                        <option key={tIdx} value={top}>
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
                                      className="w-full px-2 py-1 rounded-lg border bg-transparent text-xs"
                                      style={{ borderColor: T.divider }}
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
                                    className="w-full px-2 py-1 rounded-lg border bg-transparent text-xs"
                                    style={{ borderColor: T.divider }}
                                  >
                                    <option value="">-- Select Type --</option>
                                    {availableTypes.map((t, tIdx) => (
                                      <option key={tIdx} value={t}>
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
                                      className="w-full px-1.5 py-0.5 rounded border text-[11px] bg-transparent"
                                      style={{ borderColor: T.divider }}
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
                                    className="w-full px-2 py-1 rounded-lg border bg-transparent text-xs font-mono font-medium"
                                    style={{ borderColor: T.divider }}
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
                                    className="w-full px-1 py-1 rounded-lg border bg-transparent text-xs"
                                    style={{ borderColor: T.divider }}
                                  >
                                    <option value="">--</option>
                                    <option value="Understand">Understand</option>
                                    <option value="Apply">Apply</option>
                                    <option value="Analyze">Analyze</option>
                                    <option value="Evaluate">Evaluate</option>
                                    <option value="Create">Create</option>
                                  </select>
                                </div>

                                <div className="col-span-1 text-center">
                                  <button
                                    onClick={() => removeSubQuestion(qIdx, sIdx)}
                                    className="text-slate-400 hover:text-red-400"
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
                            className="text-xs text-indigo-400 hover:text-indigo-300 font-semibold flex items-center gap-1 mt-2"
                          >
                            <Plus className="w-3.5 h-3.5" /> Add Sub-question option
                          </button>
                        </div>
                      </div>
                    );
                  })}

                  <button
                    onClick={addMajorQuestion}
                    className="w-full py-3 rounded-2xl border border-dashed text-xs font-semibold text-indigo-400 hover:bg-indigo-500/5 flex items-center justify-center gap-2 transition-all"
                    style={{ borderColor: T.divider }}
                  >
                    <Plus className="w-4 h-4" /> Add Major Question
                  </button>
                </div>

                {/* Validation and Balance Bar */}
                <div className="p-4 rounded-xl border space-y-3" style={{ borderColor: T.divider, background: T.inputBg || "transparent" }}>
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Attempted Marks:</span>
                      <span className={`text-base font-bold font-mono ${isMarksBalanced ? "text-emerald-400" : "text-amber-400"}`}>
                        {computedAttemptedMarks} / {totalMarks} Marks
                      </span>
                      {isMarksBalanced ? (
                        <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 flex items-center gap-1">
                          <CheckCircle2 className="w-3 h-3" /> Balanced
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-500/10 text-amber-400 flex items-center gap-1">
                          <AlertTriangle className="w-3 h-3" /> Mismatch ({totalMarks - computedAttemptedMarks} Marks)
                        </span>
                      )}
                    </div>

                    <div>
                      {hasWeightageWarning && (
                        <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-amber-500/10 text-amber-400 border border-amber-500/20 flex items-center gap-1">
                          <AlertTriangle className="w-3.5 h-3.5" /> Weightage deviation &gt;10% detected
                        </span>
                      )}
                    </div>
                  </div>

                  {blockingErrors.length > 0 && (
                    <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300 space-y-1">
                      <span className="font-semibold block flex items-center gap-1.5 text-red-400">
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
                  <div className="p-4 rounded-2xl bg-indigo-500/10 border border-indigo-500/30 space-y-2.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-indigo-400 flex items-center gap-2">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                        {generationMessage || "Running Planner + Generator + Verifier pipeline..."}
                      </span>
                      <span className="font-bold font-mono text-indigo-400">{generationProgress}%</span>
                    </div>
                    <div className="w-full bg-slate-500/20 rounded-full h-2 overflow-hidden">
                      <div
                        className="bg-indigo-600 h-2 rounded-full transition-all duration-300"
                        style={{ width: `${Math.max(5, generationProgress)}%` }}
                      />
                    </div>
                    <p className="text-[11px] text-slate-400">
                      Generating questions scoped strictly to uploaded course materials with Jaccard uniqueness checks, term grounding, and zero cross-domain leakage.
                    </p>
                  </div>
                )}

                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                  <button
                    onClick={() => setCurrentStage("weightage")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                    style={{ borderColor: T.divider }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Weightage
                  </button>

                  <div className="flex items-center gap-3">
                    <button
                      onClick={handleSaveSettings}
                      disabled={savingSettings}
                      className="px-4 py-2.5 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                      style={{ borderColor: T.divider }}
                    >
                      {savingSettings ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                      Save Draft
                    </button>

                    <button
                      onClick={() => handleGenerate(false)}
                      disabled={generating || blockingErrors.length > 0}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2 shadow-sm"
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
                  <h2 className="text-xl font-bold flex items-center gap-2">
                    <FileText className="w-6 h-6 text-indigo-500" />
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
                    className="px-3.5 py-2 rounded-xl text-xs font-semibold text-emerald-300 bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 flex items-center gap-1.5 transition-all"
                  >
                    {approvingAll ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />}
                    Approve All
                  </button>

                  <button
                    onClick={handleDownload}
                    disabled={questions.length === 0}
                    className="px-4 py-2 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 flex items-center gap-1.5 shadow-sm"
                  >
                    <Download className="w-3.5 h-3.5" /> Download DOCX
                  </button>

                  <button
                    onClick={handleFinalize}
                    disabled={questions.length === 0}
                    className="px-4 py-2 rounded-xl text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-700 flex items-center gap-1.5 shadow-sm"
                  >
                    <CheckSquare className="w-3.5 h-3.5" /> Finalize to Audit
                  </button>
                </div>
              </div>

              {questions.length === 0 ? (
                <div className="p-12 text-center rounded-2xl" style={{ ...CARD }}>
                  <FileText className="w-10 h-10 text-slate-400 mx-auto mb-3" />
                  <p className="text-base font-semibold">No questions generated yet</p>
                  <p className="text-sm text-slate-400 mt-1">Configure your paper blueprint in Step 4 and click 'Generate Questions'.</p>
                  <button
                    onClick={() => setCurrentStage("skeleton")}
                    className="mt-4 px-4 py-2 rounded-lg text-sm text-white font-medium bg-indigo-600"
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
                          style={{ ...CARD, borderColor: T.divider }}
                        >
                          <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: T.divider }}>
                            <div className="flex items-center gap-2.5">
                              <span className="font-extrabold text-base text-indigo-400">
                                Question {qNum}
                              </span>
                              <span className="text-xs px-2.5 py-0.5 rounded-md bg-indigo-500/10 text-indigo-300 font-medium">
                                {choiceCaption}
                              </span>
                            </div>
                            <span className="text-xs text-slate-400 font-medium">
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
                                    borderColor: isFlagged ? "rgba(245, 158, 11, 0.4)" : T.divider,
                                    background: isFlagged ? "rgba(245, 158, 11, 0.03)" : "rgba(255, 255, 255, 0.02)",
                                  }}
                                >
                                  {/* Sub-question metadata row */}
                                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 text-xs border-b pb-2.5" style={{ borderColor: T.divider }}>
                                    <div className="flex items-center flex-wrap gap-2">
                                      <span className="font-bold text-indigo-400 text-sm">
                                        Q{q.question_number}.{q.sub_letter}
                                      </span>
                                      <span className="px-2 py-0.5 rounded bg-slate-500/10 font-medium">
                                        Module {q.module_no}
                                      </span>
                                      {q.subtopic && (
                                        <span className="px-2 py-0.5 rounded bg-slate-500/10 text-slate-300 font-medium max-w-xs truncate">
                                          {q.subtopic}
                                        </span>
                                      )}
                                      <span className="px-2 py-0.5 rounded bg-purple-500/10 text-purple-400 font-medium">
                                        {q.question_type || q.archetype || "Conceptual"}
                                      </span>
                                      <span className="px-2 py-0.5 rounded bg-indigo-500/10 text-indigo-400 font-medium">
                                        {q.co_mapped}
                                      </span>
                                      <span className="px-2 py-0.5 rounded bg-amber-500/10 text-amber-500 font-medium">
                                        {q.bloom_level}
                                      </span>
                                      <span className="font-bold text-slate-200">
                                        {q.marks} Marks
                                      </span>
                                    </div>

                                    {/* Verification / Approval status badge */}
                                    <div>
                                      {isApproved ? (
                                        <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 flex items-center gap-1.5">
                                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Approved
                                        </span>
                                      ) : isFlagged ? (
                                        <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-400 border border-amber-500/30 flex items-center gap-1.5">
                                          <AlertTriangle className="w-3.5 h-3.5 text-amber-400" /> Needs Faculty Edit
                                        </span>
                                      ) : (
                                        <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-500/15 text-blue-400 border border-blue-500/30 flex items-center gap-1.5">
                                          <FileCheck className="w-3.5 h-3.5 text-blue-400" /> Grounded & Verified
                                        </span>
                                      )}
                                    </div>
                                  </div>

                                  {/* Flag reason notice if ungrounded or failed verification */}
                                  {isFlagged && (
                                    <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-300 flex items-start gap-2">
                                      <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                                      <div>
                                        <span className="font-bold">Verification Check Notice: </span>
                                        {q.flag_reason || "Source content insufficient or verification check flagged for faculty review."}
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
                                        style={{ background: "transparent", borderColor: T.divider }}
                                      />
                                      <div className="flex justify-end gap-2">
                                        <button
                                          onClick={() => setEditingQuestionId(null)}
                                          className="px-3 py-1 rounded text-xs border hover:bg-slate-500/10"
                                        >
                                          Cancel
                                        </button>
                                        <button
                                          onClick={() => handleSaveEdit(q.id)}
                                          className="px-3 py-1 rounded text-xs bg-indigo-600 text-white font-medium hover:bg-indigo-700"
                                        >
                                          Save & Approve
                                        </button>
                                      </div>
                                    </div>
                                  ) : (
                                    <p className="text-sm leading-relaxed whitespace-pre-wrap">{q.question_text}</p>
                                  )}

                                  {/* Bottom info & controls */}
                                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 pt-2 text-xs text-slate-400 border-t" style={{ borderColor: T.divider }}>
                                    <div>
                                      {q.source_file && (
                                        <span>
                                          Grounding: <strong>{q.source_file}</strong> (p. {q.source_page || 1})
                                        </span>
                                      )}
                                    </div>

                                    <div className="flex items-center gap-2">
                                      <button
                                        onClick={() => {
                                          setEditingQuestionId(q.id);
                                          setEditText(q.question_text);
                                        }}
                                        className="px-2.5 py-1 rounded-lg border hover:bg-slate-500/10 flex items-center gap-1 text-slate-300"
                                        style={{ borderColor: T.divider }}
                                        title="Inline edit text"
                                      >
                                        <Edit2 className="w-3 h-3" /> Edit
                                      </button>

                                      <button
                                        onClick={() => handleRegenerateQuestion(q.id)}
                                        disabled={isRegenerating}
                                        className="px-2.5 py-1 rounded-lg border hover:bg-slate-500/10 flex items-center gap-1 text-indigo-400 hover:text-indigo-300 disabled:opacity-50"
                                        style={{ borderColor: T.divider }}
                                        title="Regenerate question keeping slot properties"
                                      >
                                        {isRegenerating ? (
                                          <Loader2 className="w-3 h-3 animate-spin text-indigo-400" />
                                        ) : (
                                          <RefreshCw className="w-3 h-3" />
                                        )}
                                        {isRegenerating ? "Regenerating..." : "Regenerate"}
                                      </button>

                                      {!isApproved && (
                                        <button
                                          onClick={() => handleApproveQuestion(q.id)}
                                          disabled={isApproving}
                                          className="px-2.5 py-1 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 flex items-center gap-1"
                                          title="Approve this question"
                                        >
                                          {isApproving ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
                                          Approve
                                        </button>
                                      )}

                                      <button
                                        onClick={() => setExpandedAnswer((prev) => ({ ...prev, [q.id]: !isExpanded }))}
                                        className="hover:text-indigo-400 flex items-center gap-1 ml-1"
                                      >
                                        {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                                        Model Answer
                                      </button>
                                    </div>
                                  </div>

                                  {isExpanded && q.model_answer_outline && (
                                    <div className="p-4 rounded-xl bg-slate-500/5 text-xs space-y-1.5 border" style={{ borderColor: T.divider }}>
                                      <p className="font-semibold text-slate-300">Model Answer & Evaluation Rubric:</p>
                                      <pre className="font-sans whitespace-pre-wrap text-slate-400 leading-relaxed">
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
              <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                <button
                  onClick={() => setCurrentStage("skeleton")}
                  className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                  style={{ borderColor: T.divider }}
                >
                  <ArrowLeft className="w-4 h-4" /> Back to Skeleton Builder
                </button>

                <button
                  onClick={() => {
                    setCurrentStage("upload");
                    persistDraft("upload");
                  }}
                  className="px-4 py-2 rounded-xl text-sm font-semibold text-slate-400 hover:text-white flex items-center gap-1.5"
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
