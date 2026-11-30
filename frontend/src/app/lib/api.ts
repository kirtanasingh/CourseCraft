const API_BASE_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const ACTIVE_GENERATION_JOBS_KEY = "coursecraft_active_generation_jobs";

export type UserProfile = {
  id: string;
  email: string;
  full_name: string;
  employee_id?: string | null;
  department?: string | null;
  program?: string | null;
  division?: string | null;
  university_name?: string | null;
};

type AuthResponse = {
  access_token: string;
  token_type: string;
  user: UserProfile;
};

export type GenerationResponse = {
  course_id: string;
  status: string;
  sections: {
    syllabus_analysis: Record<string, unknown>;
    course_outcomes: Record<string, unknown>;
    lesson_plan: Record<string, unknown>;
  };
};

export type SectionSummary = {
  content: unknown;
  status: string;
  version: number;
  needs_review: boolean;
};

export type CourseDetailResponse = {
  id: string;
  course_name: string;
  course_code: string;
  status: string;
  sections: Record<string, SectionSummary>;
};

export type SectionResponse = {
  course_id: string;
  section_key: string;
  content: unknown;
  status: string;
  version: number;
  faculty_override: unknown;
  needs_review: boolean;
  updated_at: string | null;
};

export type CascadeFlagResponse = {
  edited_section: string;
  flagged_sections: string[];
};

export type CourseCreateRequest = {
  course_name: string;
  code: string;
  semester: string;
  program: string;
};

export type CourseCreateResponse = {
  id: string;
};

export type UploadResponse = {
  course_id: string;
  file_type: string;
  file_path: string;
  pages_extracted: number;
  chunks_created: number;
  keywords_preview: string[];
  validation_confidence: string;
  message: string;
};

export type ExtractionStatus = {
  course_id: string;
  syllabus_uploaded: boolean;
  marking_scheme_uploaded: boolean;
  ready_for_generation: boolean;
};

export type CourseGenerationJobResponse = {
  job_id: string;
  status: string;
};

export type GenerationJobStatus = {
  status: "queued" | "running" | "complete" | "failed";
  current_agent: string | null;
  progress: Record<string, string>;
};

export type CourseListItem = {
  id: string;
  course_name: string;
  course_code: string;
  semester: string | null;
  status: string;
  program: string | null;
  syllabus_path?: string | null;
};

async function parseResponse(response: Response) {
  const text = await response.text();

  if (!text) return {};

  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

function formatApiError(body: any): string {
  if (!body) return "Unable to complete the request.";

  const detail = body.detail;

  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    return detail
      .map((err: any) => {
        if (err.msg && err.loc) {
          return `${err.loc.join(" → ")}: ${err.msg}`;
        }
        if (err.msg) return err.msg;
        return JSON.stringify(err);
      })
      .join("\n");
  }

  if (detail && typeof detail === "object") {
    if (Array.isArray(detail.errors) && detail.errors.length > 0) {
      const pfx = detail.message ? `${detail.message}\n• ` : "• ";
      return `${pfx}${detail.errors.join("\n• ")}`;
    }
    if (detail.message) return detail.message;
    return JSON.stringify(detail);
  }

  if (body.message) return body.message;

  return "Unable to complete the request.";
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init.headers,
    },
  });

  const body = await parseResponse(response);

  if (!response.ok) {
    const errorMsg = formatApiError(body);
    const err: any = new Error(errorMsg);
    err.status = response.status;
    err.data = body;
    err.detail = body?.detail;
    err.response = { status: response.status, data: body };
    throw err;
  }

  return body as T;
}

async function authorizedRequest<T>(
  path: string,
  init: RequestInit
): Promise<T> {
  const token = localStorage.getItem("coursecraft_token");
  const headers = new Headers(init.headers);

  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (!headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token ?? ""}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });

  const body = await parseResponse(response);

  if (!response.ok) {
    const errorMsg = formatApiError(body);
    const err: any = new Error(errorMsg);
    err.status = response.status;
    err.data = body;
    err.detail = body?.detail;
    err.response = { status: response.status, data: body };
    throw err;
  }

  return body as T;
}

