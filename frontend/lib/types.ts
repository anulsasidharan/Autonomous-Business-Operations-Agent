// Types mirroring ../docs/API_CONTRACT.md (Project 3 - Autonomous Business Operations Agent).

export type Role = "admin" | "operator" | "viewer";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page?: number;
  page_size?: number;
}

export interface HealthCheck {
  status: "ok" | "error";
  // Usually a short string, but some checks (e.g. "llm") return a structured object.
  detail?: string | Record<string, unknown>;
}

export interface ReadyResponse {
  status: "ready" | "degraded";
  checks: Record<string, HealthCheck | Record<string, HealthCheck>>;
}

// ---- inbox ----
export type EmailClassification = "sales_inquiry" | "support" | "partnership" | "spam" | "other";
export type Folder = "inbox" | "processed" | "all";

export interface Email {
  id: string;
  message_id: string;
  from_email: string;
  from_name: string;
  to_email: string;
  subject: string;
  body: string;
  received_at: string;
  folder: string;
  classification: EmailClassification | null;
  processed: boolean;
  injection_flagged: boolean;
  lead_id?: string | null;
  workflow_run_id?: string | null;
}

export type SimulateTemplate = "enterprise_inquiry" | "smb_pricing" | "support_misrouted" | "partnership" | "spam" | "custom";

// ---- CRM ----
export type LeadStatus = "new" | "researching" | "qualified" | "disqualified" | "contacted" | "meeting_booked" | "won" | "lost";
export type Fit = "high" | "medium" | "low";

export interface Lead {
  id: string;
  contact_id: string;
  company_id: string;
  company_name: string;
  contact_name: string;
  contact_email: string;
  source: "email" | "web_form" | "referral" | "manual";
  status: LeadStatus;
  score: number | null;
  fit: Fit | null;
  estimated_value: number | null;
  owner?: string | null;
  created_at: string;
  updated_at: string;
  workflow_run_id?: string | null;
}

export interface Company {
  id: string;
  name: string;
  domain: string;
  industry: string;
  size_band: "1-10" | "11-50" | "51-200" | "201-1000" | "1000+";
  region: string;
  website: string;
  is_existing_customer: boolean;
  crm_id: string;
  created_at: string;
}

export interface Contact {
  id: string;
  company_id: string;
  name: string;
  email: string;
  title: string;
  phone?: string | null;
  crm_id: string;
}

export type OpportunityStage = "discovery" | "proposal" | "negotiation" | "closed_won" | "closed_lost";

export interface Opportunity {
  id: string;
  company_id: string;
  name: string;
  stage: OpportunityStage;
  amount: number;
  close_date?: string | null;
  owner: string;
  created_at: string;
}

export interface Activity {
  id: string;
  company_id: string;
  contact_id?: string | null;
  type: "email" | "call" | "meeting" | "note" | "crm_update" | "task";
  summary: string;
  occurred_at: string;
  actor: "human" | "agent";
}

export interface CompanyResearch {
  company_name: string;
  summary: string;
  industry: string;
  employee_estimate: string | number;
  tech_signals: string[];
  recent_news: { title: string; date: string; snippet: string }[];
  fit_notes: string[];
  sources: { title: string; url: string }[];
  provider: "mock" | "web";
}

export type NextStep = "send_reply" | "book_meeting" | "nurture" | "route_to_support" | "ignore";

export interface Qualification {
  score: number;
  fit: Fit;
  budget: "unknown" | "low" | "medium" | "high";
  authority: boolean;
  need: string;
  timeline: string;
  reasons: string[];
  recommended_next_step: NextStep;
}

export interface DraftReply {
  subject: string;
  body: string;
  tone: string;
  products_referenced: string[];
  citations: { title: string; snippet: string }[];
  requires_approval: boolean;
}

