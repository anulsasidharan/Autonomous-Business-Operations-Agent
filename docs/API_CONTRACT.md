# Project 3 – Backend API Contract (v1)

Base URL `http://localhost:8002` (env `NEXT_PUBLIC_API_URL`). Prefix `/api/v1` except health. Auth: bearer JWT
(demo login when `DEMO_MODE=true`). Every response carries `X-Request-ID`. Errors `{ "detail": string }`.

## Health
`GET /health`, `GET /health/live`, `GET /health/ready` → `{status, checks:{database, redis, vector_store, llm, integrations:{crm, email, calendar}}}`

## Auth
`POST /auth/demo-login {email?, role?: "admin"|"operator"|"viewer"}` → `{access_token, token_type, user}`; `GET /auth/me`
`User = { id, email, full_name, role }`

## Dashboard
`GET /dashboard/summary` → `{ new_leads, leads_qualified_this_week, workflows_running, workflows_waiting_approval, pending_approvals, meetings_this_week, tasks_due, pipeline_value, funnel: {new, researched, qualified, contacted, meeting_booked, won, lost}, recent_workflows: WorkflowRunSummary[], recent_actions: AgentAction[] }`

## Inbox (demo email)
| GET `/inbox?folder=inbox|processed|all&search=` → `Email[]` |
| GET `/inbox/{id}` → `Email & { lead_id?, workflow_run_id? }` |
| POST `/inbox/{id}/process` → starts the lead workflow from this email → `{ workflow_run_id, lead_id, status:"running" }` |
| POST `/inbox/simulate` (demo) body `{ template: "enterprise_inquiry"|"smb_pricing"|"support_misrouted"|"partnership"|"spam"|"custom", custom?: {from_email, from_name, company, subject, body} }` → `Email` (creates a new demo email) |

`Email = { id, message_id, from_email, from_name, to_email, subject, body, received_at, folder, classification: "sales_inquiry"|"support"|"partnership"|"spam"|"other"|null, processed: boolean, injection_flagged: boolean }`

## Leads / CRM
| GET `/leads?status=&search=&page=&page_size=` → `{ items: Lead[], total }` |
| GET `/leads/{id}` → `LeadDetail` |
| PATCH `/leads/{id}` `{ status?, owner?, notes? }` |
| GET `/companies?search=` → `Company[]`; GET `/companies/{id}` → `Company & { contacts: Contact[], leads: Lead[], opportunities: Opportunity[], activities: Activity[], memory: MemoryItem[] }` |
| GET `/opportunities?stage=` → `Opportunity[]`; PATCH `/opportunities/{id}` `{stage?, amount?}` (approval gate: creates approval_request unless demo auto) |

```ts
Lead = { id, contact_id, company_id, company_name, contact_name, contact_email, source:"email"|"web_form"|"referral"|"manual", status:"new"|"researching"|"qualified"|"disqualified"|"contacted"|"meeting_booked"|"won"|"lost", score:number|null, fit:"high"|"medium"|"low"|null, estimated_value:number|null, owner?, created_at, updated_at, workflow_run_id?: string }
LeadDetail = Lead & { company: Company, contact: Contact, email?: Email, qualification: Qualification|null, research: CompanyResearch|null, crm_history: Activity[], drafted_reply: DraftReply|null, documents: Document[], tasks: Task[], meetings: Meeting[], workflow: WorkflowRun|null }
Company = { id, name, domain, industry, size_band:"1-10"|"11-50"|"51-200"|"201-1000"|"1000+", region, website, is_existing_customer: boolean, crm_id, created_at }
Contact = { id, company_id, name, email, title, phone?, crm_id }
Opportunity = { id, company_id, name, stage:"discovery"|"proposal"|"negotiation"|"closed_won"|"closed_lost", amount, close_date?, owner, created_at }
Activity = { id, company_id, contact_id?, type:"email"|"call"|"meeting"|"note"|"crm_update"|"task", summary, occurred_at, actor: "human"|"agent" }
CompanyResearch = { company_name, summary, industry, employee_estimate, tech_signals: string[], recent_news: {title, date, snippet}[], fit_notes: string[], sources: {title,url}[], provider: "mock"|"web" }
Qualification = { score: number, fit:"high"|"medium"|"low", budget:"unknown"|"low"|"medium"|"high", authority:boolean, need: string, timeline: string, reasons: string[], recommended_next_step: "send_reply"|"book_meeting"|"nurture"|"route_to_support"|"ignore" }
DraftReply = { subject, body, tone, products_referenced: string[], citations: {title, snippet}[], requires_approval: boolean }
```

## Workflows (durable, resumable)
| GET `/workflows?status=&page=` → `{ items: WorkflowRunSummary[], total }` |
| GET `/workflows/{id}` → `WorkflowRun` |
| GET `/workflows/{id}/events` → `WorkflowEvent[]` |
| GET `/workflows/{id}/messages` → `AgentMessage[]` (agent-to-agent structured messages) |
| POST `/workflows/{id}/resume` (after failure/manual intervention) → `WorkflowRun` |
| POST `/workflows/{id}/cancel` → `WorkflowRun` |
| POST `/workflows/simulate-failure` (demo only) body `{ lead_id, failure: "crm_unavailable"|"calendar_failure"|"tool_timeout"|"llm_error"|"bad_input" }` → `{ workflow_run_id }` (runs workflow with a fault injected to demonstrate retry/fallback/manual intervention) |