export const authApi = {
  login: (email: string, password: string) =>
    request<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  register: (data: {
    email: string;
    password: string;
    full_name: string;
    employee_id?: string;
    department?: string;
    program?: string;
  }) =>
    request<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  me: () =>
    authorizedRequest<UserProfile>("/api/auth/me", {
      method: "GET",
    }),

  changePassword: (data: {
    current_password: string;
    new_password: string;
    confirm_password: string;
  }) =>
    authorizedRequest<{ status: string; message: string }>("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateProfile: (data: {
    full_name?: string;
    employee_id?: string;
    department?: string;
    program?: string;
    division?: string;
    university_name?: string;
  }) =>
    authorizedRequest<UserProfile>("/api/auth/profile", {
      method: "PUT",
      body: JSON.stringify(data),
    }),
};

export function saveSession(token: string) {
  localStorage.setItem("coursecraft_token", token);
  localStorage.removeItem("ppn_user");
}

export function clearSession() {
  localStorage.removeItem("coursecraft_token");
  localStorage.removeItem("ppn_user");
}

export function getStoredToken() {
  return localStorage.getItem("coursecraft_token");
}

export function saveActiveGenerationJob(courseId: string, jobId: string) {
  const saved = getActiveGenerationJobs();
  localStorage.setItem(ACTIVE_GENERATION_JOBS_KEY, JSON.stringify({ ...saved, [courseId]: jobId }));
}

export function getActiveGenerationJob(courseId: string | null): string | null {
  return courseId ? getActiveGenerationJobs()[courseId] ?? null : null;
}

function getActiveGenerationJobs(): Record<string, string> {
  try {
    const value = JSON.parse(localStorage.getItem(ACTIVE_GENERATION_JOBS_KEY) ?? "{}");
    return value && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
}

export const courseApi = {
  list: () =>
    authorizedRequest<CourseListItem[]>("/api/courses", {
      method: "GET",
    }),

  create: (data: CourseCreateRequest) =>
    authorizedRequest<CourseCreateResponse>("/api/courses", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  get: (courseId: string) =>
    authorizedRequest<CourseDetailResponse>(`/api/courses/${courseId}`, {
      method: "GET",
    }),

  generate: (courseId: string) =>
    authorizedRequest<GenerationResponse>(
      `/api/generate/${courseId}`,
      {
        method: "POST",
      }
    ),

  remove: (courseId: string) =>
    authorizedRequest<void>(`/api/courses/${encodeURIComponent(courseId)}`, {
      method: "DELETE",
    }),
};

export const coursesApi = courseApi;

export const uploadApi = {
  syllabus: (courseId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);

    return authorizedRequest<UploadResponse>(`/api/upload/syllabus?course_id=${encodeURIComponent(courseId)}`, {
      method: "POST",
      body: form,
    });
  },

  markingScheme: (courseId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);

    return authorizedRequest<UploadResponse>(`/api/upload/marking-scheme?course_id=${encodeURIComponent(courseId)}`, {
      method: "POST",
      body: form,
    });
  },

  bundle: (courseId: string, syllabusFile: File, markingSchemeFile: File) => {
    const form = new FormData();
    form.append("syllabus_file", syllabusFile);
    form.append("marking_scheme_file", markingSchemeFile);

    return authorizedRequest<{
      syllabus: UploadResponse;
      marking_scheme: UploadResponse;
      ready_for_generation: boolean;
    }>(`/api/upload/bundle?course_id=${encodeURIComponent(courseId)}`, {
      method: "POST",
      body: form,
    });
  },

  status: (courseId: string) =>
    authorizedRequest<ExtractionStatus>(`/api/upload/status/${courseId}`, {
      method: "GET",
    }),
};

export const generateApi = {
  start: (courseId: string) =>
    authorizedRequest<CourseGenerationJobResponse>(`/api/generate/${courseId}`, {
      method: "POST",
    }),
  status: (jobId: string) =>
    authorizedRequest<GenerationJobStatus>(`/api/generate/status/${jobId}`, {
      method: "GET",
    }),
};

export interface DocumentSectionItem {
  id: string;
  course_id: string;
  document_type: string;
  section_key: string;
  title: string;
  description?: string | null;
  content: unknown;
  status: string;
  approved: boolean;
  version: number;
  warnings: string[];
  approved_by?: string | null;
  badge?: string | null;
  updated_at: string | null;
}

export interface DocumentSectionsResponse {
  course_id: string;
  document_type: string;
  document_name: string;
  all_approved: boolean;
  approved_count: number;
  total_count: number;
  sections: DocumentSectionItem[];
}

