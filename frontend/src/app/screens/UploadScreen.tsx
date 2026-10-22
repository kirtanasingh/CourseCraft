import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { PipelineStepper } from "../components/PipelineStepper";
import { Upload, FileText, CheckCircle2, X, Copy, AlertCircle, Loader2, Lock } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { courseApi, uploadApi, type CourseDetailResponse } from "../lib/api";
import { useAuth } from "../context/AuthContext";

type UploadCourseDetail = CourseDetailResponse & {
  semester?: string;
  program?: string;
  syllabus_path?: string | null;
  marking_scheme_path?: string | null;
};

const LABEL_STYLE: React.CSSProperties = {
  color: "#818CF8",
  textTransform: "uppercase",
  fontSize: "11px",
  letterSpacing: "0.08em",
  fontWeight: 600,
};

const PROGRAMS = [
  "B.Tech in Information Technology",
  "B.Tech in Computer Engineering",
  "B.Tech in Electronics and Computer Science",
  "B.Tech in Electronics and Telecommunication",
  "B.Tech in Biomedical Engineering",
];

function statusLabel(status: string | undefined): string {
  switch (status) {
    case "generating":
      return "Generation in progress";
    case "complete":
      return "Generation complete";
    case "failed":
      return "Generation failed";
    default:
      return status ?? "Unknown";
  }
}

function statusColor(status: string | undefined): string {
  switch (status) {
    case "generating":
      return "#818CF8";
    case "complete":
      return "#10B981";
    case "failed":
      return "#F87171";
    default:
      return "#94A3B8";
  }
}

