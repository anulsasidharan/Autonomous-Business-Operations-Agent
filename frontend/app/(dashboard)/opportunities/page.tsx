"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import type { Opportunity, OpportunityStage } from "@/lib/types";
import { formatCurrency, formatRelative, STAGE_ORDER, stageTone, titleCase } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorState, PageHeader, Select, SkeletonCards, Tabs } from "@/components/ui";

export default function OpportunitiesPage() {
  const [view, setView] = useState<"board" | "table">("board");
  const [stageFilter, setStageFilter] = useState("");
  const { data, loading, error, refresh, setData } = useAsync(() => api.opportunities.list(stageFilter), [stageFilter]);
  const [notice, setNotice] = useState<string | null>(null);

  const move = useAction(async (opp: Opportunity, stage: OpportunityStage) => {
    const res = await api.opportunities.update(opp.id, { stage });
    if ("approval_request_id" in res) {
      setNotice(`Stage change for “${opp.name}” needs approval (request ${res.approval_request_id.slice(0, 8)}). See Approvals.`);
      return;
    }
    setData((prev) => (prev ? prev.map((o) => (o.id === opp.id ? res : o)) : prev));
  });

  const total = (data ?? []).filter((o) => !o.stage.startsWith("closed")).reduce((s, o) => s + o.amount, 0);

  return (
    <>
      <PageHeader
        title="Opportunities"
        description={`Pipeline from the CRM adapter · open value ${formatCurrency(total)}. Stage changes are CRM mutations and may require approval.`}
        actions={
          <Tabs
            items={[
              { key: "board", label: "Board" },
              { key: "table", label: "Table" },
            ]}
            value={view}
            onChange={setView}
          />
        }
      />
      {error && !data && <ErrorState message={error} onRetry={refresh} />}
      {move.error && <ErrorState message={move.error} />}
      {notice && (
        <p className="mb-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-inset ring-amber-200">
          {notice}{" "}
          <Link href="/approvals" className="font-medium underline">
            Open approvals
          </Link>
        </p>
      )}

      {loading && !data ? (
        <SkeletonCards count={5} />
      ) : view === "board" ? (
        <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-5">
          {STAGE_ORDER.map((stage) => {
            const items = (data ?? []).filter((o) => o.stage === stage);
            return (
              <div key={stage} className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
                <div className="mb-3 flex items-center justify-between">
                  <Badge tone={stageTone(stage)}>{titleCase(stage)}</Badge>
                  <span className="text-xs tabular-nums text-slate-500">{items.length}</span>
                </div>
                <div className="space-y-2">
                  {items.length === 0 && <p className="py-4 text-center text-xs text-slate-400">Empty</p>}
                  {items.map((o) => (
                    <article key={o.id} className="rounded-lg border border-slate-200 bg-white p-3 shadow-card">
                      <p className="text-sm font-medium text-slate-900">{o.name}</p>
                      <p className="text-xs text-slate-500">
                        <Link href={`/companies/${o.company_id}`} className="hover:text-accent-700">
                          company
                        </Link>{" "}
                        · {o.owner}
                      </p>
                      <p className="mt-1 text-sm tabular-nums text-slate-800">{formatCurrency(o.amount)}</p>
                      <Select value={o.stage} onChange={(e) => move.run(o, e.target.value as OpportunityStage)} className="mt-2 h-8 py-1 text-xs" aria-label="Move stage">
                        {STAGE_ORDER.map((s) => (
                          <option key={s} value={s}>
                            {titleCase(s)}
                          </option>
                        ))}
                      </Select>
                    </article>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <Card padded={false}>
          <div className="border-b border-slate-100 p-4">
            <Select value={stageFilter} onChange={(e) => setStageFilter(e.target.value)} className="sm:w-48">
              <option value="">All stages</option>
              {STAGE_ORDER.map((s) => (
                <option key={s} value={s}>
                  {titleCase(s)}
                </option>
              ))}
            </Select>
          </div>
          {(data ?? []).length === 0 ? (
            <EmptyState title="No opportunities" className="m-4" />
          ) : (
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Opportunity</th>
                  <th className="px-4 py-2.5">Stage</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                  <th className="px-4 py-2.5">Owner</th>
                  <th className="px-4 py-2.5">Close date</th>
                  <th className="px-4 py-2.5">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data ?? []).map((o) => (
                  <tr key={o.id}>
                    <td className="px-4 py-2.5 font-medium text-slate-900">{o.name}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone={stageTone(o.stage)}>{titleCase(o.stage)}</Badge>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{formatCurrency(o.amount)}</td>
                    <td className="px-4 py-2.5">{o.owner}</td>
                    <td className="px-4 py-2.5 text-slate-500">{o.close_date ?? "—"}</td>
                    <td className="px-4 py-2.5 text-slate-500">{formatRelative(o.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}
    </>
  );
}
