"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import type { Task } from "@/lib/types";
import { formatDate, formatRelative, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Input, PageHeader, Select, SkeletonRows, Table } from "@/components/ui";
import type { Column } from "@/components/ui";

export default function TasksPage() {
  const [status, setStatus] = useState("open");
  const [dueBefore, setDueBefore] = useState("");
  const { data, loading, error, refresh, setData } = useAsync(
    () => api.tasks.list({ status, due_before: dueBefore ? new Date(dueBefore).toISOString() : undefined }),
    [status, dueBefore],
  );
  const toggle = useAction(async (task: Task) => {
    const updated = await api.tasks.update(task.id, { status: task.status === "done" ? "open" : "done" });
    setData((prev) => (prev ? prev.map((t) => (t.id === task.id ? updated : t)) : prev));
  });

  const columns: Column<Task>[] = [
    {
      key: "done",
      header: "",
      className: "w-10",
      render: (t) => (
        <input
          type="checkbox"
          checked={t.status === "done"}
          onChange={() => toggle.run(t)}
          aria-label={`Mark ${t.title} ${t.status === "done" ? "open" : "done"}`}
          className="h-4 w-4 rounded border-slate-300 text-accent-600 focus:ring-accent-500"
        />
      ),
    },
    {
      key: "title",
      header: "Task",
      render: (t) => (
        <div>
          <p className={t.status === "done" ? "text-slate-400 line-through" : "font-medium text-slate-900"}>{t.title}</p>
          <p className="text-xs text-slate-500">{t.description}</p>
        </div>
      ),
    },
    { key: "kind", header: "Kind", render: (t) => <Badge size="xs">{titleCase(t.kind)}</Badge> },
    {
      key: "due",
      header: "Due",
      render: (t) => {
        const overdue = t.status === "open" && new Date(t.due_at).getTime() < Date.now();
        return (
          <span className={overdue ? "font-medium text-rose-600" : "text-slate-600"} title={formatDate(t.due_at)}>
            {formatRelative(t.due_at)}
          </span>
        );
      },
    },
    { key: "owner", header: "Owner", render: (t) => t.owner },
    { key: "by", header: "Created by", render: (t) => <Badge tone={t.created_by === "agent" ? "accent" : "neutral"} size="xs">{t.created_by}</Badge> },
    {
      key: "lead",
      header: "Lead",
      render: (t) =>
        t.lead_id ? (
          <Link href={`/leads/${t.lead_id}`} className="text-xs text-accent-700 hover:underline">
            open
          </Link>
        ) : (
          <span className="text-slate-400">—</span>
        ),
    },
  ];

  return (
    <>
      <PageHeader title="Tasks" description="Follow-ups and next steps created by the follow-up agent or by people." />
      <Card padded={false}>
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row">
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="sm:w-40">
            <option value="open">Open</option>
            <option value="done">Done</option>
            <option value="cancelled">Cancelled</option>
            <option value="">All</option>
          </Select>
          <Input type="date" value={dueBefore} onChange={(e) => setDueBefore(e.target.value)} className="sm:w-48" aria-label="Due before" />
          {dueBefore && (
            <Button variant="ghost" size="sm" onClick={() => setDueBefore("")}>
              Clear date
            </Button>
          )}
        </div>
        {error && !data && (
          <div className="p-4">
            <ErrorState message={error} onRetry={refresh} />
          </div>
        )}
        {toggle.error && (
          <div className="p-4">
            <ErrorState message={toggle.error} />
          </div>
        )}
        {loading && !data ? <SkeletonRows rows={6} /> : <Table columns={columns} rows={data ?? []} rowKey={(t) => t.id} emptyState={<EmptyState title="No tasks" description="Follow-up tasks are created when a workflow completes." />} dense />}
      </Card>
    </>
  );
}
