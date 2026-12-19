"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { Company } from "@/lib/types";
import { formatRelative } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorState, PageHeader, SearchInput, SkeletonRows, Table } from "@/components/ui";
import type { Column } from "@/components/ui";

export default function CompaniesPage() {
  const router = useRouter();
  const [search, setSearch] = useState("");
  const { data, loading, error, refresh } = useAsync(() => api.companies.list(search), [search]);

  const columns: Column<Company>[] = [
    {
      key: "name",
      header: "Company",
      render: (c) => (
        <div>
          <p className="font-medium text-slate-900">{c.name}</p>
          <p className="text-xs text-slate-500">{c.domain}</p>
        </div>
      ),
    },
    { key: "industry", header: "Industry", render: (c) => c.industry },
    { key: "size", header: "Size", render: (c) => <span className="tabular-nums">{c.size_band}</span> },
    { key: "region", header: "Region", render: (c) => c.region },
    { key: "customer", header: "Relationship", render: (c) => <Badge tone={c.is_existing_customer ? "success" : "neutral"}>{c.is_existing_customer ? "Customer" : "Prospect"}</Badge> },
    { key: "crm", header: "CRM id", render: (c) => <code className="font-mono text-xs text-slate-500">{c.crm_id}</code> },
    { key: "created", header: "Created", render: (c) => <span className="text-slate-500">{formatRelative(c.created_at)}</span> },
  ];

  return (
    <>
      <PageHeader title="Companies" description="Accounts known to the CRM adapter, enriched by the research agent." />
      <Card padded={false}>
        <div className="border-b border-slate-100 p-4">
          <SearchInput placeholder="Search companies…" value={search} onChange={(e) => setSearch(e.target.value)} className="sm:w-72" />
        </div>
        {error && !data && (
          <div className="p-4">
            <ErrorState message={error} onRetry={refresh} />
          </div>
        )}
        {loading && !data ? (
          <SkeletonRows rows={8} />
        ) : (
          <Table columns={columns} rows={data ?? []} rowKey={(c) => c.id} onRowClick={(c) => router.push(`/companies/${c.id}`)} emptyState={<EmptyState title="No companies" />} />
        )}
      </Card>
    </>
  );
}
