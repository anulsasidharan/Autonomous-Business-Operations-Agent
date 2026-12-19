"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import type { DocumentKind, LeadDetail } from "@/lib/types";
import { fitTone, formatCurrency, formatDate, formatRelative, LEAD_STATUS_LABELS, leadStatusTone, titleCase, workflowTone } from "@/lib/format";
import { Badge, Button, Card, Drawer, EmptyState, ErrorState, KeyValue, PageHeader, Select, Skeleton, StatusPill, Tabs } from "@/components/ui";
import { ActivityTimeline, DraftReplyPanel, QualificationPanel, ResearchPanel, ScoreRing } from "@/components/leads/Panels";
import { WorkflowSteps } from "@/components/workflows/WorkflowSteps";

type Tab = "overview" | "research" | "crm" | "reply" | "documents" | "tasks" | "workflow";

export default function LeadDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: lead, loading, error, refresh, setData } = useAsync(() => api.leads.get(id), [id]);
  const [tab, setTab] = useState<Tab>("overview");

  const updateStatus = useAction(async (status: string) => {
    const updated = await api.leads.update(id, { status });
    setData((prev) => (prev ? { ...prev, ...updated } : prev));
  });

  if (error && !lead) return <ErrorState message={error} onRetry={refresh} />;
  if (!lead || loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <>
      <PageHeader
        breadcrumb={
          <Link href="/leads" className="hover:text-accent-700">
            ← Leads
          </Link>
        }
        title={
          <span className="flex flex-wrap items-center gap-3">
            {lead.company_name}
            <StatusPill label={LEAD_STATUS_LABELS[lead.status] ?? lead.status} tone={leadStatusTone(lead.status)} />
            {lead.fit && <Badge tone={fitTone(lead.fit)}>{titleCase(lead.fit)} fit</Badge>}
            {lead.score !== null && <Badge tone="neutral">Score {lead.score}</Badge>}
          </span>
        }
        description={`${lead.contact_name} · ${lead.contact_email} · via ${titleCase(lead.source)} · created ${formatRelative(lead.created_at)}`}
        actions={
          <>
            <Select value={lead.status} onChange={(e) => updateStatus.run(e.target.value)} className="w-44" aria-label="Lead status">
              {Object.entries(LEAD_STATUS_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
            {lead.workflow ? (
              <Link href={`/workflows/${lead.workflow.id}`}>
                <Button variant="secondary">Open workflow</Button>
              </Link>
            ) : lead.email?.id ? (
              <Link href="/inbox">
                <Button>Process in inbox</Button>
              </Link>
            ) : null}
          </>
        }
      />
      {updateStatus.error && <ErrorState message={updateStatus.error} />}

      <Tabs
        className="mb-4"
        items={[
          { key: "overview", label: "Overview" },
          { key: "research", label: "Research" },
          { key: "crm", label: "CRM history", count: lead.crm_history.length },
          { key: "reply", label: "Draft reply" },
          { key: "documents", label: "Documents", count: lead.documents.length },
          { key: "tasks", label: "Tasks & meetings", count: lead.tasks.length + lead.meetings.length },
          { key: "workflow", label: "Workflow" },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === "overview" && <Overview lead={lead} />}
      {tab === "research" && (
        <Card title="Company research" description="Produced by the research agent (mock provider; swap in a web search tool later).">
          <ResearchPanel research={lead.research} />
        </Card>
      )}
      {tab === "crm" && (
        <Card title="CRM history" description="Activities from the CRM adapter (mock in demo mode).">
          <ActivityTimeline activities={lead.crm_history} />
        </Card>
      )}
      {tab === "reply" && (
        <Card title="Drafted reply" description="External sending always requires a human action.">
          <DraftReplyPanel draft={lead.drafted_reply} />
        </Card>
      )}
      {tab === "documents" && <Documents lead={lead} onChanged={refresh} />}
      {tab === "tasks" && <TasksMeetings lead={lead} />}
      {tab === "workflow" && (
        <Card
          title="Workflow"
          description={lead.workflow ? `Run ${lead.workflow.id.slice(0, 8)} · ${lead.workflow.status.replace(/_/g, " ")}` : "No workflow has run for this lead yet."}
          actions={
            lead.workflow && (
              <Link href={`/workflows/${lead.workflow.id}`} className="text-xs font-medium text-accent-700 hover:underline">
                Open full workflow screen
              </Link>
            )
          }
        >
          {lead.workflow ? (
            <div className="grid gap-6 md:grid-cols-2">
              <WorkflowSteps steps={lead.workflow.steps} compact />
              <div className="space-y-2 text-sm">
                <StatusPill label={lead.workflow.status.replace(/_/g, " ")} tone={workflowTone(lead.workflow.status)} pulse={lead.workflow.status === "running"} />
                <KeyValue
                  items={[
                    { label: "Current step", value: lead.workflow.current_step ? titleCase(lead.workflow.current_step) : "—" },
                    { label: "Approval", value: titleCase(lead.workflow.approval_status) },
                    { label: "Started", value: formatDate(lead.workflow.started_at) },
                    { label: "Finished", value: formatDate(lead.workflow.finished_at) },
                  ]}
                />
              </div>
            </div>
          ) : (
            <EmptyState title="No workflow yet" description="Process the originating email from the inbox to start one." className="py-8" />
          )}
        </Card>
      )}
    </>
  );
}

function Overview({ lead }: { lead: LeadDetail }) {
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Contact">
        <KeyValue
          items={[
            { label: "Name", value: lead.contact.name },
            { label: "Title", value: lead.contact.title },
            { label: "Email", value: lead.contact.email },
            { label: "Phone", value: lead.contact.phone ?? "—" },
            { label: "CRM id", value: <code className="text-xs">{lead.contact.crm_id}</code> },
          ]}
        />
      </Card>
      <Card title="Company">
        <KeyValue
          items={[
            {
              label: "Name",
              value: (
                <Link href={`/companies/${lead.company.id}`} className="text-accent-700 hover:underline">
                  {lead.company.name}
                </Link>
              ),
            },
            { label: "Industry", value: lead.company.industry },
            { label: "Size", value: `${lead.company.size_band} employees` },
            { label: "Region", value: lead.company.region },
            { label: "Existing customer", value: <Badge tone={lead.company.is_existing_customer ? "success" : "neutral"}>{lead.company.is_existing_customer ? "Yes" : "No"}</Badge> },
            { label: "Est. value", value: formatCurrency(lead.estimated_value) },
          ]}
        />
      </Card>
      <Card title="Qualification" description="Score, fit and recommended next step.">
        {lead.qualification ? (
          <QualificationPanel qualification={lead.qualification} />
        ) : lead.score !== null ? (
          <div className="flex items-center gap-3">
            <ScoreRing score={lead.score} />
            <p className="text-sm text-slate-500">Score recorded; detailed qualification not available.</p>
          </div>
        ) : (
          <EmptyState title="Not qualified yet" className="py-6" />
        )}
      </Card>
      {lead.email && (
        <Card title="Originating email" className="lg:col-span-3" description={`${lead.email.from_name} <${lead.email.from_email}> · ${formatDate(lead.email.received_at)}`}>
          <p className="text-sm font-medium text-slate-800">{lead.email.subject}</p>
          <pre className="mt-2 max-h-56 overflow-y-auto whitespace-pre-wrap font-sans text-sm text-slate-600">{lead.email.body}</pre>
        </Card>
      )}
    </div>
  );
}

const DOC_KINDS: DocumentKind[] = ["proposal", "meeting_summary", "sales_brief", "follow_up"];

function Documents({ lead, onChanged }: { lead: LeadDetail; onChanged: () => void }) {
  const [kind, setKind] = useState<DocumentKind>("sales_brief");
  const [openId, setOpenId] = useState<string | null>(null);
  const doc = useAsync(() => (openId ? api.documents.get(openId) : Promise.resolve(null)), [openId]);
  const generate = useAction(async () => {
    await api.documents.generate(lead.id, kind);
    onChanged();
  });
  return (
    <Card
      title="Documents"
      description="Generated by the document agent from the lead context and product knowledge."
      actions={
        <>
          <Select value={kind} onChange={(e) => setKind(e.target.value as DocumentKind)} className="w-40">
            {DOC_KINDS.map((k) => (
              <option key={k} value={k}>
                {titleCase(k)}
              </option>
            ))}
          </Select>
          <Button size="sm" onClick={() => generate.run()} loading={generate.busy}>
            Generate
          </Button>
        </>
      }
    >
      {generate.error && <ErrorState message={generate.error} />}
      {lead.documents.length === 0 ? (
        <EmptyState title="No documents" description="Generate a sales brief or proposal for this lead." className="py-8" />
      ) : (
        <ul className="divide-y divide-slate-100">
          {lead.documents.map((d) => (
            <li key={d.id} className="flex items-start justify-between gap-4 py-3">
              <div className="min-w-0">
                <button type="button" onClick={() => setOpenId(d.id)} className="text-sm font-medium text-slate-900 hover:text-accent-700">
                  {d.title}
                </button>
                <p className="line-clamp-2 text-xs text-slate-500">{d.content_preview}</p>
              </div>
              <div className="shrink-0 text-right text-xs text-slate-500">
                <Badge size="xs">{titleCase(d.kind)}</Badge>
                <p className="mt-1">{formatRelative(d.created_at)}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Drawer open={!!openId} onClose={() => setOpenId(null)} title={doc.data?.title ?? "Document"}>
        {doc.data ? <pre className="whitespace-pre-wrap font-sans text-sm text-slate-700">{doc.data.content}</pre> : <Skeleton className="h-64" />}
      </Drawer>
    </Card>
  );
}

function TasksMeetings({ lead }: { lead: LeadDetail }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Follow-up tasks" description="Created by the follow-up agent.">
        {lead.tasks.length === 0 ? (
          <EmptyState title="No tasks" className="py-8" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {lead.tasks.map((t) => (
              <li key={t.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                <div>
                  <p className={t.status === "done" ? "text-slate-400 line-through" : "text-slate-800"}>{t.title}</p>
                  <p className="text-xs text-slate-500">{t.description}</p>
                </div>
                <div className="shrink-0 text-right text-xs">
                  <Badge tone={t.status === "done" ? "success" : "warning"} size="xs">
                    {t.status}
                  </Badge>
                  <p className="mt-1 text-slate-500">due {formatDate(t.due_at)}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Meetings" description="Proposed by the calendar agent (mock provider in demo mode).">
        {lead.meetings.length === 0 ? (
          <EmptyState title="No meetings" className="py-8" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {lead.meetings.map((m) => (
              <li key={m.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                <div>
                  <p className="text-slate-800">{m.title}</p>
                  <p className="text-xs text-slate-500">
                    {formatDate(m.start)} · {titleCase(m.location)} · {m.attendees.join(", ")}
                  </p>
                </div>
                <Badge tone={m.status === "confirmed" ? "success" : m.status === "cancelled" ? "danger" : "warning"} size="xs">
                  {m.status}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
