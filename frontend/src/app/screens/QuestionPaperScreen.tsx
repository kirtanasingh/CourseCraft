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

type WorkflowStage = "upload" | "summary" | "blueprint" | "questions";

interface UploadedFileItem {
  id: string;
  file?: File;
  name: string;
  size: number;
  type: string;
  status: "queued" | "extracting" | "analyzing" | "complete" | "partial" | "error";
  progress: number;
  scanned_pages?: number[];
  error_message?: string;
  total_items?: number;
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

  // Stage 2: Summary state
  const [analysisSummary, setAnalysisSummary] = useState<AnalysisSummary | null>(null);
  const [confirmedModules, setConfirmedModules] = useState<Record<string, boolean>>({});
  const [editingModuleIdx, setEditingModuleIdx] = useState<number | null>(null);
  const [editModuleTitle, setEditModuleTitle] = useState<string>("");

  // Stage 3: Blueprint Settings
  const [examType, setExamType] = useState<string>("MSE-2");
  const [examDate, setExamDate] = useState<string>("05/10/2026");
  const [duration, setDuration] = useState<string>("45 min");
  const [totalMarks, setTotalMarks] = useState<number>(20);
  const [questionsConfig, setQuestionsConfig] = useState<any[]>([
    {
      question_number: 1,
      choice_rule: "Solve any two (5 marks each)",
      marks_per_subquestion: 5,
      num_attempt: 2,
      sub_questions: [
        { sub_letter: "A", module_no: "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
        { sub_letter: "B", module_no: "2", co_mapped: "CO2", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
        { sub_letter: "C", module_no: "2", co_mapped: "CO2", bloom_level: "Apply", category: "30% GATE / Thought Provoking" },
      ],
    },
    {
      question_number: 2,
      choice_rule: "Solve any one (10 marks each)",
      marks_per_subquestion: 10,
      num_attempt: 1,
      sub_questions: [
        { sub_letter: "A", module_no: "3", co_mapped: "CO3", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
        { sub_letter: "B", module_no: "4", co_mapped: "CO4", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
      ],
    },
  ]);
  const [savingSettings, setSavingSettings] = useState(false);

  // Stage 4: Generated Questions
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [paperStatus, setPaperStatus] = useState<string>("draft");
  const [generating, setGenerating] = useState(false);
  const [expandedAnswer, setExpandedAnswer] = useState<Record<string, boolean>>({});
  const [editingQuestionId, setEditingQuestionId] = useState<string | null>(null);
  const [editText, setEditText] = useState<string>("");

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
  }, [selectedCourseId]);

  // Clean up polling on unmount
  useEffect(() => {
    return () => {
      if (pollingRef.current) clearInterval(pollingRef.current);
    };
  }, []);

  // Load existing saved paper
  const loadCoursePaper = async () => {
    try {
      const p = await questionPaperApi.getPaper(selectedCourseId, examType);
      if (p) {
        if (p.exam_date) setExamDate(p.exam_date);
        if (p.duration) setDuration(p.duration);
        if (p.total_marks) setTotalMarks(p.total_marks);
        if (p.structure_settings?.questions_config) setQuestionsConfig(p.structure_settings.questions_config);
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
        }
        if (draft.blueprint_config?.questions_config) {
          setQuestionsConfig(draft.blueprint_config.questions_config);
          if (draft.blueprint_config.total_marks) setTotalMarks(draft.blueprint_config.total_marks);
          if (draft.blueprint_config.exam_type) setExamType(draft.blueprint_config.exam_type);
        }
        if (draft.current_stage) {
          setCurrentStage(draft.current_stage as WorkflowStage);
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
          exam_type: examType,
          exam_date: examDate,
          duration,
          total_marks: totalMarks,
          questions_config: questionsConfig,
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
    if (filesToUpload.length === 0 && fileList.every((f) => f.status === "complete" || f.status === "partial")) {
      toast.info("All files are already analyzed.");
      return;
    }

    setAnalyzing(true);
    setAnalysisProgress(5);
    setAnalysisMessage("Uploading reference materials to analysis queue...");
    setUploadError(null);

    try {
      const res = await questionPaperApi.analyzeMaterials(selectedCourseId, filesToUpload, sessionId);
      setActiveJobId(res.job_id);
      toast.success("Analysis started in background");

      // Begin polling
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

  // Check if "Next" to summary should be enabled
  const allFilesAnalyzed =
    fileList.length > 0 &&
    fileList.every((f) => f.status === "complete" || f.status === "partial") &&
    !analyzing;

  const handleProceedToSummary = () => {
    if (!allFilesAnalyzed) {
      toast.error("Please ensure all files have been analyzed before proceeding.");
      return;
    }
    setCurrentStage("summary");
    persistDraft("summary");
  };

  const handleProceedToBlueprint = () => {
    setCurrentStage("blueprint");
    persistDraft("blueprint");
  };

  // Preset Blueprint applier
  const applyPresetBlueprint = (preset: "mse20" | "mse30" | "ese60") => {
    if (preset === "mse20") {
      setExamType("MSE-2");
      setTotalMarks(20);
      setDuration("45 min");
      setQuestionsConfig([
        {
          question_number: 1,
          choice_rule: "Solve any two (5 marks each)",
          marks_per_subquestion: 5,
          num_attempt: 2,
          sub_questions: [
            { sub_letter: "A", module_no: "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
            { sub_letter: "B", module_no: "2", co_mapped: "CO2", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", module_no: "2", co_mapped: "CO2", bloom_level: "Apply", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 2,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
          sub_questions: [
            { sub_letter: "A", module_no: "3", co_mapped: "CO3", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "4", co_mapped: "CO4", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied MSE-2 (20 Marks) blueprint");
    } else if (preset === "mse30") {
      setExamType("MSE-1");
      setTotalMarks(30);
      setDuration("60 min");
      setQuestionsConfig([
        {
          question_number: 1,
          choice_rule: "Solve any two (5 marks each)",
          marks_per_subquestion: 5,
          num_attempt: 2,
          sub_questions: [
            { sub_letter: "A", module_no: "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
            { sub_letter: "B", module_no: "1", co_mapped: "CO1", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", module_no: "2", co_mapped: "CO2", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 2,
          choice_rule: "Solve any two (5 marks each)",
          marks_per_subquestion: 5,
          num_attempt: 2,
          sub_questions: [
            { sub_letter: "A", module_no: "2", co_mapped: "CO2", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "3", co_mapped: "CO3", bloom_level: "Analyze", category: "30% From Assignments" },
            { sub_letter: "C", module_no: "3", co_mapped: "CO3", bloom_level: "Evaluate", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 3,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
          sub_questions: [
            { sub_letter: "A", module_no: "4", co_mapped: "CO4", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "4", co_mapped: "CO4", bloom_level: "Create", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied MSE (30 Marks) blueprint");
    } else {
      setExamType("ESE");
      setTotalMarks(60);
      setDuration("120 min");
      setQuestionsConfig([
        {
          question_number: 1,
          choice_rule: "Solve any two (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 2,
          sub_questions: [
            { sub_letter: "A", module_no: "1", co_mapped: "CO1", bloom_level: "Understand", category: "30% From Assignments" },
            { sub_letter: "B", module_no: "1", co_mapped: "CO1", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
          ],
        },
        {
          question_number: 2,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
          sub_questions: [
            { sub_letter: "A", module_no: "2", co_mapped: "CO2", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "2", co_mapped: "CO2", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 3,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
          sub_questions: [
            { sub_letter: "A", module_no: "3", co_mapped: "CO3", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "3", co_mapped: "CO3", bloom_level: "Evaluate", category: "30% From Assignments" },
          ],
        },
        {
          question_number: 4,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
          sub_questions: [
            { sub_letter: "A", module_no: "4", co_mapped: "CO4", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "4", co_mapped: "CO4", bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 5,
          choice_rule: "Solve any two (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 2,
          sub_questions: [
            { sub_letter: "A", module_no: "5", co_mapped: "CO5", bloom_level: "Evaluate", category: "30% From Assignments" },
            { sub_letter: "B", module_no: "6", co_mapped: "CO6", bloom_level: "Create", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", module_no: "6", co_mapped: "CO6", bloom_level: "Create", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied ESE (60 Marks) blueprint");
    }
  };

  const addMajorQuestion = () => {
    const nextQNum = questionsConfig.length + 1;
    const newQ = {
      question_number: nextQNum,
      choice_rule: "Solve any one (10 marks each)",
      marks_per_subquestion: 10,
      num_attempt: 1,
      sub_questions: [
        { sub_letter: "A", module_no: String(Math.min(nextQNum, 6)), co_mapped: `CO${Math.min(nextQNum, 6)}`, bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
        { sub_letter: "B", module_no: String(Math.min(nextQNum, 6)), co_mapped: `CO${Math.min(nextQNum, 6)}`, bloom_level: "Analyze", category: "30% GATE / Thought Provoking" },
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
    const newSq = {
      sub_letter: nextLetter,
      module_no: q.sub_questions[0]?.module_no || "1",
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
      .filter((_: any, idx: number) => idx !== sIndex)
      .map((sq: any, idx: number) => ({ ...sq, sub_letter: String.fromCharCode(65 + idx) }));
    if (updated[qIndex].num_attempt > updated[qIndex].sub_questions.length) {
      updated[qIndex].num_attempt = updated[qIndex].sub_questions.length;
    }
    setQuestionsConfig(updated);
  };

  const handleSaveSettings = async () => {
    if (!selectedCourseId) return;
    setSavingSettings(true);
    try {
      const payload = {
        exam_type: examType,
        exam_date: examDate,
        duration,
        total_marks: totalMarks,
        structure_settings: {
          total_marks: totalMarks,
          questions_config: questionsConfig,
        },
      };
      const res = await questionPaperApi.saveSettings(selectedCourseId, payload);
      await persistDraft("blueprint");
      if (res.validation?.warnings?.length > 0) {
        toast.warning("Settings saved with note", { description: res.validation.warnings[0] });
      } else {
        toast.success("Exam settings saved successfully");
      }
    } catch (err: any) {
      toast.error("Save failed", { description: err.message });
    } finally {
      setSavingSettings(false);
    }
  };

  const handleGenerate = async () => {
    if (!selectedCourseId) return;
    setGenerating(true);
    try {
      const payload = {
        exam_type: examType,
        exam_date: examDate,
        duration,
        total_marks: totalMarks,
        session_id: sessionId,
        structure_settings: {
          total_marks: totalMarks,
          questions_config: questionsConfig,
        },
      };
      const res = await questionPaperApi.generate(selectedCourseId, payload);
      setQuestions(res.questions || []);
      setPaperStatus(res.status || "generated");
      setCurrentStage("questions");
      await persistDraft("questions");
      toast.success("Question paper generated successfully!");
    } catch (err: any) {
      toast.error("Generation failed", { description: err.message });
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveEdit = async (qId: string) => {
    if (!selectedCourseId) return;
    try {
      await questionPaperApi.updateQuestion(selectedCourseId, qId, { question_text: editText });
      setQuestions((prev) =>
        prev.map((q) => (q.id === qId ? { ...q, question_text: editText } : q))
      );
      setEditingQuestionId(null);
      toast.success("Question updated");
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

  const handleDownload = async () => {
    if (!selectedCourseId) return;
    try {
      await questionPaperApi.downloadDocx(selectedCourseId);
      toast.success("Question Paper DOCX downloaded successfully");
    } catch (err: any) {
      toast.error("Download failed", { description: err.message });
    }
  };

  // Computations
  const computedAttemptedMarks = questionsConfig.reduce((acc, q) => {
    return acc + (Number(q.marks_per_subquestion) || 0) * (Number(q.num_attempt) || 0);
  }, 0);

  const totalMaxMarks = questionsConfig.reduce((acc, q) => {
    return acc + (Number(q.marks_per_subquestion) || 0) * (q.sub_questions?.length || 0);
  }, 0);

  const categorySplit = questionsConfig.reduce((acc, q) => {
    const marks = Number(q.marks_per_subquestion) || 0;
    (q.sub_questions || []).forEach((sq: any) => {
      const c = sq.category || "40% Other than Assignments & Advanced";
      acc[c] = (acc[c] || 0) + marks;
    });
    return acc;
  }, {} as Record<string, number>);

  const isMarksBalanced = computedAttemptedMarks === Number(totalMarks);

  return (
    <>
      <Toaster />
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

          {/* Stepper Navigation Indicator */}
          <div className="grid grid-cols-4 gap-2 p-2 rounded-2xl border text-xs font-medium" style={{ ...CARD, borderColor: T.divider }}>
            {[
              { key: "upload", step: "1", title: "Upload & Analyze", icon: FileUp },
              { key: "summary", step: "2", title: "Content Hierarchy", icon: Layers },
              { key: "blueprint", step: "3", title: "Blueprint Builder", icon: CheckSquare },
              { key: "questions", step: "4", title: "Questions & Export", icon: FileText },
            ].map((st) => {
              const Icon = st.icon;
              const isActive = currentStage === st.key;
              const isPast =
                (st.key === "upload") ||
                (st.key === "summary" && (currentStage === "summary" || currentStage === "blueprint" || currentStage === "questions")) ||
                (st.key === "blueprint" && (currentStage === "blueprint" || currentStage === "questions")) ||
                (st.key === "questions" && currentStage === "questions");

              return (
                <button
                  key={st.key}
                  onClick={() => {
                    if (st.key === "upload") setCurrentStage("upload");
                    else if (st.key === "summary" && allFilesAnalyzed) setCurrentStage("summary");
                    else if (st.key === "blueprint" && analysisSummary) setCurrentStage("blueprint");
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

          {/* ================= STAGE 1: DOCUMENT UPLOAD ONLY ================= */}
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

                {/* Validation Error Alert */}
                {uploadError && (
                  <div className="p-4 rounded-xl border border-red-500/30 bg-red-500/10 text-red-400 text-sm flex items-start gap-3">
                    <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
                    <div>
                      <p className="font-semibold">Upload Validation Notice</p>
                      <p className="mt-0.5">{uploadError}</p>
                    </div>
                  </div>
                )}

                {/* Drag and Drop Dropzone */}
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

                {/* Uploaded Files Table */}
                {fileList.length > 0 && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                      <span>Selected Files ({fileList.length}/10)</span>
                      <span>Status</span>
                    </div>

                    <div className="divide-y rounded-xl border overflow-hidden" style={{ borderColor: T.divider }}>
                      {fileList.map((item) => (
                        <div key={item.id} className="p-4 flex items-center justify-between gap-4" style={{ background: T.inputBg || "transparent" }}>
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
                            {/* Status Badges */}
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
                            {item.status === "complete" && (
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

                            {/* Remove button */}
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
                      ))}
                    </div>
                  </div>
                )}

                {/* Progress bar during background analysis */}
                {analyzing && (
                  <div className="p-4 rounded-xl border border-indigo-500/30 bg-indigo-500/5 space-y-2">
                    <div className="flex items-center justify-between text-xs font-medium">
                      <span className="flex items-center gap-2">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
                        {analysisMessage}
                      </span>
                      <span className="font-bold text-indigo-500">{analysisProgress}%</span>
                    </div>
                    <div className="w-full bg-slate-700/30 h-2 rounded-full overflow-hidden">
                      <div
                        className="bg-indigo-600 h-2 rounded-full transition-all duration-300"
                        style={{ width: `${analysisProgress}%` }}
                      />
                    </div>
                  </div>
                )}

                {/* Action Bar */}
                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                  <div>
                    {analysisSummary && (
                      <button
                        onClick={() => setCurrentStage("summary")}
                        className="text-xs font-medium text-indigo-400 hover:underline flex items-center gap-1"
                      >
                        <Layers className="w-3.5 h-3.5" /> Resume existing analysis summary
                      </button>
                    )}
                  </div>

                  <div className="flex items-center gap-3">
                    <button
                      onClick={handleStartAnalysis}
                      disabled={analyzing || fileList.length === 0}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2 shadow-sm transition-all"
                    >
                      {analyzing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                      {analyzing ? "Analyzing in Background..." : "Analyze Materials"}
                    </button>

                    <button
                      onClick={handleProceedToSummary}
                      disabled={!allFilesAnalyzed}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-2 shadow-sm transition-all"
                    >
                      Next: Review Hierarchy <ArrowRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ================= STAGE 2: ANALYSIS SUMMARY SCREEN ================= */}
          {currentStage === "summary" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD }}>
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-xl font-bold flex items-center gap-2">
                      <Layers className="w-6 h-6 text-indigo-500" />
                      Curriculum Hierarchy & Grounding Summary
                    </h2>
                    <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                      Extracted modules, topics, and pedagogical content types strictly derived from your uploaded reference documents.
                    </p>
                  </div>

                  <span className="px-3 py-1 rounded-full text-xs font-bold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                    {analysisSummary?.total_modules || 0} Modules Detected
                  </span>
                </div>

                {/* Scanned / Failed Pages Warning */}
                {analysisSummary?.failed_pages && analysisSummary.failed_pages.length > 0 && (
                  <div className="p-4 rounded-xl border border-amber-500/30 bg-amber-500/10 text-amber-300 text-sm space-y-1">
                    <div className="flex items-center gap-2 font-semibold">
                      <AlertTriangle className="w-4 h-4" /> Scanned Image Warning
                    </div>
                    {analysisSummary.failed_pages.map((fp, i) => (
                      <p key={i} className="text-xs text-amber-200">
                        • <strong>{fp.filename}</strong>: Pages {fp.scanned_pages?.join(", ")} are scanned images without selectable text. Question generation will rely on other pages.
                      </p>
                    ))}
                  </div>
                )}

                {/* Low Confidence Warning */}
                {analysisSummary?.has_low_confidence && (
                  <div className="p-4 rounded-xl border border-blue-500/30 bg-blue-500/10 text-blue-300 text-sm flex items-start gap-3">
                    <HelpCircle className="w-5 h-5 shrink-0 mt-0.5" />
                    <div>
                      <p className="font-semibold">Review Recommended</p>
                      <p className="text-xs mt-0.5">
                        Some module titles were auto-clustered from slide/section headings. Please confirm or edit module titles below to ensure exact exam syllabus alignment.
                      </p>
                    </div>
                  </div>
                )}

                {/* Modules Hierarchy Cards */}
                <div className="space-y-4">
                  {analysisSummary?.modules?.map((mod, idx) => {
                    const isConfirmed = confirmedModules[mod.module_number] || !mod.low_confidence;
                    const isEditing = editingModuleIdx === idx;

                    return (
                      <div
                        key={idx}
                        className={`p-5 rounded-xl border transition-all ${
                          mod.low_confidence && !confirmedModules[mod.module_number]
                            ? "border-amber-500/40 bg-amber-500/5"
                            : "border-slate-700/50"
                        }`}
                        style={{ background: T.inputBg || "transparent" }}
                      >
                        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b pb-3" style={{ borderColor: T.divider }}>
                          <div className="flex items-center gap-3">
                            <span className="px-2.5 py-1 rounded-lg text-xs font-bold bg-indigo-600 text-white">
                              Module {mod.module_number}
                            </span>

                            {isEditing ? (
                              <div className="flex items-center gap-2">
                                <input
                                  type="text"
                                  value={editModuleTitle}
                                  onChange={(e) => setEditModuleTitle(e.target.value)}
                                  className="px-2 py-1 text-sm rounded border bg-transparent"
                                />
                                <button
                                  onClick={() => {
                                    if (analysisSummary) {
                                      const updated = { ...analysisSummary };
                                      updated.modules[idx].title = editModuleTitle;
                                      setAnalysisSummary(updated);
                                      setConfirmedModules((prev) => ({ ...prev, [mod.module_number]: true }));
                                    }
                                    setEditingModuleIdx(null);
                                  }}
                                  className="px-2.5 py-1 text-xs bg-indigo-600 text-white rounded font-medium"
                                >
                                  Save
                                </button>
                              </div>
                            ) : (
                              <div className="flex items-center gap-2">
                                <h3 className="text-base font-bold">{mod.title}</h3>
                                <button
                                  onClick={() => {
                                    setEditingModuleIdx(idx);
                                    setEditModuleTitle(mod.title);
                                  }}
                                  className="text-slate-400 hover:text-indigo-400"
                                  title="Edit module title"
                                >
                                  <Edit2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            )}
                          </div>

                          <div className="flex items-center gap-3 text-xs">
                            {mod.low_confidence && (
                              <span className="px-2 py-0.5 rounded text-amber-400 bg-amber-500/10 font-medium">
                                ⚠️ Low Confidence Detection
                              </span>
                            )}

                            {mod.low_confidence && !confirmedModules[mod.module_number] && (
                              <button
                                onClick={() => setConfirmedModules((prev) => ({ ...prev, [mod.module_number]: true }))}
                                className="px-2.5 py-1 rounded bg-indigo-600 text-white font-medium hover:bg-indigo-700"
                              >
                                Please Confirm Scope
                              </button>
                            )}

                            {isConfirmed && mod.low_confidence && (
                              <span className="px-2 py-0.5 rounded text-emerald-400 bg-emerald-500/10 font-medium flex items-center gap-1">
                                <CheckCircle2 className="w-3 h-3" /> Confirmed
                              </span>
                            )}
                          </div>
                        </div>

                        {/* Topics and Content Types */}
                        <div className="pt-3 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                          <div>
                            <span className="font-semibold text-slate-400 uppercase tracking-wider">Grounded Topics:</span>
                            <div className="flex flex-wrap gap-1.5 mt-2">
                              {mod.topics?.map((top, tIdx) => (
                                <span key={tIdx} className="px-2.5 py-1 rounded-md bg-slate-500/10 text-slate-300 font-medium">
                                  {top}
                                </span>
                              ))}
                            </div>
                          </div>

                          <div>
                            <span className="font-semibold text-slate-400 uppercase tracking-wider">Identified Content Types:</span>
                            <div className="flex flex-wrap gap-1.5 mt-2">
                              {mod.content_types?.map((ct, ctIdx) => (
                                <span
                                  key={ctIdx}
                                  className={`px-2.5 py-1 rounded-md capitalize font-medium ${
                                    ct === "formulas"
                                      ? "bg-purple-500/10 text-purple-400 border border-purple-500/20"
                                      : ct === "numerical_problems"
                                      ? "bg-cyan-500/10 text-cyan-400 border border-cyan-500/20"
                                      : ct === "diagrams"
                                      ? "bg-amber-500/10 text-amber-400 border border-amber-500/20"
                                      : ct === "case_studies"
                                      ? "bg-pink-500/10 text-pink-400 border border-pink-500/20"
                                      : "bg-indigo-500/10 text-indigo-400 border border-indigo-500/20"
                                  }`}
                                >
                                  {ct.replace("_", " ")}
                                </span>
                              ))}
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Footer Navigation */}
                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                  <button
                    onClick={() => setCurrentStage("upload")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                    style={{ borderColor: T.divider }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Uploads
                  </button>

                  <button
                    onClick={handleProceedToBlueprint}
                    className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 flex items-center gap-2 shadow-sm"
                  >
                    Proceed to Blueprint Builder <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* ================= STAGE 3: SKELETON BUILDER & BLUEPRINT ================= */}
          {currentStage === "blueprint" && (
            <div className="space-y-6">
              <div className="p-8 rounded-2xl space-y-6" style={{ ...CARD }}>
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <h2 className="text-xl font-bold flex items-center gap-2">
                      <CheckSquare className="w-6 h-6 text-indigo-500" />
                      Examination Blueprint & Skeleton Builder
                    </h2>
                    <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                      Configure exam metadata, question allocations, module distributions, and VIT compliance category splits.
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

                {/* Exam Settings Fields */}
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 p-4 rounded-xl border" style={{ borderColor: T.divider, background: T.inputBg || "transparent" }}>
                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Exam Type</label>
                    <select
                      value={examType}
                      onChange={(e) => setExamType(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg text-sm border bg-transparent"
                      style={{ borderColor: T.divider }}
                    >
                      <option value="MSE-1">MSE-1</option>
                      <option value="MSE-2">MSE-2</option>
                      <option value="ESE">ESE (Semester End)</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Exam Date</label>
                    <input
                      type="text"
                      value={examDate}
                      onChange={(e) => setExamDate(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg text-sm border bg-transparent"
                      style={{ borderColor: T.divider }}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Duration</label>
                    <input
                      type="text"
                      value={duration}
                      onChange={(e) => setDuration(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg text-sm border bg-transparent"
                      style={{ borderColor: T.divider }}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Target Marks</label>
                    <input
                      type="number"
                      value={totalMarks}
                      onChange={(e) => setTotalMarks(Number(e.target.value))}
                      className="w-full px-3 py-2 rounded-lg text-sm border bg-transparent font-bold"
                      style={{ borderColor: T.divider }}
                    />
                  </div>
                </div>

                {/* Question Configuration Table */}
                <div className="space-y-4">
                  {questionsConfig.map((q, qIdx) => (
                    <div key={qIdx} className="p-5 rounded-xl border space-y-3" style={{ borderColor: T.divider }}>
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <span className="font-bold text-sm text-indigo-400">Question {q.question_number}</span>
                          <input
                            type="text"
                            value={q.choice_rule}
                            onChange={(e) => {
                              const updated = [...questionsConfig];
                              updated[qIdx].choice_rule = e.target.value;
                              setQuestionsConfig(updated);
                            }}
                            className="px-2 py-1 text-xs rounded border bg-transparent w-64"
                            style={{ borderColor: T.divider }}
                            placeholder="Choice Rule, e.g. Solve any two"
                          />
                        </div>

                        <div className="flex items-center gap-3 text-xs">
                          <label className="text-slate-400">Marks each:</label>
                          <input
                            type="number"
                            value={q.marks_per_subquestion}
                            onChange={(e) => {
                              const updated = [...questionsConfig];
                              updated[qIdx].marks_per_subquestion = Number(e.target.value);
                              setQuestionsConfig(updated);
                            }}
                            className="w-16 px-2 py-1 text-xs rounded border bg-transparent text-center font-bold"
                            style={{ borderColor: T.divider }}
                          />

                          <label className="text-slate-400">Attempt count:</label>
                          <input
                            type="number"
                            value={q.num_attempt}
                            onChange={(e) => {
                              const updated = [...questionsConfig];
                              updated[qIdx].num_attempt = Number(e.target.value);
                              setQuestionsConfig(updated);
                            }}
                            className="w-16 px-2 py-1 text-xs rounded border bg-transparent text-center font-bold"
                            style={{ borderColor: T.divider }}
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
                      <div className="space-y-2 pt-2">
                        {q.sub_questions.map((sq: any, sIdx: number) => (
                          <div key={sIdx} className="grid grid-cols-12 gap-2 items-center p-2 rounded-lg bg-slate-500/5 text-xs">
                            <span className="col-span-1 font-bold text-center text-indigo-400">{sq.sub_letter}</span>

                            <div className="col-span-2">
                              <select
                                value={sq.module_no}
                                onChange={(e) => {
                                  const updated = [...questionsConfig];
                                  updated[qIdx].sub_questions[sIdx].module_no = e.target.value;
                                  setQuestionsConfig(updated);
                                }}
                                className="w-full px-2 py-1 rounded border bg-transparent text-xs"
                                style={{ borderColor: T.divider }}
                              >
                                {analysisSummary?.modules?.length ? (
                                  analysisSummary.modules.map((m) => (
                                    <option key={m.module_number} value={m.module_number}>
                                      Module {m.module_number}
                                    </option>
                                  ))
                                ) : (
                                  [1, 2, 3, 4, 5, 6].map((m) => (
                                    <option key={m} value={String(m)}>Module {m}</option>
                                  ))
                                )}
                              </select>
                            </div>

                            <div className="col-span-2">
                              <select
                                value={sq.co_mapped}
                                onChange={(e) => {
                                  const updated = [...questionsConfig];
                                  updated[qIdx].sub_questions[sIdx].co_mapped = e.target.value;
                                  setQuestionsConfig(updated);
                                }}
                                className="w-full px-2 py-1 rounded border bg-transparent text-xs font-medium"
                                style={{ borderColor: T.divider }}
                              >
                                {["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"].map((co) => (
                                  <option key={co} value={co}>{co}</option>
                                ))}
                              </select>
                            </div>

                            <div className="col-span-3">
                              <select
                                value={sq.bloom_level}
                                onChange={(e) => {
                                  const updated = [...questionsConfig];
                                  updated[qIdx].sub_questions[sIdx].bloom_level = e.target.value;
                                  setQuestionsConfig(updated);
                                }}
                                className="w-full px-2 py-1 rounded border bg-transparent text-xs"
                                style={{ borderColor: T.divider }}
                              >
                                {["Understand", "Apply", "Analyze", "Evaluate", "Create"].map((bl) => (
                                  <option key={bl} value={bl}>{bl}</option>
                                ))}
                              </select>
                            </div>

                            <div className="col-span-3">
                              <select
                                value={sq.category}
                                onChange={(e) => {
                                  const updated = [...questionsConfig];
                                  updated[qIdx].sub_questions[sIdx].category = e.target.value;
                                  setQuestionsConfig(updated);
                                }}
                                className="w-full px-2 py-1 rounded border bg-transparent text-xs"
                                style={{ borderColor: T.divider }}
                              >
                                <option value="30% From Assignments">30% Assignments</option>
                                <option value="40% Other than Assignments & Advanced">40% Other & Advanced</option>
                                <option value="30% GATE / Thought Provoking">30% GATE / Thought Provoking</option>
                              </select>
                            </div>

                            <div className="col-span-1 text-center">
                              <button
                                onClick={() => removeSubQuestion(qIdx, sIdx)}
                                className="text-slate-400 hover:text-red-400"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>
                        ))}

                        <button
                          onClick={() => addSubQuestion(qIdx)}
                          className="text-xs text-indigo-400 hover:text-indigo-300 font-medium flex items-center gap-1 mt-1"
                        >
                          <Plus className="w-3 h-3" /> Add Sub-question option
                        </button>
                      </div>
                    </div>
                  ))}

                  <button
                    onClick={addMajorQuestion}
                    className="w-full py-2.5 rounded-xl border border-dashed text-xs font-semibold text-indigo-400 hover:bg-indigo-500/5 flex items-center justify-center gap-1.5 transition-all"
                    style={{ borderColor: T.divider }}
                  >
                    <Plus className="w-4 h-4" /> Add Major Question
                  </button>
                </div>

                {/* Marks Balance & Category Split Validation */}
                <div className="p-4 rounded-xl border grid grid-cols-1 md:grid-cols-2 gap-4 text-xs" style={{ borderColor: T.divider, background: T.inputBg || "transparent" }}>
                  <div>
                    <span className="font-semibold text-slate-400 uppercase tracking-wider">Marks Balance:</span>
                    <div className="flex items-center gap-2 mt-1">
                      <span className={`font-bold text-sm ${isMarksBalanced ? "text-emerald-400" : "text-amber-400"}`}>
                        {computedAttemptedMarks} / {totalMarks} Marks Attempted
                      </span>
                      {isMarksBalanced ? (
                        <span className="text-emerald-400 flex items-center gap-1"><CheckCircle2 className="w-3.5 h-3.5" /> Balanced</span>
                      ) : (
                        <span className="text-amber-400 flex items-center gap-1"><AlertTriangle className="w-3.5 h-3.5" /> Mismatch</span>
                      )}
                    </div>
                  </div>

                  <div>
                    <span className="font-semibold text-slate-400 uppercase tracking-wider">Category Split:</span>
                    <div className="flex items-center gap-3 mt-1 text-slate-300 font-medium">
                      <span>Assignments: {categorySplit["30% From Assignments"] || 0}M</span>
                      <span>Other: {categorySplit["40% Other than Assignments & Advanced"] || 0}M</span>
                      <span>GATE: {categorySplit["30% GATE / Thought Provoking"] || 0}M</span>
                    </div>
                  </div>
                </div>

                {/* Navigation Bar */}
                <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                  <button
                    onClick={() => setCurrentStage("summary")}
                    className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                    style={{ borderColor: T.divider }}
                  >
                    <ArrowLeft className="w-4 h-4" /> Back to Hierarchy
                  </button>

                  <div className="flex items-center gap-3">
                    <button
                      onClick={handleSaveSettings}
                      disabled={savingSettings}
                      className="px-4 py-2.5 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                      style={{ borderColor: T.divider }}
                    >
                      {savingSettings ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                      Save Settings
                    </button>

                    <button
                      onClick={handleGenerate}
                      disabled={generating || !isMarksBalanced}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 flex items-center gap-2 shadow-sm"
                    >
                      {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                      {generating ? "Generating..." : "Generate Questions"}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ================= STAGE 4: GENERATED QUESTIONS & EXPORT ================= */}
          {currentStage === "questions" && (
            <div className="space-y-6">
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-6 rounded-2xl" style={{ ...CARD }}>
                <div>
                  <h2 className="text-xl font-bold flex items-center gap-2">
                    <FileText className="w-6 h-6 text-indigo-500" />
                    Generated Questions & VIT Export
                  </h2>
                  <p className="text-sm mt-1" style={{ color: T.textSecondary }}>
                    Grounded scenario-based questions matching VIT standards with model answer rubrics.
                  </p>
                </div>

                <div className="flex items-center gap-3">
                  <button
                    onClick={handleDownload}
                    className="px-4 py-2 rounded-xl text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 flex items-center gap-2 shadow-sm"
                  >
                    <Download className="w-4 h-4" /> Download DOCX
                  </button>

                  <button
                    onClick={handleFinalize}
                    className="px-4 py-2 rounded-xl text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 flex items-center gap-2 shadow-sm"
                  >
                    <CheckSquare className="w-4 h-4" /> Finalize to Audit
                  </button>
                </div>
              </div>

              {questions.length === 0 ? (
                <div className="p-12 text-center rounded-2xl" style={{ ...CARD }}>
                  <FileText className="w-10 h-10 text-slate-400 mx-auto mb-3" />
                  <p className="text-base font-semibold">No questions generated yet</p>
                  <p className="text-sm text-slate-400 mt-1">Configure your paper blueprint in Step 3 and click 'Generate Questions'.</p>
                  <button
                    onClick={() => setCurrentStage("blueprint")}
                    className="mt-4 px-4 py-2 rounded-lg text-sm text-white font-medium bg-indigo-600"
                  >
                    Go to Blueprint Builder
                  </button>
                </div>
              ) : (
                <div className="space-y-4">
                  {questions.map((q) => {
                    const isExpanded = !!expandedAnswer[q.id];
                    const isEditing = editingQuestionId === q.id;

                    return (
                      <div key={q.id} className="p-6 rounded-2xl space-y-3" style={{ ...CARD }}>
                        <div className="flex items-center justify-between text-xs border-b pb-2" style={{ borderColor: T.divider }}>
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-indigo-500 text-sm">
                              Q{q.question_number}.{q.sub_letter}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-slate-500/10 font-medium">Module {q.module_no}</span>
                            <span className="px-2 py-0.5 rounded bg-indigo-500/10 text-indigo-500 font-medium">{q.co_mapped}</span>
                            <span className="px-2 py-0.5 rounded bg-amber-500/10 text-amber-600 font-medium">{q.bloom_level}</span>
                            <span className="px-2 py-0.5 rounded bg-slate-500/10 text-slate-400">{q.category}</span>
                          </div>
                          <span className="font-bold text-sm">{q.marks} Marks</span>
                        </div>

                        {isEditing ? (
                          <div className="space-y-2">
                            <textarea
                              value={editText}
                              onChange={(e) => setEditText(e.target.value)}
                              rows={3}
                              className="w-full p-3 rounded-lg border text-sm"
                              style={{ background: "transparent", borderColor: T.divider }}
                            />
                            <div className="flex justify-end gap-2">
                              <button
                                onClick={() => setEditingQuestionId(null)}
                                className="px-3 py-1 rounded text-xs border"
                              >
                                Cancel
                              </button>
                              <button
                                onClick={() => handleSaveEdit(q.id)}
                                className="px-3 py-1 rounded text-xs bg-indigo-600 text-white font-medium"
                              >
                                Save Changes
                              </button>
                            </div>
                          </div>
                        ) : (
                          <p className="text-sm leading-relaxed">{q.question_text}</p>
                        )}

                        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 pt-2 text-xs text-slate-400 border-t" style={{ borderColor: T.divider }}>
                          <div>
                            {q.source_file && (
                              <span>Grounding: <strong>{q.source_file}</strong> (p. {q.source_page || 1})</span>
                            )}
                          </div>
                          <div className="flex items-center gap-3">
                            <button
                              onClick={() => {
                                setEditingQuestionId(q.id);
                                setEditText(q.question_text);
                              }}
                              className="hover:text-indigo-400 flex items-center gap-1"
                            >
                              <Edit2 className="w-3.5 h-3.5" /> Edit
                            </button>
                            <button
                              onClick={() => setExpandedAnswer((prev) => ({ ...prev, [q.id]: !isExpanded }))}
                              className="hover:text-indigo-400 flex items-center gap-1"
                            >
                              {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              Model Answer Outline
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
              )}

              {/* Navigation Back */}
              <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
                <button
                  onClick={() => setCurrentStage("blueprint")}
                  className="px-4 py-2 rounded-xl text-sm font-semibold border flex items-center gap-2 hover:bg-slate-500/10"
                  style={{ borderColor: T.divider }}
                >
                  <ArrowLeft className="w-4 h-4" /> Back to Blueprint Builder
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
