"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { AuditLog } from "@/lib/types";
import { formatDate, titleCase } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorState, Input, PageHeader, Pagination, SkeletonRows, Table } from "@/components/ui";
import type { Column } from "@/components/ui";

const PAGE_SIZE = 25;

const ACTOR_TONE: Record<AuditLog["actor_type"], "accent" | "info" | "neutral"> = { agent: "accent", user: "info", system: "neutral" };

export default function AuditPage() {
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [expanded, setExpanded] = useState<string | null>(null);
  const { data, loading, error, refresh } = useAsync(() => api.audit.list({ page, page_size: PAGE_SIZE, actor, action }), [page, actor, action]);

  const columns: Column<AuditLog>[] = [
    { key: "time", header: "Time", render: (l) => <span className="whitespace-nowrap text-slate-500">{formatDate(l.created_at)}</span> },
    {
      key: "actor",
      header: "Actor",
      render: (l) => (
        <div className="flex items-center gap-2">
          <Badge tone={ACTOR_TONE[l.actor_type] ?? "neutral"} size="xs">{titleCase(l.actor_type)}</Badge>
          <span className="text-slate-800">{l.actor}</span>
        </div>
      ),
    },
    { key: "action", header: "Action", render: (l) => <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs">{l.action}</code> },
    { key: "resource", header: "Resource", render: (l) => <span className="text-slate-600">{l.resource_type} <span className="font-mono text-xs text-slate-400">{l.resource_id?.slice(0, 8)}</span></span> },
    { key: "request", header: "Request ID", render: (l) => <span className="font-mono text-xs text-slate-400">{l.request_id?.slice(0, 8) || "—"}</span> },
    {
      key: "details",
      header: "Details",
      render: (l) => (
        <button type="button" className="text-xs text-accent-700 hover:underline" onClick={() => setExpanded(expanded === l.id ? null : l.id)}>
          {expanded === l.id ? "Hide" : "View"}
        </button>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Audit log" description="Every consequential action by users, agents and the system — who did what, when, and under which request." />
      <Card padded={false}>
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row">
          <Input placeholder="Filter by actor…" value={actor} onChange={(e) => { setActor(e.target.value); setPage(1); }} className="sm:w-64" />
          <Input placeholder="Filter by action (e.g. approval.approved)" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} className="sm:w-80" />
        </div>
        {error && !data && <div className="p-4"><ErrorState message={error} onRetry={refresh} /></div>}
        {loading && !data ? (
          <SkeletonRows rows={10} />
        ) : (
          <Table columns={columns} rows={data?.items ?? []} rowKey={(l) => l.id} emptyState={<EmptyState title="No audit entries" description="Actions will appear here as the platform is used." />} dense />
        )}
        {expanded && data?.items.find((l) => l.id === expanded) && (
          <pre className="mx-4 mb-4 overflow-x-auto rounded-lg bg-slate-900 p-3 font-mono text-xs text-slate-100">
            {JSON.stringify(data.items.find((l) => l.id === expanded)?.details ?? {}, null, 2)}
          </pre>
        )}
        {data && <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} />}
      </Card>
    </>
  );
}