export interface DocumentApprovalStatus {
  document_type: string;
  document_name: string;
  all_approved: boolean;
  approved_count: number;
  total_count: number;
  unapproved_keys: string[];
}

export interface AllDocumentsApprovalStatusResponse {
  course_id: string;
  all_5_approved: boolean;
  total_approved_documents: number;
  documents: Record<string, DocumentApprovalStatus>;
}

export const sectionsApi = {
  approve: (courseId: string, sectionKey: string) =>
    authorizedRequest<SectionResponse>(`/api/sections/${encodeURIComponent(courseId)}/${encodeURIComponent(sectionKey)}/approve`, {
      method: "POST",
    }),
  update: (courseId: string, sectionKey: string, content: unknown) =>
    authorizedRequest<CascadeFlagResponse>(`/api/sections/${encodeURIComponent(courseId)}/${encodeURIComponent(sectionKey)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    }),
  regenerate: (courseId: string, sectionKey: string, instruction?: string) =>
    authorizedRequest<SectionResponse>(`/api/sections/${encodeURIComponent(courseId)}/${encodeURIComponent(sectionKey)}/regenerate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: instruction ?? null }),
    }),
  getDocumentSections: (courseId: string, docType: string) =>
    authorizedRequest<DocumentSectionsResponse>(`/api/sections/${encodeURIComponent(courseId)}/documents/${encodeURIComponent(docType)}`, {
      method: "GET",
    }),
  updateDocumentSection: (courseId: string, docType: string, sectionKey: string, content: unknown) =>
    authorizedRequest<DocumentSectionItem>(`/api/sections/${encodeURIComponent(courseId)}/documents/${encodeURIComponent(docType)}/${encodeURIComponent(sectionKey)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    }),
  approveDocumentSection: (courseId: string, docType: string, sectionKey: string) =>
    authorizedRequest<DocumentSectionItem>(`/api/sections/${encodeURIComponent(courseId)}/documents/${encodeURIComponent(docType)}/${encodeURIComponent(sectionKey)}/approve`, {
      method: "POST",
    }),
  approveAllDocumentSections: (courseId: string, docType: string) =>
    authorizedRequest<DocumentSectionsResponse>(`/api/sections/${encodeURIComponent(courseId)}/documents/${encodeURIComponent(docType)}/approve-all`, {
      method: "POST",
    }),
  getAllDocumentsApprovalStatus: (courseId: string) =>
    authorizedRequest<AllDocumentsApprovalStatusResponse>(`/api/sections/${encodeURIComponent(courseId)}/documents/approval-status`, {
      method: "GET",
    }),
  uploadProgrammeCatalogue: (courseId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return authorizedRequest<any>(`/api/sections/${encodeURIComponent(courseId)}/mapping/catalogue/upload`, {
      method: "POST",
      body: form,
    });
  },
  suggestMappingChain: (courseId: string) =>
    authorizedRequest<any>(`/api/sections/${encodeURIComponent(courseId)}/mapping/suggest`, {
      method: "POST",
    }),
  addFacultyPI: (courseId: string, data: { code: string; blooms_level: string; text: string }) =>
    authorizedRequest<any>(`/api/sections/${encodeURIComponent(courseId)}/mapping/catalogue/add-pi`, {
      method: "POST",
      body: JSON.stringify(data),
      headers: { "Content-Type": "application/json" },
    }),
};


export const exportApi = {
  async downloadAap(courseId: string): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/generate/${encodeURIComponent(courseId)}/download`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );

    if (!response.ok) {
      let message = `Download failed (${response.status})`;
      try {
        const body = await response.json();
        const d = body?.detail;
        if (d?.pending_sections) message = `${d.message}: ${d.pending_sections.join(", ")}`;
        else if (typeof d === "string") message = d;
      } catch {
        /* non-JSON error body, keep default message */
      }
      throw new Error(message);
    }

    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const filename = disposition.match(/filename="?([^";]+)"?/)?.[1] ?? "AAP.docx";

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};

export interface MissingDataReport {
  ready: boolean;
  missing_critical: string[];
  warnings: string[];
  summary: string;
}

export interface DocumentSummaryItem {
  key: string;
  number: number;
  label: string;
  filename: string;
  status: "generated" | "failed";
  reason: string;
  error_type?: string | null;
}

