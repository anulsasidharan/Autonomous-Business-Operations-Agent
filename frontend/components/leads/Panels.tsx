"use client";

import { useState } from "react";
import Link from "next/link";
import { Badge, Button, EmptyState, KeyValue, Textarea, Input, Timeline } from "@/components/ui";
import { fitTone, formatCurrency, formatDate, formatRelative, stageTone, titleCase } from "@/lib/format";
import type { Activity, CompanyResearch, DraftReply, Qualification, Company, Contact, Opportunity } from "@/lib/types";

/** Lead qualification result: score, fit and the reasons behind the recommendation. */
export function QualificationPanel({ qualification }: { qualification: Qualification | null }) {
  if (!qualification) return <EmptyState title="Not qualified yet" description="The qualification step runs after research and the CRM check." className="py-8" />;
  const q = qualification;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <ScoreRing score={q.score} />
        <div>
          <div className="flex items-center gap-2">
            <Badge tone={fitTone(q.fit)}>{titleCase(q.fit)} fit</Badge>
            <Badge tone="accent">Next: {titleCase(q.recommended_next_step)}</Badge>
          </div>
          <p className="mt-1 text-sm text-slate-600">{q.need}</p>
        </div>
      </div>
      <KeyValue
        columns={2}
        items={[
          { label: "Budget", value: titleCase(q.budget) },
          { label: "Authority", value: q.authority ? "Decision maker" : "Influencer / unknown" },
          { label: "Timeline", value: q.timeline || "—" },
          { label: "Score", value: `${q.score} / 100` },
        ]}
      />
      <div>
        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Reasons</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          {q.reasons.map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function ScoreRing({ score }: { score: number }) {
  const clamped = Math.max(0, Math.min(100, score));
  const r = 22;
  const c = 2 * Math.PI * r;
  const color = clamped >= 70 ? "#10b981" : clamped >= 40 ? "#f59e0b" : "#f43f5e";
  return (
    <svg width="60" height="60" viewBox="0 0 60 60" role="img" aria-label={`Score ${clamped}`}>
      <circle cx="30" cy="30" r={r} fill="none" stroke="#e2e8f0" strokeWidth="6" />
      <circle cx="30" cy="30" r={r} fill="none" stroke={color} strokeWidth="6" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - clamped / 100)} transform="rotate(-90 30 30)" />
      <text x="30" y="34" textAnchor="middle" fontSize="13" fontWeight="600" fill="#0f172a">
        {clamped}
      </text>
    </svg>
  );
}

