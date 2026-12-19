"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useAction, usePolling } from "@/lib/hooks";
import { formatCost, formatDate, formatDuration, formatNumber, formatRelative, titleCase, workflowTone } from "@/lib/format";
import type { FailureKind, WorkflowEvent, WorkflowRun } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorState, JsonBlock, Select, Skeleton, SkeletonRows, StatusPill, Tabs } from "@/components/ui";
import { WorkflowSteps } from "./WorkflowSteps";
import { AgentMessageCard } from "./AgentMessageCard";
import { ApproveRejectBar, CrmSnapshotPanel, DraftReplyPanel, QualificationPanel, ResearchPanel } from "@/components/leads/Panels";

const FAILURES: { value: FailureKind; label: string }[] = [
  { value: "crm_unavailable", label: "CRM unavailable" },
  { value: "calendar_failure", label: "Calendar failure" },
  { value: "tool_timeout", label: "Tool timeout" },
  { value: "llm_error", label: "LLM error" },
  { value: "bad_input", label: "Bad input" },
];

const ACTIVE: WorkflowRun["status"][] = ["running", "waiting_for_approval"];

type SideTab = "reply" | "qualification" | "research" | "crm" | "knowledge" | "messages" | "memory" | "events";

/**
 * Full workflow screen: the vertical process on the left, inspectable agent
 * output on the right. Polls the backend every 2 s while the run is active.
 */
