"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { Lead, MemoryItem, Opportunity } from "@/lib/types";
import { fitTone, formatCurrency, formatRelative, LEAD_STATUS_LABELS, leadStatusTone, stageTone, titleCase } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorState, KeyValue, PageHeader, Skeleton, StatusPill, Table } from "@/components/ui";
import type { Column } from "@/components/ui";
import { ActivityTimeline } from "@/components/leads/Panels";

const SCOPE_INFO: Record<MemoryItem["scope"], { label: string; description: string }> = {
  working: { label: "Working memory", description: "Current task and immediate data (short-lived, Redis)." },
  semantic: { label: "Semantic memory", description: "Product information, company knowledge, policies." },
  episodic: { label: "Episodic memory", description: "Past interactions, actions and their outcomes." },
  long_term: { label: "Long-term memory", description: "Durable customer and organisational history." },
};

export default function CompanyDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: company, loading, error, refresh } = useAsync(() => api.companies.get(id), [id]);

  if (error && !company) return <ErrorState message={error} onRetry={refresh} />;
  if (!company || loading) return <Skeleton className="h-64" />;

  const leadColumns: Column<Lead>[] = [
    { key: "contact", header: "Contact", render: (l) => l.contact_name },
    { key: "status", header: "Status", render: (l) => <StatusPill label={LEAD_STATUS_LABELS[l.status]} tone={leadStatusTone(l.status)} /> },
    { key: "fit", header: "Fit", render: (l) => (l.fit ? <Badge tone={fitTone(l.fit)}>{titleCase(l.fit)}</Badge> : "—") },
    { key: "updated", header: "Updated", render: (l) => <span className="text-slate-500">{formatRelative(l.updated_at)}</span> },
  ];
  const oppColumns: Column<Opportunity>[] = [
    { key: "name", header: "Opportunity", render: (o) => <span className="font-medium text-slate-900">{o.name}</span> },
    { key: "stage", header: "Stage", render: (o) => <Badge tone={stageTone(o.stage)}>{titleCase(o.stage)}</Badge> },
    { key: "amount", header: "Amount", align: "right", render: (o) => <span className="tabular-nums">{formatCurrency(o.amount)}</span> },
    { key: "owner", header: "Owner", render: (o) => o.owner },
  ];

  const memoryByScope = (["working", "semantic", "episodic", "long_term"] as const).map((scope) => ({
    scope,
    items: company.memory.filter((m) => m.scope === scope),
  }));

  return (
    <>
      <PageHeader
        breadcrumb={
          <Link href="/companies" className="hover:text-accent-700">
            ← Companies
          </Link>
        }
        title={
          <span className="flex items-center gap-3">
            {company.name}
            <Badge tone={company.is_existing_customer ? "success" : "neutral"}>{company.is_existing_customer ? "Existing customer" : "Prospect"}</Badge>
          </span>
        }
        description={`${company.industry} · ${company.size_band} employees · ${company.region}`}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Profile">
          <KeyValue
            items={[
              { label: "Domain", value: company.domain },
              {
                label: "Website",
                value: (
                  <a href={company.website} target="_blank" rel="noreferrer" className="text-accent-700 hover:underline">
                    {company.website}
                  </a>
                ),
              },
              { label: "CRM id", value: <code className="text-xs">{company.crm_id}</code> },
              { label: "In CRM since", value: formatRelative(company.created_at) },
            ]}
          />
        </Card>
        <Card title="Contacts" className="lg:col-span-2">
          {company.contacts.length === 0 ? (
            <EmptyState title="No contacts" className="py-6" />
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {company.contacts.map((c) => (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>
                    <span className="font-medium text-slate-900">{c.name}</span> <span className="text-slate-500">· {c.title}</span>
                  </span>
                  <span className="text-xs text-slate-500">
                    {c.email}
                    {c.phone && ` · ${c.phone}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Leads" padded={false} className="lg:col-span-2">
          <Table columns={leadColumns} rows={company.leads} rowKey={(l) => l.id} onRowClick={(l) => router.push(`/leads/${l.id}`)} emptyState={<EmptyState title="No leads" />} dense />
        </Card>
        <Card title="Opportunities" padded={false}>
          <Table columns={oppColumns} rows={company.opportunities} rowKey={(o) => o.id} emptyState={<EmptyState title="No opportunities" />} dense />
        </Card>

        <Card title="Activity history" className="lg:col-span-2">
          <ActivityTimeline activities={company.activities} />
        </Card>
        <Card title="Memory" description="What the agents remember about this company, by memory type.">
          <div className="space-y-4">
            {memoryByScope.map(({ scope, items }) => (
              <div key={scope}>
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">{SCOPE_INFO[scope].label}</p>
                <p className="text-[11px] text-slate-400">{SCOPE_INFO[scope].description}</p>
                {items.length === 0 ? (
                  <p className="mt-1 text-xs text-slate-400">Nothing stored.</p>
                ) : (
                  <ul className="mt-1 space-y-1">
                    {items.map((m) => (
                      <li key={m.id} className="rounded-md bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700">
                        {m.content}
                        <span className="ml-1 text-slate-400">· {formatRelative(m.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </Card>
      </div>
    </>
  );
}
