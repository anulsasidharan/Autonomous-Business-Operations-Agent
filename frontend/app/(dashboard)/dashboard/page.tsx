"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { AgentAction, DashboardSummary, WorkflowRunSummary } from "@/lib/types";
import { formatCurrency, formatRelative, titleCase, workflowTone } from "@/lib/format";
import { Card, EmptyState, ErrorState, PageHeader, SkeletonCards, SkeletonRows, StatCard, StatusPill, Table, Timeline } from "@/components/ui";
import type { Column } from "@/components/ui";

const FUNNEL: { key: keyof DashboardSummary["funnel"]; label: string; color: string }[] = [
  { key: "new", label: "New", color: "bg-sky-500" },
  { key: "researched", label: "Researched", color: "bg-sky-600" },
  { key: "qualified", label: "Qualified", color: "bg-accent-500" },
  { key: "contacted", label: "Contacted", color: "bg-accent-600" },
  { key: "meeting_booked", label: "Meeting booked", color: "bg-emerald-500" },
  { key: "won", label: "Won", color: "bg-emerald-600" },
  { key: "lost", label: "Lost", color: "bg-slate-400" },
];

export default function DashboardPage() {
  const router = useRouter();
  const { data, loading, error, refresh } = useAsync(() => api.dashboard.summary());

  const columns: Column<WorkflowRunSummary>[] = [
    { key: "company", header: "Company", render: (w) => <span className="font-medium text-slate-900">{w.company_name}</span> },
    { key: "status", header: "Status", render: (w) => <StatusPill label={w.status.replace(/_/g, " ")} tone={workflowTone(w.status)} pulse={w.status === "running"} /> },
    { key: "step", header: "Current step", render: (w) => <span className="text-slate-600">{w.current_step ? titleCase(w.current_step) : "—"}</span> },
    { key: "updated", header: "Updated", render: (w) => <span className="text-slate-500">{formatRelative(w.updated_at)}</span> },
  ];

  return (
    <>
      <PageHeader title="Operations dashboard" description="What the digital operations employee is working on right now, and where a human is needed." />
      {error && !data && <ErrorState message={error} onRetry={refresh} />}

      {loading && !data ? (
        <SkeletonCards count={8} />
      ) : data ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="New leads" value={data.new_leads} hint={<Link href="/leads?status=new" className="text-accent-700 hover:underline">Open lead queue</Link>} />
          <StatCard label="Qualified this week" value={data.leads_qualified_this_week} tone="success" />
          <StatCard label="Workflows running" value={data.workflows_running} tone="accent" />
          <StatCard label="Waiting for approval" value={data.workflows_waiting_approval} tone={data.workflows_waiting_approval > 0 ? "warning" : "neutral"} hint={<Link href="/approvals" className="text-accent-700 hover:underline">Review approvals</Link>} />
          <StatCard label="Pending approvals" value={data.pending_approvals} tone={data.pending_approvals > 0 ? "warning" : "neutral"} />
          <StatCard label="Meetings this week" value={data.meetings_this_week} />
          <StatCard label="Tasks due" value={data.tasks_due} tone={data.tasks_due > 0 ? "danger" : "neutral"} hint={<Link href="/tasks" className="text-accent-700 hover:underline">See tasks</Link>} />
          <StatCard label="Pipeline value" value={formatCurrency(data.pipeline_value)} hint="Open opportunities" />
        </div>
      ) : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Lead funnel" description="Where leads are in the process" className="lg:col-span-1">
          {data ? <Funnel data={data.funnel} /> : <SkeletonRows rows={6} />}
        </Card>
        <Card title="Recent workflows" className="lg:col-span-2" padded={false} actions={<Link href="/workflows" className="text-xs font-medium text-accent-700 hover:underline">View all</Link>}>
          {loading && !data ? (
            <SkeletonRows />
          ) : (
            <Table
              columns={columns}
              rows={data?.recent_workflows ?? []}
              rowKey={(w) => w.id}
              onRowClick={(w) => router.push(`/workflows/${w.id}`)}
              emptyState={<EmptyState title="No workflows yet" description="Process an email from the inbox to start the first lead workflow." />}
              dense
            />
          )}
        </Card>
      </div>

      <Card className="mt-6" title="Recent agent actions" description="Latest things the agents did or asked for">
        {data ? <ActionFeed actions={data.recent_actions} /> : <SkeletonRows rows={5} />}
      </Card>
    </>
  );
}

function Funnel({ data }: { data: DashboardSummary["funnel"] }) {
  const max = Math.max(...FUNNEL.map((f) => data[f.key] ?? 0), 1);
  return (
    <ul className="space-y-3">
      {FUNNEL.map((f) => (
        <li key={f.key}>
          <div className="mb-1 flex justify-between text-xs">
            <span className="font-medium text-slate-700">{f.label}</span>
            <span className="tabular-nums text-slate-500">{data[f.key] ?? 0}</span>
          </div>
          <div className="h-2 rounded-full bg-slate-100">
            <div className={`h-2 rounded-full ${f.color}`} style={{ width: `${Math.max(2, ((data[f.key] ?? 0) / max) * 100)}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function ActionFeed({ actions }: { actions: AgentAction[] }) {
  if (actions.length === 0) return <EmptyState title="No agent activity yet" description="Actions appear here as workflows run." className="py-8" />;
  return (
    <Timeline
      items={actions.slice(0, 10).map((a) => ({
        id: a.id,
        title: (
          <span>
            <span className="font-mono text-xs text-accent-700">{a.agent}</span> · {titleCase(a.action)}
            {a.workflow_run_id && (
              <Link href={`/workflows/${a.workflow_run_id}`} className="ml-2 text-xs text-slate-400 hover:text-accent-700">
                open workflow
              </Link>
            )}
          </span>
        ),
        meta: formatRelative(a.created_at),
        body: <span className="line-clamp-2 text-xs">{a.summary ?? a.message ?? ""}</span>,
        tone: a.status === "failed" ? "danger" : a.status === "pending_approval" ? "warning" : "accent",
      }))}
    />
  );
}