export function UploadScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const urlCourseId = searchParams.get("course");
  const T = useTheme();
  const { user } = useAuth();
  const INPUT_STYLE = { background: T.inputBg, borderColor: T.inputBorder, borderRadius: "8px", color: T.inputColor };
  const READONLY_STYLE = { background: T.inputBg, borderColor: T.inputBorder, borderRadius: "8px", color: T.textSecondary };
  const SELECT_STYLE: React.CSSProperties = { background: T.inputBg, borderColor: T.inputBorder, borderRadius: "8px", color: T.inputColor, border: `1px solid ${T.inputBorder}` };
  const [syllabusFile, setSyllabusFile] = useState<File | null>(null);
  const [markingFile, setMarkingFile] = useState<File | null>(null);
  const [courseName, setCourseName] = useState("");
  const [courseCode, setCourseCode] = useState("");
  const [semester, setSemester] = useState("");
  const [academicYear, setAcademicYear] = useState("2025-26");
  const [teachingHours, setTeachingHours] = useState("");
  const [credits, setCredits] = useState("");
  const [prerequisites, setPrerequisites] = useState("");
  const [program, setProgram] = useState("");
  const [courseId, setCourseId] = useState<string | null>(null);
  const [syllabusStatus, setSyllabusStatus] = useState<"idle" | "uploading" | "valid" | "invalid">("idle");
  const [markingStatus, setMarkingStatus] = useState<"idle" | "uploading" | "valid" | "invalid">("idle");
  const [syllabusError, setSyllabusError] = useState<string | null>(null);
  const [markingError, setMarkingError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const courseCreationRef = useRef<Promise<string> | null>(null);

  // Loading/lock state for when this screen is revisited for a course that
  // already exists (via the stepper or a saved link), instead of always
  // rendering a blank "new course" form.
  const [loadingExisting, setLoadingExisting] = useState<boolean>(Boolean(urlCourseId));
  const [lockedCourse, setLockedCourse] = useState<UploadCourseDetail | null>(null);

  useEffect(() => {
    if (!urlCourseId) {
      setLoadingExisting(false);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const fetched = (await courseApi.get(urlCourseId)) as UploadCourseDetail;
        if (cancelled) return;
        if (fetched.status && fetched.status !== "draft") {
          // Generation has already started (or finished) for this course:
          // show a locked summary instead of an editable form, so Upload
          // can never be re-triggered or duplicated once Generate AAP has
          // been clicked.
          setLockedCourse(fetched);
        } else {
          // Still a draft: resume editing the SAME course instead of
          // silently creating a duplicate one when Generate AAP is clicked.
          setCourseId(fetched.id);
          setCourseName(fetched.course_name ?? "");
          setCourseCode(fetched.course_code ?? "");
          if (fetched.semester) setSemester(fetched.semester);
          if (fetched.program) setProgram(fetched.program);
          if (fetched.syllabus_path) setSyllabusStatus("valid");
          if (fetched.marking_scheme_path) setMarkingStatus("valid");
        }
      } catch (err) {
        if (!cancelled) {
          toast.error(err instanceof Error ? err.message : "Unable to load this course.");
        }
      } finally {
        if (!cancelled) setLoadingExisting(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlCourseId]);

  const requireCourseFields = () => {
    if (!courseName.trim() || !courseCode.trim() || !semester.trim() || !program.trim()) {
      throw new Error("Fill course name, course code, semester, and program before uploading files.");
    }
  };

  const ensureCourseId = async () => {
    if (courseId) return courseId;

    if (courseCreationRef.current) {
      return await courseCreationRef.current;
    }

    requireCourseFields();

    courseCreationRef.current = (async () => {
      const created = await courseApi.create({
        course_name: courseName,
        code: courseCode,
        semester,
        program,
      });
      setCourseId(created.id);
      return created.id;
    })();

    try {
      return await courseCreationRef.current;
    } finally {
      courseCreationRef.current = null;
    }
  };

  const resetFileState = (kind: "syllabus" | "marking") => {
    if (kind === "syllabus") {
      setSyllabusFile(null);
      setSyllabusStatus("idle");
      setSyllabusError(null);
    } else {
      setMarkingFile(null);
      setMarkingStatus("idle");
      setMarkingError(null);
    }
  };

  const uploadAndValidate = async (kind: "syllabus" | "marking", file: File) => {
    const id = await ensureCourseId();

    if (kind === "syllabus") {
      setSyllabusStatus("uploading");
      setSyllabusError(null);
      const result = await uploadApi.syllabus(id, file);
      setSyllabusStatus("valid");
      if (result.validation_confidence !== "high") {
        toast.info("Syllabus uploaded", { description: `Validation confidence: ${result.validation_confidence}` });
      }
      return result;
    }

    setMarkingStatus("uploading");
    setMarkingError(null);
    const result = await uploadApi.markingScheme(id, file);
    setMarkingStatus("valid");
    if (result.validation_confidence !== "high") {
      toast.info("Marking scheme uploaded", { description: `Validation confidence: ${result.validation_confidence}` });
    }
    return result;
  };

  const handleSyllabusUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setSyllabusFile(file);
    try {
      await uploadAndValidate("syllabus", file);
    } catch (error) {
      setSyllabusStatus("invalid");
      const message = error instanceof Error ? error.message : "Unable to validate syllabus.";
      setSyllabusError(message);
      toast.error(message);
    }
  };

  const handleMarkingUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setMarkingFile(file);
    try {
      await uploadAndValidate("marking", file);
    } catch (error) {
      setMarkingStatus("invalid");
      const message = error instanceof Error ? error.message : "Unable to validate marking scheme.";
      setMarkingError(message);
      toast.error(message);
    }
  };

  const handleClone = () => {
    setCourseName("Data Warehousing and Mining");
    setCourseCode("DWM301");
    setSemester("5");
    setAcademicYear("2025-26");
    setTeachingHours("60");
    setCredits("4");
    setPrerequisites("Database Management Systems, SQL, Data Structures");
    setProgram("B.Tech in Information Technology");
    toast.success("Cloned from DWM301 - Data Warehousing and Mining", { description: "Update course details as needed." });
  };

  const canGenerate = Boolean(courseId && syllabusStatus === "valid" && markingStatus === "valid");

  const handleGenerate = async () => {
    if (!courseName || !courseCode || !semester || !program) {
      toast.error("Fill course name, course code, semester, and program first.");
      return;
    }

    setIsSubmitting(true);
    try {
      const id = await ensureCourseId();
      navigate(`/processing?course=${id}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to process the course files.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <PipelineStepper currentStep={0} />

        <div className="flex-1 p-8 overflow-auto">
          <div className="max-w-3xl mx-auto">
            {loadingExisting ? (
              <div className="p-8 rounded-2xl flex items-center justify-center gap-3" style={{ ...T.cardStyle }}>
                <Loader2 className="w-5 h-5 animate-spin" style={{ color: "#818CF8" }} />
                <span style={{ color: T.textSecondary }}>Loading course...</span>
              </div>
            ) : lockedCourse ? (
              <div className="p-8 rounded-2xl" style={{ ...T.cardStyle }}>
                <div className="flex items-center gap-3 mb-4">
                  <div
                    className="w-10 h-10 rounded-full flex items-center justify-center"
                    style={{ background: "rgba(79,70,229,0.12)" }}
                  >
                    <Lock className="w-5 h-5" style={{ color: "#818CF8" }} />
                  </div>
                  <div>
                    <h1 style={{ color: T.textPrimary }}>{lockedCourse.course_name}</h1>
                    <p className="text-sm" style={{ color: T.textSecondary }}>{lockedCourse.course_code}</p>
                  </div>
                </div>

                <div
                  className="flex items-center justify-between p-4 rounded-xl mb-6"
                  style={{ background: T.subCardBg, border: `1px solid ${T.cardBorder}` }}
                >
                  <div>
                    <p className="text-sm font-medium" style={{ color: T.textPrimary }}>
                      {statusLabel(lockedCourse.status)}
                    </p>
                    <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                      Upload is locked because generation has already started for this course.
                    </p>
                  </div>
                  <span
                    className="text-xs px-2.5 py-1 rounded-full"
                    style={{ background: "rgba(79,70,229,0.12)", color: statusColor(lockedCourse.status) }}
                  >
                    {lockedCourse.status}
                  </span>
                </div>

                <div className="flex justify-end">
                  <Button
                    onClick={() => navigate(`/agents?course=${lockedCourse.id}`)}
                    style={{ background: "#4F46E5", color: "#fff", border: "none", borderRadius: "10px" }}
                  >
                    View progress
                  </Button>
                </div>
              </div>
            ) : (
              <div
                className="p-8 rounded-2xl"
                style={{ ...T.cardStyle }}
              >
                {/* Header */}
                <div className="mb-6">
                  <h1 className="mb-1" style={{ color: T.textPrimary }}>Upload Course Materials</h1>
                  <p className="text-sm" style={{ color: T.textSecondary }}>
                    Upload syllabus and marking scheme to start AI-based AAP generation.
                  </p>
                </div>

                {/* Clone button */}
                <button
                  onClick={handleClone}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium border mb-6 transition-all"
                  style={{
                    borderColor: "#2D3167",
                    color: "#818CF8",
                    background: "rgba(79,70,229,0.06)",
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.borderColor = "#4F46E5")}
                  onMouseLeave={(e) => (e.currentTarget.style.borderColor = "#2D3167")}
                >
                  <Copy className="w-4 h-4" />
                  Clone from previous course
                </button>

                {/* File uploads */}
                <div className="space-y-5 mb-8">
                  {/* Syllabus */}
                  <div>
                    <Label className="mb-2 block" style={LABEL_STYLE}>Syllabus Upload</Label>
                    <div
                      className="border-2 rounded-xl p-6 text-center transition-all"
                      style={{
                        background: syllabusFile ? "rgba(79,70,229,0.06)" : T.inputBg,
                        borderColor: syllabusStatus === "invalid" ? "#F87171" : syllabusFile ? "#4F46E5" : T.inputBorder,
                        borderStyle: syllabusFile ? "solid" : "dashed",
                      }}
                    >
                      {!syllabusFile ? (
                        <>
                          <Upload className="w-9 h-9 mx-auto mb-2" style={{ color: "#818CF8" }} />
                          <p className="text-sm mb-3" style={{ color: "#94A3B8" }}>
                            {syllabusStatus === "valid"
                              ? "Previously uploaded for this course"
                              : "Click to browse - text-based PDF, up to 15 MB"}
                          </p>
                          <input type="file" accept=".pdf,application/pdf" onChange={handleSyllabusUpload} className="hidden" id="syllabus-upload" />
                          <label htmlFor="syllabus-upload">
                            <Button
                              variant="outline"
                              size="sm"
                              className="cursor-pointer"
                              asChild
                              style={{ borderColor: "#2D3167", color: "#818CF8", background: "rgba(79,70,229,0.06)" }}
                            >
                              <span>{syllabusStatus === "valid" ? "Replace File" : "Choose File"}</span>
                            </Button>
                          </label>
                        </>
                      ) : syllabusStatus === "uploading" ? (
                        <div className="flex items-center justify-center gap-3">
                          <Loader2 className="w-5 h-5 animate-spin" style={{ color: "#818CF8" }} />
                          <span className="text-sm" style={{ color: T.textSecondary }}>{syllabusFile.name}</span>
                        </div>
                      ) : (
                        <div className="flex items-center justify-center gap-3">
                          <FileText className="w-5 h-5" style={{ color: "#4F46E5" }} />
                          <span className="text-sm" style={{ color: T.textPrimary }}>{syllabusFile.name}</span>
                          {syllabusStatus === "valid" ? (
                            <CheckCircle2 className="w-5 h-5" style={{ color: "#10B981" }} />
                          ) : (
                            <AlertCircle className="w-5 h-5" style={{ color: "#F87171" }} />
                          )}
                          <button onClick={() => resetFileState("syllabus")} className="p-1 rounded transition-colors" style={{ background: "transparent" }}>
                            <X className="w-4 h-4" style={{ color: "#475569" }} />
                          </button>
                        </div>
                      )}
                    </div>
                    {syllabusError && <p className="mt-2 text-xs" style={{ color: "#F87171" }}>{syllabusError}</p>}
                  </div>

                  {/* Marking scheme */}
                  <div>
                    <Label className="mb-2 block" style={LABEL_STYLE}>Marking Scheme Upload</Label>
                    <div
                      className="border-2 rounded-xl p-6 text-center transition-all"
                      style={{
                        background: markingFile ? "rgba(79,70,229,0.06)" : T.inputBg,
                        borderColor: markingStatus === "invalid" ? "#F87171" : markingFile ? "#4F46E5" : T.inputBorder,
                        borderStyle: markingFile ? "solid" : "dashed",
                      }}
                    >
                      {!markingFile ? (
                        <>
                          <Upload className="w-9 h-9 mx-auto mb-2" style={{ color: "#818CF8" }} />
                          <p className="text-sm mb-3" style={{ color: "#94A3B8" }}>
                            {markingStatus === "valid"
                              ? "Previously uploaded for this course"
                              : "Click to browse - text-based PDF, up to 15 MB"}
                          </p>
                          <input type="file" accept=".pdf,application/pdf" onChange={handleMarkingUpload} className="hidden" id="marking-upload" />
                          <label htmlFor="marking-upload">
                            <Button
                              variant="outline"
                              size="sm"
                              className="cursor-pointer"
                              asChild
                              style={{ borderColor: "#2D3167", color: "#818CF8", background: "rgba(79,70,229,0.06)" }}
                            >
                              <span>{markingStatus === "valid" ? "Replace File" : "Choose File"}</span>
                            </Button>
                          </label>
                        </>
                      ) : markingStatus === "uploading" ? (
                        <div className="flex items-center justify-center gap-3">
                          <Loader2 className="w-5 h-5 animate-spin" style={{ color: "#818CF8" }} />
                          <span className="text-sm" style={{ color: T.textSecondary }}>{markingFile.name}</span>
                        </div>
                      ) : (
                        <div className="flex items-center justify-center gap-3">
                          <FileText className="w-5 h-5" style={{ color: "#4F46E5" }} />
                          <span className="text-sm" style={{ color: T.textPrimary }}>{markingFile.name}</span>
                          {markingStatus === "valid" ? (
                            <CheckCircle2 className="w-5 h-5" style={{ color: "#10B981" }} />
                          ) : (
                            <AlertCircle className="w-5 h-5" style={{ color: "#F87171" }} />
                          )}
                          <button onClick={() => resetFileState("marking")} className="p-1 rounded transition-colors" style={{ background: "transparent" }}>
                            <X className="w-4 h-4" style={{ color: "#475569" }} />
                          </button>
                        </div>
                      )}
                    </div>
                    {markingError && <p className="mt-2 text-xs" style={{ color: "#F87171" }}>{markingError}</p>}
                  </div>
                </div>

                {/* Course info form */}
                <div className="mb-8">
                  <h3 className="mb-4" style={{ color: T.textPrimary }}>Course Information</h3>
                  <div className="grid grid-cols-2 gap-4">
                    {/* Auto-filled read-only fields */}
                    <div>
                      <Label className="mb-2 block text-sm" style={LABEL_STYLE}>
                        Faculty Name
                        <span
                          className="ml-2 text-xs px-1.5 py-0.5 rounded"
                          style={{ background: "rgba(79,70,229,0.15)", color: "#818CF8" }}
                        >
                          auto-filled
                        </span>
                      </Label>
                      <Input value={user?.full_name ?? "Faculty Member"} readOnly style={READONLY_STYLE} />
                    </div>
                    <div>
                      <Label className="mb-2 block text-sm" style={LABEL_STYLE}>
                        Department
                        <span
                          className="ml-2 text-xs px-1.5 py-0.5 rounded"
                          style={{ background: "rgba(79,70,229,0.15)", color: "#818CF8" }}
                        >
                          auto-filled
                        </span>
                      </Label>
                      <Input value={user?.department ?? "Information Technology"} readOnly style={READONLY_STYLE} />
                    </div>

                    <div>
                      <Label htmlFor="courseName" className="mb-2 block" style={LABEL_STYLE}>Course Name</Label>
                      <Input
                        id="courseName"
                        placeholder="e.g., Data Structures and Algorithms"
                        value={courseName}
                        onChange={(e) => setCourseName(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>
                    <div>
                      <Label htmlFor="courseCode" className="mb-2 block" style={LABEL_STYLE}>Course Code</Label>
                      <Input
                        id="courseCode"
                        placeholder="e.g., CS301"
                        value={courseCode}
                        onChange={(e) => setCourseCode(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="semester" className="mb-2 block" style={LABEL_STYLE}>Semester</Label>
                      <select
                        id="semester"
                        value={semester}
                        onChange={(e) => setSemester(e.target.value)}
                        className="w-full px-3 py-2 text-sm border rounded-lg outline-none"
                        style={{ ...SELECT_STYLE, color: semester ? T.inputColor : T.textMuted }}
                      >
                        <option value="" disabled>Select semester</option>
                        {[1,2,3,4,5,6,7,8].map(n => <option key={n} value={n}>Semester {n}</option>)}
                      </select>
                    </div>

                    <div>
                      <Label htmlFor="year" className="mb-2 block" style={LABEL_STYLE}>Academic Year</Label>
                      <Input
                        id="year"
                        placeholder="e.g., 2025-26"
                        value={academicYear}
                        onChange={(e) => setAcademicYear(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="hours" className="mb-2 block" style={LABEL_STYLE}>Teaching Hours</Label>
                      <Input
                        id="hours"
                        type="number"
                        placeholder="e.g., 60"
                        value={teachingHours}
                        onChange={(e) => setTeachingHours(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="credits" className="mb-2 block" style={LABEL_STYLE}>Credits</Label>
                      <Input
                        id="credits"
                        type="number"
                        placeholder="e.g., 4"
                        value={credits}
                        onChange={(e) => setCredits(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div className="col-span-2">
                      <Label htmlFor="program" className="mb-2 block" style={LABEL_STYLE}>Program</Label>
                      <select
                        id="program"
                        value={program}
                        onChange={(e) => setProgram(e.target.value)}
                        className="w-full px-3 py-2 text-sm border rounded-lg outline-none"
                        style={{ ...SELECT_STYLE, color: program ? T.inputColor : T.textMuted }}
                      >
                        <option value="" disabled>Select program</option>
                        {PROGRAMS.map(p => <option key={p} value={p}>{p}</option>)}
                      </select>
                    </div>

                    <div className="col-span-2">
                      <Label htmlFor="prerequisites" className="mb-2 block" style={LABEL_STYLE}>Prerequisites</Label>
                      <Input
                        id="prerequisites"
                        placeholder="e.g., Programming Fundamentals, Discrete Mathematics"
                        value={prerequisites}
                        onChange={(e) => setPrerequisites(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>
                  </div>
                </div>

                {/* CTA */}
                <div className="text-center">
                  <Button
                    onClick={handleGenerate}
                    disabled={!canGenerate || isSubmitting}
                    className="px-10 transition-all"
                    style={{
                      background: canGenerate ? "#4F46E5" : T.divider,
                      color: canGenerate ? "#FFFFFF" : T.textMuted,
                      cursor: canGenerate ? "pointer" : "not-allowed",
                      border: "none",
                      borderRadius: "10px",
                    }}
                    onMouseEnter={(e) => { if (canGenerate) e.currentTarget.style.background = "#6366F1"; }}
                    onMouseLeave={(e) => { if (canGenerate) e.currentTarget.style.background = "#4F46E5"; }}
                  >
                    {isSubmitting ? "Extracting & generating..." : "Generate AAP"}
                  </Button>
                  <p className="text-xs mt-3" style={{ color: "#475569" }}>
                    Your input will be processed through a 17-agent AI system.
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}