export interface MemoryItem {
  id: string;
  scope: "working" | "semantic" | "episodic" | "long_term";
  company_id?: string | null;
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface CompanyDetail extends Company {
  contacts: Contact[];
  leads: Lead[];
  opportunities: Opportunity[];
  activities: Activity[];
  memory: MemoryItem[];
}

// ---- workflows ----
export type StepName =
  | "lead_received"
  | "understand_inquiry"
  | "research_company"
  | "knowledge_lookup"
  | "crm_check"
  | "qualify_lead"
  | "draft_response"
  | "approval"
  | "crm_update"
  | "create_follow_up"
  | "schedule_meeting"
  | "memory_update"
  | "completed";

export type WorkflowStatus = "running" | "waiting_for_approval" | "completed" | "failed" | "cancelled" | "needs_intervention";
export type StepStatus = "pending" | "running" | "completed" | "waiting" | "failed" | "skipped";

export interface WorkflowStep {
  name: StepName;
  label: string;
  status: StepStatus;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  agent: string | null;
  summary: string | null;
}

export interface AgentMessage {
  id: string;
  workflow_run_id: string;
  from_agent: string;
  to_agent: string;
  task: string;
  context: Record<string, unknown>;
  result: Record<string, unknown> | null;
  created_at: string;
}

export interface WorkflowEvent {
  id: string;
  workflow_run_id: string;
  event_type:
    | "step_started"
    | "step_completed"
    | "tool_called"
    | "llm_called"
    | "agent_message"
    | "approval_requested"
    | "approval_resolved"
    | "retry"
    | "fallback"
    | "error"
    | "workflow_completed";
  step: string | null;
  tool?: string | null;
  message: string;
  duration_ms: number | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface WorkflowRunSummary {
  id: string;
  lead_id: string;
  company_name: string;
  status: WorkflowStatus;
  current_step: StepName | null;
  started_at: string;
  updated_at: string;
  finished_at?: string | null;
  duration_ms?: number | null;
}

export type ApprovalStatus = "not_required" | "pending" | "approved" | "rejected";

export interface WorkflowRun extends WorkflowRunSummary {
  steps: WorkflowStep[];
  working_memory: { current_task: string; current_step: StepName; data: Record<string, unknown> } | null;
  qualification: Qualification | null;
  research: CompanyResearch | null;
  crm_snapshot: { company?: Company | null; contacts: Contact[]; opportunities: Opportunity[]; activities: Activity[] } | null;
  knowledge_evidence: { id: string; title: string; snippet: string; score: number }[];
  drafted_reply: DraftReply | null;
  approval_request_id: string | null;
  approval_status: ApprovalStatus;
  crm_updates: { entity: string; crm_id: string; changes: Record<string, unknown>; status: string }[];
  follow_up_task_id: string | null;
  meeting_id: string | null;
  agent_messages: AgentMessage[];
  retries: { step: string; attempt: number; error: string; outcome: "retried" | "fallback" | "manual" }[];
  errors: string[];
  token_usage: TokenUsage;
}

export type FailureKind = "crm_unavailable" | "calendar_failure" | "tool_timeout" | "llm_error" | "bad_input";

// ---- approvals ----
export type ApprovalActionType = "send_email" | "crm_update" | "create_meeting" | "send_proposal" | "high_value_lead";

export interface ApprovalRequest {
  id: string;
  workflow_run_id: string;
  lead_id: string;
  company_name: string;
  action_type: ApprovalActionType;
  summary: string;
  payload: Record<string, unknown>;
  risk_level: "low" | "medium" | "high";
  status: "pending" | "approved" | "rejected";
  requested_by: "agent";
  created_at: string;
  decided_at?: string | null;
  decided_by?: string | null;
  decision_note?: string | null;
}

// ---- calendar / tasks / documents ----
export interface Meeting {
  id: string;
  lead_id?: string | null;
  company_id?: string | null;
  title: string;
  start: string;
  end: string;
  attendees: string[];
  location: "video" | "phone" | "onsite";
  status: "proposed" | "confirmed" | "cancelled";
  provider: "mock" | "google" | "microsoft";
  external_id?: string | null;
}

export interface Slot {
  start: string;
  end: string;
}

export interface Task {
  id: string;
  lead_id?: string | null;
  company_id?: string | null;
  title: string;
  description: string;
  due_at: string;
  status: "open" | "done" | "cancelled";
  owner: string;
  created_by: "agent" | "human";
  kind: "follow_up" | "call" | "email" | "review";
}

export type DocumentKind = "proposal" | "meeting_summary" | "sales_brief" | "follow_up";

export interface Document {
  id: string;
  lead_id?: string | null;
  company_id?: string | null;
  kind: DocumentKind;
  title: string;
  content_preview: string;
  created_by: "agent" | "human";
  created_at: string;
  storage_path?: string | null;
}

export interface DocumentDetail extends Document {
  content: string;
}

export interface LeadDetail extends Lead {
  company: Company;
  contact: Contact;
  email?: Email | null;
  qualification: Qualification | null;
  research: CompanyResearch | null;
  crm_history: Activity[];
  drafted_reply: DraftReply | null;
  documents: Document[];
  tasks: Task[];
  meetings: Meeting[];
  workflow: WorkflowRun | null;
}

// ---- dashboard ----
export interface AgentAction {
  id: string;
  agent: string;
  action: string;
  summary?: string;
  message?: string;
  workflow_run_id?: string | null;
  lead_id?: string | null;
  status?: string;
  created_at: string;
}

export interface DashboardSummary {
  new_leads: number;
  leads_qualified_this_week: number;
  workflows_running: number;
  workflows_waiting_approval: number;
  pending_approvals: number;
  meetings_this_week: number;
  tasks_due: number;
  pipeline_value: number;
  funnel: Record<"new" | "researched" | "qualified" | "contacted" | "meeting_booked" | "won" | "lost", number>;
  recent_workflows: WorkflowRunSummary[];
  recent_actions: AgentAction[];
}

// ---- agents / audit / settings ----
export interface AgentInfo {
  name: string;
  role: string;
  description: string;
  tools: string[];
  last_run_at?: string | null;
  runs: number;
  avg_duration_ms: number;
}

export interface AgentsResponse {
  agents: AgentInfo[];
  graph: { nodes: { id: string; label: string }[]; edges: { source: string; target: string; label?: string }[] };
  recent_runs: WorkflowRunSummary[];
  stats: {
    runs_total: number;
    runs_completed: number;
    runs_failed: number;
    avg_duration_ms: number;
    total_tokens: number;
    total_estimated_cost_usd: number;
  };
}

export interface AuditLog {
  id: string;
  actor: string;
  actor_type: "user" | "agent" | "system";
  action: string;
  resource_type: string;
  resource_id: string;
  details: Record<string, unknown>;
  request_id: string;
  created_at: string;
}

export interface SettingsResponse {
  demo_mode: boolean;
  environment: string;
  llm: {
    llm_provider: string;
    llm_model: string;
    embedding_provider: string;
    embedding_model: string;
    api_key_configured: boolean;
    tracing: boolean;
  };
  vector_store: string;
  redis: "real" | "fake";
  database: "sqlite" | "postgres";
  integrations: { crm: string; email: string; calendar: string; research: string };
  approval_policy: { send_email: boolean; crm_update: boolean; create_meeting: boolean; high_value_threshold: number };
}

export interface McpTool {
  name: string;
  description: string;
  requires_approval: boolean;
}

export interface MemoryResponse {
  working: Record<string, unknown> | null;
  semantic: MemoryItem[];
  episodic: MemoryItem[];
  long_term: MemoryItem[];
}
