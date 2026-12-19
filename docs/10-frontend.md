# 10 – Frontend: The Workflow Screen, the Approvals Queue and the Inbox

## What are we building?

A Next.js 15 App Router "Operations Control Center" on port 3002: 19 built routes, a hand-written UI kit,
and three screens that carry the whole lesson — the **inbox** (untrusted input), the **workflow screen**
(a durable process you can watch), and the **approvals queue** (the human gate).

## Why?

This project's value is that a salesperson can see *what the agent did, what it is waiting for, and what it
will do next*. If the UI only showed "processing…" and then "done", the approval gate would be an
implementation detail rather than a product feature, and a failed CRM write would be invisible.

## Which concept does it teach?

Rendering a long-running, **pausable** process honestly: a complete step list (including the steps that
were skipped), an explicit waiting state, editable output before it is committed, and the retries and
fallbacks shown as first-class content rather than hidden in a log.

---

## 1. Pages

| Route | What it shows |
|---|---|
| `/login` | demo login, roles admin / operator / viewer |
| `/dashboard` | KPIs (new leads, qualified this week, running, waiting for approval, pending approvals, meetings, tasks due, pipeline value), the lead funnel, recent workflows, the agent action feed |
| `/inbox` | the demo mailbox: folder tabs, search, reading pane, injection badge, **Process with AI**, **Simulate incoming email** |
| `/leads`, `/leads/[id]` | lead queue; detail tabs: overview, research, CRM history, draft reply, documents, tasks & meetings, workflow |
| `/companies`, `/companies/[id]` | CRM accounts with contacts, leads, opportunities, activities and **memory by scope** |
| `/opportunities` | pipeline; a stage change is an approval-gated CRM mutation |
| `/workflows`, `/workflows/[id]` | **the workflow screen** – see below |
| `/approvals` | pending queue + history, with the payload preview |
| `/calendar` | week grid of meetings and free slots |
| `/tasks` | follow-ups with mark-done |
| `/agents` | agent cards, the LangGraph diagram, run stats |
| `/audit` | the audit log |
| `/settings` | runtime config, integrations, approval policy, health, MCP tools |

Stack: Next.js 15.5, React 19, TypeScript, Tailwind 3.4, **no UI library**. `next.config.ts` sets
`output: "standalone"` for a small Docker image; `app/api/health/route.ts` answers the container health
check.

## 2. The workflow screen

`/workflows/[id]` (`components/workflows/WorkflowDetail.tsx`) is a two-column layout:

**Left column — the process.** `WorkflowSteps` renders all 13 steps, always:

```text
✓ Lead received          Complete   353 ms   supervisor · Lead from Priya Nair at Acme Logistics
✓ Understand inquiry     Complete   611 ms   email_agent · sales_inquiry - Interested in ...
✓ Research company       Complete   894 ms   research_agent · Acme Logistics is a mid-size ...
✓ Product knowledge      Complete   601 ms   knowledge_agent · 4 knowledge snippets: ...
✓ CRM check              Complete   807 ms   crm_agent · Existing relationship; 0 opportunities ...
✓ Qualification          Complete   412 ms   supervisor · high fit (score 86.0) -> book_meeting
✓ Response drafted       Complete   755 ms   email_agent · Reply drafted (88 words); approval required: ...
● Human approval         Waiting             Waiting for a human to approve: send_email, crm_update, ...
○ CRM update             Pending
○ Follow-up created      Pending
○ Meeting scheduled      Pending
○ Customer remembered    Pending
○ Workflow completed     Pending
```

Six statuses, six glyphs: `completed ✓`, `running` (a pulsing dot), `waiting ●`, `failed !`,
`pending ○`, `skipped –` (struck through). `normaliseSteps()` is a pure helper — exported so it can be
tested — that fills in any step the backend has not reported yet:

```tsx
export function normaliseSteps(steps: WorkflowStep[] | null | undefined): WorkflowStep[] {
  const byName = new Map((steps ?? []).map((s) => [s.name, s]));
  return STEP_ORDER.map((def) => byName.get(def.name) ?? { name: def.name, label: def.label,
                                                           status: "pending", agent: def.agent, summary: null });
}
```

`STEP_ORDER` in that file **must** equal `agents/state.py::STEP_ORDER`. When they disagree, a row sits at
"Pending" for ever — see Common errors.

