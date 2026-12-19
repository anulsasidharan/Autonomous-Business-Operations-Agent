# Frontend → Backend assumptions (Project 3)

The frontend is finished. The backend MUST satisfy these in addition to `API_CONTRACT.md`.

1. `StepName` order and default labels rendered by `frontend/components/workflows/WorkflowSteps.tsx`:
   `lead_received` "Lead received", `understand_inquiry` "Understand inquiry", `research_company` "Research company",
   `knowledge_lookup` "Product knowledge", `crm_check` "CRM check", `qualify_lead` "Qualification",
   `draft_response` "Response drafted", `approval` "Human approval", `crm_update` "CRM update",
   `create_follow_up` "Follow-up created", `schedule_meeting` "Meeting scheduled", `memory_update` "Customer remembered",
   `completed` "Workflow completed". Backend `steps[]` labels win when present; missing steps render as pending.
   Use these same ids as LangGraph node names and in `GET /agents` graph nodes.
2. Paused run: `status == "waiting_for_approval"`, `approval_status == "pending"`, `approval_request_id` set.
   `POST /approvals/{id}/approve` body `{note?, edited_reply?: {subject, body}}`; approve/reject both return `{approval, workflow}`.
3. `POST /workflows/simulate-failure` → `{workflow_run_id}`; `POST /inbox/{id}/process` → `{workflow_run_id, lead_id, status}`.
4. `PATCH /opportunities/{id}` and `POST /calendar/meetings` may return either the entity or `{approval_request_id}`.
5. `crm_updates[].status`: `applied|executed` (green), `pending|pending_approval` (amber).
6. Dashboard `recent_actions[]` items: `{id, agent, action, summary, workflow_run_id?, status?, created_at}`.
7. `GET /health/ready` → `checks.integrations` is a nested `{crm, email, calendar}` object.
8. CORS allow `http://localhost:3002`; `Access-Control-Expose-Headers: X-Request-ID`.
