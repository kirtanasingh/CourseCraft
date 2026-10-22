import React, { useState, useEffect } from "react";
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
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { coursesApi, questionPaperApi, ReferenceMaterialItem, QuestionItem } from "../lib/api";

export function QuestionPaperScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const [searchParams, setSearchParams] = useSearchParams();

  const [courses, setCourses] = useState<any[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>(searchParams.get("course") || "");
  const [activeTab, setActiveTab] = useState<"materials" | "settings" | "questions">("materials");

  const [materials, setMaterials] = useState<ReferenceMaterialItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [selectedFileType, setSelectedFileType] = useState<string>("textbook");
  const [selectedModules, setSelectedModules] = useState<string[]>(["Module 1", "Module 2"]);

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

  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [paperStatus, setPaperStatus] = useState<string>("draft");
  const [generating, setGenerating] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [expandedAnswer, setExpandedAnswer] = useState<Record<string, boolean>>({});
  const [editingQuestionId, setEditingQuestionId] = useState<string | null>(null);
  const [editText, setEditText] = useState<string>("");

  useEffect(() => {
    coursesApi.list().then((res) => {
      setCourses(res);
      if (!selectedCourseId && res.length > 0) setSelectedCourseId(res[0].id);
    }).catch(console.error);
  }, []);

  useEffect(() => {
    if (!selectedCourseId) return;
    setSearchParams({ course: selectedCourseId });
    loadCourseMaterials();
    loadCoursePaper();
  }, [selectedCourseId, examType]);

  const loadCourseMaterials = async () => {
    try {
      const mats = await questionPaperApi.listMaterials(selectedCourseId);
      setMaterials(mats);
    } catch (e) {
      console.error(e);
    }
  };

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
        } else {
          setQuestions([]);
          setPaperStatus("draft");
        }
      }
    } catch (e) {
      console.error(e);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !selectedCourseId) return;
    setUploading(true);
    try {
      await questionPaperApi.uploadMaterial(selectedCourseId, file, selectedFileType, selectedModules);
      toast.success("Reference material uploaded and indexed");
      loadCourseMaterials();
    } catch (err: any) {
      toast.error("Upload failed", { description: err.message });
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteMaterial = async (id: string) => {
    try {
      await questionPaperApi.deleteMaterial(id);
      toast.success("Material deleted");
      loadCourseMaterials();
    } catch (err: any) {
      toast.error("Delete failed", { description: err.message });
    }
  };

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

  const applyPreset = (presetName: string) => {
    if (presetName === "mse20") {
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
      toast.info("Applied MSE-2 (20 Marks, 2 Questions) blueprint");
    } else if (presetName === "mse30") {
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
            { sub_letter: "B", module_no: "2", co_mapped: "CO2", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "C", module_no: "2", co_mapped: "CO2", bloom_level: "Apply", category: "30% GATE / Thought Provoking" },
          ],
        },
        {
          question_number: 2,
          choice_rule: "Solve all questions (5 marks each)",
          marks_per_subquestion: 5,
          num_attempt: 2,
          sub_questions: [
            { sub_letter: "A", module_no: "3", co_mapped: "CO3", bloom_level: "Apply", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "3", co_mapped: "CO3", bloom_level: "Analyze", category: "30% From Assignments" },
          ],
        },
        {
          question_number: 3,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
          sub_questions: [
            { sub_letter: "A", module_no: "4", co_mapped: "CO4", bloom_level: "Analyze", category: "40% Other than Assignments & Advanced" },
            { sub_letter: "B", module_no: "5", co_mapped: "CO5", bloom_level: "Evaluate", category: "30% GATE / Thought Provoking" },
          ],
        },
      ]);
      toast.info("Applied 3-Question (30 Marks) blueprint");
    } else if (presetName === "ese60") {
      setExamType("ESE");
      setTotalMarks(60);
      setDuration("180 min");
      setQuestionsConfig([
        {
          question_number: 1,
          choice_rule: "Solve any one (10 marks each)",
          marks_per_subquestion: 10,
          num_attempt: 1,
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
      toast.info("Applied ESE (60 Marks, 5 Questions) blueprint");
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
        structure_settings: {
          total_marks: totalMarks,
          questions_config: questionsConfig,
        },
      };
      const res = await questionPaperApi.generate(selectedCourseId, payload);
      setQuestions(res.questions || []);
      setPaperStatus(res.status || "generated");
      setActiveTab("questions");
      toast.success("Question Paper generated successfully!");
    } catch (err: any) {
      toast.error("Generation failed", { description: err.message });
    } finally {
      setGenerating(false);
    }
  };

  const handleFinalize = async () => {
    if (!selectedCourseId) return;
    try {
      await questionPaperApi.finalize(selectedCourseId);
      setPaperStatus("finalized");
      toast.success("Question Paper finalized and fed to Audit!", {
        description: "Part A1, Part A2, Part B, and Part C of Audit are now pre-filled.",
      });
    } catch (err: any) {
      toast.error("Finalization failed", { description: err.message });
    }
  };

  const handleDownloadDocx = async () => {
    if (!selectedCourseId) return;
    try {
      await questionPaperApi.downloadDocx(selectedCourseId);
      toast.success("Question paper downloaded (.docx)");
    } catch (err: any) {
      toast.error("Download failed", { description: err.message });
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

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col overflow-auto p-8" style={{ background: T.pageBg, color: T.textPrimary }}>
        <div className="max-w-6xl mx-auto w-full space-y-6">
          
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

          <div className="flex border-b" style={{ borderColor: T.divider }}>
            {[
              { key: "materials", label: "1. Reference Materials", icon: BookOpen },
              { key: "settings", label: "2. Paper Settings & Blueprint", icon: CheckSquare },
              { key: "questions", label: "3. Generated Questions & Export", icon: FileText },
            ].map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  onClick={() => setActiveTab(tab.key as any)}
                  className="flex items-center gap-2 px-6 py-3 text-sm font-medium border-b-2 transition-all"
                  style={{
                    borderColor: isActive ? "#4F46E5" : "transparent",
                    color: isActive ? "#4F46E5" : T.textSecondary,
                  }}
                >
                  <Icon className="w-4 h-4" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          {activeTab === "materials" && (
            <div className="space-y-6">
              <div className="p-6 rounded-2xl space-y-4" style={{ ...CARD }}>
                <h2 className="text-lg font-semibold flex items-center gap-2">
                  <Upload className="w-5 h-5 text-indigo-500" />
                  Upload Course Reference Material
                </h2>
                <p className="text-sm" style={{ color: T.textSecondary }}>
                  Upload textbook PDFs or lecture slide decks (PPT/PPTX). Questions will be grounded with source page citations.
                </p>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
                  <div>
                    <label className="block text-xs font-medium mb-1">Material Type</label>
                    <select
                      value={selectedFileType}
                      onChange={(e) => setSelectedFileType(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg text-sm border"
                      style={{ background: T.inputBg || "transparent", borderColor: T.divider }}
                    >
                      <option value="textbook">Textbook (PDF)</option>
                      <option value="reference_book">Reference Book (PDF)</option>
                      <option value="slides">Lecture Slides (PPT/PPTX)</option>
                    </select>
                  </div>

                  <div className="md:col-span-2">
                    <label className="block text-xs font-medium mb-1">Target Module(s) Covered</label>
                    <div className="flex flex-wrap gap-2">
                      {["Module 1", "Module 2", "Module 3", "Module 4", "Module 5", "Module 6"].map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => {
                            setSelectedModules((prev) =>
                              prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m]
                            );
                          }}
                          className={`px-3 py-1 text-xs rounded-full border transition-all ${
                            selectedModules.includes(m)
                              ? "bg-indigo-600 text-white border-indigo-600"
                              : "border-slate-300 text-slate-500 hover:border-indigo-400"
                          }`}
                        >
                          {m}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="pt-3">
                  <label className="flex flex-col items-center justify-center border-2 border-dashed rounded-xl p-8 cursor-pointer hover:border-indigo-500 transition-all">
                    {uploading ? (
                      <Loader2 className="w-8 h-8 animate-spin text-indigo-500" />
                    ) : (
                      <>
                        <Upload className="w-8 h-8 text-indigo-500 mb-2" />
                        <span className="text-sm font-medium">Click to select PDF or PPT/PPTX file</span>
                        <span className="text-xs text-slate-400 mt-1">Automatic text layer and slide notes extraction</span>
                      </>
                    )}
                    <input
                      type="file"
                      accept=".pdf,.ppt,.pptx"
                      onChange={handleFileUpload}
                      disabled={uploading}
                      className="hidden"
                    />
                  </label>
                </div>
              </div>

              <div className="p-6 rounded-2xl space-y-4" style={{ ...CARD }}>
                <h3 className="text-base font-semibold">Indexed Course Materials ({materials.length})</h3>
                {materials.length === 0 ? (
                  <p className="text-sm text-slate-400 py-4 text-center">No reference material uploaded yet. Questions will be synthesized from course syllabus.</p>
                ) : (
                  <div className="divide-y" style={{ borderColor: T.divider }}>
                    {materials.map((m) => (
                      <div key={m.id} className="py-3 flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <BookOpen className="w-5 h-5 text-indigo-400" />
                          <div>
                            <p className="text-sm font-medium">{m.filename}</p>
                            <div className="flex items-center gap-2 text-xs text-slate-400 mt-0.5">
                              <span className="capitalize">{m.file_type.replace("_", " ")}</span>
                              <span>•</span>
                              <span>{m.chunks_count} indexed chunks</span>
                              <span>•</span>
                              <span>{(m.modules_covered || []).join(", ")}</span>
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-3">
                          <span className={`text-xs px-2.5 py-1 rounded-full ${m.status === "ready" ? "bg-emerald-500/10 text-emerald-500" : "bg-amber-500/10 text-amber-500"}`}>
                            {m.status}
                          </span>
                          <button
                            onClick={() => handleDeleteMaterial(m.id)}
                            className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded-lg transition-all"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === "settings" && (
            <div className="space-y-6">
              {/* Presets Bar */}
              <div className="p-4 rounded-2xl flex flex-wrap items-center justify-between gap-3 border" style={{ ...CARD, borderColor: T.divider }}>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-indigo-400">VIT Blueprints:</span>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => applyPreset("mse20")}
                      className="px-3 py-1.5 rounded-lg text-xs font-medium border border-indigo-500/40 hover:bg-indigo-500/10 transition-colors"
                      style={{ color: T.textPrimary }}
                    >
                      MSE 20M (2 Qs)
                    </button>
                    <button
                      type="button"
                      onClick={() => applyPreset("mse30")}
                      className="px-3 py-1.5 rounded-lg text-xs font-medium border border-indigo-500/40 hover:bg-indigo-500/10 transition-colors"
                      style={{ color: T.textPrimary }}
                    >
                      MSE 30M (3 Qs)
                    </button>
                    <button
                      type="button"
                      onClick={() => applyPreset("ese60")}
                      className="px-3 py-1.5 rounded-lg text-xs font-medium border border-indigo-500/40 hover:bg-indigo-500/10 transition-colors"
                      style={{ color: T.textPrimary }}
                    >
                      ESE 60M (5 Qs)
                    </button>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={addMajorQuestion}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-white bg-indigo-600 hover:bg-indigo-500 transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" /> Add Major Question
                </button>
              </div>

              {/* General Exam Config */}
              <div className="p-6 rounded-2xl grid grid-cols-1 md:grid-cols-4 gap-4" style={{ ...CARD }}>
                <div>
                  <label className="block text-xs font-medium mb-1">Exam Type</label>
                  <select
                    value={examType}
                    onChange={(e) => setExamType(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg text-sm border"
                    style={{ background: T.inputBg || "transparent", borderColor: T.divider, color: T.textPrimary }}
                  >
                    <option value="MSE-1">MSE-1</option>
                    <option value="MSE-2">MSE-2</option>
                    <option value="ESE">End Semester Exam (ESE)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Exam Date</label>
                  <input
                    type="text"
                    value={examDate}
                    onChange={(e) => setExamDate(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg text-sm border"
                    style={{ background: T.inputBg || "transparent", borderColor: T.divider, color: T.textPrimary }}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Duration</label>
                  <input
                    type="text"
                    value={duration}
                    onChange={(e) => setDuration(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg text-sm border"
                    style={{ background: T.inputBg || "transparent", borderColor: T.divider, color: T.textPrimary }}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Total Marks</label>
                  <input
                    type="number"
                    value={totalMarks}
                    onChange={(e) => setTotalMarks(Number(e.target.value))}
                    className="w-full px-3 py-2 rounded-lg text-sm border font-semibold"
                    style={{ background: T.inputBg || "transparent", borderColor: T.divider, color: T.textPrimary }}
                  />
                </div>
              </div>

              {/* Questions List (N Questions) */}
              <div className="space-y-4">
                {questionsConfig.map((q, qIndex) => (
                  <div key={q.question_number} className="p-6 rounded-2xl space-y-4" style={{ ...CARD }}>
                    <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b pb-3" style={{ borderColor: T.divider }}>
                      <div className="flex items-center gap-3">
                        <span className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center font-bold text-sm">
                          Q{q.question_number}
                        </span>
                        <div>
                          <input
                            type="text"
                            value={q.choice_rule}
                            onChange={(e) => {
                              const updated = [...questionsConfig];
                              updated[qIndex].choice_rule = e.target.value;
                              setQuestionsConfig(updated);
                            }}
                            className="font-semibold text-sm border-b border-dashed focus:outline-none"
                            style={{ background: "transparent", color: T.textPrimary }}
                          />
                          <p className="text-xs text-slate-400 mt-0.5">
                            Attempt {q.num_attempt} out of {q.sub_questions.length} • {q.marks_per_subquestion} marks each = {(q.num_attempt || 0) * (q.marks_per_subquestion || 0)} marks
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-3">
                        <div className="flex items-center gap-1.5">
                          <span className="text-xs text-slate-400">Attempt:</span>
                          <input
                            type="number"
                            min={1}
                            max={q.sub_questions.length}
                            value={q.num_attempt}
                            onChange={(e) => {
                              const updated = [...questionsConfig];
                              updated[qIndex].num_attempt = Math.min(Number(e.target.value), q.sub_questions.length);
                              setQuestionsConfig(updated);
                            }}
                            className="w-12 px-1.5 py-1 text-xs rounded border text-center"
                            style={{ background: "transparent", borderColor: T.divider, color: T.textPrimary }}
                          />
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span className="text-xs text-slate-400">Marks each:</span>
                          <input
                            type="number"
                            min={1}
                            value={q.marks_per_subquestion}
                            onChange={(e) => {
                              const updated = [...questionsConfig];
                              updated[qIndex].marks_per_subquestion = Number(e.target.value);
                              setQuestionsConfig(updated);
                            }}
                            className="w-14 px-1.5 py-1 text-xs rounded border text-center font-bold"
                            style={{ background: "transparent", borderColor: T.divider, color: T.textPrimary }}
                          />
                        </div>
                        <button
                          type="button"
                          onClick={() => removeMajorQuestion(qIndex)}
                          className="p-1.5 text-rose-400 hover:bg-rose-500/10 rounded-lg transition-colors"
                          title="Delete Question"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>

                    {/* Sub-questions List */}
                    <div className="space-y-2">
                      {q.sub_questions.map((sq: any, sIndex: number) => (
                        <div key={sq.sub_letter} className="grid grid-cols-1 md:grid-cols-12 gap-2 items-center p-2 rounded-lg bg-slate-500/5 text-xs">
                          <div className="md:col-span-1 font-bold text-center text-indigo-400">{sq.sub_letter}</div>
                          <div className="md:col-span-2">
                            <select
                              value={sq.module_no}
                              onChange={(e) => {
                                const updated = [...questionsConfig];
                                updated[qIndex].sub_questions[sIndex].module_no = e.target.value;
                                setQuestionsConfig(updated);
                              }}
                              className="w-full px-2 py-1 rounded border"
                              style={{ background: "transparent", borderColor: T.divider, color: T.textPrimary }}
                            >
                              {[1, 2, 3, 4, 5, 6].map((m) => (
                                <option key={m} value={m}>Module {m}</option>
                              ))}
                            </select>
                          </div>
                          <div className="md:col-span-2">
                            <input
                              type="text"
                              value={sq.co_mapped}
                              onChange={(e) => {
                                const updated = [...questionsConfig];
                                updated[qIndex].sub_questions[sIndex].co_mapped = e.target.value;
                                setQuestionsConfig(updated);
                              }}
                              className="w-full px-2 py-1 rounded border text-center font-medium"
                              style={{ background: "transparent", borderColor: T.divider, color: T.textPrimary }}
                            />
                          </div>
                          <div className="md:col-span-3">
                            <select
                              value={sq.bloom_level}
                              onChange={(e) => {
                                const updated = [...questionsConfig];
                                updated[qIndex].sub_questions[sIndex].bloom_level = e.target.value;
                                setQuestionsConfig(updated);
                              }}
                              className="w-full px-2 py-1 rounded border"
                              style={{ background: "transparent", borderColor: T.divider, color: T.textPrimary }}
                            >
                              {["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"].map((b) => (
                                <option key={b} value={b}>{b}</option>
                              ))}
                            </select>
                          </div>
                          <div className="md:col-span-3">
                            <select
                              value={sq.category}
                              onChange={(e) => {
                                const updated = [...questionsConfig];
                                updated[qIndex].sub_questions[sIndex].category = e.target.value;
                                setQuestionsConfig(updated);
                              }}
                              className="w-full px-2 py-1 rounded border"
                              style={{ background: "transparent", borderColor: T.divider, color: T.textPrimary }}
                            >
                              <option value="30% From Assignments">30% From Assignments</option>
                              <option value="40% Other than Assignments & Advanced">40% Other & Advanced</option>
                              <option value="30% GATE / Thought Provoking">30% GATE / Thought Provoking</option>
                            </select>
                          </div>
                          <div className="md:col-span-1 text-right">
                            <button
                              type="button"
                              onClick={() => removeSubQuestion(qIndex, sIndex)}
                              className="p-1 text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 rounded transition-colors"
                              title="Delete Sub-question"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="pt-2">
                      <button
                        type="button"
                        onClick={() => addSubQuestion(qIndex)}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs border border-dashed border-indigo-500/40 text-indigo-400 hover:bg-indigo-500/10 transition-colors"
                      >
                        <Plus className="w-3 h-3" /> Add Sub-question ({String.fromCharCode(65 + q.sub_questions.length)})
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              {/* Validation & Actions Bar */}
              <div className="p-6 rounded-2xl flex flex-col md:flex-row items-center justify-between gap-4" style={{ ...CARD }}>
                <div>
                  <div className="flex items-center gap-3">
                    <span className="text-sm font-semibold">Total Attempt Marks:</span>
                    <span className={`text-base font-bold ${computedAttemptedMarks === totalMarks ? "text-emerald-400" : "text-amber-400"}`}>
                      {computedAttemptedMarks} / {totalMarks}
                    </span>
                    {computedAttemptedMarks === totalMarks ? (
                      <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 font-medium">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Balanced
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 font-medium">
                        <AlertTriangle className="w-3.5 h-3.5" /> Difference of {Math.abs(computedAttemptedMarks - totalMarks)}m
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-400 mt-1">
                    VIT Weighting: Assignments {Math.round(((categorySplit["30% From Assignments"] || 0) / (totalMaxMarks || 1)) * 100)}% | Other {Math.round(((categorySplit["40% Other than Assignments & Advanced"] || 0) / (totalMaxMarks || 1)) * 100)}% | GATE {Math.round(((categorySplit["30% GATE / Thought Provoking"] || 0) / (totalMaxMarks || 1)) * 100)}%
                  </p>
                  {computedAttemptedMarks !== totalMarks && (
                    <p className="text-xs text-amber-400 mt-1 font-medium">
                      ⚠️ Adjust question marks or attempts so total attempted marks equals {totalMarks} before generating.
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  <button
                    onClick={handleSaveSettings}
                    disabled={savingSettings}
                    className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium border hover:bg-slate-500/10 transition-all"
                    style={{ borderColor: T.divider }}
                  >
                    <Save className="w-4 h-4" />
                    {savingSettings ? "Saving..." : "Save Blueprint"}
                  </button>
                  <button
                    onClick={handleGenerate}
                    disabled={generating || computedAttemptedMarks !== totalMarks}
                    className="flex items-center gap-2 px-6 py-2 rounded-lg text-sm font-medium text-white shadow-lg shadow-indigo-500/30 hover:opacity-90 disabled:opacity-50 transition-all"
                    style={{ background: "#4F46E5" }}
                  >
                    {generating ? (
                      <><Loader2 className="w-4 h-4 animate-spin" /> Grounding with Groq...</>
                    ) : (
                      <><Sparkles className="w-4 h-4" /> Generate Question Paper</>
                    )}
                  </button>
                </div>
              </div>
            </div>
          )}

          {activeTab === "questions" && (
            <div className="space-y-6">
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-5 rounded-2xl" style={{ ...CARD }}>
                <div>
                  <div className="flex items-center gap-2">
                    <span className={`text-xs px-2.5 py-1 rounded-full font-semibold ${paperStatus === "finalized" ? "bg-emerald-500/10 text-emerald-500" : "bg-indigo-500/10 text-indigo-500"}`}>
                      {paperStatus.toUpperCase()}
                    </span>
                    <span className="text-sm font-medium">{questions.length} Questions Set</span>
                  </div>
                  <p className="text-xs text-slate-400 mt-1">
                    Grounded in uploaded materials. You can review, edit model answers, and export to Word.
                  </p>
                </div>

                <div className="flex items-center gap-3">
                  <button
                    onClick={handleDownloadDocx}
                    className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium border hover:bg-slate-500/10 transition-all"
                    style={{ borderColor: T.divider }}
                  >
                    <Download className="w-4 h-4" />
                    Export Word (.docx)
                  </button>
                  <button
                    onClick={handleFinalize}
                    className="flex items-center gap-2 px-5 py-2 rounded-lg text-sm font-medium text-white shadow-md shadow-emerald-500/20 hover:opacity-90 transition-all"
                    style={{ background: "#10B981" }}
                  >
                    <FileCheck className="w-4 h-4" />
                    Finalize & Feed Audit
                  </button>
                </div>
              </div>

              {questions.length === 0 ? (
                <div className="p-12 text-center rounded-2xl" style={{ ...CARD }}>
                  <FileText className="w-10 h-10 text-slate-400 mx-auto mb-3" />
                  <p className="text-base font-semibold">No questions generated yet</p>
                  <p className="text-sm text-slate-400 mt-1">Configure your paper blueprint in Step 2 and click 'Generate Question Paper'.</p>
                  <button
                    onClick={() => setActiveTab("settings")}
                    className="mt-4 px-4 py-2 rounded-lg text-sm text-white font-medium bg-indigo-600"
                  >
                    Go to Settings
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
            </div>
          )}

        </div>
      </div>
    </>
  );
}
