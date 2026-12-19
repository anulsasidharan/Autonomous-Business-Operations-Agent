"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { Lead, LeadStatus } from "@/lib/types";
import { fitTone, formatCurrency, formatRelative, LEAD_STATUS_LABELS, leadStatusTone, titleCase } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorState, PageHeader, Pagination, SearchInput, Select, SkeletonRows, StatusPill, Table } from "@/components/ui";
import type { Column } from "@/components/ui";

const PAGE_SIZE = 20;

function LeadsTable() {
  const router = useRouter();
  const params = useSearchParams();
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const { data, loading, error, refresh } = useAsync(() => api.leads.list({ status, search, page, page_size: PAGE_SIZE }), [status, search, page]);

  const columns: Column<Lead>[] = [
    {
      key: "company",
      header: "Company",
      render: (l) => (
        <div>
          <p className="font-medium text-slate-900">{l.company_name}</p>
          <p className="text-xs text-slate-500">
            {l.contact_name} · {l.contact_email}
          </p>
        </div>
      ),
    },
    { key: "status", header: "Status", render: (l) => <StatusPill label={LEAD_STATUS_LABELS[l.status] ?? l.status} tone={leadStatusTone(l.status)} /> },
    { key: "score", header: "Score", render: (l) => <span className="tabular-nums">{l.score ?? "—"}</span> },
    { key: "fit", header: "Fit", render: (l) => (l.fit ? <Badge tone={fitTone(l.fit)}>{titleCase(l.fit)}</Badge> : <span className="text-slate-400">—</span>) },
    { key: "value", header: "Est. value", align: "right", render: (l) => <span className="tabular-nums">{formatCurrency(l.estimated_value)}</span> },
    { key: "source", header: "Source", render: (l) => <span className="text-slate-600">{titleCase(l.source)}</span> },
    { key: "updated", header: "Updated", render: (l) => <span className="text-slate-500">{formatRelative(l.updated_at)}</span> },
  ];

  return (
    <Card padded={false}>
      <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row">
        <SearchInput
          placeholder="Search company or contact…"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          className="sm:w-72"
        />
        <Select
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
          className="sm:w-48"
        >
          <option value="">All statuses</option>
          {(Object.keys(LEAD_STATUS_LABELS) as LeadStatus[]).map((s) => (
            <option key={s} value={s}>
              {LEAD_STATUS_LABELS[s]}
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
          rowKey={(l) => l.id}
          onRowClick={(l) => router.push(`/leads/${l.id}`)}
          emptyState={<EmptyState title="No leads" description="Process an inbox email to create the first lead." />}
        />
      )}
      {data && <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} />}
    </Card>
  );
}

export default function LeadsPage() {
  return (
    <>
      <PageHeader title="Leads" description="Every inbound inquiry the operations agent has researched, qualified and acted on." />
      <Suspense fallback={<SkeletonRows rows={8} />}>
        <LeadsTable />
      </Suspense>
    </>
  );
}
