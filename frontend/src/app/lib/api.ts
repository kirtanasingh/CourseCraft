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
  office_hours?: string | null;
  roles?: string[];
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

export type OfficeHourEntry = {
  division: string;
  day: string;
  time: string;
  venue: string;
};

export type FacultyDetailsPayload = {
  faculty_names: string;
  divisions: string[];
  batches: string[];
  office_hours: OfficeHourEntry[];
  semester_start_date: string;
  semester_end_date: string;
  cluster_mentor: string;
  vrefer_link?: string;
  teams_link?: string;
  library_availability?: string;
  certifications_done?: string;
  past_results: {
    previous_year?: string;
    pass_percentage?: string;
    remarks?: string;
  };
};

export type CourseDetailResponse = {
  id: string;
  course_name: string;
  course_code: string;
  semester?: string;
  status: string;
  program?: string | null;
  academic_year?: string | null;
  department?: string | null;
  teaching_hours?: number | null;
  credits?: number | null;
  prerequisites?: string | null;
  faculty_name?: string | null;
  office_hours?: OfficeHourEntry[];
  syllabus_path?: string | null;
  confirmed_structure_facts?: ConfirmedStructureFacts | null;
  approved_detailed_syllabus_id?: string | null;
  faculty_details?: FacultyDetailsPayload | null;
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
  warnings?: string[];
  faculty_only_warnings?: string[];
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
  academic_year?: string;
  department?: string;
  teaching_hours?: number;
  prerequisites?: string;
  faculty_name?: string;
  office_hours?: OfficeHourEntry[];
  confirmed_structure_facts?: ConfirmedStructureFacts;
  approved_detailed_syllabus_id?: string;
  faculty_details?: FacultyDetailsPayload;
};

export type CourseUpdateRequest = Partial<CourseCreateRequest> & {
  status?: string;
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
  error?: string | null;
  has_degraded?: boolean;
  degraded_agents?: Record<string, string>;
  search_quota_exhausted?: boolean;
  search_banner?: string | null;
  search_status?: Record<string, any> | null;
  started_at?: string | null;
  completed_at?: string | null;
  elapsed_seconds?: number;
  estimated_remaining_seconds?: number;
};

export type SearchProviderStatus = {
  configured: boolean;
  status: "ok" | "missing" | "exhausted" | "error" | string;
  quota_exhausted: boolean;
  calls_cap: number;
  last_error?: string;
  message: string;
};

export type CourseListItem = {
  id: string;
  course_name: string;
  course_code: string;
  semester: string | null;
  status: string;
  program: string | null;
  department?: string | null;
  cluster_id?: string | null;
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

// ---------------------------------------------------------------------------
// Backend reachability pub/sub for the global "Offline / Backend unreachable"
// banner. Automatically flips offline on network failures and clears on the
// next successful response or health check.
// ---------------------------------------------------------------------------
type ReachabilityListener = (reachable: boolean, reason?: string) => void;
let _backendReachable = true;
let _backendUnreachableReason = "";
const _reachabilityListeners = new Set<ReachabilityListener>();

export function subscribeBackendReachability(listener: ReachabilityListener): () => void {
  _reachabilityListeners.add(listener);
  listener(_backendReachable, _backendUnreachableReason);
  return () => {
    _reachabilityListeners.delete(listener);
  };
}

function setBackendReachability(reachable: boolean, reason = "") {
  if (_backendReachable === reachable && _backendUnreachableReason === reason) return;
  _backendReachable = reachable;
  _backendUnreachableReason = reason;
  _reachabilityListeners.forEach((fn) => fn(reachable, reason));
}

export async function checkBackendHealth(): Promise<boolean> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 5000);
  try {
    const res = await fetch(`${API_BASE_URL}/health`, { method: "GET", signal: controller.signal });
    if (res.ok) {
      setBackendReachability(true, "");
      return true;
    }
    setBackendReachability(false, `Backend returned HTTP ${res.status}`);
    return false;
  } catch {
    setBackendReachability(false, "Cannot connect to backend server");
    return false;
  } finally {
    window.clearTimeout(timer);
  }
}

export interface ApiRequestError extends Error {
  status?: number;
  errorId?: string;
  isNetworkError?: boolean;
  isTimeout?: boolean;
  retryable?: boolean;
  data?: any;
  detail?: any;
  response?: { status: number; data: any };
}

function buildUserFriendlyHttpError(status: number, body: any): ApiRequestError {
  const detailText = formatApiError(body);
  const errorId: string | undefined = typeof body?.error_id === "string" ? body.error_id : undefined;
  let message: string;
  if (status === 429) {
    message = `Rate limit reached (HTTP 429): ${detailText || "Too many requests — please wait a moment and retry."}`;
  } else if (status >= 500) {
    const ref = errorId ? ` (ref: ${errorId})` : "";
    message = `Server error (HTTP ${status}): ${detailText}${ref}`;
  } else if (status === 401) {
    message = detailText || "Session expired (HTTP 401). Please log in again.";
  } else if (status === 403) {
    message = `Access denied (HTTP 403): ${detailText}`;
  } else if (status === 404) {
    message = detailText || "Requested resource not found (HTTP 404).";
  } else {
    message = detailText || `Request failed (HTTP ${status}).`;
  }
  const err = new Error(message) as ApiRequestError;
  err.status = status;
  err.errorId = errorId;
  err.data = body;
  err.detail = body?.detail;
  err.retryable = status === 429 || status === 502 || status === 503 || status === 504;
  err.response = { status, data: body };
  return err;
}

function buildNetworkError(rawErr: unknown, timeoutMs: number): ApiRequestError {
  const isAbort =
    (rawErr instanceof DOMException && rawErr.name === "AbortError") ||
    (rawErr instanceof Error && rawErr.name === "AbortError");
  if (isAbort) {
    const secs = Math.round(timeoutMs / 1000);
    const err = new Error(
      `Request timed out after ${secs}s. The server may be busy or restarting — please retry.`
    ) as ApiRequestError;
    err.isTimeout = true;
    err.retryable = true;
    return err;
  }
  const offline = typeof navigator !== "undefined" && navigator.onLine === false;
  const reason = offline
    ? "You appear to be offline. Check your internet connection and retry."
    : "Cannot reach the backend server (it may be restarting or offline). Click Retry once the server is up.";
  setBackendReachability(false, reason);
  const err = new Error(reason) as ApiRequestError;
  err.isNetworkError = true;
  err.retryable = true;
  return err;
}

type FetchOptions = RequestInit & {
  timeoutMs?: number;
  maxRetries?: number;
};

async function fetchWithResilience(
  url: string,
  init: FetchOptions
): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const isFormData = init.body instanceof FormData;
  const defaultTimeout = isFormData ? 90_000 : method === "GET" ? 20_000 : 30_000;
  const timeoutMs = init.timeoutMs ?? defaultTimeout;
  const maxRetries = init.maxRetries ?? (method === "GET" ? 2 : 0);

  const { timeoutMs: _t, maxRetries: _r, ...fetchInit } = init;

  let lastError: ApiRequestError | null = null;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url, {
        ...fetchInit,
        signal: fetchInit.signal ?? controller.signal,
      });
      window.clearTimeout(timer);
      setBackendReachability(true, "");

      if (
        attempt < maxRetries &&
        (response.status === 429 || response.status === 502 || response.status === 503 || response.status === 504)
      ) {
        const retryAfterHdr = response.headers.get("Retry-After");
        const retrySecs = retryAfterHdr ? Number(retryAfterHdr) : NaN;
        const delayMs = Number.isFinite(retrySecs) && retrySecs > 0
          ? Math.min(5000, retrySecs * 1000)
          : Math.min(3000, 450 * Math.pow(2, attempt) + Math.random() * 200);
        await new Promise((resolve) => window.setTimeout(resolve, delayMs));
        continue;
      }

      return response;
    } catch (rawErr) {
      window.clearTimeout(timer);
      lastError = buildNetworkError(rawErr, timeoutMs);
      if (attempt < maxRetries) {
        const delayMs = Math.min(3000, 450 * Math.pow(2, attempt) + Math.random() * 200);
        await new Promise((resolve) => window.setTimeout(resolve, delayMs));
        continue;
      }
      throw lastError;
    }
  }

  throw lastError ?? buildNetworkError(new Error("Request failed"), timeoutMs);
}

async function request<T>(path: string, init: FetchOptions): Promise<T> {
  const response = await fetchWithResilience(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init.headers,
    },
  });

  const body = await parseResponse(response);

  if (!response.ok) {
    throw buildUserFriendlyHttpError(response.status, body);
  }

  return body as T;
}

