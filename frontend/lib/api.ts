// Typed API client for the Meridian Ops backend.
// TEACHING POINT: one place owns the base URL, the bearer token, request IDs and
// error normalisation. Pages never call fetch() directly.

import type {
  AgentMessage,
  AgentsResponse,
  ApprovalRequest,
  AuditLog,
  Company,
  CompanyDetail,
  DashboardSummary,
  Document,
  DocumentDetail,
  DocumentKind,
  Email,
  FailureKind,
  Folder,
  Lead,
  LeadDetail,
  McpTool,
  Meeting,
  MemoryResponse,
  Opportunity,
  Paginated,
  ReadyResponse,
  Role,
  SettingsResponse,
  SimulateTemplate,
  Slot,
  Task,
  User,
  WorkflowEvent,
  WorkflowRun,
  WorkflowRunSummary,
} from "./types";

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8002").replace(/\/$/, "");
export const API_PREFIX = "/api/v1";
export const DEMO_MODE = (process.env.NEXT_PUBLIC_DEMO_MODE ?? "true") !== "false";

const TOKEN_KEY = "meridian.token";
const USER_KEY = "meridian.user";

export class ApiError extends Error {
  status: number;
  requestId: string | null;
  constructor(message: string, status: number, requestId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requestId = requestId;
  }
}

export class NetworkError extends Error {
  constructor(message = `Backend unreachable at ${API_BASE_URL}`) {
    super(message);
    this.name = "NetworkError";
  }
}

// ---- token storage (browser only) ----
export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setSession(token: string, user: User) {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
    window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch {
    /* storage unavailable (private mode) */
  }
}

export function getStoredUser(): User | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

export function clearSession() {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
  } catch {
    /* ignore */
  }
}

/** Build a query string, skipping empty values. Exported for tests. */
export function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") return;
    search.set(key, String(value));
  });
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

/** Normalise any error payload from FastAPI ({detail: string | [{msg}]}) into a message. */
export function extractErrorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") return fallback;
  const detail = (payload as { detail?: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : null))
      .filter(Boolean);
    if (msgs.length) return msgs.join("; ");
  }
  return fallback;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  auth?: boolean;
  prefix?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, prefix = true } = options;
  const url = `${API_BASE_URL}${prefix ? API_PREFIX : ""}${path}`;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = auth ? getToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new NetworkError();
  }

  const requestId = response.headers.get("x-request-id");

  if (response.status === 401 && auth && typeof window !== "undefined") {
    clearSession();
    if (!window.location.pathname.startsWith("/login")) {
      window.location.href = "/login?reason=expired";
    }
  }

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      /* non-json error body */
    }
    throw new ApiError(extractErrorMessage(payload, `${response.status} ${response.statusText}`), response.status, requestId);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

// ---- health ----
export const health = {
  ready: () => request<ReadyResponse>("/health/ready", { auth: false, prefix: false }),
  basic: () => request<{ status: string; version?: string }>("/health", { auth: false, prefix: false }),
};

// ---- auth ----
export const auth = {
  demoLogin: (email: string, role: Role) =>
    request<{ access_token: string; token_type: string; user: User }>("/auth/demo-login", {
      method: "POST",
      body: { email, role },
      auth: false,
    }),
  me: () => request<User>("/auth/me"),
};

// ---- dashboard ----
export const dashboard = {
  summary: () => request<DashboardSummary>("/dashboard/summary"),
};

// ---- inbox ----
export const inbox = {
  list: (params: { folder?: Folder; search?: string } = {}) => request<Email[]>(`/inbox${buildQuery(params)}`),
  get: (id: string) => request<Email>(`/inbox/${id}`),
  process: (id: string) =>
    request<{ workflow_run_id: string; lead_id: string; status: string }>(`/inbox/${id}/process`, { method: "POST" }),
  simulate: (template: SimulateTemplate, custom?: { from_email: string; from_name: string; company: string; subject: string; body: string }) =>
    request<Email>("/inbox/simulate", { method: "POST", body: { template, custom } }),
};

// ---- leads / crm ----
export interface LeadFilters {
  status?: string;
  search?: string;
  page?: number;
  page_size?: number;
}

export const leads = {
  list: (filters: LeadFilters = {}) => request<Paginated<Lead>>(`/leads${buildQuery({ ...filters })}`),
  get: (id: string) => request<LeadDetail>(`/leads/${id}`),
  update: (id: string, data: { status?: string; owner?: string; notes?: string }) =>
    request<Lead>(`/leads/${id}`, { method: "PATCH", body: data }),
};