export interface DocumentJobResponse {
  job_id: string;
  course_id: string;
  status: "queued" | "generating" | "complete" | "success" | "partial" | "failed";
  progress: number;
  current_message: string;
  files: Record<string, string>;
  errors: Record<string, string>;
  documents?: DocumentSummaryItem[];
  zip_filename?: string;
}

export interface BundleGenerationResponse {
  status: string;
  message: string;
  files: Record<string, string>;
  errors: Record<string, string>;
  documents: DocumentSummaryItem[];
  summary: { total_requested: number; total_succeeded: number; total_failed: number };
  zip_filename: string;
}

export const courseDocumentsApi = {
  getMissingDataReport: (courseId: string) =>
    authorizedRequest<MissingDataReport>(`/api/generate/${encodeURIComponent(courseId)}/documents/missing-data`, {
      method: "GET",
    }),

  startJob: (courseId: string, docType = "all") =>
    authorizedRequest<DocumentJobResponse>(
      `/api/generate/${encodeURIComponent(courseId)}/documents/job?doc_type=${encodeURIComponent(docType)}`,
      { method: "POST" }
    ),

  getJobStatus: (courseId: string, jobId: string) =>
    authorizedRequest<DocumentJobResponse>(
      `/api/generate/${encodeURIComponent(courseId)}/documents/job/${encodeURIComponent(jobId)}`,
      { method: "GET" }
    ),

  generateBundle: (courseId: string, only?: string[]) =>
    authorizedRequest<BundleGenerationResponse>(
      `/api/generate/${encodeURIComponent(courseId)}/documents/bundle${only && only.length ? `?only=${encodeURIComponent(only.join(","))}` : ""}`,
      { method: "POST" }
    ),

  async downloadSingleDoc(courseId: string, docType: string, defaultName: string): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/generate/${encodeURIComponent(courseId)}/documents/download/${encodeURIComponent(docType)}`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      let detail = `Download failed (${response.status})`;
      try {
        const errJson = await response.json();
        detail = errJson?.detail || detail;
      } catch {}
      const err: any = new Error(detail);
      err.status = response.status;
      err.detail = detail;
      throw err;
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const filename = disposition.match(/filename="?([^";]+)"?/)?.[1] ?? defaultName;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  async downloadAllZip(courseId: string): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/generate/${encodeURIComponent(courseId)}/documents/download-all`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      let detail = `ZIP download failed (${response.status})`;
      try {
        const errJson = await response.json();
        detail = errJson?.detail || detail;
      } catch {}
      const err: any = new Error(detail);
      err.status = response.status;
      err.detail = detail;
      throw err;
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const filename = disposition.match(/filename="?([^";]+)"?/)?.[1] ?? "VIT_Course_Documents.zip";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};

export interface ReferenceMaterialItem {
  id: string;
  filename: string;
  file_type: string;
  modules_covered: string[];
  status: string;
  chunks_count: number;
  created_at?: string;
  error_message?: string;
}

export interface QuestionItem {
  id: string;
  question_number: number;
  sub_letter: string;
  choice_rule?: string;
  question_text: string;
  module_no: string;
  subtopic?: string;
  question_type?: string;
  archetype?: string;
  co_mapped: string;
  bloom_level: string;
  category: string;
  marks: number;
  model_answer_outline?: string;
  source_file?: string;
  source_page?: number;
  status?: string;
  needs_faculty_edit?: boolean;
  flag_reason?: string;
  regenerate_error?: string;
  versions?: any[];
}

export interface AnalysisJobFile {
  file_id: string;
  filename: string;
  file_type: string;
  file_size: number;
  status: "queued" | "extracting" | "analyzing" | "complete" | "partial" | "error";
  progress: number;
  total_items?: number;
  processed_items?: number;
  scanned_pages?: number[];
  chunks_count?: number;
  hierarchy?: any;
  error_message?: string;
}

export interface AnalysisSummaryModule {
  module_number: string;
  title: string;
  topics: string[];
  content_types: string[];
  confidence: number;
  low_confidence: boolean;
  review_note?: string;
  sources?: string[];
}

export interface AnalysisSummary {
  modules: AnalysisSummaryModule[];
  total_modules: number;
  has_low_confidence: boolean;
  failed_pages: Array<{ filename: string; scanned_pages: number[]; message: string }>;
  total_files: number;
  analyzed_files: number;
}