async function authorizedRequest<T>(
  path: string,
  init: FetchOptions
): Promise<T> {
  const token = localStorage.getItem("coursecraft_token");
  const headers = new Headers(init.headers);

  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (!headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token ?? ""}`);
  }

  const response = await fetchWithResilience(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });

  const body = await parseResponse(response);

  if (!response.ok) {
    throw buildUserFriendlyHttpError(response.status, body);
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
    office_hours?: string;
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

  update: (courseId: string, data: CourseUpdateRequest) =>
    authorizedRequest<CourseDetailResponse>(`/api/courses/${courseId}`, {
      method: "PUT",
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
  retryResearch: (courseId: string) =>
    authorizedRequest<{
      status: string;
      progress: Record<string, string>;
      degraded_agents: Record<string, string>;
      has_degraded: boolean;
      search_banner: string;
      search_status: Record<string, any>;
    }>(`/api/generate/${encodeURIComponent(courseId)}/retry-research`, {
      method: "POST",
    }),
  searchStatus: () =>
    authorizedRequest<SearchProviderStatus>("/api/generate/search-status", {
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
  faculty_only_warnings?: string[];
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
  course_name?: string | null;
  course_code?: string | null;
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
  getDocumentsSummary: (courseId: string) =>
    authorizedRequest<AllDocumentsApprovalStatusResponse>(`/api/sections/${encodeURIComponent(courseId)}/documents/summary`, {
      method: "GET",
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

export interface FacultyMissingFieldItem {
  field: string;
  section: string;
  ui_location: string;
}

export interface MissingDataReport {
  ready: boolean;
  missing_critical: string[];
  warnings: string[];
  faculty_fields?: FacultyMissingFieldItem[];
  summary: string;
}

export interface DocumentSummaryItem {
  key: string;
  number: number;
  label: string;
  filename: string;
  status: "generated" | "failed" | "pending" | string;
  reason: string;
  error_type?: string | null;
  size_bytes?: number | null;
  size_label?: string;
}

export interface AssemblyStepItem {
  key: string;
  label: string;
  sub: string;
  status: "pending" | "active" | "completed" | "failed";
  reason?: string;
  started_at?: string | null;
  completed_at?: string | null;
  elapsed_seconds?: number | null;
}

export interface MissingSectionInfo {
  document_type: string;
  document_label: string;
  section_key: string;
  title: string;
}

export interface AssemblyPreviewResponse {
  course_id: string;
  course_code: string;
  course_name: string;
  semester?: string | null;
  department?: string | null;
  approved_sections_count: number;
  total_sections_count: number;
  aap_approved_count: number;
  aap_total_count: number;
  per_document_counts?: Record<
    string,
    {
      label: string;
      approved: number;
      total: number;
      missing: MissingSectionInfo[];
    }
  >;
  missing_sections?: MissingSectionInfo[];
  all_approved?: boolean;
  active_job_id?: string | null;
  active_job?: DocumentJobResponse | null;
  last_assembled_at?: string | null;
  needs_reassembly?: boolean;
  can_auto_start?: boolean;
  documents: DocumentSummaryItem[];
  zip_filename: string;
  zip_size_bytes: number;
  zip_size_label: string;
}

export interface DocumentJobResponse {
  job_id: string;
  course_id: string;
  doc_type?: string;
  status: "queued" | "generating" | "complete" | "success" | "partial" | "failed";
  progress: number;
  current_message: string;
  course_code?: string | null;
  course_name?: string | null;
  files: Record<string, string>;
  errors: Record<string, string>;
  documents?: DocumentSummaryItem[];
  steps?: AssemblyStepItem[];
  zip_filename?: string;
  zip_size_bytes?: number;
  zip_size_label?: string;
  elapsed_seconds?: number;
  estimated_total_seconds?: number;
  estimated_remaining_seconds?: number;
  already_complete?: boolean;
}

export interface BundleGenerationResponse {
  status: string;
  message: string;
  files: Record<string, string>;
  errors: Record<string, string>;
  documents: DocumentSummaryItem[];
  summary: { total_requested: number; total_succeeded: number; total_failed: number };
  zip_filename: string;
  zip_size_bytes?: number;
  zip_size_label?: string;
}

export const courseDocumentsApi = {
  getMissingDataReport: (courseId: string) =>
    authorizedRequest<MissingDataReport>(`/api/generate/${encodeURIComponent(courseId)}/documents/missing-data`, {
      method: "GET",
    }),

  getAssemblyPreview: (courseId: string) =>
    authorizedRequest<AssemblyPreviewResponse>(`/api/generate/${encodeURIComponent(courseId)}/documents/assembly-preview`, {
      method: "GET",
    }),

  startJob: (courseId: string, docType = "all", only?: string[], force = true) =>
    authorizedRequest<DocumentJobResponse>(
      `/api/generate/${encodeURIComponent(courseId)}/documents/job?doc_type=${encodeURIComponent(docType)}&force=${force ? "true" : "false"}${only && only.length ? `&only=${encodeURIComponent(only.join(","))}` : ""}`,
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
  status: "queued" | "extracting" | "ocr" | "analyzing" | "complete" | "ready" | "partial" | "failed" | "error" | "stalled" | "cancelled";
  progress: number;
  total_items?: number;
  processed_items?: number;
  scanned_pages?: number[];
  chunks_count?: number;
  hierarchy?: any;
  analysis_details?: any;
  partial_modules?: any[];
  eta_seconds?: number | null;
  stage_message?: string | null;
  error_message?: string;
  last_progress_at?: string;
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
  status: "queued" | "extracting" | "ocr" | "analyzing" | "complete" | "partial" | "failed" | "stalled" | "cancelled";
  progress: number;
  current_message: string;
  files: AnalysisJobFile[];
  analysis_summary?: AnalysisSummary;
  partial_modules?: any[];
  can_continue_partial?: boolean;
  eta_seconds?: number | null;
  stalled?: boolean;
  last_progress_at?: string;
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
  completed_questions?: number;
  total_questions?: number;
  current_step_label?: string;
  paper_id?: string | null;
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

  cancelAnalysisJob: (jobId: string) =>
    authorizedRequest<AnalysisJobResponse>(`/api/question-paper/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    }),

  continuePartialAnalysisJob: (jobId: string) =>
    authorizedRequest<AnalysisJobResponse>(`/api/question-paper/jobs/${encodeURIComponent(jobId)}/continue-partial`, {
      method: "POST",
    }),

  retryAnalysisJob: (jobId: string) =>
    authorizedRequest<{ job_id: string; session_id: string; status: string; files_count: number; message: string }>(
      `/api/question-paper/jobs/${encodeURIComponent(jobId)}/retry`,
      { method: "POST" }
    ),

  retryMaterial: (materialId: string) =>
    authorizedRequest<{ job_id: string; session_id: string; status: string; files_count: number; message: string }>(
      `/api/question-paper/materials/${encodeURIComponent(materialId)}/retry`,
      { method: "POST" }
    ),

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

  async _downloadWithAuth(url: string, fallbackName: string): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetchWithResilience(
      url,
      { method: "GET", headers: { Authorization: `Bearer ${token ?? ""}` }, timeoutMs: 90_000, maxRetries: 1 }
    );
    if (!response.ok) {
      const body = await parseResponse(response);
      throw buildUserFriendlyHttpError(response.status, body);
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/(?:filename\*=UTF-8''|filename="?)([^";]+)"?/i);
    const filename = match ? decodeURIComponent(match[1].trim().replace(/^["']|["']$/g, "")) : fallbackName;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  },

  getAutofillDetails: (courseId: string, examType = "MSE-2") =>
    authorizedRequest<{
      course_id: string;
      subject: string;
      course_code: string;
      semester: string;
      department: string;
      exam_type: string;
      total_marks: number;
      duration: string;
      exam_defaults: Record<string, { total_marks: number; duration: string }>;
      has_confirmed_structure: boolean;
      has_approved_ds: boolean;
    }>(
      `/api/question-paper/${encodeURIComponent(courseId)}/autofill-details?exam_type=${encodeURIComponent(examType)}`,
      { method: "GET" }
    ),

  checkTopicMismatch: (
    courseId: string,
    payload?: { session_id?: string; uploaded_topics?: string[]; uploaded_filenames?: string[] }
  ) =>
    authorizedRequest<{
      mismatch: boolean;
      severity: string;
      overlap_ratio: number;
      matched_topics: number;
      course_label: string;
      detected_subject_hint: string;
      message: string;
    }>(`/api/question-paper/${encodeURIComponent(courseId)}/check-topic-mismatch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),

  duplicatePaper: (paperId: string) =>
    authorizedRequest<{ status: string; id: string; version: number; title: string }>(
      `/api/question-papers/${encodeURIComponent(paperId)}/duplicate`,
      { method: "POST" }
    ),

  deletePaper: (paperId: string) =>
    authorizedRequest<{ status: string; id: string }>(
      `/api/question-papers/${encodeURIComponent(paperId)}`,
      { method: "DELETE" }
    ),

  listSavedPapers: (courseId?: string) => {
    const qs = courseId ? `?course_id=${encodeURIComponent(courseId)}` : "";
    return authorizedRequest<any[]>(`/api/question-papers${qs}`, { method: "GET" });
  },

  getPaperById: (paperId: string) =>
    authorizedRequest<any>(`/api/question-papers/${encodeURIComponent(paperId)}`, { method: "GET" }),

  async downloadDocx(courseId: string, allowBlanks: boolean = false, paperId?: string): Promise<void> {
    const pqs = paperId ? `&paper_id=${encodeURIComponent(paperId)}` : "";
    await this._downloadWithAuth(
      `${API_BASE_URL}/api/question-paper/${encodeURIComponent(courseId)}/download?allow_blanks=${allowBlanks ? "true" : "false"}${pqs}`,
      "Question_Paper.docx"
    );
  },

  async downloadSpecificPaperDocx(paperId: string, allowBlanks: boolean = false): Promise<void> {
    await this._downloadWithAuth(
      `${API_BASE_URL}/api/question-papers/${encodeURIComponent(paperId)}/download-docx?allow_blanks=${allowBlanks ? "true" : "false"}`,
      "Question_Paper.docx"
    );
  },

  async downloadSpecificModelAnswersDocx(paperId: string): Promise<void> {
    await this._downloadWithAuth(
      `${API_BASE_URL}/api/question-papers/${encodeURIComponent(paperId)}/download-model-answers`,
      "Model_Answers.docx"
    );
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

export type AnalyticsCourseSummary = {
  id: string;
  course_code: string;
  course_name: string;
  semester: string;
  credits: number;
  total_hours: number;
  has_mappings: boolean;
  has_qp: boolean;
  has_audit: boolean;
  has_batches: boolean;
  has_reviews: boolean;
  co_coverage_pct: number;
  bloom_levels_count: number;
  verified_resources_pct: number;
  approved_sections_pct: number;
  open_comments: number;
  batch_count: number;
  health_score: number;
};

export type AnalyticsMatrixCell = {
  co: string;
  col: string;
  n: number;
  N: number;
  raw: string;
  ratio: number;
  lo_pi_tags: string[];
};

export type AnalyticsCoPoMatrix = {
  co_keys: string[];
  po_cols: string[];
  pso_cols: string[];
  total_los: number;
  mapped_cos_count: number;
  po_cells: AnalyticsMatrixCell[];
  pso_cells: AnalyticsMatrixCell[];
  sankey_links: { source: string; target: string; value: number; N: number; raw: string }[];
  co_descriptions: Record<string, string>;
  co_blooms: Record<string, string>;
  co_modules: Record<string, number[]>;
};

export type AnalyticsBloomRow = {
  level: string;
  short_label: string;
  co_count: number;
  target_pct: number;
  equiv_marks: number;
  actual_marks: number;
  actual_pct: number;
  qp_question_count: number;
  qp_marks: number;
};

export type AnalyticsBloomAnalytics = {
  levels: string[];
  target_vs_actual: AnalyticsBloomRow[];
  by_co: { co: string; co_bloom: string; qp_marks: number; blooms: Record<string, number> }[];
  by_module: { module_no: number; module_title: string; total_marks: number; blooms: Record<string, number> }[];
  gaps: string[];
  hots_pct: number;
  has_qp_audit: boolean;
};

export type AnalyticsModuleSummary = {
  module_no: number;
  title: string;
  hours: number;
  topic_count: number;
  topics: string[];
  mapped_cos: string[];
  pct_hours: number;
};

export type AnalyticsHoursWeightage = {
  modules: AnalyticsModuleSummary[];
  total_hours: number;
  credits: number;
  theory_hours: number;
  practical_hours: number;
  tutorial_hours: number;
  vertical?: string | null;
  assessment_components: {
    component: string;
    isa: number;
    mse: number;
    ese: number;
    total: number;
    isa_pct: number;
    mse_pct: number;
    ese_pct: number;
  }[];
};

export type AnalyticsAssessmentCoverage = {
  co_cols: string[];
  matrix_rows: {
    module_no: number;
    module_title: string;
    cells: {
      co: string;
      marks: number;
      question_count: number;
      blooms: string[];
      mapped_expected: boolean;
      is_gap: boolean;
    }[];
  }[];
  empty_gaps: string[];
  has_qp: boolean;
  sankey: {
    nodes: { id: string; label: string; stage: string; module_no?: number; co?: string }[];
    links: { source: string; target: string; value: number; co?: string; module_no?: number }[];
  };
};

export type AnalyticsResourceQuality = {
  sections: {
    section_code: string;
    key: string;
    label: string;
    verified_count: number;
    unverified_count: number;
    total_count: number;
  }[];
  total_verified: number;
  total_items: number;
  verified_pct: number;
  dropped_items: {
    section_code: string;
    entity: string;
    url: string;
    status: string;
    reason: string;
  }[];
  dropped_count: number;
  missing_placeholder_fields: { section?: string; field?: string; label?: string; reason?: string }[];
  missing_placeholder_count: number;
};

export type AnalyticsReviewProgress = {
  submissions: {
    id: string;
    document_type: string;
    document_label: string;
    version_no: number;
    status: string;
    rating?: number | null;
    submitted_at?: string | null;
    decided_at?: string | null;
    hours_in_status: number;
  }[];
  status_summary: { status: string; count: number }[];
  comment_heat_strip: {
    section_key: string;
    total_comments: number;
    open_comments: number;
    resolved_comments: number;
    required_changes: number;
  }[];
  section_approval_by_doc: { doc_type: string; label: string; approved: number; total: number }[];
  approved_sections: number;
  total_sections: number;
  open_comments: number;
  resolved_comments: number;
  total_comments: number;
};

export type AnalyticsAssignmentBatch = {
  id: string;
  title: string;
  assignment_type: string;
  status: string;
  total_students: number;
  total_marks: number;
  overall_ready: boolean;
  avg_neighbor_diff?: number | null;
  min_neighbor_diff?: number | null;
  worst_tier_deviation?: number | null;
  passed_hard?: number | null;
  failed_hard?: number | null;
  divisions: { name: string; count: number }[];
  dimensions: { name: string; unique_count: number; values: { value: string; count: number }[] }[];
  word_histogram: { bucket: string; count: number }[];
  tier_histogram: { tier: string; count: number }[];
  validation_checks: { name: string; severity: string; status: string; message: string }[];
};

export type AnalyticsWorkspaceResponse = {
  empty: boolean;
  scope: string;
  courses: AnalyticsCourseSummary[];
  semesters: string[];
  selected_course: {
    id: string;
    course_code: string;
    course_name: string;
    semester: string;
    program: string;
    department: string;
    credits: number;
    theory_hours: number;
    practical_hours: number;
    tutorial_hours: number;
    vertical?: string | null;
  } | null;
  filters: { course_id: string | null; semester: string; doc_type: string };
  health_strip?: {
    co_coverage: { mapped_cos: number; total_cos: number; pct: number; total_lo_pi_links: number; sparkline: number[] };
    bloom_coverage: { active_levels: number; total_levels: number; hots_pct: number; pct: number; sparkline: number[] };
    verified_resources: { verified_count: number; total_count: number; pct: number; dropped_count: number; sparkline: number[] };
    documents_approved: { approved_sections: number; total_sections: number; pct: number; docs_fully_approved: number; total_docs: number; sparkline: number[] };
    review_comments: { open_count: number; resolved_count: number; total_count: number; sparkline: number[] };
  };
  co_po_matrix?: AnalyticsCoPoMatrix;
  bloom_analytics?: AnalyticsBloomAnalytics;
  hours_and_weightage?: AnalyticsHoursWeightage;
  assessment_coverage?: AnalyticsAssessmentCoverage;
  resource_quality?: AnalyticsResourceQuality;
  review_progress?: AnalyticsReviewProgress;
  assignment_analytics?: { batches: AnalyticsAssignmentBatch[] };
  multi_course_comparison?: AnalyticsCourseSummary[];
  insights?: Record<string, string>;
  cached: boolean;
  content_hash?: string;
  timing_ms: number;
};

export const analyticsApi = {
  getDashboard: (range = "This Semester") =>
    authorizedRequest<AnalyticsDashboardResponse>(
      `/api/analytics/dashboard?range=${encodeURIComponent(range)}`,
      { method: "GET" }
    ),
  getWorkspace: (params?: { course_id?: string | null; semester?: string | null; doc_type?: string | null; scope?: string }) => {
    const qs = new URLSearchParams();
    if (params?.course_id) qs.set("course_id", params.course_id);
    if (params?.semester && params.semester !== "all") qs.set("semester", params.semester);
    if (params?.doc_type && params.doc_type !== "all") qs.set("doc_type", params.doc_type);
    if (params?.scope) qs.set("scope", params.scope);
    const qStr = qs.toString();
    return authorizedRequest<AnalyticsWorkspaceResponse>(
      `/api/analytics/workspace${qStr ? `?${qStr}` : ""}`,
      { method: "GET" }
    );
  },
};

// ---------------------------------------------------------------------------
// Phase 1: Per-run Programme Structure Scanner & Extracted Facts API
// ---------------------------------------------------------------------------

export type ExtractedCourseFact = {
  code: string;
  title: string;
  vertical: string | null;
  theory_hours: number | null;
  practical_hours: number | null;
  tutorial_hours: number | null;
  practical_hours_note?: string | null;
  credits: number | null;
  preferred_semester: number | null;
  preferred_semester_raw?: string | null;
  head_of_learning?: string | null;
  source_pages?: number[];
  needs_review?: boolean;
};

export type AssessmentBreakdown = {
  isa: number | null;
  mse: number | null;
  ese: number | null;
  total: number | null;
};

export type ExtractedAssessment = {
  theory: AssessmentBreakdown | null;
  practical: AssessmentBreakdown | null;
};

export type ResolvedPrerequisiteItem = {
  input: string;
  code: string;
  title: string | null;
  semester: number | null;
  credits?: number | null;
  vertical?: string | null;
  source_pages?: number[];
  found: boolean;
};

export type ExtractedSyllabusMetadata = {
  course_code?: string;
  course_title?: string;
  semester?: number | null;
  credits?: number | null;
  header_lines?: string[];
  footer_lines?: string[];
  header_text?: string;
  footer_text?: string;
  module_titles?: string[];
  syllabus_fingerprint?: string;
};

export type StructureCandidate = {
  code: string;
  title: string;
  vertical: string | null;
  credits: number | null;
  preferred_semester: number | null;
  source_pages: number[];
  score: number;
  signals?: Record<string, unknown>;
};

export type StructureValidationResult = {
  credit_formula_ok: boolean | null;
  assessment_sum_ok: boolean | null;
  catalogue_semester_credits_ok: boolean | null;
  checks?: Array<Record<string, unknown>>;
};

export type StructureScanResponse = {
  file_hash: string;
  cached: boolean;
  source_filename?: string;
  course: ExtractedCourseFact | null;
  paired_lab_course: ExtractedCourseFact | null;
  assessment: ExtractedAssessment;
  prerequisites_resolved: {
    prerequisites: ResolvedPrerequisiteItem[];
    prerequisite_for: ResolvedPrerequisiteItem[];
  };
  source_pages: number[];
  confidence: "exact_code" | "base_code" | "exact_title" | "fuzzy_title" | "multi_signal" | "ambiguous" | "not_found" | string;
  match_score: number;
  match_threshold?: number;
  match_margin?: number;
  candidates: StructureCandidate[];
  warnings: string[];
  validation: StructureValidationResult;
  semester_totals?: Array<{
    semester: number | null;
    semester_label: string;
    page: number;
    computed_credits: number;
    declared_credits: number | null;
    matches: boolean | null;
    course_count: number;
  }>;
  parse_failures?: Array<{
    page: number;
    reason: string;
    llm_fallback_attempted?: boolean;
    llm_fallback_used?: boolean;
  }>;
  catalogue_count: number;
  needs_review: boolean;
};

export type ConfirmedStructureFacts = {
  confirmed: boolean;
  confirmed_at?: string;
  confirmed_by?: string | null;
  file_hash?: string | null;
  source_filename?: string | null;
  course: ExtractedCourseFact;
  paired_lab_course: ExtractedCourseFact | null;
  assessment: ExtractedAssessment;
  prerequisites_resolved: {
    prerequisites: ResolvedPrerequisiteItem[];
    prerequisite_for: ResolvedPrerequisiteItem[];
  };
  source_pages: number[];
  confidence?: string;
  warnings: string[];
  validation: StructureValidationResult;
};

export const structureApi = {
  scan: async (
    file: File,
    options?: {
      course_code?: string;
      course_title?: string;
      semester_hint?: number | null;
      credits_hint?: number | null;
      header_text?: string;
      footer_text?: string;
      module_titles?: string[];
      prerequisite_codes?: string;
      prerequisite_for_codes?: string;
    }
  ): Promise<StructureScanResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    if (options?.course_code?.trim()) {
      formData.append("course_code", options.course_code.trim());
    }
    if (options?.course_title?.trim()) {
      formData.append("course_title", options.course_title.trim());
    }
    if (options?.semester_hint != null) {
      formData.append("semester_hint", String(options.semester_hint));
    }
    if (options?.credits_hint != null) {
      formData.append("credits_hint", String(options.credits_hint));
    }
    if (options?.header_text?.trim()) {
      formData.append("header_text", options.header_text.trim());
    }
    if (options?.footer_text?.trim()) {
      formData.append("footer_text", options.footer_text.trim());
    }
    if (options?.module_titles?.length) {
      formData.append("module_titles", JSON.stringify(options.module_titles));
    }
    if (options?.prerequisite_codes?.trim()) {
      formData.append("prerequisite_codes", options.prerequisite_codes.trim());
    }
    if (options?.prerequisite_for_codes?.trim()) {
      formData.append("prerequisite_for_codes", options.prerequisite_for_codes.trim());
    }
    return authorizedRequest<StructureScanResponse>("/api/structure/scan", {
      method: "POST",
      body: formData,
    });
  },

  lookupByCode: (code: string) =>
    authorizedRequest<{
      found: boolean;
      code?: string;
      file_hash?: string;
      course?: {
        code: string;
        title: string;
        preferred_semester?: number | string | null;
        credits?: number | null;
        vertical?: string | null;
      };
      assessment?: { isa?: number | null; mse?: number | null; ese?: number | null; total?: number | null };
      exam_defaults?: Record<string, { total_marks: number; duration: string }>;
    }>(`/api/structure/lookup-code?code=${encodeURIComponent(code)}`, { method: "GET" }),

  search: (
    fileHash: string,
    query: string,
    limit = 15,
    hints?: {
      course_code?: string;
      course_title?: string;
      semester_hint?: number | null;
      credits_hint?: number | null;
    }
  ) => {
    const params = new URLSearchParams({
      q: query,
      limit: String(limit),
    });
    if (hints?.course_code?.trim()) params.set("course_code", hints.course_code.trim());
    if (hints?.course_title?.trim()) params.set("course_title", hints.course_title.trim());
    if (hints?.semester_hint != null) params.set("semester_hint", String(hints.semester_hint));
    if (hints?.credits_hint != null) params.set("credits_hint", String(hints.credits_hint));
    return authorizedRequest<{ file_hash: string; query: string; results: StructureCandidate[] }>(
      `/api/structure/${encodeURIComponent(fileHash)}/search?${params.toString()}`,
      { method: "GET" }
    );
  },

  selectCourse: (
    fileHash: string,
    payload: {
      course_code: string;
      prerequisite_codes?: string | string[];
      prerequisite_for_codes?: string | string[];
    }
  ) =>
    authorizedRequest<StructureScanResponse>(
      `/api/structure/${encodeURIComponent(fileHash)}/select`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  validate: (payload: {
    course: ExtractedCourseFact | null;
    paired_lab_course: ExtractedCourseFact | null;
    assessment: ExtractedAssessment;
  }) =>
    authorizedRequest<{ warnings: string[]; validation: StructureValidationResult }>(
      "/api/structure/validate",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  getForCourse: (courseId: string) =>
    authorizedRequest<{
      course_id: string;
      confirmed: boolean;
      confirmed_structure_facts: ConfirmedStructureFacts | null;
    }>(`/api/structure/course/${encodeURIComponent(courseId)}`, { method: "GET" }),

  confirmForCourse: (courseId: string, payload: ConfirmedStructureFacts) =>
    authorizedRequest<{
      status: string;
      course_id: string;
      confirmed_structure_facts: ConfirmedStructureFacts;
    }>(`/api/structure/confirm/${encodeURIComponent(courseId)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};

// ---------------------------------------------------------------------------
// Detailed Syllabus Studio API (separate tab, mirrors Question Paper Studio)
// ---------------------------------------------------------------------------

export type StudioModuleItem = {
  module_no: number;
  title: string;
  content: string;
  topics: string[];
  hours: number | null;
  self_learning_topics?: string;
  mapped_cos?: string[];
  hours_status?: string;
};

export type HoursValidationResult = {
  status: "valid" | "mismatch" | "proposed" | "error" | "empty";
  valid: boolean;
  requires_confirmation: boolean;
  target_hours: number;
  current_hours: number;
  error?: string | null;
  message?: string | null;
  proposed_modules: StudioModuleItem[];
};

export type StudioOnlineRef = {
  title: string;
  url: string;
};

export type StudioPracticalItem = {
  sr_no: number;
  title: string;
};

export type DetailedSyllabusJobStatus = {
  job_id: string;
  user_id: string;
  course_id?: string | null;
  course_code: string;
  course_title: string;
  status: "queued" | "generating" | "complete" | "failed" | "cancelled";
  progress: number;
  current_message: string;
  syllabus_id?: string | null;
  version?: number | null;
  error?: string | null;
  sections_ready?: string[];
  stage_timings?: Record<string, number>;
  verification_pending?: boolean;
  cancelled?: boolean;
};

export type DetailedSyllabusVersionSummary = {
  id: string;
  version: number;
  status: string;
  source_type: string;
  approved_at?: string | null;
  created_at?: string | null;
};

export type DetailedSyllabusListItem = {
  id: string;
  course_id?: string | null;
  title: string;
  course_code?: string | null;
  version: number;
  status: string;
  source_type: string;
  approved_at?: string | null;
  created_at?: string | null;
  lo_count: number;
  module_count: number;
};

export type DetailedSyllabusRecord = {
  id: string;
  course_id?: string | null;
  parent_version_id?: string | null;
  title: string;
  course_code?: string | null;
  version: number;
  status: "Draft" | "Approved" | string;
  source_type: "generated" | "imported" | string;
  content: Record<string, any>;
  approved_at?: string | null;
  approved_by?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  versions?: DetailedSyllabusVersionSummary[];
  forked_new_version?: boolean;
};

export const detailedSyllabusApi = {
  parseInput: async (params: {
    file?: File | null;
    raw_text?: string;
    theory_hours_per_week?: number | null;
  }) => {
    const fd = new FormData();
    if (params.file) fd.append("file", params.file);
    if (params.raw_text?.trim()) fd.append("raw_text", params.raw_text.trim());
    if (params.theory_hours_per_week && params.theory_hours_per_week > 0) {
      fd.append("theory_hours_per_week", String(params.theory_hours_per_week));
    }
    return authorizedRequest<{
      modules: StudioModuleItem[];
      textbooks: string[];
      reference_books: string[];
      online_references: StudioOnlineRef[];
      practicals: StudioPracticalItem[];
      raw_text_preview?: string;
      parse_hint?: string | null;
      hours_validation: HoursValidationResult | null;
      extracted_metadata?: ExtractedSyllabusMetadata;
    }>("/api/detailed-syllabus/parse-input", {
      method: "POST",
      body: fd,
    });
  },

  validateHours: (modules: StudioModuleItem[], theoryHoursPerWeek: number) =>
    authorizedRequest<HoursValidationResult>("/api/detailed-syllabus/validate-hours", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        modules,
        theory_hours_per_week: theoryHoursPerWeek,
      }),
    }),

  importDocx: async (file: File, options?: { course_id?: string; program?: string }) => {
    const fd = new FormData();
    fd.append("file", file);
    if (options?.course_id) fd.append("course_id", options.course_id);
    if (options?.program) fd.append("program", options.program);
    return authorizedRequest<DetailedSyllabusRecord>("/api/detailed-syllabus/import-docx", {
      method: "POST",
      body: fd,
    });
  },

  startGenerateJob: (payload: {
    course_id?: string | null;
    program?: string | null;
    confirmed_structure_facts: ConfirmedStructureFacts;
    modules: StudioModuleItem[];
    prerequisites_input?: string;
    prerequisite_for_input?: string;
    ksa_mapping?: string;
    textbooks?: string[];
    reference_books?: string[];
    online_references?: StudioOnlineRef[];
    practicals?: StudioPracticalItem[];
  }) =>
    authorizedRequest<DetailedSyllabusJobStatus>("/api/detailed-syllabus/generate-job", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  pollJob: (jobId: string) =>
    authorizedRequest<DetailedSyllabusJobStatus>(
      `/api/detailed-syllabus/jobs/${encodeURIComponent(jobId)}`,
      { method: "GET" }
    ),

  cancelJob: (jobId: string) =>
    authorizedRequest<DetailedSyllabusJobStatus>(
      `/api/detailed-syllabus/jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: "POST" }
    ),

  list: (courseId?: string) =>
    authorizedRequest<DetailedSyllabusListItem[]>(
      courseId
        ? `/api/detailed-syllabus?course_id=${encodeURIComponent(courseId)}`
        : "/api/detailed-syllabus",
      { method: "GET" }
    ),

  get: (syllabusId: string) =>
    authorizedRequest<DetailedSyllabusRecord>(
      `/api/detailed-syllabus/${encodeURIComponent(syllabusId)}`,
      { method: "GET" }
    ),

  editSection: (syllabusId: string, sectionKey: string, value: unknown) =>
    authorizedRequest<DetailedSyllabusRecord>(
      `/api/detailed-syllabus/${encodeURIComponent(syllabusId)}/sections/${encodeURIComponent(sectionKey)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ value }),
      }
    ),

  regenerateSection: (syllabusId: string, sectionKey: string, instruction?: string) =>
    authorizedRequest<DetailedSyllabusRecord>(
      `/api/detailed-syllabus/${encodeURIComponent(syllabusId)}/sections/${encodeURIComponent(sectionKey)}/regenerate`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ instruction: instruction || undefined }),
      }
    ),

  approveSection: (syllabusId: string, sectionKey: string) =>
    authorizedRequest<DetailedSyllabusRecord>(
      `/api/detailed-syllabus/${encodeURIComponent(syllabusId)}/sections/${encodeURIComponent(sectionKey)}/approve`,
      { method: "POST" }
    ),

  approveAndFreeze: (syllabusId: string) =>
    authorizedRequest<DetailedSyllabusRecord>(
      `/api/detailed-syllabus/${encodeURIComponent(syllabusId)}/approve`,
      { method: "POST" }
    ),

  deleteVersion: (syllabusId: string) =>
    authorizedRequest<void>(`/api/detailed-syllabus/${encodeURIComponent(syllabusId)}`, {
      method: "DELETE",
    }),

  async downloadDocx(syllabusId: string, fallbackName = "Detailed_Syllabus.docx"): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/detailed-syllabus/${encodeURIComponent(syllabusId)}/download-docx`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      const errJson = await response.json().catch(() => null);
      throw new Error(errJson?.detail || `Download failed (${response.status})`);
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/(?:filename\*=UTF-8''|filename="?)([^";]+)"?/i);
    const filename = match ? decodeURIComponent(match[1].trim().replace(/^["']|["']$/g, "")) : fallbackName;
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


// =========================================================================
// Cluster Mentor Review Workflow & Notifications API
// =========================================================================

export type ClusterMemberMini = { id: string; full_name: string; email: string };
export type ClusterSubjectItem = {
  id: string;
  department: string;
  subject_prefix: string;
  subject_title?: string | null;
  cluster_id: string;
};

export type ClusterResolveResponse = {
  cluster_id?: string | null;
  cluster_name: string;
  assigned: boolean;
  is_unassigned: boolean;
  subject_prefix: string;
  department: string;
};

export type ClusterItem = {
  id: string;
  name: string;
  department?: string | null;
  description?: string | null;
  mentors: ClusterMemberMini[];
  faculty: ClusterMemberMini[];
  subjects?: ClusterSubjectItem[];
};

export type CourseDocLifecycleItem = {
  document_type: string;
  internal_document_type: string | null;
  label: string;
  has_equivalent: boolean;
  lifecycle_state: "ai_generated" | "faculty_approved" | "mentor_approved";
  badge_label: string;
  faculty_approved: boolean;
  mentor_approved: boolean;
  reason: string;
  latest_submission_id: string | null;
  latest_review_status: string | null;
  latest_version_no: number | null;
  latest_rating: number | null;
  latest_mentor_id?: string | null;
  latest_mentor_name?: string | null;
  latest_submitted_at?: string | null;
  latest_updated_at?: string | null;
};

export type CourseLifecycleResponse = {
  course_id: string;
  course_name: string;
  course_code?: string | null;
  cluster_id?: string | null;
  suggested_cluster_id?: string | null;
  suggested_cluster_name?: string | null;
  is_unassigned?: boolean;
  subject_prefix?: string | null;
  documents: Record<string, CourseDocLifecycleItem>;
};

export type ReviewSubmissionItem = {
  id: string;
  course_id: string;
  course_name: string;
  course_code?: string | null;
  document_type: string;
  document_label: string;
  version_no: number;
  cluster_id: string;
  cluster_name: string;
  faculty_id: string;
  faculty_name: string;
  mentor_id: string;
  mentor_name: string;
  status: "submitted" | "under_review" | "changes_requested" | "resubmitted" | "approved" | "withdrawn";
  rating?: number | null;
  rubric_scores?: Record<string, number> | null;
  overall_feedback?: string | null;
  submitted_at: string;
  decided_at?: string | null;
  updated_at?: string | null;
  previous_submission_id?: string | null;
  unresolved_comment_count: number;
};

export type ReviewCommentItem = {
  id: string;
  submission_id: string;
  section_key: string;
  author_id: string;
  author_name: string;
  kind: "suggestion" | "improvement" | "required_change";
  text: string;
  resolved: boolean;
  faculty_reply?: string | null;
  resolved_at?: string | null;
  created_at: string;
};

export type ReviewEventItem = {
  id: string;
  submission_id: string;
  actor_id: string;
  actor_name: string;
  event: string;
  payload: Record<string, unknown>;
  at: string;
};

export type ReviewSubmissionDetail = {
  viewer_role: "faculty" | "mentor";
  submission: ReviewSubmissionItem;
  comments: ReviewCommentItem[];
  history: ReviewEventItem[];
  versions: Array<{
    id: string;
    version_no: number;
    status: string;
    rating?: number | null;
    submitted_at: string;
    decided_at?: string | null;
  }>;
  diff: {
    changed_section_keys: string[];
    diffs: Record<string, { previous: unknown; current: unknown }>;
    previous_unresolved_comments: ReviewCommentItem[];
  };
};

export type ReviewSnapshotSection = {
  section_key: string;
  title: string;
  description?: string;
  content: unknown;
  version: number;
  approved: boolean;
};

export type ReviewDocumentPayload = {
  submission: ReviewSubmissionItem;
  viewer_role: "faculty" | "mentor";
  sections: ReviewSnapshotSection[];
  comments_by_section: Record<string, ReviewCommentItem[]>;
  changed_section_keys: string[];
  section_diffs: Record<string, { previous: unknown; current: unknown }>;
  previous_unresolved_comments: ReviewCommentItem[];
};

export type NotificationRecord = {
  id: string;
  submission_id?: string | null;
  title: string;
  description: string;
  variant: "info" | "warning" | "success" | "failed";
  link?: string | null;
  read: boolean;
  created_at: string;
};

export const reviewsApi = {
  listClusters: () => authorizedRequest<ClusterItem[]>("/api/clusters", { method: "GET" }),
  resolveCluster: (params: { course_code?: string | null; course_name?: string | null; department?: string | null }) => {
    const q = new URLSearchParams();
    if (params.course_code) q.set("course_code", params.course_code);
    if (params.course_name) q.set("course_name", params.course_name);
    if (params.department) q.set("department", params.department);
    const qs = q.toString();
    return authorizedRequest<ClusterResolveResponse>(`/api/clusters/resolve${qs ? `?${qs}` : ""}`, { method: "GET" });
  },
  seedClusters: () => authorizedRequest<ClusterItem[]>("/api/clusters/seed", { method: "POST" }),
  createCluster: (payload: { name: string; department?: string; description?: string }) =>
    authorizedRequest<ClusterItem>("/api/clusters", { method: "POST", body: JSON.stringify(payload) }),
  moveSubject: (payload: { subject_prefix: string; target_cluster_id: string; subject_title?: string; department?: string }) =>
    authorizedRequest<ClusterItem>("/api/clusters/subjects/move", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  assignMember: (clusterId: string, payload: { email?: string; user_id?: string; role: "faculty" | "mentor" }) =>
    authorizedRequest<ClusterItem>(`/api/clusters/${encodeURIComponent(clusterId)}/members`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  removeMember: (clusterId: string, userId: string, role?: "faculty" | "mentor") =>
    authorizedRequest<ClusterItem>(
      `/api/clusters/${encodeURIComponent(clusterId)}/members/${encodeURIComponent(userId)}${role ? `?role=${role}` : ""}`,
      { method: "DELETE" }
    ),

  getCourseLifecycle: (courseId: string) =>
    authorizedRequest<CourseLifecycleResponse>(`/api/reviews/course-status/${encodeURIComponent(courseId)}`, {
      method: "GET",
    }),

  submit: (payload: { course_id: string; document_type: string; cluster_id: string; mentor_id: string }) =>
    authorizedRequest<ReviewSubmissionItem>("/api/reviews/submit", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  submitBatch: (payload: { course_id: string; document_types: string[]; cluster_id: string; mentor_id: string }) =>
    authorizedRequest<{ submissions: ReviewSubmissionItem[]; count: number }>("/api/reviews/submit", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  withdraw: (submissionId: string) =>
    authorizedRequest<ReviewSubmissionItem>(`/api/reviews/${encodeURIComponent(submissionId)}/withdraw`, {
      method: "POST",
    }),

  mine: () => authorizedRequest<ReviewSubmissionItem[]>("/api/reviews/mine", { method: "GET" }),

  assigned: (params?: { status?: string; course_id?: string; document_type?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.course_id) q.set("course_id", params.course_id);
    if (params?.document_type) q.set("document_type", params.document_type);
    const qs = q.toString();
    return authorizedRequest<ReviewSubmissionItem[]>(`/api/reviews/assigned${qs ? `?${qs}` : ""}`, { method: "GET" });
  },

  getDetail: (submissionId: string) =>
    authorizedRequest<ReviewSubmissionDetail>(`/api/reviews/${encodeURIComponent(submissionId)}`, { method: "GET" }),

  getDocument: (submissionId: string) =>
    authorizedRequest<ReviewDocumentPayload>(`/api/reviews/${encodeURIComponent(submissionId)}/document`, {
      method: "GET",
    }),

  reply: (submissionId: string, payload: { comment_id: string; faculty_reply: string; resolve?: boolean }) =>
    authorizedRequest<ReviewCommentItem>(`/api/reviews/${encodeURIComponent(submissionId)}/reply`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resubmit: (submissionId: string) =>
    authorizedRequest<ReviewSubmissionItem>(`/api/reviews/${encodeURIComponent(submissionId)}/resubmit`, {
      method: "POST",
    }),

  addComment: (
    submissionId: string,
    payload: { section_key: string; kind: "suggestion" | "improvement" | "required_change"; text: string }
  ) =>
    authorizedRequest<ReviewCommentItem>(`/api/reviews/${encodeURIComponent(submissionId)}/comments`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  rate: (submissionId: string, payload: { rating?: number; rubric_scores?: Record<string, number>; comment?: string }) =>
    authorizedRequest<ReviewSubmissionItem>(`/api/reviews/${encodeURIComponent(submissionId)}/rate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  requestChanges: (
    submissionId: string,
    payload: { overall_feedback: string; rating?: number; rubric_scores?: Record<string, number> }
  ) =>
    authorizedRequest<ReviewSubmissionItem>(`/api/reviews/${encodeURIComponent(submissionId)}/request-changes`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  approve: (
    submissionId: string,
    payload?: { overall_feedback?: string; rating?: number; rubric_scores?: Record<string, number> }
  ) =>
    authorizedRequest<ReviewSubmissionItem>(`/api/reviews/${encodeURIComponent(submissionId)}/approve`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
};

export type MentorOverviewResponse = {
  kpis: {
    waiting_for_review: number;
    under_review: number;
    changes_requested: number;
    approved_this_month: number;
    avg_turnaround_days: number | null;
    avg_rating_given: number | null;
    total_submissions: number;
  };
  needs_attention: Array<{
    id: string;
    course_id: string;
    course_code?: string | null;
    course_name: string;
    cluster_name: string;
    faculty_name: string;
    document_type: string;
    document_label: string;
    version_no: number;
    status: string;
    submitted_at: string | null;
    days_waiting: number;
    overdue: boolean;
    priority_reason: string;
  }>;
};

export type MentorQueueItem = {
  id: string;
  course_id: string;
  course_code?: string | null;
  course_name: string;
  cluster_id: string;
  cluster_name: string;
  faculty_id: string;
  faculty_name: string;
  document_type: string;
  document_label: string;
  version_no: number;
  status: string;
  rating?: number | null;
  rubric_scores?: Record<string, number> | null;
  submitted_at: string | null;
  decided_at: string | null;
  days_waiting: number;
  overdue: boolean;
};

export type MentorQueueResponse = {
  items: MentorQueueItem[];
  filters: {
    clusters: Array<{ id: string; name: string }>;
    courses: Array<{ id: string; code?: string | null; name: string }>;
    faculty: Array<{ id: string; name: string }>;
  };
};

export type MentorClusterMatrix = {
  id: string;
  name: string;
  department?: string | null;
  description?: string | null;
  mentors: Array<{ id: string; full_name: string; email: string }>;
  faculty: Array<{ id: string; full_name: string; email: string }>;
  courses: Array<{
    course_id: string;
    course_code?: string | null;
    course_name: string;
    faculty_name: string;
    documents: Record<
      string,
      {
        document_type: string;
        label: string;
        status: string;
        submission_id: string | null;
        version_no: number | null;
        rating: number | null;
      }
    >;
  }>;
};

export type PreReviewCheckItem = {
  key: string;
  label: string;
  status: "pass" | "warning" | "fail";
  detail: string;
  value?: number | null;
  expected?: number | null;
  count?: number;
};

export type MentorInsightsResponse = {
  has_data: boolean;
  rating_by_document_type: Array<{ document_type: string; label: string; avg_rating: number; count: number }>;
  turnaround_over_time: Array<{ period: string; avg_days: number; count: number }>;
  status_distribution: Array<{ status: string; label: string; count: number }>;
  frequent_feedback_sections: Array<{ section_key: string; count: number }>;
};

export type MentorHistoryItem = {
  id: string;
  course_id: string;
  course_code?: string | null;
  course_name: string;
  cluster_name: string;
  faculty_name: string;
  document_type: string;
  document_label: string;
  version_no: number;
  status: string;
  rating?: number | null;
  rubric_scores?: Record<string, number> | null;
  overall_feedback?: string | null;
  submitted_at: string | null;
  decided_at: string | null;
  turnaround_days: number;
  comment_count: number;
  resolved_comment_count: number;
};

export const mentorApi = {
  getOverview: () => authorizedRequest<MentorOverviewResponse>("/api/mentor/overview", { method: "GET" }),

  getQueue: (params?: {
    cluster_id?: string;
    course_id?: string;
    document_type?: string;
    status?: string;
    faculty_id?: string;
    search?: string;
  }) => {
    const q = new URLSearchParams();
    if (params?.cluster_id) q.set("cluster_id", params.cluster_id);
    if (params?.course_id) q.set("course_id", params.course_id);
    if (params?.document_type) q.set("document_type", params.document_type);
    if (params?.status) q.set("status", params.status);
    if (params?.faculty_id) q.set("faculty_id", params.faculty_id);
    if (params?.search) q.set("search", params.search);
    const qs = q.toString();
    return authorizedRequest<MentorQueueResponse>(`/api/mentor/queue${qs ? `?${qs}` : ""}`, { method: "GET" });
  },

  getClustersMatrix: () =>
    authorizedRequest<MentorClusterMatrix[]>("/api/mentor/clusters-matrix", { method: "GET" }),

  getPreReviewChecks: (submissionId: string) =>
    authorizedRequest<{ submission_id: string; course_code?: string | null; checks: PreReviewCheckItem[] }>(
      `/api/mentor/submissions/${encodeURIComponent(submissionId)}/pre-review-checks`,
      { method: "GET" }
    ),

  getInsights: () => authorizedRequest<MentorInsightsResponse>("/api/mentor/insights", { method: "GET" }),

  getHistory: () => authorizedRequest<MentorHistoryItem[]>("/api/mentor/history", { method: "GET" }),

  startReportJob: (submissionId: string) =>
    authorizedRequest<{
      job_id: string;
      status: string;
      progress: number;
      current_message: string;
      filename?: string;
      error?: string;
    }>(`/api/mentor/reports/job/${encodeURIComponent(submissionId)}`, { method: "POST" }),

  pollReportJob: (jobId: string) =>
    authorizedRequest<{
      job_id: string;
      status: string;
      progress: number;
      current_message: string;
      filename?: string;
      error?: string;
    }>(`/api/mentor/reports/jobs/${encodeURIComponent(jobId)}`, { method: "GET" }),

  async downloadReportDocx(submissionId: string, fallbackName = "Mentor_Review_Report.docx"): Promise<void> {
    const token = localStorage.getItem("coursecraft_token");
    const response = await fetch(
      `${API_BASE_URL}/api/mentor/submissions/${encodeURIComponent(submissionId)}/report-docx`,
      { headers: { Authorization: `Bearer ${token ?? ""}` } }
    );
    if (!response.ok) {
      throw new Error(`Failed to download review report (${response.status})`);
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const filename = disposition.match(/filename="?([^";]+)"?/)?.[1] ?? fallbackName;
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

export const notificationsApi = {
  list: () => authorizedRequest<NotificationRecord[]>("/api/notifications", { method: "GET" }),
  toggleRead: (id: string) =>
    authorizedRequest<{ id: string; read: boolean }>(`/api/notifications/${encodeURIComponent(id)}/read`, {
      method: "POST",
    }),
  markAllRead: () =>
    authorizedRequest<{ status: string }>("/api/notifications/read-all", { method: "POST" }),
};

// ---------------------------------------------------------------------------
// Assignment Generator (Phase 1)
// ---------------------------------------------------------------------------

export type AssignmentDivisionInput = {
  division_name: string;
  student_count: number;
};

export type AssignmentDivisionRecord = {
  id: string;
  division_index: number;
  division_name: string;
  student_count: number;
};

export type AssignmentItemRecord = {
  id: string;
  division_id: string;
  global_index: number;
  division_student_index: number;
  student_identifier: string;
  tuple_json?: Record<string, string> | null;
  tuple_hash?: string | null;
  difficulty_tier?: number | null;
  current_version: number;
  status: string;
};

export type AssignmentBatchListItem = {
  id: string;
  course_id: string;
  course_code: string;
  course_name: string;
  title: string;
  assignment_type?: string | null;
  module_scope?: string | null;
  co_target?: string | null;
  mode: string;
  total_marks?: number | null;
  marks_suggested: boolean;
  marks_source?: string | null;
  duration: string;
  issue_date?: string | null;
  deadline_date?: string | null;
  allocator_seed: number;
  status: string;
  design_version: number;
  total_students: number;
  divisions: AssignmentDivisionRecord[];
  error_code?: string | null;
  user_message?: string | null;
  created_at?: string | null;
};

export type AssignmentValidationCheck = {
  name: string;
  severity: "hard" | "warn";
  status: "pass" | "fail" | "warn";
  message: string;
  numbers?: Record<string, unknown>;
};

export type AssignmentValidationReport = {
  overall_ready: boolean;
  status_label: string;
  summary: {
    total_students: number;
    unique_tuples: number;
    dimensions: number;
    passed_hard: number;
    failed_hard: number;
    avg_neighbor_diff: number;
    min_neighbor_diff: number;
    mean_tier: number;
    worst_tier_deviation: number;
    tier_tolerance: number;
  };
  checks: AssignmentValidationCheck[];
};

export type AssignmentDesignRequirement = {
  name: string;
  description: string;
  marks: number;
  co_mapping: string[];
  rubric: {
    full_marks: string;
    partial_marks: string;
    zero_marks: string;
  };
};

export type AssignmentDesignDimension = {
  name: string;
  kind: "syllabus" | "llm" | "numeric" | string;
  values: Array<{ value: string; difficulty?: string; tier?: number }>;
};

export type AssignmentDesignJson = {
  assignment_type: string;
  type_id?: string;
  unit_name?: string;
  question_based?: boolean;
  naming_suffix?: string;
  title: string;
  scope?: {
    module_scope?: string;
    selected_modules?: number[];
    module_choice_reason?: string;
    topics_in_scope?: string[];
    selected_topics?: string[];
    cos_covered?: string[];
  };
  learning_intent?: string;
  estimated_total_hours?: number;
  workload_budget_hours?: number;
  mode: string;
  is_group_mode?: boolean;
  group_size?: number;
  duration: string;
  total_marks: number;
  deliverables?: string[];
  submission_format?: string[];
  requirements?: AssignmentDesignRequirement[];
  questions?: Array<{
    question_number: number;
    title: string;
    style_key: string;
    style: string;
    topic: string;
    co_mapping: string[];
    marks: number;
    bank_columns?: string[];
    question_text: string;
  }>;
  parameter_sets?: Array<{
    set_id: string;
    question_number: number;
    values_summary: string;
    numbers: string[];
  }>;
  type_options?: Record<string, unknown>;
  dimensions?: AssignmentDesignDimension[];
  references?: Array<{ id?: string; kind?: string; title: string; url?: string }>;
  combinatorial_capacity?: number;
  extensions_applied?: string[];
};

export type AssignmentBatchExportMeta = {
  generated_at?: string;
  template_version?: string;
  design_version?: number;
  is_partial?: boolean;
  included_count?: number;
  excluded_count?: number;
  excluded_students?: Array<{ student_identifier: string; status: string; reason: string }>;
  zip_filename?: string;
  zip_size_bytes?: number;
  excel_filename?: string;
  excel_size_bytes?: number;
  sheet_download_name?: string;
  sheet_size_bytes?: number;
  sheet_template_version?: string;
  sheet_generated_at?: string;
  pdf_converter_available?: boolean;
  divisions?: Array<{
    division_index: number;
    division_name: string;
    student_count: number;
    ready_count: number;
    filename: string;
    size_bytes: number;
  }>;
};

export type ExportValidationReport = {
  valid: boolean;
  status: string;
  checked_docx_count: number;
  total_cohort_count: number;
  is_partial: boolean;
  excluded_count: number;
  issues_count: number;
  issues: string[];
  validated_at?: string;
  sheet_validation?: {
    valid: boolean;
    status: string;
    bank_row_count: number;
    expected_student_count: number;
    repeating_header?: boolean;
    cant_split_rows?: boolean;
    issues_count: number;
    issues: string[];
  };
};

export type AssignmentBatchDetail = AssignmentBatchListItem & {
  items: AssignmentItemRecord[];
  allocator_stats?: Record<string, unknown> | null;
  design_json?: AssignmentDesignJson | null;
  validation_report?: AssignmentValidationReport | null;
  content_validation_report?: AssignmentValidationReport | null;
  content_progress?: Record<string, unknown> | null;
  export_validation_report?: ExportValidationReport | null;
  export_metadata?: AssignmentBatchExportMeta | null;
  error?: string | null;
  technical_detail?: string | null;
};

export type AssignmentJobStatus = {
  job_id: string;
  batch_id: string;
  mode: string;
  status: "queued" | "running" | "complete" | "failed" | string;
  step:
    | "queued"
    | "analysing_syllabus"
    | "designing"
    | "allocating"
    | "validating"
    | "writing_assignments"
    | "complete"
    | "failed"
    | string;
  progress: number;
  current_message: string;
  batch_status: string;
  counters?: Record<string, unknown> | null;
  error?: string | null;
  error_code?: string | null;
  user_message?: string | null;
  technical_detail?: string | null;
};

export type BankDimensionHeader = {
  name: string;
  kind: string;
  values_count: number;
};

export type BankRowRecord = {
  item_id: string;
  global_index: number;
  division_id: string;
  division_name: string;
  division_student_index: number;
  student_identifier: string;
  current_version: number;
  status: string;
  error?: string | null;
  has_content?: boolean;
  total_estimated_hours?: number | null;
  scenario_preview?: string | null;
  difficulty_tier?: number | null;
  tuple_values: Record<string, string>;
};

export type PersonalisationBankResponse = {
  batch_id: string;
  batch_status: string;
  status_label: string;
  total_students: number;
  filtered_total: number;
  page: number;
  page_size: number;
  total_pages: number;
  divisions: AssignmentDivisionRecord[];
  dimensions: BankDimensionHeader[];
  capacity: number;
  extensions_applied: string[];
  validation_report?: AssignmentValidationReport | null;
  content_validation_report?: AssignmentValidationReport | null;
  content_progress?: Record<string, unknown> | null;
  rows: BankRowRecord[];
};

export type SingleStudentRegenerateResponse = {
  batch_id: string;
  batch_status: string;
  item: AssignmentItemRecord;
  validation_report?: AssignmentValidationReport | null;
  content_validation_report?: AssignmentValidationReport | null;
};

export type StudentAssignmentTask = {
  requirement_name: string;
  marks: number;
  co_mapping: string[];
  task_text: string;
  sub_questions: string[];
  estimated_hours: number;
};

export type StudentAssignmentCommonPart = {
  title: string;
  course_code: string;
  course_name: string;
  semester?: string | null;
  program?: string | null;
  department?: string | null;
  assignment_type: string;
  mode: string;
  duration: string;
  issue_date?: string | null;
  deadline_date?: string | null;
  total_marks: number;
  scope?: {
    module_scope?: string;
    selected_modules?: number[];
    module_choice_reason?: string;
    topics_in_scope?: string[];
    cos_covered?: string[];
  };
  learning_intent?: string;
  estimated_total_hours?: number;
  workload_budget_hours?: number;
  write_in_fields?: {
    name_label: string;
    roll_no_label: string;
    blank_line: string;
  };
  general_instructions: string[];
  marks_table: Array<{
    index: number;
    name: string;
    description: string;
    marks: number;
    co_mapping: string[];
  }>;
  rubric: Array<{
    name: string;
    marks: number;
    full_marks: string;
    partial_marks: string;
    zero_marks: string;
  }>;
  deliverables: string[];
  submission_format: string[];
  verified_references: Array<{ id?: string; kind?: string; title: string; authors?: string; url?: string }>;
};

export type StudentAssignmentPersonalPart = {
  student_identifier: string;
  assigned_tuple: Record<string, string>;
  personalised_parameters_title?: string;
  personalised_parameters?: Array<{ dimension: string; value: string; raw_value?: string }>;
  scenario: string;
  tasks: StudentAssignmentTask[];
  individual_requirements: string[];
  total_estimated_hours: number;
  grounding_source_ids?: string[];
};

export type StudentAssignmentContent = {
  common: StudentAssignmentCommonPart;
  personal: StudentAssignmentPersonalPart;
};

export type ItemVersionDetail = {
  version: number;
  created_by_action: string;
  created_at?: string | null;
  tuple_json?: Record<string, string> | null;
  difficulty_tier?: number | null;
  scenario_text?: string | null;
  content?: StudentAssignmentContent | null;
};

export type AssignmentItemPreview = {
  item_id: string;
  batch_id: string;
  division_name: string;
  student_identifier: string;
  current_version: number;
  selected_version: number;
  status: string;
  error?: string | null;
  tuple_json?: Record<string, string> | null;
  difficulty_tier?: number | null;
  content?: StudentAssignmentContent | null;
  versions: ItemVersionDetail[];
};

export type CourseAssignmentSummary = {
  course_id: string;
  course_code: string;
  course_name: string;
  semester: string;
  program?: string | null;
  department?: string | null;
  academic_year?: string | null;
  credits?: number | null;
  teaching_hours?: number | null;
  has_approved_detailed_syllabus: boolean;
  has_draft_detailed_syllabus: boolean;
  has_confirmed_structure: boolean;
  modules_count: number;
  modules: Array<{
    module_number?: number | null;
    title: string;
    hours?: number | null;
    topics?: string[];
    co_mapping?: string[];
  }>;
  cos_count: number;
  co_codes: string[];
  los_count: number;
  verified_resources_count: number;
  isa_marks?: number | null;
  default_total_marks?: number | null;
  marks_suggested: boolean;
  marks_source: string;
  suggested_title: string;
  suggested_module_scope: string;
  suggested_duration: string;
  missing_notes: string[];
  groq_quota?: {
    model: string;
    rpm: number;
    tpm: number;
    estimated_tokens_per_student: number;
    source?: string;
  } | null;
  assignment_types?: Array<{
    id: string;
    label: string;
    short_description: string;
    unit_name: string;
    unit_plural: string;
    question_based: boolean;
    allowed_styles: string[];
    count_range: [number, number];
    default_count: number;
    supports_group_mode: boolean;
    default_duration: string;
    default_options: Record<string, unknown>;
  }>;
  question_styles?: Array<{
    key: string;
    label: string;
    weight: number;
    conformity_rule: string;
  }>;
};

export type CreateAssignmentBatchPayload = {
  course_id: string;
  divisions: AssignmentDivisionInput[];
  title?: string;
  assignment_type?: string;
  module_scope?: string;
  co_target?: string;
  mode?: string;
  total_marks?: number;
  duration?: string;
  issue_date?: string;
  deadline_date?: string;
  allocator_seed?: number;
  selected_modules?: number[];
  selected_topics?: string[];
  question_count?: number;
  style_mix?: Record<string, number>;
  style_mix_auto?: boolean;
  question_marks?: number[];
  group_mode?: boolean;
  group_size?: number;
  type_options?: Record<string, unknown>;
  extra_options?: Record<string, unknown>;
};

export const assignmentsApi = {
  getCourseInfo: (courseId: string) =>
    authorizedRequest<CourseAssignmentSummary>(
      `/api/assignments/courses/${encodeURIComponent(courseId)}/info`,
      { method: "GET" }
    ),

  createBatch: (payload: CreateAssignmentBatchPayload) =>
    authorizedRequest<AssignmentBatchDetail>("/api/assignments/batches", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listBatches: () =>
    authorizedRequest<AssignmentBatchListItem[]>("/api/assignments/batches", {
      method: "GET",
    }),

  getBatch: (batchId: string, includeItems = false) =>
    authorizedRequest<AssignmentBatchDetail>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}?include_items=${includeItems}`,
      { method: "GET" }
    ),

  deleteBatch: (batchId: string) =>
    authorizedRequest<void>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}`,
      { method: "DELETE" }
    ),

  runAll: (batchId: string, opts?: { regenerate?: boolean; confirm_invalidate?: boolean; sync?: boolean }) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/run-all`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  retryBatch: (
    batchId: string,
    opts?: { continue_pipeline?: boolean; sync?: boolean; new_seed?: number }
  ) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/retry`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  runPhase2: (batchId: string, opts?: { regenerate?: boolean; confirm_invalidate?: boolean }) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/run`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  runDesign: (batchId: string, opts?: { regenerate?: boolean; confirm_invalidate?: boolean }) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/design`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  runAllocate: (batchId: string) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/allocate`,
      { method: "POST", body: JSON.stringify({}) }
    ),

  generateContent: (
    batchId: string,
    opts?: { sync?: boolean; include_design_and_allocate?: boolean }
  ) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/generate`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  regenerateFailed: (batchId: string, opts?: { sync?: boolean }) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/regenerate-failed`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  getJobStatus: (batchId: string) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/job-status`,
      { method: "GET" }
    ),

  getBank: (
    batchId: string,
    params?: { page?: number; page_size?: number; division?: string; search?: string }
  ) => {
    const q = new URLSearchParams();
    if (params?.page) q.set("page", String(params.page));
    if (params?.page_size) q.set("page_size", String(params.page_size));
    if (params?.division) q.set("division", params.division);
    if (params?.search) q.set("search", params.search);
    const qs = q.toString();
    return authorizedRequest<PersonalisationBankResponse>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/bank${qs ? `?${qs}` : ""}`,
      { method: "GET" }
    );
  },

  getItemPreview: (batchId: string, itemId: string, version?: number) => {
    const qs = version ? `?version=${encodeURIComponent(String(version))}` : "";
    return authorizedRequest<AssignmentItemPreview>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(itemId)}${qs}`,
      { method: "GET" }
    );
  },

  regenerateStudent: (
    batchId: string,
    itemId: string,
    mode: "variation_only" | "content_only" | "variation_and_content" = "variation_only"
  ) =>
    authorizedRequest<SingleStudentRegenerateResponse>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(itemId)}/regenerate`,
      { method: "POST", body: JSON.stringify({ mode }) }
    ),

  triggerExport: (batchId: string, opts?: { sync?: boolean; partial?: boolean; sheet_only?: boolean }) =>
    authorizedRequest<AssignmentJobStatus>(
      `/api/assignments/batches/${encodeURIComponent(batchId)}/export`,
      { method: "POST", body: JSON.stringify(opts ?? {}) }
    ),

  downloadSheet: (batchId: string, opts?: { fallbackName?: string }) =>
    questionPaperApi._downloadWithAuth(
      `${API_BASE_URL}/api/assignments/batches/${encodeURIComponent(batchId)}/download-sheet`,
      opts?.fallbackName ?? "Assignment_Sheet.docx"
    ),

  downloadZip: (batchId: string, opts?: { partial?: boolean; divisionIndex?: number; fallbackName?: string }) => {
    const q = new URLSearchParams();
    if (opts?.partial) q.set("partial", "true");
    if (opts?.divisionIndex) q.set("division_index", String(opts.divisionIndex));
    const qs = q.toString();
    return questionPaperApi._downloadWithAuth(
      `${API_BASE_URL}/api/assignments/batches/${encodeURIComponent(batchId)}/download-zip${qs ? `?${qs}` : ""}`,
      opts?.fallbackName ?? "Assignment_Batch.zip"
    );
  },

  downloadExcel: (batchId: string, opts?: { partial?: boolean; fallbackName?: string }) => {
    const qs = opts?.partial ? "?partial=true" : "";
    return questionPaperApi._downloadWithAuth(
      `${API_BASE_URL}/api/assignments/batches/${encodeURIComponent(batchId)}/download-excel${qs}`,
      opts?.fallbackName ?? "Personalisation_Bank.xlsx"
    );
  },

  downloadItemDocx: (batchId: string, itemId: string, opts?: { version?: number; fallbackName?: string }) => {
    const qs = opts?.version ? `?version=${encodeURIComponent(String(opts.version))}` : "";
    return questionPaperApi._downloadWithAuth(
      `${API_BASE_URL}/api/assignments/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(itemId)}/docx${qs}`,
      opts?.fallbackName ?? "Student_Assignment.docx"
    );
  },

  downloadItemPdf: (batchId: string, itemId: string, opts?: { version?: number; fallbackName?: string }) => {
    const qs = opts?.version ? `?version=${encodeURIComponent(String(opts.version))}` : "";
    return questionPaperApi._downloadWithAuth(
      `${API_BASE_URL}/api/assignments/batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(itemId)}/pdf${qs}`,
      opts?.fallbackName ?? "Student_Assignment.pdf"
    );
  },
};