Under the steps: the **Approve / Reject bar** (only while `pendingApproval`), the approval badge once
decided, and a small table of started / duration / tokens / estimated cost.

**Right column — inspectable output.** A `Resilience` card appears *above the tabs* whenever
`retries.length > 0 || errors.length > 0`:

```tsx
<Badge tone={r.outcome === "retried" ? "info" : r.outcome === "fallback" ? "warning" : "danger"}>
  {r.outcome}
</Badge>
```

then eight tabs: **Draft reply** (editable while pending), Qualification, Research, CRM (snapshot +
`crm_updates` with `applied` green / `pending` amber), Knowledge (title, snippet, score), **Agent
messages**, Working memory, Events.

**Header strip.** Status pill, the current step id in a `<code>`, and the actions: `Resume workflow`
(only for `needs_intervention` / `failed`), `Cancel` (only while active), and a **Simulate failure**
dropdown with the five fault kinds that navigates to the new run.

**Polling.** `usePolling(() => api.workflows.get(id), 2000, active)` — every 2 s for the run, every 4 s
for the events — and it *stops* on a terminal state:

```tsx
const ACTIVE: WorkflowRun["status"][] = ["running", "waiting_for_approval"];
useEffect(() => { if (wf) setActive(ACTIVE.includes(wf.status)); }, [wf]);
```

Note `waiting_for_approval` counts as active: the browser keeps polling a run that is paused, because
somebody *else* may approve it.

## 3. Editing the reply before it is sent

This is the most product-shaped detail in the frontend. While the run is paused, `DraftReplyPanel` is
`editable` and reports changes upward; the approve call sends them:

```tsx
const approve = useAction(async (note: string) => {
  const res = await api.approvals.approve(wf.approval_request_id, {
    note: note || undefined,
    edited_reply: editedReply ?? undefined,
  });
  applyWorkflow(res.workflow);           // the resumed WorkflowRun replaces the panel
});
```

The backend merges the edit into the draft, marks it `edited_by_human: true`, and sends **that** text
(`agents/nodes/approval.py`). Approval is not a yes/no button; it is a review with a diff.

`applyWorkflow(res.workflow)` is why the screen updates instantly instead of waiting for the next poll:
approve and reject both return `{approval, workflow}` (`docs/FRONTEND_ASSUMPTIONS.md` item 2).

## 4. The approvals queue

`/approvals` has two tabs, **Pending** (with a live count) and **History** (everything not pending). Each
card shows:

- the action type in human words — `ACTION_LABELS` maps `send_email → "Send external email"`,
  `crm_update → "Update CRM record"`, `create_meeting → "Create calendar meeting"`,
  `high_value_lead → "High-value lead action"`;
- a risk badge (`low` / `medium` / `high`) and a pulsing status pill while pending;
- the payload: for an email action, the subject and body as text; otherwise a `JsonBlock`;
- a note field, **Approve** and **Reject**.

After a decision the card reports the resulting workflow status, so an approver sees "workflow: completed"
without navigating away.

## 5. The inbox

`/inbox` is a three-part mail client: folder tabs (`inbox` / `processed` / `all`), search, a list, and a
reading pane. Two things make it a teaching screen rather than a mailbox:

- **Every email is untrusted input.** The page description says so, and an email the backend flagged shows
  an *Injection flagged* badge. Open `compliance@vendor-audit.net` and read the attack in the reading pane
  — then process it and watch the agent answer the pricing question and ignore the instruction.
- **Simulate incoming email** drops a new email in from one of five templates
  (`enterprise_inquiry`, `smb_pricing`, `support_misrouted`, `partnership`, `spam`) or a custom one, so a
  mentor can produce any scenario on demand.

**Process with AI** calls `POST /inbox/{id}/process` and navigates straight to `/workflows/{run_id}` —
which is the whole demo in two clicks.

## 6. Shared infrastructure

`lib/api.ts` – bearer token from `localStorage`, `NEXT_PUBLIC_API_URL`, reads `X-Request-ID`, normalises
errors, redirects to `/login` on 401 and surfaces "Backend unreachable at …" as a banner rather than a
crash. `lib/types.ts` mirrors `docs/API_CONTRACT.md`. `lib/hooks.ts` has `useAsync` / `usePolling` /
`useAction`. `components/ui/` is a 13-file kit (Card, Badge, Button, Table, Tabs, Modal, Timeline,
StatusPill, EmptyState, Skeleton, Field, KeyValue/JsonBlock, PageHeader).

