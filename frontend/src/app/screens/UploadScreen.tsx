import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { PipelineStepper } from "../components/PipelineStepper";
import {
  AlertCircle,
  AlertTriangle,
  BookOpenCheck,
  CheckCircle2,
  Clock,
  FileText,
  FileUp,
  Loader2,
  Lock,
  Plus,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import {
  authApi,
  courseApi,
  detailedSyllabusApi,
  structureApi,
  uploadApi,
  type ConfirmedStructureFacts,
  type CourseDetailResponse,
  type DetailedSyllabusListItem,
  type FacultyDetailsPayload,
  type OfficeHourEntry,
} from "../lib/api";
import { ExtractedFactsCard } from "../components/ExtractedFactsCard";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/ThemeComponents";
import {
  formatTimeRange,
  getDisplayName,
  hasRealFullName,
  KNOWN_DEPARTMENTS,
  OFFICE_DAYS,
  OFFICE_DIVISIONS,
  parseTimeRange,
  TIME_SLOTS_30M,
  timeSlotToMinutes,
} from "../lib/userUtils";

interface OfficeHourFormRow {
  division: string;
  day: string;
  fromTime: string;
  toTime: string;
  venue: string;
}

function toOfficeHourFormRow(entry: OfficeHourEntry): OfficeHourFormRow {
  const parsed = parseTimeRange(entry.time || "");
  return {
    division: (entry.division || "").trim(),
    day: (entry.day || parsed.day || "").trim(),
    fromTime: parsed.from || "04:00 PM",
    toTime: parsed.to || "05:00 PM",
    venue: (entry.venue || "").trim(),
  };
}

// Legacy separate syllabus + marking-scheme upload path is OFF by default.
const ENABLE_LEGACY_AAP_UPLOAD =
  String(import.meta.env.VITE_ENABLE_LEGACY_AAP_UPLOAD ?? "").toLowerCase() === "true";

type UploadCourseDetail = CourseDetailResponse & {
  semester?: string;
  program?: string;
  syllabus_path?: string | null;
  marking_scheme_path?: string | null;
};

const PROGRAMS = [
  "B.Tech in Information Technology",
  "B.Tech in Computer Engineering",
  "B.Tech in Electronics and Computer Science",
  "B.Tech in Electronics and Telecommunication",
  "B.Tech in Biomedical Engineering",
];

function semesterToEngYear(sem: string): string {
  const n = Number(sem);
  if (n === 1 || n === 2) return "FE";
  if (n === 3 || n === 4) return "SE";
  if (n === 5 || n === 6) return "TE";
  if (n === 7 || n === 8) return "BE";
  return "";
}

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

export function UploadScreen() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const urlCourseId = searchParams.get("course");
  const T = useTheme();
  const { user, refreshUser } = useAuth();

  const INPUT_STYLE = { background: T.inputBg, borderColor: T.inputBorder, borderRadius: "8px", color: T.inputColor };
  const READONLY_STYLE = { background: T.inputBg, borderColor: T.inputBorder, borderRadius: "8px", color: T.textSecondary };
  const SELECT_STYLE: React.CSSProperties = {
    background: T.inputBg,
    borderColor: T.inputBorder,
    borderRadius: "8px",
    color: T.inputColor,
    border: `1px solid ${T.inputBorder}`,
  };
  const LABEL_STYLE: React.CSSProperties = {
    color: T.textAccent,
    textTransform: "uppercase",
    fontSize: "11px",
    letterSpacing: "0.08em",
    fontWeight: 600,
  };

  // Approved Detailed Syllabus state
  const [approvedSyllabi, setApprovedSyllabi] = useState<DetailedSyllabusListItem[]>([]);
  const [loadingSyllabi, setLoadingSyllabi] = useState(true);
  const [selectedApprovedDsId, setSelectedApprovedDsId] = useState<string>("");
  const [importingExistingDs, setImportingExistingDs] = useState(false);
  const importDsInputRef = useRef<HTMLInputElement | null>(null);

  // Confirmed Programme Structure facts (reused from Approved Detailed Syllabus or scanned per run)
  const [confirmedStructureFacts, setConfirmedStructureFacts] = useState<ConfirmedStructureFacts | null>(null);

  // Course metadata (NO credit input anywhere — credits come strictly from confirmed structure facts)
  const [courseName, setCourseName] = useState("");
  const [courseCode, setCourseCode] = useState("");
  const [semester, setSemester] = useState("");
  const [academicYear, setAcademicYear] = useState("2026-27");
  const [program, setProgram] = useState("B.Tech in Information Technology");

  // Faculty Details Form (names, department, divisions, batches, office hours, semester dates, cluster mentor, past results)
  const [department, setDepartment] = useState(user?.department ?? "");
  const [facultyName, setFacultyName] = useState(() => (user ? getDisplayName(user) : ""));
  const [divisionsText, setDivisionsText] = useState("");
  const [batchesText, setBatchesText] = useState("");
  const [semesterStartDate, setSemesterStartDate] = useState("");
  const [semesterEndDate, setSemesterEndDate] = useState("");
  const [clusterMentor, setClusterMentor] = useState("");
  const [pastResultYear, setPastResultYear] = useState("");
  const [pastPassPercent, setPastPassPercent] = useState("");
  const [pastRemarks, setPastRemarks] = useState("");
  const [vreferLink, setVreferLink] = useState("");
  const [teamsLink, setTeamsLink] = useState("");
  const [libraryAvailability, setLibraryAvailability] = useState("");
  const [certificationsDone, setCertificationsDone] = useState("");
  const [officeHours, setOfficeHours] = useState<OfficeHourFormRow[]>([
    { division: "", day: "", fromTime: "04:00 PM", toTime: "05:00 PM", venue: "" },
  ]);

  // Legacy-only file upload state (hidden behind ENABLE_LEGACY_AAP_UPLOAD=true, OFF by default)
  const [syllabusFile, setSyllabusFile] = useState<File | null>(null);
  const [markingFile, setMarkingFile] = useState<File | null>(null);
  const [syllabusStatus, setSyllabusStatus] = useState<"idle" | "uploading" | "valid" | "invalid">("idle");
  const [markingStatus, setMarkingStatus] = useState<"idle" | "uploading" | "valid" | "invalid">("idle");
  const [syllabusError, setSyllabusError] = useState<string | null>(null);
  const [markingError, setMarkingError] = useState<string | null>(null);

  const [courseId, setCourseId] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const courseCreationRef = useRef<Promise<string> | null>(null);
  const [loadingExisting, setLoadingExisting] = useState<boolean>(Boolean(urlCourseId));
  const [lockedCourse, setLockedCourse] = useState<UploadCourseDetail | null>(null);

  useEffect(() => {
    if (!user) return;
    if (!facultyName || !hasRealFullName({ full_name: facultyName })) {
      setFacultyName(getDisplayName(user));
    }
    if (user.department && !department) {
      setDepartment(user.department);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.full_name, user?.email, user?.department]);

  // Load Approved Detailed Syllabi from Detailed Syllabus Studio
  useEffect(() => {
    let cancelled = false;
    setLoadingSyllabi(true);
    detailedSyllabusApi
      .list()
      .then((list) => {
        if (!cancelled) {
          setApprovedSyllabi((list || []).filter((item) => item.status === "Approved"));
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoadingSyllabi(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Load existing draft/locked course when revisiting via ?course=<id>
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
          setLockedCourse(fetched);
        } else {
          setCourseId(fetched.id);
          setCourseName(fetched.course_name ?? "");
          setCourseCode(fetched.course_code ?? "");
          if (fetched.semester) setSemester(fetched.semester);
          if (fetched.program) setProgram(fetched.program);
          if (fetched.department) setDepartment(fetched.department);
          if (fetched.academic_year) setAcademicYear(fetched.academic_year);
          if (fetched.faculty_name) setFacultyName(fetched.faculty_name);
          if (Array.isArray(fetched.office_hours) && fetched.office_hours.length > 0) {
            setOfficeHours(fetched.office_hours.map(toOfficeHourFormRow));
          }
          if (fetched.confirmed_structure_facts?.confirmed) {
            setConfirmedStructureFacts(fetched.confirmed_structure_facts);
          }
          if (fetched.approved_detailed_syllabus_id) {
            setSelectedApprovedDsId(fetched.approved_detailed_syllabus_id);
          }
          if (fetched.faculty_details) {
            const fd = fetched.faculty_details;
            if (fd.faculty_names) setFacultyName(fd.faculty_names);
            if (Array.isArray(fd.divisions)) setDivisionsText(fd.divisions.join(", "));
            if (Array.isArray(fd.batches)) setBatchesText(fd.batches.join(", "));
            if (fd.semester_start_date) setSemesterStartDate(fd.semester_start_date);
            if (fd.semester_end_date) setSemesterEndDate(fd.semester_end_date);
            if (fd.cluster_mentor) setClusterMentor(fd.cluster_mentor);
            if (fd.past_results?.previous_year) setPastResultYear(fd.past_results.previous_year);
            if (fd.past_results?.pass_percentage) setPastPassPercent(fd.past_results.pass_percentage);
            if (fd.past_results?.remarks) setPastRemarks(fd.past_results.remarks);
            if (fd.vrefer_link) setVreferLink(fd.vrefer_link);
            if (fd.teams_link) setTeamsLink(fd.teams_link);
            if (fd.library_availability) setLibraryAvailability(fd.library_availability);
            if (fd.certifications_done) setCertificationsDone(fd.certifications_done);
          }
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
  }, [urlCourseId]);

  // When faculty selects an Approved Detailed Syllabus, reuse its confirmed structure facts (no re-scan!)
  const handleSelectApprovedSyllabus = async (syllabusId: string) => {
    setSelectedApprovedDsId(syllabusId);
    if (!syllabusId) return;
    try {
      const rec = await detailedSyllabusApi.get(syllabusId);
      const hdr = rec.content?.header || {};
      const sf = rec.content?.confirmed_structure_facts as ConfirmedStructureFacts | undefined;
      if (hdr.course_name) setCourseName(String(hdr.course_name));
      if (hdr.course_code) setCourseCode(String(hdr.course_code));
      if (hdr.recommended_semester) setSemester(String(hdr.recommended_semester));
      if (sf?.confirmed) {
        setConfirmedStructureFacts(sf);
        if (sf.course?.title) setCourseName(sf.course.title);
        if (sf.course?.code) setCourseCode(sf.course.code);
        if (sf.course?.preferred_semester != null) setSemester(String(sf.course.preferred_semester));
        toast.success(`Loaded Approved Detailed Syllabus v${rec.version} & reused confirmed structure facts (no re-scan).`);
      } else {
        toast.info(`Loaded Approved Detailed Syllabus v${rec.version}. Confirm Programme Structure facts below.`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load selected Detailed Syllabus.");
    }
  };

  // Quick "Upload existing .docx" option inside AAP form
  const handleImportExistingDsDocx = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportingExistingDs(true);
    try {
      const rec = await detailedSyllabusApi.importDocx(file, { program });
      toast.info(
        `Imported "${file.name}" as Draft v${rec.version}. Review & approve it in Detailed Syllabus Studio to unlock AAP generation.`,
        {
          action: {
            label: "Open Studio",
            onClick: () => navigate(`/detailed-syllabus?syllabus=${rec.id}`),
          },
        }
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to import Detailed Syllabus .docx.");
    } finally {
      setImportingExistingDs(false);
      if (importDsInputRef.current) importDsInputRef.current.value = "";
    }
  };

  const handleApplyStructureFacts = (facts: ConfirmedStructureFacts) => {
    if (facts.course?.code) setCourseCode(facts.course.code);
    if (facts.course?.title) setCourseName(facts.course.title);
    if (facts.course?.preferred_semester != null) {
      setSemester(String(facts.course.preferred_semester));
    }
  };

  const buildCoursePayload = () => {
    const activeRows = officeHours.filter((oh) => oh.division.trim() || oh.day.trim() || oh.venue.trim());
    for (let i = 0; i < activeRows.length; i++) {
      const r = activeRows[i];
      if (timeSlotToMinutes(r.fromTime) >= timeSlotToMinutes(r.toTime)) {
        throw new Error(`Office hour row ${i + 1}: "From" time (${r.fromTime}) must be earlier than "To" time (${r.toTime}).`);
      }
    }
    const cleanedOfficeHours: OfficeHourEntry[] = activeRows.map((oh) => ({
      division: oh.division.trim(),
      day: oh.day.trim(),
      time: formatTimeRange(oh.fromTime, oh.toTime),
      venue: oh.venue.trim(),
    }));

    const facultyDetails: FacultyDetailsPayload = {
      faculty_names: facultyName.trim(),
      divisions: divisionsText.split(",").map((s) => s.trim()).filter(Boolean),
      batches: batchesText.split(",").map((s) => s.trim()).filter(Boolean),
      office_hours: cleanedOfficeHours,
      semester_start_date: semesterStartDate.trim(),
      semester_end_date: semesterEndDate.trim(),
      cluster_mentor: clusterMentor.trim(),
      vrefer_link: vreferLink.trim() || undefined,
      teams_link: teamsLink.trim() || undefined,
      library_availability: libraryAvailability.trim() || undefined,
      certifications_done: certificationsDone.trim() || undefined,
      past_results: {
        previous_year: pastResultYear.trim() || undefined,
        pass_percentage: pastPassPercent.trim() || undefined,
        remarks: pastRemarks.trim() || undefined,
      },
    };

    // NOTE: Intentionally NO `credits` field in payload — credits come strictly from confirmed structure facts.
    return {
      course_name: courseName.trim(),
      code: courseCode.trim(),
      semester: semester.trim(),
      program: program.trim(),
      academic_year: academicYear.trim() || undefined,
      department: department.trim() || user?.department?.trim() || undefined,
      faculty_name: facultyName.trim() || undefined,
      office_hours: cleanedOfficeHours,
      confirmed_structure_facts: confirmedStructureFacts?.confirmed ? confirmedStructureFacts : undefined,
      approved_detailed_syllabus_id: selectedApprovedDsId || undefined,
      faculty_details: facultyDetails,
    };
  };

  const ensureCourseId = async () => {
    if (courseId) return courseId;
    if (courseCreationRef.current) return await courseCreationRef.current;
    if (!courseName.trim() || !courseCode.trim() || !semester.trim() || !program.trim()) {
      throw new Error("Course name, code, semester, and program are required.");
    }
    courseCreationRef.current = (async () => {
      const created = await courseApi.create(buildCoursePayload());
      setCourseId(created.id);
      return created.id;
    })();
    try {
      return await courseCreationRef.current;
    } finally {
      courseCreationRef.current = null;
    }
  };

  // Legacy-only upload handlers (only mounted when VITE_ENABLE_LEGACY_AAP_UPLOAD === "true")
  const handleLegacyUpload = async (kind: "syllabus" | "marking", e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (kind === "syllabus") {
      setSyllabusFile(file);
      setSyllabusStatus("uploading");
      setSyllabusError(null);
    } else {
      setMarkingFile(file);
      setMarkingStatus("uploading");
      setMarkingError(null);
    }
    try {
      const id = await ensureCourseId();
      if (kind === "syllabus") {
        await uploadApi.syllabus(id, file);
        setSyllabusStatus("valid");
      } else {
        await uploadApi.markingScheme(id, file);
        setMarkingStatus("valid");
      }
      toast.success(`${kind === "syllabus" ? "Syllabus" : "Marking scheme"} uploaded (legacy mode).`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Upload failed.";
      if (kind === "syllabus") {
        setSyllabusStatus("invalid");
        setSyllabusError(msg);
      } else {
        setMarkingStatus("invalid");
        setMarkingError(msg);
      }
      toast.error(msg);
    }
  };

  const blockReason = !selectedApprovedDsId && !ENABLE_LEGACY_AAP_UPLOAD
    ? "Select an Approved Detailed Syllabus version (or import and approve one in Detailed Syllabus Studio)."
    : !confirmedStructureFacts?.confirmed
    ? "Upload the Programme Structure PDF and confirm the Extracted Facts card (or reuse confirmed facts from an Approved Detailed Syllabus)."
    : !courseName.trim() || !courseCode.trim() || !semester.trim() || !program.trim()
    ? "Confirm Course Name, Course Code, Semester, and Program."
    : null;

  const canGenerate = ENABLE_LEGACY_AAP_UPLOAD
    ? Boolean(courseId && syllabusStatus === "valid" && markingStatus === "valid")
    : blockReason === null;

  const handleGenerate = async () => {
    if (blockReason && !ENABLE_LEGACY_AAP_UPLOAD) {
      toast.error(blockReason);
      return;
    }

    setIsSubmitting(true);
    try {
      const id = await ensureCourseId();
      await courseApi.update(id, buildCoursePayload());
      if (confirmedStructureFacts?.confirmed) {
        await structureApi.confirmForCourse(id, confirmedStructureFacts);
      }
      navigate(`/processing?course=${id}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to start AAP generation.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const updateOfficeHour = (index: number, field: keyof OfficeHourFormRow, value: string) => {
    setOfficeHours((prev) => prev.map((entry, idx) => (idx === index ? { ...entry, [field]: value } : entry)));
  };

  const handleDepartmentChange = async (nextDept: string) => {
    setDepartment(nextDept);
    if (nextDept && user && nextDept !== (user.department ?? "")) {
      try {
        await authApi.updateProfile({ department: nextDept });
        await refreshUser();
      } catch {
        // Silently ignore background profile sync errors during form editing
      }
    }
  };

  const departmentOptions = department && !KNOWN_DEPARTMENTS.includes(department)
    ? [department, ...KNOWN_DEPARTMENTS]
    : KNOWN_DEPARTMENTS;

  const engYear = semesterToEngYear(semester);

  return (
    <>
      <Toaster />
      <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
        <PipelineStepper currentStep={0} />

        <div className="flex-1 cc-page-scroll">
          <div className="cc-page-container">
            {loadingExisting ? (
              <div className="p-8 rounded-2xl flex items-center justify-center gap-3" style={{ ...T.cardStyle }}>
                <Loader2 className="w-5 h-5 animate-spin" style={{ color: T.accent }} />
                <span style={{ color: T.textSecondary }}>Loading course...</span>
              </div>
            ) : lockedCourse ? (
              <div className="p-8 rounded-2xl" style={{ ...T.cardStyle }}>
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-10 h-10 rounded-full flex items-center justify-center" style={{ background: T.status.info.bg }}>
                    <Lock className="w-5 h-5" style={{ color: T.accent }} />
                  </div>
                  <div>
                    <h1 className="text-xl font-bold" style={{ color: T.textPrimary }}>{lockedCourse.course_name}</h1>
                    <p className="text-sm" style={{ color: T.textSecondary }}>{lockedCourse.course_code}</p>
                  </div>
                </div>
                <div
                  className="flex items-center justify-between p-4 rounded-xl mb-6"
                  style={{ background: T.subCardBg, border: `1px solid ${T.cardBorder}` }}
                >
                  <div>
                    <p className="text-sm font-medium" style={{ color: T.textPrimary }}>{statusLabel(lockedCourse.status)}</p>
                    <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                      AAP setup is locked because generation has already started for this course.
                    </p>
                  </div>
                  <StatusBadge
                    variant={lockedCourse.status === "complete" ? "success" : lockedCourse.status === "failed" ? "failed" : "running"}
                    label={lockedCourse.status}
                  />
                </div>
                <div className="flex justify-end">
                  <Button
                    onClick={() => navigate(`/agents?course=${lockedCourse.id}`)}
                    style={{ background: T.accent, color: T.textOnAccent, border: "none", borderRadius: "10px" }}
                  >
                    View progress
                  </Button>
                </div>
              </div>
            ) : (
              <div className="p-5 sm:p-8 rounded-2xl space-y-8" style={{ ...T.cardStyle }}>
                {/* Header */}
                <div>
                  <h1 className="text-2xl font-semibold mb-1" style={{ color: T.textPrimary }}>
                    AAP Generation Setup
                  </h1>
                  <p className="text-sm" style={{ color: T.textSecondary }}>
                    Select an Approved Detailed Syllabus, confirm Programme Structure facts (credits, hours, vertical, and marks come strictly from the structure PDF), and enter faculty delivery details.
                  </p>
                </div>

                {/* STEP 1: Approved Detailed Syllabus (Dropdown or Upload existing .docx) */}
                <div
                  className="rounded-2xl border p-5 space-y-4"
                  style={{ background: T.subCardBg, borderColor: selectedApprovedDsId ? T.status.success.border : T.cardBorder }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5">
                      <div
                        className="w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0"
                        style={{
                          background: selectedApprovedDsId ? T.status.success.bg : T.status.info.bg,
                          color: selectedApprovedDsId ? T.status.success.text : T.accent,
                        }}
                      >
                        <BookOpenCheck className="w-5 h-5" />
                      </div>
                      <div>
                        <h2 className="text-sm font-semibold" style={{ color: T.textPrimary }}>
                          1. Approved Detailed Syllabus (Required)
                        </h2>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>
                          COs, LOs, PIs, CO-PO/PSO matrices, modules, hours, and Annexure are copied verbatim — never regenerated by an LLM.
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        ref={importDsInputRef}
                        type="file"
                        accept=".docx"
                        className="hidden"
                        onChange={handleImportExistingDsDocx}
                      />
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={importingExistingDs}
                        onClick={() => importDsInputRef.current?.click()}
                        style={{ borderColor: T.border, color: T.textAccent, background: T.inputBg }}
                      >
                        {importingExistingDs ? (
                          <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                        ) : (
                          <FileUp className="w-3.5 h-3.5 mr-1.5" />
                        )}
                        Upload existing .docx
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => navigate("/detailed-syllabus")}
                        style={{ borderColor: T.border, color: T.textSecondary, background: T.inputBg }}
                      >
                        Open Studio
                      </Button>
                    </div>
                  </div>

                  <div>
                    <Label htmlFor="approvedDsSelect" className="mb-1.5 block" style={LABEL_STYLE}>
                      Select Approved Detailed Syllabus Version
                    </Label>
                    {loadingSyllabi ? (
                      <div className="flex items-center gap-2 text-xs py-2" style={{ color: T.textSecondary }}>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading approved syllabi...
                      </div>
                    ) : (
                      <select
                        id="approvedDsSelect"
                        value={selectedApprovedDsId}
                        onChange={(e) => void handleSelectApprovedSyllabus(e.target.value)}
                        className="w-full px-3 py-2.5 text-sm border rounded-lg outline-none"
                        style={SELECT_STYLE}
                      >
                        <option value="">— Choose an Approved Detailed Syllabus —</option>
                        {approvedSyllabi.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.title} · v{item.version} (Approved · {item.module_count} modules, {item.lo_count} LOs)
                          </option>
                        ))}
                      </select>
                    )}
                    {!loadingSyllabi && approvedSyllabi.length === 0 && (
                      <p className="text-xs mt-2 flex items-center gap-1.5" style={{ color: T.status.warning.text }}>
                        <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0" />
                        No approved Detailed Syllabus versions found yet. Create or import &amp; approve one in Detailed Syllabus Studio first.
                      </p>
                    )}
                  </div>
                </div>

                {/* STEP 2: Programme Structure PDF -> ExtractedFactsCard */}
                <div className="space-y-2">
                  <h2 className="text-xs font-bold uppercase tracking-wider" style={{ color: T.textAccent }}>
                    2. Programme Structure Facts (Credits, Hours, Vertical &amp; Marks — Reused or Scanned Per Run)
                  </h2>
                  <ExtractedFactsCard
                    contextLabel="AAP Generation Form"
                    courseCode={courseCode}
                    courseTitle={courseName}
                    initialConfirmedFacts={confirmedStructureFacts}
                    courseId={courseId}
                    onConfirmedChange={setConfirmedStructureFacts}
                    onApplyToForm={handleApplyStructureFacts}
                  />
                </div>

                {/* STEP 3: Course & Faculty Details Form (NO credit input anywhere!) */}
                <div className="space-y-5">
                  <h2 className="text-base font-semibold" style={{ color: T.textPrimary }}>
                    3. Course &amp; Faculty Details
                  </h2>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <Label htmlFor="courseName" className="mb-1.5 block" style={LABEL_STYLE}>Course Name</Label>
                      <Input
                        id="courseName"
                        placeholder="Auto-filled from confirmed structure facts"
                        value={courseName}
                        onChange={(e) => setCourseName(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>
                    <div>
                      <Label htmlFor="courseCode" className="mb-1.5 block" style={LABEL_STYLE}>Course Code</Label>
                      <Input
                        id="courseCode"
                        placeholder="e.g. PCIT15T"
                        value={courseCode}
                        onChange={(e) => setCourseCode(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="semester" className="mb-1.5 block" style={LABEL_STYLE}>
                        Semester {engYear && <span className="ml-1.5 px-1.5 py-0.5 rounded" style={{ background: T.status.info.bg, color: T.textAccent }}>{engYear}</span>}
                      </Label>
                      <select
                        id="semester"
                        value={semester}
                        onChange={(e) => setSemester(e.target.value)}
                        className="w-full px-3 py-2 text-sm border rounded-lg outline-none"
                        style={{ ...SELECT_STYLE, color: semester ? T.inputColor : T.textMuted }}
                      >
                        <option value="" disabled>Select semester</option>
                        {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                          <option key={n} value={n}>
                            Semester {n} ({semesterToEngYear(String(n))})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <Label htmlFor="year" className="mb-1.5 block" style={LABEL_STYLE}>Academic Year</Label>
                      <Input
                        id="year"
                        placeholder="e.g., 2026-27"
                        value={academicYear}
                        onChange={(e) => setAcademicYear(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div className="md:col-span-2">
                      <Label htmlFor="program" className="mb-1.5 block" style={LABEL_STYLE}>Programme</Label>
                      <select
                        id="program"
                        value={program}
                        onChange={(e) => setProgram(e.target.value)}
                        className="w-full px-3 py-2 text-sm border rounded-lg outline-none"
                        style={SELECT_STYLE}
                      >
                        {PROGRAMS.map((p) => (
                          <option key={p} value={p}>{p}</option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <Label htmlFor="facultyName" className="mb-1.5 block" style={LABEL_STYLE}>Faculty Name(s)</Label>
                      <Input
                        id="facultyName"
                        placeholder="e.g., Prof. A. Sharma, Prof. B. Patel"
                        value={facultyName}
                        onChange={(e) => setFacultyName(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="clusterMentor" className="mb-1.5 block" style={LABEL_STYLE}>Cluster Mentor</Label>
                      <Input
                        id="clusterMentor"
                        placeholder="Enter Cluster Mentor name"
                        value={clusterMentor}
                        onChange={(e) => setClusterMentor(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="divisions" className="mb-1.5 block" style={LABEL_STYLE}>Divisions (comma-separated)</Label>
                      <Input
                        id="divisions"
                        placeholder="e.g., A, B"
                        value={divisionsText}
                        onChange={(e) => setDivisionsText(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="batches" className="mb-1.5 block" style={LABEL_STYLE}>Lab Batches (comma-separated)</Label>
                      <Input
                        id="batches"
                        placeholder="e.g., A1, A2, A3, B1, B2, B3"
                        value={batchesText}
                        onChange={(e) => setBatchesText(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="semStart" className="mb-1.5 block" style={LABEL_STYLE}>Semester Start Date</Label>
                      <Input
                        id="semStart"
                        type="date"
                        value={semesterStartDate}
                        onChange={(e) => setSemesterStartDate(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    <div>
                      <Label htmlFor="semEnd" className="mb-1.5 block" style={LABEL_STYLE}>Semester End Date</Label>
                      <Input
                        id="semEnd"
                        type="date"
                        value={semesterEndDate}
                        onChange={(e) => setSemesterEndDate(e.target.value)}
                        style={INPUT_STYLE}
                      />
                    </div>

                    {/* Past Results & Optional Faculty Links */}
                    <div className="md:col-span-2 rounded-xl border p-4 space-y-3" style={{ background: T.subCardBg, borderColor: T.divider }}>
                      <Label style={LABEL_STYLE}>Past Results (Optional — shown as &ldquo;--&rdquo; if blank)</Label>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        <Input
                          placeholder="Previous Academic Year (e.g. 2025-26)"
                          value={pastResultYear}
                          onChange={(e) => setPastResultYear(e.target.value)}
                          style={INPUT_STYLE}
                        />
                        <Input
                          placeholder="Pass % (e.g. 96.4%)"
                          value={pastPassPercent}
                          onChange={(e) => setPastPassPercent(e.target.value)}
                          style={INPUT_STYLE}
                        />
                        <Input
                          placeholder="Key observations / improvement plan"
                          value={pastRemarks}
                          onChange={(e) => setPastRemarks(e.target.value)}
                          style={INPUT_STYLE}
                        />
                      </div>
                    </div>

                    <div className="md:col-span-2 rounded-xl border p-4 space-y-3" style={{ background: T.subCardBg, borderColor: T.divider }}>
                      <Label style={LABEL_STYLE}>Optional Links, Library &amp; Certifications (shown as &ldquo;--&rdquo; if blank)</Label>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <div>
                          <Label htmlFor="vreferLink" className="mb-1 block text-xs" style={{ color: T.textSecondary }}>
                            v-Refer Link (Optional)
                          </Label>
                          <Input
                            id="vreferLink"
                            placeholder="https://vrefer.vit.edu.in/..."
                            value={vreferLink}
                            onChange={(e) => setVreferLink(e.target.value)}
                            style={INPUT_STYLE}
                          />
                        </div>
                        <div>
                          <Label htmlFor="teamsLink" className="mb-1 block text-xs" style={{ color: T.textSecondary }}>
                            Microsoft Teams / Microsite Link (Optional)
                          </Label>
                          <Input
                            id="teamsLink"
                            placeholder="https://teams.microsoft.com/..."
                            value={teamsLink}
                            onChange={(e) => setTeamsLink(e.target.value)}
                            style={INPUT_STYLE}
                          />
                        </div>
                        <div>
                          <Label htmlFor="libraryAvailability" className="mb-1 block text-xs" style={{ color: T.textSecondary }}>
                            Library Availability (Optional)
                          </Label>
                          <Input
                            id="libraryAvailability"
                            placeholder="e.g., Available in VIT Central Library"
                            value={libraryAvailability}
                            onChange={(e) => setLibraryAvailability(e.target.value)}
                            style={INPUT_STYLE}
                          />
                        </div>
                        <div>
                          <Label htmlFor="certificationsDone" className="mb-1 block text-xs" style={{ color: T.textSecondary }}>
                            Certifications Completed (Optional)
                          </Label>
                          <Input
                            id="certificationsDone"
                            placeholder="e.g., Completed Oct 2025"
                            value={certificationsDone}
                            onChange={(e) => setCertificationsDone(e.target.value)}
                            style={INPUT_STYLE}
                          />
                        </div>
                      </div>
                    </div>

                    {/* Department (editable dropdown auto-filled from user profile, saves changes back) */}
                    <div className="md:col-span-2">
                      <Label htmlFor="courseDepartment" className="mb-1.5 block" style={LABEL_STYLE}>Department</Label>
                      <select
                        id="courseDepartment"
                        value={department}
                        onChange={(e) => void handleDepartmentChange(e.target.value)}
                        className="w-full px-3 py-2 text-sm border rounded-lg outline-none"
                        style={SELECT_STYLE}
                      >
                        <option value="">Select department...</option>
                        {departmentOptions.map((dept) => (
                          <option key={dept} value={dept} style={{ backgroundColor: T.surface, color: T.text }}>
                            {dept}
                          </option>
                        ))}
                      </select>
                    </div>

                    {/* Office Hours */}
                    <div className="md:col-span-2 pt-1">
                      <div className="flex items-center justify-between mb-2">
                        <Label className="flex items-center gap-1.5 text-sm" style={LABEL_STYLE}>
                          <Clock className="w-3.5 h-3.5" /> Office Hours (AAP Section 1.h)
                        </Label>
                        <button
                          type="button"
                          onClick={() =>
                            setOfficeHours((prev) => [
                              ...prev,
                              { division: "", day: "", fromTime: "04:00 PM", toTime: "05:00 PM", venue: "" },
                            ])
                          }
                          className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-lg border"
                          style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                        >
                          <Plus className="w-3.5 h-3.5" /> Add Office Hour
                        </button>
                      </div>
                      <div className="space-y-2.5">
                        {officeHours.map((entry, idx) => {
                          const invalidRange =
                            timeSlotToMinutes(entry.fromTime) >= timeSlotToMinutes(entry.toTime);
                          return (
                            <div key={idx} className="space-y-1">
                              <div className="grid grid-cols-12 gap-2 items-center">
                                <div className="col-span-2">
                                  <select
                                    value={entry.division}
                                    onChange={(e) => updateOfficeHour(idx, "division", e.target.value)}
                                    className="w-full px-2 py-2 text-xs border rounded-lg outline-none"
                                    style={SELECT_STYLE}
                                    aria-label="Division"
                                  >
                                    <option value="">Div</option>
                                    {OFFICE_DIVISIONS.map((div) => (
                                      <option key={div} value={div} style={{ backgroundColor: T.surface, color: T.text }}>
                                        Div {div}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                                <div className="col-span-2">
                                  <select
                                    value={entry.day}
                                    onChange={(e) => updateOfficeHour(idx, "day", e.target.value)}
                                    className="w-full px-2 py-2 text-xs border rounded-lg outline-none"
                                    style={SELECT_STYLE}
                                    aria-label="Day"
                                  >
                                    <option value="">Day</option>
                                    {OFFICE_DAYS.map((d) => (
                                      <option key={d} value={d} style={{ backgroundColor: T.surface, color: T.text }}>
                                        {d}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                                <div className="col-span-2">
                                  <select
                                    value={entry.fromTime}
                                    onChange={(e) => updateOfficeHour(idx, "fromTime", e.target.value)}
                                    className="w-full px-2 py-2 text-xs border rounded-lg outline-none"
                                    style={SELECT_STYLE}
                                    aria-label="From time"
                                  >
                                    {TIME_SLOTS_30M.map((slot) => (
                                      <option key={slot} value={slot} style={{ backgroundColor: T.surface, color: T.text }}>
                                        {slot}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                                <div className="col-span-2">
                                  <select
                                    value={entry.toTime}
                                    onChange={(e) => updateOfficeHour(idx, "toTime", e.target.value)}
                                    className="w-full px-2 py-2 text-xs border rounded-lg outline-none"
                                    style={SELECT_STYLE}
                                    aria-label="To time"
                                  >
                                    {TIME_SLOTS_30M.map((slot) => (
                                      <option key={slot} value={slot} style={{ backgroundColor: T.surface, color: T.text }}>
                                        {slot}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                                <div className="col-span-3">
                                  <Input
                                    placeholder="Venue (Room CC2)"
                                    value={entry.venue}
                                    onChange={(e) => updateOfficeHour(idx, "venue", e.target.value)}
                                    style={INPUT_STYLE}
                                  />
                                </div>
                                <div className="col-span-1 flex justify-end">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      setOfficeHours((prev) =>
                                        prev.length <= 1
                                          ? [{ division: "", day: "", fromTime: "04:00 PM", toTime: "05:00 PM", venue: "" }]
                                          : prev.filter((_, i) => i !== idx)
                                      )
                                    }
                                    style={{ color: T.textMuted, background: "transparent" }}
                                  >
                                    <Trash2 className="w-4 h-4" />
                                  </button>
                                </div>
                              </div>
                              {invalidRange && (
                                <p className="text-[11px]" style={{ color: T.status.danger.text }}>
                                  &quot;From&quot; time must be earlier than &quot;To&quot; time.
                                </p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                </div>

                {/* LEGACY UPLOAD PATH — hidden behind flag OFF by default */}
                {ENABLE_LEGACY_AAP_UPLOAD && (
                  <div className="space-y-4 pt-4 border-t" style={{ borderColor: T.divider }}>
                    <p className="text-xs font-semibold uppercase" style={{ color: T.textMuted }}>
                      Legacy Uploads (Flag Enabled)
                    </p>
                    <div className="grid grid-cols-2 gap-4">
                      <div className="rounded-xl border p-4 text-center space-y-2" style={{ borderColor: T.inputBorder }}>
                        <Label style={LABEL_STYLE}>Legacy Marking Scheme PDF</Label>
                        <input type="file" accept=".pdf" id="legacy-marking" className="hidden" onChange={(e) => void handleLegacyUpload("marking", e)} />
                        <label htmlFor="legacy-marking">
                          <Button type="button" size="sm" variant="outline" asChild>
                            <span className="cursor-pointer"><Upload className="w-3.5 h-3.5 mr-1" /> {markingFile?.name || "Choose PDF"}</span>
                          </Button>
                        </label>
                        {markingStatus === "valid" && <CheckCircle2 className="w-4 h-4 mx-auto" style={{ color: T.status.success.text }} />}
                        {markingError && <p className="text-xs" style={{ color: T.status.danger.text }}>{markingError}</p>}
                      </div>
                      <div className="rounded-xl border p-4 text-center space-y-2" style={{ borderColor: T.inputBorder }}>
                        <Label style={LABEL_STYLE}>Legacy Syllabus PDF</Label>
                        <input type="file" accept=".pdf" id="legacy-syllabus" className="hidden" onChange={(e) => void handleLegacyUpload("syllabus", e)} />
                        <label htmlFor="legacy-syllabus">
                          <Button type="button" size="sm" variant="outline" asChild>
                            <span className="cursor-pointer"><Upload className="w-3.5 h-3.5 mr-1" /> {syllabusFile?.name || "Choose PDF"}</span>
                          </Button>
                        </label>
                        {syllabusStatus === "valid" && <CheckCircle2 className="w-4 h-4 mx-auto" style={{ color: T.status.success.text }} />}
                        {syllabusError && <p className="text-xs" style={{ color: T.status.danger.text }}>{syllabusError}</p>}
                      </div>
                    </div>
                  </div>
                )}

                {/* Blocking reason banner */}
                {blockReason && !ENABLE_LEGACY_AAP_UPLOAD && (
                  <div
                    className="rounded-xl border p-3.5 text-xs flex items-start gap-2"
                    style={{
                      background: T.status.warning.bg,
                      borderColor: T.status.warning.border,
                      color: T.status.warning.text,
                    }}
                  >
                    <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                    <span>
                      <strong>Generation blocked:</strong> {blockReason}
                    </span>
                  </div>
                )}

                {/* Generate CTA */}
                <div className="text-center pt-2">
                  <Button
                    onClick={handleGenerate}
                    disabled={!canGenerate || isSubmitting}
                    className="px-10 transition-all shadow-sm"
                    style={{
                      background: canGenerate ? T.accent : T.surfaceSunken,
                      color: canGenerate ? T.textOnAccent : T.textMuted,
                      cursor: canGenerate ? "pointer" : "not-allowed",
                      border: `1px solid ${canGenerate ? T.accentBorder : T.border}`,
                      borderRadius: "10px",
                    }}
                  >
                    {isSubmitting ? "Starting AAP pipeline..." : "Generate AAP"}
                  </Button>
                  <p className="text-xs mt-3" style={{ color: T.textSecondary }}>
                    Deterministic sections are copied verbatim from the Approved Detailed Syllabus and confirmed Programme Structure facts.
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
