import type {
  AnalyticsSummaryResponse,
  AuthUser,
  CourseCatalog,
  PipelineJobSummary,
  ReportLogRow,
  ReviewFindingsResponse,
  ReviewQueueResponse,
  SalesRep,
  SheetResponse,
  TranscriptsResponse,
} from "../types";

const TOKEN_STORAGE_KEY = "accredian-qa-token";
const API_BASE = ((import.meta as any).env?.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

function authHeaders(extra?: HeadersInit): HeadersInit {
  const token = getAuthToken();
  return {
    ...(extra || {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (typeof data?.message === "string") return data.message;
  } catch {
    // ignore json parse failure
  }
  return `Request failed (${res.status})`;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(url), {
    ...init,
    headers: authHeaders(init?.headers),
  });
  if (!res.ok) {
    throw new Error(await parseError(res));
  }
  return res.json() as Promise<T>;
}

export const api = {
  login: async (email: string, password: string) => {
    const res = await fetchJson<{ token: string; user: AuthUser }>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    setAuthToken(res.token);
    return res;
  },

  me: () => fetchJson<{ user: AuthUser }>("/api/auth/me"),

  logout: async () => {
    try {
      await fetch(apiUrl("/api/auth/logout"), { method: "POST", headers: authHeaders() });
    } catch {
      // ignore network error during logout
    } finally {
      setAuthToken(null);
    }
  },
  getSalesReps: () => fetchJson<{ reps: SalesRep[] }>("/api/config/reps"),

  upsertSalesRep: (payload: {
    name: string;
    rep_id: string;
    original_rep_id?: string;
    original_name?: string;
  }) =>
    fetchJson<{ reps: SalesRep[] }>("/api/config/reps", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteSalesRep: (params: { rep_id?: string; name?: string }) => {
    const q = new URLSearchParams();
    if (params.rep_id) q.set("rep_id", params.rep_id);
    if (params.name) q.set("name", params.name);
    return fetchJson<{ reps: SalesRep[] }>(`/api/config/reps?${q.toString()}`, {
      method: "DELETE",
    });
  },

  getAdminActivity: (params?: {
    user_email?: string;
    date_from?: string;
    date_to?: string;
  }) => {
    const q = new URLSearchParams();
    if (params?.user_email && params.user_email !== "all")
      q.set("user_email", params.user_email);
    if (params?.date_from) q.set("date_from", params.date_from);
    if (params?.date_to) q.set("date_to", params.date_to);
    const qs = q.toString();
    return fetchJson<{ users: any[]; daily_counts: any[]; recent_runs: any[] }>(
      `/api/admin/activity${qs ? `?${qs}` : ""}`
    );
  },

  getDomains: () => fetchJson<{ domains: string[] }>("/api/config/domains"),

  getCatalog: () => fetchJson<{ catalog: CourseCatalog }>("/api/catalog"),

  getSheetRecordings: (sheetUrl?: string) => {
    const params = sheetUrl ? `?sheet_url=${encodeURIComponent(sheetUrl)}` : "";
    return fetchJson<SheetResponse>(`/api/sheet/recordings${params}`);
  },

  runPipeline: async (formData: FormData) => {
    const res = await fetch(apiUrl("/api/pipeline/run"), {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });
    if (!res.ok) {
      throw new Error(await parseError(res));
    }
    return res.json() as Promise<{
      pipeline_id: string;
      status: string;
      current_step: string;
      warning?: string | null;
    }>;
  },

  getPipelineJob: (pipelineId: string) =>
    fetchJson<PipelineJobSummary>(`/api/pipeline/job/${encodeURIComponent(pipelineId)}`),

  stopPipelineJob: (pipelineId: string) =>
    fetchJson<{ status: string; current_step: string; message: string }>(
      `/api/pipeline/job/${encodeURIComponent(pipelineId)}/stop`,
      { method: "POST" }
    ),

  deletePipelineJob: (pipelineId: string) =>
    fetchJson<{ status: string; pipeline_id: string }>(
      `/api/pipeline/job/${encodeURIComponent(pipelineId)}`,
      { method: "DELETE" }
    ),

  deleteReportLog: (logId: string) =>
    fetchJson<{ status: string; id: string }>(
      `/api/report-logs/${encodeURIComponent(logId)}`,
      { method: "DELETE" }
    ),

  getReportHtml: async (pipelineId: string): Promise<string> => {
    const res = await fetch(apiUrl(`/api/pipeline/job/${encodeURIComponent(pipelineId)}/report-html`));
    if (!res.ok) {
      throw new Error(await parseError(res));
    }
    return res.text();
  },

  getReportDownloadUrl: (pipelineId: string) =>
    apiUrl(`/api/pipeline/job/${encodeURIComponent(pipelineId)}/report-html?download=true`),

  getTranscripts: (pipelineId: string) =>
    fetchJson<TranscriptsResponse>(`/api/pipeline/job/${encodeURIComponent(pipelineId)}/transcripts`),

  getAudioUrl: (pipelineId: string) =>
    apiUrl(`/api/pipeline/job/${encodeURIComponent(pipelineId)}/audio`),

  getReviewQueue: (includeLegacy = false) =>
    fetchJson<ReviewQueueResponse>(`/api/review/queue?include_legacy=${includeLegacy}`),

  getReviewFindings: (pipelineId: string) =>
    fetchJson<ReviewFindingsResponse>(`/api/review/${encodeURIComponent(pipelineId)}/findings`),

  submitReview: (
    pipelineId: string,
    payload: {
      reviewer_id: string;
      reviews: {
        finding_id: string;
        action: "confirm" | "change" | "dismiss";
        new_severity?: string;
        override_reason?: string;
      }[];
    }
  ) =>
    fetchJson<{ result: unknown; status: string }>(
      `/api/review/${encodeURIComponent(pipelineId)}/submit`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  getReportLogs: (params: {
    search?: string;
    review_status?: string;
    domain?: string;
    limit?: number;
  }) => {
    const q = new URLSearchParams();
    if (params.search) q.set("search", params.search);
    if (params.review_status && params.review_status !== "ALL")
      q.set("review_status", params.review_status);
    if (params.domain && params.domain !== "ALL") q.set("domain", params.domain);
    if (params.limit) q.set("limit", String(params.limit));
    return fetchJson<{ logs: ReportLogRow[] }>(`/api/report-logs?${q.toString()}`);
  },

  getLogDownloadUrl: (logId: string, type: "html" | "cleaned_vtt" | "initial_stt" | "audio") =>
    apiUrl(`/api/report-logs/${encodeURIComponent(logId)}/download/${type}`),

  openReportLog: (logId: string) =>
    fetchJson<{ pipeline_id: string; report_log_id: string; html_ready: boolean }>(
      `/api/report-logs/${encodeURIComponent(logId)}/open`,
      { method: "POST" }
    ),

  getAnalyticsSummary: (domain = "ALL") => {
    const q = domain && domain !== "ALL" ? `?domain=${encodeURIComponent(domain)}` : "";
    return fetchJson<AnalyticsSummaryResponse>(`/api/analytics/summary${q}`);
  },

  getRepAnalysisCount: (params: {
    rep_id: string;
    start_date: string;
    num_weeks: number;
  }) => {
    const q = new URLSearchParams({
      rep_id: params.rep_id,
      start_date: params.start_date,
      num_weeks: String(params.num_weeks),
    });
    return fetchJson<{ selected_count: number; previous_count: number }>(
      `/api/rep-analysis/count?${q.toString()}`
    );
  },

  runRepAnalysisByRep: (payload: {
    rep_id: string;
    rep_name: string;
    start_date: string;
    num_weeks: number;
  }) =>
    fetchJson<any>("/api/rep-analysis/by-rep", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  runRepAnalysisByRepWithUploads: async (payload: {
    rep_id: string;
    rep_name: string;
    start_date: string;
    num_weeks: number;
    files: File[];
  }) => {
    const fd = new FormData();
    fd.append("rep_id", payload.rep_id);
    fd.append("rep_name", payload.rep_name);
    fd.append("start_date", payload.start_date);
    fd.append("num_weeks", String(payload.num_weeks));
    for (const f of payload.files) {
      fd.append("files", f);
    }
    const res = await fetch(apiUrl("/api/rep-analysis/by-rep-with-uploads"), {
      method: "POST",
      headers: authHeaders(),
      body: fd,
    });
    if (!res.ok) {
      throw new Error(await parseError(res));
    }
    return res.json() as Promise<any>;
  },

  runRepAnalysisFromUploads: async (files: File[]) => {
    const fd = new FormData();
    for (const f of files) {
      fd.append("files", f);
    }
    const res = await fetch(apiUrl("/api/rep-analysis/from-uploads"), {
      method: "POST",
      headers: authHeaders(),
      body: fd,
    });
    if (!res.ok) {
      throw new Error(await parseError(res));
    }
    return res.json() as Promise<any>;
  },

  downloadRepAnalysisPdf: async (report: unknown, repName: string) => {
    const res = await fetch(apiUrl("/api/rep-analysis/pdf"), {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(report),
    });
    if (!res.ok) {
      throw new Error(await parseError(res));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const slug = (repName || "Sales_Rep").replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || "Sales_Rep";
    a.href = url;
    a.download = `${slug}_Sales_Rep_Analysis.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  getRepAnalysisClip: async (params: { id: string; start: number; end: number }) => {
    const q = new URLSearchParams({
      id: params.id,
      start: String(Math.max(0, Math.floor(params.start))),
      end: String(Math.max(1, Math.ceil(params.end))),
    });
    const res = await fetch(apiUrl(`/api/rep-analysis/clip?${q.toString()}`), {
      headers: authHeaders(),
    });
    if (!res.ok) {
      throw new Error(await parseError(res));
    }
    const offset = Number(res.headers.get("X-Clip-Offset") || "0");
    const blob = await res.blob();
    return { blob, offset: Number.isFinite(offset) ? offset : 0 };
  },
};

export function triggerTextDownload(content: string, filename: string, mime = "text/plain") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