export interface AnalysisJobResponse {
  job_id: string;
  course_id: string;
  session_id: string;
  user_id: string;
  status: "queued" | "analyzing" | "complete" | "partial" | "failed";
  progress: number;
  current_message: string;
  files: AnalysisJobFile[];
  analysis_summary?: AnalysisSummary;
  error?: string;
}

export interface QuestionPaperWorkflowDraftResponse {
  exists: boolean;
  id?: string;
  course_id: string;
  session_id: string;
  current_stage: "upload" | "details" | "weightage" | "skeleton" | "summary" | "blueprint" | "questions";
  uploaded_files: Array<{ id: string; filename: string; file_type: string; file_size?: number }>;
  analysis_summary: AnalysisSummary;
  blueprint_config: any;
  updated_at?: string;
}

export interface ModuleQuestionTypesResponse {
  module_id: string;
  module_name: string;
  question_types: string[];
}

export interface GenerationJobResponse {
  job_id: string;
  course_id: string;
  session_id: string;
  user_id: string;
  exam_type: string;
  status: "queued" | "generating" | "complete" | "failed";
  progress: number;
  current_message: string;
  questions: any[];
  error?: string;
  created_at: string;
  completed_at?: string;
}

export const questionPaperApi = {
  analyzeMaterials: (courseId: string, files: File[], sessionId?: string) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    if (sessionId) form.append("session_id", sessionId);
    return authorizedRequest<{ job_id: string; session_id: string; status: string; files_count: number; message: string }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/analyze-materials`,
      {
        method: "POST",
        body: form,
      }
    );
  },

  getJobStatus: (jobId: string) =>
    authorizedRequest<AnalysisJobResponse>(`/api/question-paper/jobs/${encodeURIComponent(jobId)}`, {
      method: "GET",
    }),

  getWorkflowDraft: (courseId: string) =>
    authorizedRequest<QuestionPaperWorkflowDraftResponse>(`/api/question-paper/${encodeURIComponent(courseId)}/workflow-draft`, {
      method: "GET",
    }),

  saveWorkflowDraft: (courseId: string, payload: any) =>
    authorizedRequest<{ status: string; current_stage: string; session_id: string }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/workflow-draft`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  deleteWorkflowDraft: (courseId: string) =>
    authorizedRequest<{ status: string }>(`/api/question-paper/${encodeURIComponent(courseId)}/workflow-draft`, {
      method: "DELETE",
    }),

  uploadMaterial: (courseId: string, file: File, fileType: string, modulesCovered: string[]) => {
    const form = new FormData();
    form.append("file", file);
    form.append("file_type", fileType);
    form.append("modules_covered", JSON.stringify(modulesCovered));
    return authorizedRequest<ReferenceMaterialItem>(`/api/question-paper/${encodeURIComponent(courseId)}/materials`, {
      method: "POST",
      body: form,
    });
  },

  listMaterials: (courseId: string) =>
    authorizedRequest<ReferenceMaterialItem[]>(`/api/question-paper/${encodeURIComponent(courseId)}/materials`, {
      method: "GET",
    }),

  deleteMaterial: (materialId: string) =>
    authorizedRequest<{ status: string }>(`/api/question-paper/materials/${encodeURIComponent(materialId)}`, {
      method: "DELETE",
    }),

  getPaper: (courseId: string, examType = "MSE-2") =>
    authorizedRequest<any>(`/api/question-paper/${encodeURIComponent(courseId)}/paper?exam_type=${encodeURIComponent(examType)}`, {
      method: "GET",
    }),

  saveSettings: (courseId: string, payload: any) =>
    authorizedRequest<any>(`/api/question-paper/${encodeURIComponent(courseId)}/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  generate: (courseId: string, payload: any) =>
    authorizedRequest<any>(`/api/question-paper/${encodeURIComponent(courseId)}/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getModuleQuestionTypes: (courseId: string, moduleId: string, moduleName?: string, sessionId?: string) => {
    const params = new URLSearchParams();
    if (moduleName) params.append("module_name", moduleName);
    if (sessionId) params.append("session_id", sessionId);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return authorizedRequest<ModuleQuestionTypesResponse>(
      `/api/question-paper/${encodeURIComponent(courseId)}/modules/${encodeURIComponent(moduleId)}/question-types${qs}`,
      { method: "GET" }
    );
  },

  startGenerationJob: (courseId: string, payload: any) =>
    authorizedRequest<{ job_id: string; status: string; progress: number; message: string }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/generate-job`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  getGenerationJobStatus: (jobId: string) =>
    authorizedRequest<GenerationJobResponse>(
      `/api/question-paper/generation-jobs/${encodeURIComponent(jobId)}`,
      { method: "GET" }
    ),

  regenerateQuestion: (courseId: string, questionId: string, payload?: any) =>
    authorizedRequest<{ status: string; message?: string; question: any }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/questions/${encodeURIComponent(questionId)}/regenerate`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload || {}),
      }
    ),

  undoQuestion: (courseId: string, questionId: string) =>
    authorizedRequest<{ status: string; question: any }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/questions/${encodeURIComponent(questionId)}/undo`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      }
    ),

  approveQuestion: (courseId: string, questionId: string) =>
    authorizedRequest<{ status: string; question_id: string }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/questions/${encodeURIComponent(questionId)}/approve`,
      { method: "PUT" }
    ),

  approveAllQuestions: (courseId: string) =>
    authorizedRequest<{ status: string; count: number; approved_count?: number; skipped_flagged_count?: number }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/approve-all`,
      { method: "PUT" }
    ),

  updateQuestion: (courseId: string, questionId: string, payload: any) =>
    authorizedRequest<any>(`/api/question-paper/${encodeURIComponent(courseId)}/questions/${encodeURIComponent(questionId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  finalize: (courseId: string) =>
    authorizedRequest<any>(`/api/question-paper/${encodeURIComponent(courseId)}/finalize`, {
      method: "POST",
    }),

  async downloadDocx(courseId: string, allowBlanks: boolean = false): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/question-paper/${encodeURIComponent(courseId)}/download?allow_blanks=${allowBlanks ? "true" : "false"}`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      const errJson = await response.json().catch(() => null);
      throw new Error(errJson?.detail || `Download failed (${response.status})`);
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/(?:filename\*=UTF-8''|filename="?)([^";]+)"?/i);
    const filename = match ? decodeURIComponent(match[1].trim().replace(/^["']|["']$/g, "")) : "Question_Paper.docx";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  async downloadSpecificPaperDocx(paperId: string, allowBlanks: boolean = false): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/question-papers/${encodeURIComponent(paperId)}/download-docx?allow_blanks=${allowBlanks ? "true" : "false"}`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      const errJson = await response.json().catch(() => null);
      throw new Error(errJson?.detail || `Download failed (${response.status})`);
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/(?:filename\*=UTF-8''|filename="?)([^";]+)"?/i);
    const filename = match ? decodeURIComponent(match[1].trim().replace(/^["']|["']$/g, "")) : "Question_Paper.docx";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  async downloadSpecificModelAnswersDocx(paperId: string): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/question-papers/${encodeURIComponent(paperId)}/download-model-answers`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      const errJson = await response.json().catch(() => null);
      throw new Error(errJson?.detail || `Download failed (${response.status})`);
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/(?:filename\*=UTF-8''|filename="?)([^";]+)"?/i);
    const filename = match ? decodeURIComponent(match[1].trim().replace(/^["']|["']$/g, "")) : "Model_Answers.docx";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};


export type KpiMetric = {
  label: string;
  value: string;
  sub: string;
  sub_color: string;
  icon_type: string;
};

export type CoCoverageItem = {
  co: string;
  pct: number;
};

export type BloomDistributionItem = {
  level: string;
  label: string;
  count: number;
};

export type ActivityEventItem = {
  id: string;
  event_type: string;
  description: string;
  timestamp: string;
  status: string;
  course_id?: string | null;
};

export type QualityReportSection = {
  strengths: string[];
  improvements: string[];
  recommendations: string[];
};

export type AnalyticsDashboardResponse = {
  empty: boolean;
  total_courses: number;
  total_aaps: number;
  nba_pass_rate: string;
  avg_co_coverage: string;
  quality_score: string;
  hours_saved: number;
  traditional_hours: number;
  coursecraft_hours: number;
  kpis: KpiMetric[];
  co_data: CoCoverageItem[];
  bloom_data: BloomDistributionItem[];
  quality_report: QualityReportSection;
  recent_activity: ActivityEventItem[];
};

export const analyticsApi = {
  getDashboard: (range = "This Semester") =>
    authorizedRequest<AnalyticsDashboardResponse>(
      `/api/analytics/dashboard?range=${encodeURIComponent(range)}`,
      { method: "GET" }
    ),
};