```ts
type StepName = "lead_received"|"understand_inquiry"|"research_company"|"knowledge_lookup"|"crm_check"|"qualify_lead"|"draft_response"|"approval"|"crm_update"|"create_follow_up"|"schedule_meeting"|"memory_update"|"completed";
WorkflowRunSummary = { id, lead_id, company_name, status:"running"|"waiting_for_approval"|"completed"|"failed"|"cancelled"|"needs_intervention", current_step: StepName|null, started_at, updated_at, finished_at?, duration_ms? }
WorkflowRun = WorkflowRunSummary & {
  steps: WorkflowStep[],                     // ordered, one per StepName with status
  working_memory: { current_task: string, current_step: StepName, data: object },
  qualification: Qualification|null, research: CompanyResearch|null, crm_snapshot: { company?: Company, contacts: Contact[], opportunities: Opportunity[], activities: Activity[] }|null,
  knowledge_evidence: {id,title,snippet,score}[],
  drafted_reply: DraftReply|null,
  approval_request_id: string|null, approval_status:"not_required"|"pending"|"approved"|"rejected",
  crm_updates: {entity, crm_id, changes: object, status}[],
  follow_up_task_id: string|null, meeting_id: string|null,
  agent_messages: AgentMessage[],
  retries: {step, attempt, error, outcome:"retried"|"fallback"|"manual"}[],
  errors: string[],
  token_usage: { prompt_tokens, completion_tokens, total_tokens, estimated_cost_usd }
}
WorkflowStep = { name: StepName, label: string, status:"pending"|"running"|"completed"|"waiting"|"failed"|"skipped", started_at?, finished_at?, duration_ms?, agent: string|null, summary: string|null }
AgentMessage = { id, workflow_run_id, from_agent, to_agent, task, context: object, result: object|null, created_at }
WorkflowEvent = { id, workflow_run_id, event_type:"step_started"|"step_completed"|"tool_called"|"llm_called"|"agent_message"|"approval_requested"|"approval_resolved"|"retry"|"fallback"|"error"|"workflow_completed", step, tool?, message, duration_ms, payload, created_at }
```

## Approvals
| GET `/approvals?status=pending` → `ApprovalRequest[]`; GET `/approvals/{id}` |
| POST `/approvals/{id}/approve` `{ note?, edited_reply?: {subject, body} }` → `{ approval, workflow: WorkflowRun }` (resumes LangGraph via checkpointer) |
| POST `/approvals/{id}/reject` `{ note? }` → `{ approval, workflow }` |

`ApprovalRequest = { id, workflow_run_id, lead_id, company_name, action_type:"send_email"|"crm_update"|"create_meeting"|"send_proposal"|"high_value_lead", summary, payload: object (e.g. the draft reply), risk_level, status:"pending"|"approved"|"rejected", requested_by:"agent", created_at, decided_at?, decided_by?, decision_note? }`

## Calendar / Tasks / Documents
| GET `/calendar/slots?from=&to=&duration_minutes=30` → `{ slots: {start,end}[] }` |
| GET `/calendar/meetings?from=&to=` → `Meeting[]`; POST `/calendar/meetings` `{ lead_id, start, end, title, attendees: string[] }` → `Meeting` (approval gate unless demo auto-approve setting) |
| GET `/tasks?status=&due_before=` → `Task[]`; PATCH `/tasks/{id}` `{status?, due_at?}` |
| GET `/documents?lead_id=&kind=` → `Document[]`; GET `/documents/{id}` → `Document & {content}`; POST `/documents/generate` `{ lead_id, kind:"proposal"|"meeting_summary"|"sales_brief"|"follow_up" }` → `Document` |

```ts
Meeting = { id, lead_id?, company_id?, title, start, end, attendees: string[], location:"video"|"phone"|"onsite", status:"proposed"|"confirmed"|"cancelled", provider:"mock"|"google"|"microsoft", external_id? }
Task = { id, lead_id?, company_id?, title, description, due_at, status:"open"|"done"|"cancelled", owner, created_by:"agent"|"human", kind:"follow_up"|"call"|"email"|"review" }
Document = { id, lead_id?, company_id?, kind, title, content_preview, created_by:"agent"|"human", created_at, storage_path? }
```

## Agents / Audit / Settings / Memory
`GET /agents` → `{ agents: AgentInfo[], graph, recent_runs: WorkflowRunSummary[], stats }` (same shape as P1)
`GET /audit?…` → `{ items: AuditLog[], total }`
`GET /settings` → `{ demo_mode, environment, llm, vector_store, redis, database, integrations: { crm:"mock"|"hubspot"|"salesforce", email:"mock"|"gmail"|"graph", calendar:"mock"|"google"|"microsoft", research:"mock"|"tavily" }, approval_policy: { send_email, crm_update, create_meeting, high_value_threshold } }`
`GET /mcp/tools` → `{ tools: {name, description, requires_approval}[] }`
`GET /memory?company_id=&scope=` → `{ working: object|null, semantic: MemoryItem[], episodic: MemoryItem[], long_term: MemoryItem[] }`
`MemoryItem = { id, scope:"working"|"semantic"|"episodic"|"long_term", company_id?, content, metadata, created_at }`
