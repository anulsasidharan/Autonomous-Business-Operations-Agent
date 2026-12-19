"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { usePolling } from "@/lib/hooks";
import type { WorkflowRunSummary, WorkflowStatus } from "@/lib/types";
import { formatDuration, formatRelative, titleCase, workflowTone } from "@/lib/format";
import { Card, EmptyState, ErrorState, PageHeader, Pagination, Select, SkeletonRows, StatusPill, Table } from "@/components/ui";
import type { Column } from "@/components/ui";

const PAGE_SIZE = 20;
const STATUSES: WorkflowStatus[] = ["running", "waiting_for_approval", "needs_intervention", "completed", "failed", "cancelled"];

export default function WorkflowsPage() {
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  // Poll gently so running workflows advance in the list without a manual refresh.
  const { data, loading, error, refresh } = usePolling(() => api.workflows.list({ status, page, page_size: PAGE_SIZE }), 5000, true, [status, page]);

  const columns: Column<WorkflowRunSummary>[] = [
    { key: "id", header: "Run", render: (w) => <span className="font-mono text-xs text-slate-500">{w.id.slice(0, 8)}</span> },
    { key: "company", header: "Company", render: (w) => <span className="font-medium text-slate-900">{w.company_name}</span> },
    { key: "status", header: "Status", render: (w) => <StatusPill label={w.status.replace(/_/g, " ")} tone={workflowTone(w.status)} pulse={w.status === "running"} /> },
    { key: "step", header: "Current step", render: (w) => <span className="text-slate-600">{w.current_step ? titleCase(w.current_step) : "—"}</span> },
    { key: "duration", header: "Duration", render: (w) => <span className="tabular-nums">{formatDuration(w.duration_ms)}</span> },
    { key: "started", header: "Started", render: (w) => <span className="text-slate-500">{formatRelative(w.started_at)}</span> },
    { key: "updated", header: "Updated", render: (w) => <span className="text-slate-500">{formatRelative(w.updated_at)}</span> },
  ];

  return (
    <>
      <PageHeader title="Workflows" description="Durable lead workflows. Each run is checkpointed, so it can pause for a human and continue later." />
      <Card padded={false}>
        <div className="border-b border-slate-100 p-4">
          <Select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="sm:w-56"
          >
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {titleCase(s)}
              </option>
            ))}
          </Select>
        </div>
        {error && !data && (
          <div className="p-4">
            <ErrorState message={error} onRetry={refresh} />
          </div>
        )}
        {loading && !data ? (
          <SkeletonRows rows={8} />
        ) : (
          <Table
            columns={columns}
            rows={data?.items ?? []}
            rowKey={(w) => w.id}
            onRowClick={(w) => router.push(`/workflows/${w.id}`)}
            emptyState={<EmptyState title="No workflows yet" description="Process an email in the inbox to start one." />}
          />
        )}
        {data && <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} />}
      </Card>
    </>
  );
}