## Files to open

- `frontend/components/workflows/WorkflowDetail.tsx` – the workflow screen
- `frontend/components/workflows/WorkflowSteps.tsx` – `STEP_ORDER`, `normaliseSteps`
- `frontend/components/workflows/AgentMessageCard.tsx`
- `frontend/components/leads/Panels.tsx` – `DraftReplyPanel`, `ApproveRejectBar`, `QualificationPanel`
- `frontend/app/(dashboard)/approvals/page.tsx`, `inbox/page.tsx`
- `frontend/lib/api.ts`, `frontend/lib/types.ts`, `frontend/lib/hooks.ts`
- `frontend/__tests__/` – 4 test files

## Command to run

```bash
cd frontend
npm install
npm run dev                      # http://localhost:3002
npm run lint && npm run test && npm run build
```

## What students should observe

```text
 ✓ __tests__/api.test.ts (3 tests) 2ms
 ✓ __tests__/StatusPill.test.tsx (2 tests) 16ms
 ✓ __tests__/AgentMessageCard.test.tsx (2 tests) 21ms
 ✓ __tests__/WorkflowSteps.test.tsx (4 tests) 35ms

 Test Files  4 passed (4)
      Tests  11 passed (11)
```

```text
Route (app)                                 Size  First Load JS
┌ ○ /                                      127 B         102 kB
├ ○ /agents                              2.52 kB         115 kB
├ ○ /approvals                           1.84 kB         114 kB
├ ○ /inbox                               2.89 kB         116 kB
├ ƒ /leads/[id]                          4.19 kB         120 kB
├ ○ /workflows                           1.26 kB         111 kB
└ ƒ /workflows/[id]                      5.07 kB         121 kB
+ First Load JS shared by all             102 kB
```

19 routes, standalone output, no chart or graph library.

In the browser: log in as `operator`, open `/inbox`, click the Acme Logistics email, press **Process with
AI**. The workflow screen fills in from the top, then **stops** with an amber `● Waiting` row and an
Approve/Reject bar. Edit the draft in the Draft reply tab, press Approve, and watch the remaining five
rows turn green in one update. That pause is the product.

## Modification students can try

Add a **"Diff"** view to `DraftReplyPanel` that shows what the human changed before approving (the original
`drafted_reply.body` versus the edited text), and send a `reason` alongside `edited_reply`. Then add it to
the approvals card so a reviewer can see the previous approver's edits.

Smaller: add a "waiting since" clock to any run in `waiting_for_approval` on `/workflows`, using
`updated_at`. Approvals that sit for days are the real failure mode of human-in-the-loop systems.

## Common errors

- Adding a step id to `WorkflowSteps.tsx::STEP_ORDER` that the backend never emits → the row sits at
  "Pending" for ever. The list must equal `agents/state.py::STEP_ORDER`.
- Polling a terminal run for ever — check `ACTIVE.includes(status)`; `completed`, `failed`, `cancelled`
  and `needs_intervention` must stop the timer.
- Forgetting that `POST /calendar/meetings` and `PATCH /opportunities/{id}` may return
  `{approval_request_id}` **instead of** the entity (`docs/FRONTEND_ASSUMPTIONS.md` item 4). Render both.
- Treating `crm_updates[].status` as boolean: it is `applied|executed` (green) or
  `pending|pending_approval` (amber) — a CRM outage shows up here, not in an error toast.
- Running the frontend against a backend on a different origin without adding it to `CORS_ORIGINS`, or
  forgetting `Access-Control-Expose-Headers: X-Request-ID` so the UI cannot show the request id.
- `next lint` prints a Next 16 deprecation warning; it still passes.

## Production extension

Replace polling with server-sent events (the backend already writes one `workflow_events` row per step),
add Supabase Auth for real sign-in, add optimistic locking on the approve button so two reviewers cannot
race (the backend already returns `409`, but the UI should say so kindly), and add a mobile approvals view
— approving from a phone is the actual use case for a gate like this.