export const companies = {
  list: (search?: string) => request<Company[]>(`/companies${buildQuery({ search })}`),
  get: (id: string) => request<CompanyDetail>(`/companies/${id}`),
};

export const opportunities = {
  list: (stage?: string) => request<Opportunity[]>(`/opportunities${buildQuery({ stage })}`),
  update: (id: string, data: { stage?: string; amount?: number }) =>
    request<Opportunity | { approval_request_id: string }>(`/opportunities/${id}`, { method: "PATCH", body: data }),
};

// ---- workflows ----
export const workflows = {
  list: (params: { status?: string; page?: number; page_size?: number } = {}) =>
    request<Paginated<WorkflowRunSummary>>(`/workflows${buildQuery(params)}`),
  get: (id: string) => request<WorkflowRun>(`/workflows/${id}`),
  events: (id: string) => request<WorkflowEvent[]>(`/workflows/${id}/events`),
  messages: (id: string) => request<AgentMessage[]>(`/workflows/${id}/messages`),
  resume: (id: string) => request<WorkflowRun>(`/workflows/${id}/resume`, { method: "POST" }),
  cancel: (id: string) => request<WorkflowRun>(`/workflows/${id}/cancel`, { method: "POST" }),
  simulateFailure: (lead_id: string, failure: FailureKind) =>
    request<{ workflow_run_id: string }>("/workflows/simulate-failure", { method: "POST", body: { lead_id, failure } }),
};

// ---- approvals ----
export const approvals = {
  list: (status?: string) => request<ApprovalRequest[]>(`/approvals${buildQuery({ status })}`),
  get: (id: string) => request<ApprovalRequest>(`/approvals/${id}`),
  approve: (id: string, data: { note?: string; edited_reply?: { subject: string; body: string } } = {}) =>
    request<{ approval: ApprovalRequest; workflow: WorkflowRun }>(`/approvals/${id}/approve`, { method: "POST", body: data }),
  reject: (id: string, note?: string) =>
    request<{ approval: ApprovalRequest; workflow: WorkflowRun }>(`/approvals/${id}/reject`, { method: "POST", body: { note } }),
};

// ---- calendar / tasks / documents ----
export const calendar = {
  slots: (params: { from?: string; to?: string; duration_minutes?: number } = {}) =>
    request<{ slots: Slot[] }>(`/calendar/slots${buildQuery(params)}`),
  meetings: (params: { from?: string; to?: string } = {}) => request<Meeting[]>(`/calendar/meetings${buildQuery(params)}`),
  create: (data: { lead_id: string; start: string; end: string; title: string; attendees: string[] }) =>
    request<Meeting | { approval_request_id: string }>("/calendar/meetings", { method: "POST", body: data }),
};

export const tasks = {
  list: (params: { status?: string; due_before?: string } = {}) => request<Task[]>(`/tasks${buildQuery(params)}`),
  update: (id: string, data: { status?: string; due_at?: string }) => request<Task>(`/tasks/${id}`, { method: "PATCH", body: data }),
};

export const documents = {
  list: (params: { lead_id?: string; kind?: string } = {}) => request<Document[]>(`/documents${buildQuery(params)}`),
  get: (id: string) => request<DocumentDetail>(`/documents/${id}`),
  generate: (lead_id: string, kind: DocumentKind) =>
    request<Document>("/documents/generate", { method: "POST", body: { lead_id, kind } }),
};

// ---- agents / audit / settings / memory ----
export const agents = {
  overview: () => request<AgentsResponse>("/agents"),
};

export const audit = {
  list: (params: { page?: number; page_size?: number; actor?: string; action?: string } = {}) =>
    request<{ items: AuditLog[]; total: number }>(`/audit${buildQuery(params)}`),
};

export const settingsApi = {
  get: () => request<SettingsResponse>("/settings"),
  mcpTools: () => request<{ tools: McpTool[] }>("/mcp/tools"),
};

export const memory = {
  get: (params: { company_id?: string; scope?: string } = {}) => request<MemoryResponse>(`/memory${buildQuery(params)}`),
};

export const api = {
  health,
  auth,
  dashboard,
  inbox,
  leads,
  companies,
  opportunities,
  workflows,
  approvals,
  calendar,
  tasks,
  documents,
  agents,
  audit,
  settings: settingsApi,
  memory,
};

export default api;
