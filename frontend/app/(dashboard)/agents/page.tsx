"use client";

import Link from "next/link";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { AgentsResponse, WorkflowRunSummary } from "@/lib/types";
import { formatCost, formatDuration, formatNumber, formatRelative, titleCase, workflowTone } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorState, PageHeader, SkeletonCards, SkeletonRows, StatCard, StatusPill, Table } from "@/components/ui";
import type { Column } from "@/components/ui";

export default function AgentsPage() {
  const { data, loading, error, refresh } = useAsync(() => api.agents.overview());

  const runColumns: Column<WorkflowRunSummary>[] = [
    { key: "id", header: "Run", render: (r) => <span className="font-mono text-xs">{r.id.slice(0, 8)}</span> },
    { key: "company", header: "Company", render: (r) => <Link href={`/workflows/${r.id}`} className="text-accent-700 hover:underline">{r.company_name}</Link> },
    { key: "status", header: "Status", render: (r) => <StatusPill label={r.status.replace(/_/g, " ")} tone={workflowTone(r.status)} pulse={r.status === "running"} /> },
    { key: "step", header: "Current step", render: (r) => (r.current_step ? titleCase(r.current_step) : "—") },
    { key: "dur", header: "Duration", render: (r) => <span className="tabular-nums">{formatDuration(r.duration_ms)}</span> },
    { key: "started", header: "Started", render: (r) => <span className="text-slate-500">{formatRelative(r.started_at)}</span> },
  ];

  return (
    <>
      <PageHeader title="Agents" description="The specialist agents orchestrated by the Business Operations Supervisor, and how they have been performing." />
      {error && !data && <ErrorState message={error} onRetry={refresh} />}

      {loading && !data ? (
        <SkeletonCards count={4} />
      ) : data ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          <StatCard label="Total runs" value={data.stats.runs_total} />
          <StatCard label="Completed" value={data.stats.runs_completed} tone="success" />
          <StatCard label="Failed" value={data.stats.runs_failed} tone={data.stats.runs_failed ? "danger" : "neutral"} />
          <StatCard label="Avg duration" value={formatDuration(data.stats.avg_duration_ms)} />
          <StatCard label="Est. LLM cost" value={formatCost(data.stats.total_estimated_cost_usd)} hint={`${formatNumber(data.stats.total_tokens)} tokens`} />
        </div>
      ) : null}

      <div className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data?.agents.map((a) => (
          <Card key={a.name}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-semibold text-slate-900">{a.name}</h3>
                <p className="text-xs uppercase tracking-wide text-accent-700">{a.role}</p>
              </div>
              <span className="rounded-lg bg-slate-100 px-2 py-1 text-xs tabular-nums text-slate-600">{a.runs} runs</span>
            </div>
            <p className="mt-2 text-sm text-slate-600">{a.description}</p>
            <div className="mt-3 flex flex-wrap gap-1">
              {a.tools.length === 0 ? <span className="text-xs text-slate-400">No tools</span> : a.tools.map((t) => <Badge key={t} size="xs"><code className="font-mono">{t}</code></Badge>)}
            </div>
            <div className="mt-3 flex justify-between text-xs text-slate-500">
              <span>Avg {formatDuration(a.avg_duration_ms)}</span>
              <span>{a.last_run_at ? `Last run ${formatRelative(a.last_run_at)}` : "Never run"}</span>
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-6" title="Workflow graph" description="Nodes and edges of the LangGraph StateGraph (agents/graph.py).">
        {data ? <GraphDiagram graph={data.graph} /> : <SkeletonRows rows={3} />}
      </Card>

      <Card className="mt-6" title="Recent runs" padded={false}>
        {loading && !data ? <SkeletonRows /> : <Table columns={runColumns} rows={data?.recent_runs ?? []} rowKey={(r) => r.id} emptyState={<EmptyState title="No runs yet" description="Process an inbox email to start a workflow." />} dense />}
      </Card>
    </>
  );
}

/**
 * Deterministic layered layout for a small DAG: assign each node a depth
 * (longest path from a root) and render depth columns left-to-right with SVG edges.
 */
function GraphDiagram({ graph }: { graph: AgentsResponse["graph"] }) {
  const { nodes, edges } = graph;
  if (nodes.length === 0) return <p className="text-sm text-slate-500">Graph not available.</p>;

  const depth = new Map<string, number>();
  const incoming = new Map<string, string[]>();
  nodes.forEach((n) => incoming.set(n.id, []));
  edges.forEach((e) => incoming.get(e.target)?.push(e.source));
  const resolve = (id: string, seen = new Set<string>()): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (seen.has(id)) return 0;
    seen.add(id);
    const parents = incoming.get(id) ?? [];
    const d = parents.length === 0 ? 0 : Math.max(...parents.map((p) => resolve(p, seen))) + 1;
    depth.set(id, d);
    return d;
  };
  nodes.forEach((n) => resolve(n.id));

  const columns = new Map<number, string[]>();
  nodes.forEach((n) => {
    const d = depth.get(n.id) ?? 0;
    columns.set(d, [...(columns.get(d) ?? []), n.id]);
  });
  const colCount = Math.max(...columns.keys()) + 1;
  const rowCount = Math.max(...Array.from(columns.values()).map((c) => c.length));
  const W = 150;
  const H = 64;
  const pos = new Map<string, { x: number; y: number }>();
  columns.forEach((ids, col) => {
    ids.forEach((id, row) => {
      const offset = ((rowCount - ids.length) * H) / 2;
      pos.set(id, { x: col * W + 10, y: row * H + offset + 10 });
    });
  });
  const width = colCount * W + 20;
  const height = rowCount * H + 20;
  const label = (id: string) => nodes.find((n) => n.id === id)?.label ?? id;

  return (
    <div className="overflow-x-auto">
      <svg width={width} height={height} className="text-slate-700" role="img" aria-label="Workflow graph">
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#94a3b8" />
          </marker>
        </defs>
        {edges.map((e, i) => {
          const a = pos.get(e.source);
          const b = pos.get(e.target);
          if (!a || !b) return null;
          const x1 = a.x + 120;
          const y1 = a.y + 20;
          const x2 = b.x;
          const y2 = b.y + 20;
          const mid = (x1 + x2) / 2;
          return (
            <g key={i}>
              <path d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`} fill="none" stroke="#cbd5e1" strokeWidth="1.5" markerEnd="url(#arrow)" />
              {e.label && (
                <text x={mid} y={(y1 + y2) / 2 - 4} fontSize="9" textAnchor="middle" fill="#64748b">
                  {e.label}
                </text>
              )}
            </g>
          );
        })}
        {nodes.map((n) => {
          const p = pos.get(n.id)!;
          const terminal = n.id === "__start__" || n.id === "__end__" || n.id === "START" || n.id === "END";
          return (
            <g key={n.id} transform={`translate(${p.x},${p.y})`}>
              <rect width="120" height="40" rx="10" fill={terminal ? "#f1f5f9" : "#fff7ed"} stroke={terminal ? "#cbd5e1" : "#fed7aa"} />
              <text x="60" y="24" fontSize="10" textAnchor="middle" fill={terminal ? "#475569" : "#9a3412"} fontWeight="600">
                {label(n.id).length > 20 ? `${label(n.id).slice(0, 19)}…` : label(n.id)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