export function WorkflowDetail({ workflowId, embedded = false }: { workflowId: string; embedded?: boolean }) {
  const [active, setActive] = useState(true);
  const run = usePolling(() => api.workflows.get(workflowId), 2000, active, [workflowId]);
  const wf = run.data;
  // Stop polling once the run reaches a terminal state; restart if it becomes active again.
  useEffect(() => {
    if (wf) setActive(ACTIVE.includes(wf.status));
  }, [wf]);

  const events = usePolling(() => api.workflows.events(workflowId), 4000, active, [workflowId]);
  const [tab, setTab] = useState<SideTab>("reply");
  const [editedReply, setEditedReply] = useState<{ subject: string; body: string } | null>(null);
  const [failure, setFailure] = useState<FailureKind>("crm_unavailable");

  const applyWorkflow = useCallback(
    (next: WorkflowRun) => {
      run.setData(next);
      setActive(ACTIVE.includes(next.status));
      void events.refresh();
    },
    [run, events],
  );

  const approve = useAction(async (note: string) => {
    if (!wf?.approval_request_id) return;
    const res = await api.approvals.approve(wf.approval_request_id, { note: note || undefined, edited_reply: editedReply ?? undefined });
    applyWorkflow(res.workflow);
  });
  const reject = useAction(async (note: string) => {
    if (!wf?.approval_request_id) return;
    const res = await api.approvals.reject(wf.approval_request_id, note || undefined);
    applyWorkflow(res.workflow);
  });
  const resume = useAction(async () => applyWorkflow(await api.workflows.resume(workflowId)));
  const cancel = useAction(async () => applyWorkflow(await api.workflows.cancel(workflowId)));
  const simulate = useAction(async () => {
    if (!wf) return;
    const res = await api.workflows.simulateFailure(wf.lead_id, failure);
    window.location.href = `/workflows/${res.workflow_run_id}`;
  });

  const actionError = approve.error || reject.error || resume.error || cancel.error || simulate.error;
  const pendingApproval = wf?.status === "waiting_for_approval" && wf.approval_status === "pending" && !!wf.approval_request_id;

  const tabs = useMemo(
    () => [
      { key: "reply" as const, label: "Draft reply" },
      { key: "qualification" as const, label: "Qualification" },
      { key: "research" as const, label: "Research" },
      { key: "crm" as const, label: "CRM" },
      { key: "knowledge" as const, label: "Knowledge", count: wf?.knowledge_evidence.length },
      { key: "messages" as const, label: "Agent messages", count: wf?.agent_messages.length },
      { key: "memory" as const, label: "Working memory" },
      { key: "events" as const, label: "Events", count: events.data?.length },
    ],
    [wf, events.data],
  );

  if (run.error && !wf) return <ErrorState message={run.error} onRetry={run.refresh} />;
  if (!wf) {
    return (
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Process">
          <SkeletonRows rows={8} />
        </Card>
        <Card className="lg:col-span-2">
          <Skeleton className="h-64" />
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Header strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-5 py-3 shadow-card">
        <div className="flex flex-wrap items-center gap-3">
          <StatusPill label={wf.status.replace(/_/g, " ")} tone={workflowTone(wf.status)} pulse={wf.status === "running"} />
          <span className="text-sm text-slate-600">
            Lead workflow for{" "}
            <Link href={`/leads/${wf.lead_id}`} className="font-medium text-slate-900 hover:text-accent-700">
              {wf.company_name}
            </Link>
          </span>
          {wf.current_step && (
            <span className="text-xs text-slate-500">
              current step <code className="rounded bg-slate-100 px-1">{wf.current_step}</code>
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {wf.status === "needs_intervention" || wf.status === "failed" ? (
            <Button size="sm" onClick={() => resume.run()} loading={resume.busy}>
              Resume workflow
            </Button>
          ) : null}
          {ACTIVE.includes(wf.status) && (
            <Button size="sm" variant="secondary" onClick={() => cancel.run()} loading={cancel.busy}>
              Cancel
            </Button>
          )}
          <div className="flex items-center gap-1">
            <Select value={failure} onChange={(e) => setFailure(e.target.value as FailureKind)} className="h-8 py-1 text-xs" aria-label="Failure to simulate">
              {FAILURES.map((f) => (
                <option key={f.value} value={f.value}>
                  {f.label}
                </option>
              ))}
            </Select>
            <Button size="sm" variant="ghost" onClick={() => simulate.run()} loading={simulate.busy} title="Demo: re-run this lead with an injected fault to see retry / fallback / manual intervention">
              Simulate failure
            </Button>
          </div>
        </div>
      </div>

      {actionError && <ErrorState message={actionError} />}

      <div className="grid gap-4 lg:grid-cols-3">
        {/* LEFT: the visual process */}
        <Card title="Process" description="Each step is a LangGraph node. The run pauses at Human approval and resumes from its checkpoint." className={embedded ? "" : "lg:sticky lg:top-20 lg:self-start"}>
          <WorkflowSteps steps={wf.steps} />
          {pendingApproval && (
            <div className="mt-4">
              <ApproveRejectBar busy={approve.busy || reject.busy} onApprove={(n) => approve.run(n)} onReject={(n) => reject.run(n)} />
            </div>
          )}
          {wf.approval_status !== "not_required" && !pendingApproval && (
            <p className="mt-4 text-xs text-slate-500">
              Approval <Badge tone={wf.approval_status === "approved" ? "success" : wf.approval_status === "rejected" ? "danger" : "warning"} size="xs">{wf.approval_status}</Badge>
            </p>
          )}
          <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-1 border-t border-slate-100 pt-3 text-xs text-slate-500">
            <dt>Started</dt>
            <dd className="text-right text-slate-700">{formatRelative(wf.started_at)}</dd>
            <dt>Duration</dt>
            <dd className="text-right tabular-nums text-slate-700">{formatDuration(wf.duration_ms)}</dd>
            <dt>Tokens</dt>
            <dd className="text-right tabular-nums text-slate-700">{formatNumber(wf.token_usage?.total_tokens)}</dd>
            <dt>Est. cost</dt>
            <dd className="text-right tabular-nums text-slate-700">{formatCost(wf.token_usage?.estimated_cost_usd)}</dd>
          </dl>
        </Card>

        {/* RIGHT: inspectable agent output */}
        <div className="space-y-4 lg:col-span-2">
          {(wf.retries.length > 0 || wf.errors.length > 0) && (
            <Card title="Resilience" description="Retries, fallbacks and errors recorded during this run.">
              {wf.retries.length > 0 && (
                <ul className="space-y-1 text-sm">
                  {wf.retries.map((r, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 px-3 py-2">
                      <code className="text-xs">{r.step}</code>
                      <span className="text-xs text-slate-500">attempt {r.attempt}</span>
                      <Badge tone={r.outcome === "retried" ? "info" : r.outcome === "fallback" ? "warning" : "danger"} size="xs">
                        {r.outcome}
                      </Badge>
                      <span className="text-xs text-slate-600">{r.error}</span>
                    </li>
                  ))}
                </ul>
              )}
              {wf.errors.length > 0 && (
                <ul className="mt-2 space-y-1">
                  {wf.errors.map((e, i) => (
                    <li key={i} className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-inset ring-rose-200">
                      {e}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}

          <Card padded={false}>
            <div className="scroll-thin overflow-x-auto border-b border-slate-100 px-4 py-3">
              <Tabs items={tabs} value={tab} onChange={setTab} />
            </div>
            <div className="px-5 py-4">
              {tab === "reply" && (
                <DraftReplyPanel draft={wf.drafted_reply} editable={pendingApproval} onChange={setEditedReply} />
              )}
              {tab === "qualification" && <QualificationPanel qualification={wf.qualification} />}
              {tab === "research" && <ResearchPanel research={wf.research} />}
              {tab === "crm" && (
                <div className="space-y-4">
                  <CrmSnapshotPanel snapshot={wf.crm_snapshot} />
                  {wf.crm_updates.length > 0 && (
                    <div>
                      <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">CRM updates</p>
                      <ul className="space-y-1">
                        {wf.crm_updates.map((u, i) => (
                          <li key={i} className="flex items-start gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs">
                            <Badge tone={u.status === "applied" || u.status === "executed" ? "success" : u.status === "pending" || u.status === "pending_approval" ? "warning" : "neutral"} size="xs">
                              {u.status}
                            </Badge>
                            <span className="text-slate-700">
                              {u.entity} <code>{u.crm_id}</code>
                            </span>
                            <span className="ml-auto max-w-[50%] truncate font-mono text-slate-500">{JSON.stringify(u.changes)}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
              {tab === "knowledge" &&
                (wf.knowledge_evidence.length === 0 ? (
                  <EmptyState title="No product knowledge retrieved" className="py-8" />
                ) : (
                  <ul className="space-y-2">
                    {wf.knowledge_evidence.map((e) => (
                      <li key={e.id} className="rounded-lg border border-slate-200 px-3 py-2 text-sm">
                        <div className="flex items-center justify-between">
                          <p className="font-medium text-slate-800">{e.title}</p>
                          <span className="tabular-nums text-xs text-slate-500">score {e.score.toFixed(2)}</span>
                        </div>
                        <p className="mt-0.5 text-xs text-slate-600">{e.snippet}</p>
                      </li>
                    ))}
                  </ul>
                ))}
              {tab === "messages" &&
                (wf.agent_messages.length === 0 ? (
                  <EmptyState title="No agent messages yet" description="Structured agent-to-agent messages appear as specialists hand work to each other." className="py-8" />
                ) : (
                  <div className="space-y-3">
                    {wf.agent_messages.map((m) => (
                      <AgentMessageCard key={m.id} message={m} />
                    ))}
                  </div>
                ))}
              {tab === "memory" &&
                (wf.working_memory ? (
                  <div className="space-y-3 text-sm">
                    <p>
                      <span className="text-xs uppercase tracking-wide text-slate-400">Current task</span>
                      <br />
                      <span className="text-slate-800">{wf.working_memory.current_task}</span>
                    </p>
                    <p>
                      <span className="text-xs uppercase tracking-wide text-slate-400">Current step</span>{" "}
                      <code className="rounded bg-slate-100 px-1.5 text-xs">{wf.working_memory.current_step}</code>
                    </p>
                    <JsonBlock value={wf.working_memory.data} />
                  </div>
                ) : (
                  <EmptyState title="No working memory" className="py-8" />
                ))}
              {tab === "events" && <EventLog events={events.data ?? []} loading={events.loading && !events.data} />}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function EventLog({ events, loading }: { events: WorkflowEvent[]; loading: boolean }) {
  if (loading) return <SkeletonRows rows={6} />;
  if (events.length === 0) return <EmptyState title="No events yet" className="py-8" />;
  const tone = (t: WorkflowEvent["event_type"]) =>
    t === "error" ? "danger" : t === "retry" || t === "fallback" || t === "approval_requested" ? "warning" : t === "workflow_completed" || t === "step_completed" ? "success" : t === "agent_message" ? "accent" : "neutral";
  return (
    <ol className="scroll-thin max-h-[480px] space-y-1 overflow-y-auto text-xs">
      {events.map((e) => (
        <li key={e.id} className="flex items-start gap-2 rounded-md px-2 py-1.5 hover:bg-slate-50">
          <span className="w-32 shrink-0 tabular-nums text-slate-400">{formatDate(e.created_at)}</span>
          <Badge tone={tone(e.event_type)} size="xs" className="shrink-0">
            {titleCase(e.event_type)}
          </Badge>
          <span className="min-w-0 flex-1 text-slate-700">
            {e.step && <code className="mr-1 rounded bg-slate-100 px-1">{e.step}</code>}
            {e.tool && <code className="mr-1 rounded bg-accent-50 px-1 text-accent-700">{e.tool}</code>}
            {e.message}
          </span>
          {e.duration_ms !== null && <span className="shrink-0 tabular-nums text-slate-400">{formatDuration(e.duration_ms)}</span>}
        </li>
      ))}
    </ol>
  );
}
