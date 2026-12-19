# Meridian Ops Center – Frontend

Next.js 15 (App Router) + TypeScript + Tailwind CSS 3.4 "Operations Control Center" for the
Autonomous Business Operations Agent. Talks to the FastAPI backend described in
`../docs/API_CONTRACT.md`. Fictional company: **Meridian Solutions** (B2B software & services).

## Run

```bash
cp .env.example .env.local        # NEXT_PUBLIC_API_URL=http://localhost:8002
npm install
npm run dev                       # http://localhost:3002
```

Sign in at `/login` (demo mode issues a JWT from the backend; roles admin / operator / viewer).

## Scripts

| Command             | Purpose                                    |
|---------------------|--------------------------------------------|
| `npm run dev`       | Dev server on port 3002                    |
| `npm run lint`      | ESLint (next/core-web-vitals + typescript) |
| `npm run test`      | Vitest + Testing Library component tests   |
| `npm run build`     | Production build (`output: standalone`)    |
| `npm run typecheck` | `tsc --noEmit`                             |

## Pages

```text
/login            demo login
/dashboard        KPIs, lead funnel, recent workflows, agent action feed
/inbox            demo mailbox: folders, reading pane, "Process with AI", simulate incoming email
/leads, /leads/[id]          lead queue; detail tabs: overview, research, CRM history, draft reply,
                             documents (generate), tasks & meetings, workflow
/companies, /companies/[id]  CRM accounts with contacts, leads, opportunities, activities and memory by scope
/opportunities    pipeline board (stage move = approval-gated CRM mutation) / table
/workflows, /workflows/[id]  THE workflow screen: vertical process (Lead ✓ Received … Approval ● Waiting …),
                             draft reply (editable while waiting), qualification, research, CRM snapshot,
                             knowledge evidence, agent-to-agent messages, working memory, events, retries,
                             Approve / Reject / Resume / Cancel / Simulate failure
/approvals        pending queue with payload preview + history
/calendar         week grid with meetings and free slots, propose meeting
/tasks            follow-ups with mark-done
/agents           agent cards, LangGraph diagram, run stats
/audit            audit log
/settings         runtime config, integrations (mock/real), approval policy, health, MCP tools
```

## Structure

```text
app/(dashboard)/…            pages inside the AppShell (sidebar + topbar + backend status banner)
components/ui                Card, Badge, Button, Table, EmptyState, Skeleton, StatusPill, PageHeader,
                             Tabs, Modal/Drawer, Timeline, Field, KeyValue/JsonBlock
components/layout            AppShell, nav, icons
components/workflows         WorkflowSteps (normaliseSteps), WorkflowDetail, AgentMessageCard
components/leads             QualificationPanel, ResearchPanel, DraftReplyPanel, CrmSnapshotPanel, ActivityTimeline
lib/api.ts                   typed fetch client (bearer token, X-Request-ID, 401 → /login)
lib/types.ts                 contract types · lib/hooks.ts useAsync/usePolling/useAction · lib/format.ts
```

## Teaching points

* **Durable workflow visualisation** – `components/workflows/WorkflowSteps.tsx` renders the backend's ordered
  `steps[]`; `normaliseSteps` fills unreported steps as pending so the process is always complete. The
  workflow screen polls every 2 s only while the run is `running` or `waiting_for_approval`.
* **Human-in-the-loop** – while `approval_status === "pending"` the operator can edit the draft reply and
  approve (`edited_reply` is sent with the approval) or reject; the resumed `WorkflowRun` replaces the panel.
* **Agent-to-agent messages** – `AgentMessageCard` shows the structured `{from_agent, to_agent, task, context,
  result}` records, not free-form chat.
* **Failure recovery** – "Simulate failure" re-runs a lead with an injected fault (CRM unavailable, calendar
  failure, tool timeout, LLM error, bad input) so students can watch retries, fallbacks and manual intervention.
* **Untrusted input** – inbox emails flagged by the backend guardrail show an "Injection flagged" warning.

## Docker

```bash
docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com -t meridian-ops-frontend .
docker run -p 3002:3002 meridian-ops-frontend      # GET /api/health → {"status":"ok"}
```