/** Company research produced by the research agent (mock provider by default). */
export function ResearchPanel({ research }: { research: CompanyResearch | null }) {
  if (!research) return <EmptyState title="No research yet" description="The research agent enriches the company before qualification." className="py-8" />;
  return (
    <div className="space-y-4 text-sm">
      <div className="flex items-start justify-between gap-3">
        <p className="text-slate-700">{research.summary}</p>
        <Badge tone={research.provider === "web" ? "success" : "neutral"} size="xs">
          {research.provider === "web" ? "Web search" : "Mock provider"}
        </Badge>
      </div>
      <KeyValue
        columns={2}
        items={[
          { label: "Industry", value: research.industry },
          { label: "Employees", value: String(research.employee_estimate) },
        ]}
      />
      <div>
        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Tech signals</p>
        <div className="flex flex-wrap gap-1">
          {research.tech_signals.length === 0 ? <span className="text-xs text-slate-400">None detected</span> : research.tech_signals.map((t) => <Badge key={t} size="xs">{t}</Badge>)}
        </div>
      </div>
      {research.fit_notes.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Fit notes</p>
          <ul className="list-disc space-y-1 pl-5 text-slate-700">
            {research.fit_notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </div>
      )}
      {research.recent_news.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Recent news</p>
          <ul className="space-y-2">
            {research.recent_news.map((n, i) => (
              <li key={i} className="rounded-lg bg-slate-50 px-3 py-2">
                <p className="font-medium text-slate-800">{n.title}</p>
                <p className="text-xs text-slate-500">{n.date}</p>
                <p className="mt-0.5 text-xs text-slate-600">{n.snippet}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {research.sources.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Sources</p>
          <ul className="space-y-1 text-xs">
            {research.sources.map((s, i) => (
              <li key={i}>
                <a href={s.url} target="_blank" rel="noreferrer" className="text-accent-700 hover:underline">
                  {s.title}
                </a>
                <span className="ml-1 text-slate-400">{s.url}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Draft reply card. When `editable`, the operator can adjust subject/body before approving. */
export function DraftReplyPanel({
  draft,
  editable = false,
  onChange,
}: {
  draft: DraftReply | null;
  editable?: boolean;
  onChange?: (value: { subject: string; body: string }) => void;
}) {
  const [subject, setSubject] = useState(draft?.subject ?? "");
  const [body, setBody] = useState(draft?.body ?? "");
  if (!draft) return <EmptyState title="No reply drafted yet" description="The email agent drafts a personalised reply after qualification." className="py-8" />;

  function update(next: { subject?: string; body?: string }) {
    const s = next.subject ?? subject;
    const b = next.body ?? body;
    setSubject(s);
    setBody(b);
    onChange?.({ subject: s, body: b });
  }

  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={draft.requires_approval ? "warning" : "success"} size="xs">
          {draft.requires_approval ? "Requires approval before sending" : "Auto-send allowed"}
        </Badge>
        <Badge size="xs">Tone: {draft.tone}</Badge>
        {draft.products_referenced.map((p) => (
          <Badge key={p} tone="accent" size="xs">
            {p}
          </Badge>
        ))}
      </div>
      {editable ? (
        <>
          <Input value={subject} onChange={(e) => update({ subject: e.target.value })} aria-label="Subject" />
          <Textarea value={body} onChange={(e) => update({ body: e.target.value })} className="min-h-[220px] font-mono text-xs" aria-label="Body" />
          <p className="text-xs text-slate-500">Edits are sent with your approval and recorded in the audit log.</p>
        </>
      ) : (
        <div className="rounded-lg border border-slate-200 bg-slate-50">
          <p className="border-b border-slate-200 px-4 py-2 text-xs text-slate-500">
            Subject: <span className="font-medium text-slate-800">{draft.subject}</span>
          </p>
          <pre className="whitespace-pre-wrap px-4 py-3 font-sans text-sm text-slate-700">{draft.body}</pre>
        </div>
      )}
      {draft.citations.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Grounded in</p>
          <ul className="space-y-1">
            {draft.citations.map((c, i) => (
              <li key={i} className="rounded-md bg-white px-3 py-1.5 text-xs ring-1 ring-inset ring-slate-200">
                <span className="font-medium text-slate-800">{c.title}</span>
                <span className="ml-2 text-slate-500">{c.snippet}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** CRM activity history rendered as a timeline. */
export function ActivityTimeline({ activities }: { activities: Activity[] }) {
  if (activities.length === 0) return <EmptyState title="No CRM history" description="This company has no recorded activities yet." className="py-8" />;
  return (
    <Timeline
      items={activities.map((a) => ({
        id: a.id,
        title: (
          <span className="flex items-center gap-2">
            <Badge size="xs" tone={a.actor === "agent" ? "accent" : "neutral"}>
              {a.actor}
            </Badge>
            {titleCase(a.type)}
          </span>
        ),
        meta: formatRelative(a.occurred_at),
        body: a.summary,
        tone: a.actor === "agent" ? "accent" : "neutral",
      }))}
    />
  );
}

/** Snapshot of CRM records fetched by the CRM agent. */
export function CrmSnapshotPanel({ snapshot }: { snapshot: { company?: Company | null; contacts: Contact[]; opportunities: Opportunity[]; activities: Activity[] } | null }) {
  if (!snapshot) return <EmptyState title="CRM not checked yet" className="py-8" />;
  return (
    <div className="space-y-4 text-sm">
      {snapshot.company ? (
        <KeyValue
          items={[
            {
              label: "Company",
              value: (
                <Link href={`/companies/${snapshot.company.id}`} className="text-accent-700 hover:underline">
                  {snapshot.company.name}
                </Link>
              ),
            },
            { label: "Existing customer", value: <Badge tone={snapshot.company.is_existing_customer ? "success" : "neutral"}>{snapshot.company.is_existing_customer ? "Yes" : "No"}</Badge> },
            { label: "CRM id", value: <code className="text-xs">{snapshot.company.crm_id}</code> },
          ]}
        />
      ) : (
        <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">No existing CRM company record — a new one will be created after approval.</p>
      )}
      <div>
        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Contacts ({snapshot.contacts.length})</p>
        <ul className="divide-y divide-slate-100">
          {snapshot.contacts.map((c) => (
            <li key={c.id} className="flex justify-between py-1.5">
              <span className="text-slate-800">{c.name}</span>
              <span className="text-xs text-slate-500">{c.title}</span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Opportunities ({snapshot.opportunities.length})</p>
        {snapshot.opportunities.length === 0 ? (
          <p className="text-xs text-slate-400">None</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {snapshot.opportunities.map((o) => (
              <li key={o.id} className="flex items-center justify-between py-1.5">
                <span className="text-slate-800">{o.name}</span>
                <span className="flex items-center gap-2">
                  <Badge tone={stageTone(o.stage)} size="xs">
                    {titleCase(o.stage)}
                  </Badge>
                  <span className="tabular-nums text-xs text-slate-600">{formatCurrency(o.amount)}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {snapshot.activities.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Last activity</p>
          <p className="text-xs text-slate-600">
            {snapshot.activities[0].summary} <span className="text-slate-400">· {formatDate(snapshot.activities[0].occurred_at)}</span>
          </p>
        </div>
      )}
    </div>
  );
}

export function ApproveRejectBar({
  busy,
  onApprove,
  onReject,
}: {
  busy: boolean;
  onApprove: (note: string) => void;
  onReject: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  return (
    <div className="space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
      <p className="text-xs font-medium text-amber-800">This workflow is paused until a human decides.</p>
      <Input placeholder="Decision note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex gap-2">
        <Button variant="success" size="sm" loading={busy} onClick={() => onApprove(note)}>
          Approve
        </Button>
        <Button variant="danger" size="sm" disabled={busy} onClick={() => onReject(note)}>
          Reject
        </Button>
      </div>
    </div>
  );
}
