"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import type { Email, Folder, SimulateTemplate } from "@/lib/types";
import { classificationTone, formatDate, formatRelative, initials, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Input, Modal, PageHeader, SearchInput, Select, SkeletonRows, Tabs, Textarea } from "@/components/ui";
import { cn } from "@/lib/cn";

const TEMPLATES: { value: SimulateTemplate; label: string }[] = [
  { value: "enterprise_inquiry", label: "Enterprise inquiry (high value)" },
  { value: "smb_pricing", label: "SMB pricing question" },
  { value: "support_misrouted", label: "Support request sent to sales" },
  { value: "partnership", label: "Partnership proposal" },
  { value: "spam", label: "Spam / prompt injection attempt" },
  { value: "custom", label: "Custom email" },
];

export default function InboxPage() {
  const router = useRouter();
  const [folder, setFolder] = useState<Folder>("inbox");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [simulateOpen, setSimulateOpen] = useState(false);

  const list = useAsync(() => api.inbox.list({ folder, search }), [folder, search]);
  const emails = useMemo(() => list.data ?? [], [list.data]);
  const selected = emails.find((e) => e.id === selectedId) ?? emails[0] ?? null;

  useEffect(() => {
    if (!selectedId && emails.length > 0) setSelectedId(emails[0].id);
  }, [emails, selectedId]);

  const process = useAction(async (email: Email) => {
    const res = await api.inbox.process(email.id);
    router.push(`/workflows/${res.workflow_run_id}`);
  });

  return (
    <>
      <PageHeader
        title="Inbox"
        description="Demo mailbox. Every email is untrusted input: it is classified, screened for prompt injection and only then handed to the lead workflow."
        actions={
          <Button variant="secondary" onClick={() => setSimulateOpen(true)}>
            Simulate incoming email
          </Button>
        }
      />
      {list.error && !list.data && <ErrorState message={list.error} onRetry={list.refresh} />}

      <div className="grid gap-4 lg:grid-cols-5">
        <Card padded={false} className="lg:col-span-2">
          <div className="space-y-3 border-b border-slate-100 p-3">
            <Tabs
              items={[
                { key: "inbox", label: "Inbox" },
                { key: "processed", label: "Processed" },
                { key: "all", label: "All" },
              ]}
              value={folder}
              onChange={(f) => {
                setFolder(f);
                setSelectedId(null);
              }}
            />
            <SearchInput placeholder="Search sender, subject…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {list.loading && !list.data ? (
            <SkeletonRows rows={6} />
          ) : emails.length === 0 ? (
            <EmptyState title="No emails" description="Use “Simulate incoming email” to create one." className="m-3" />
          ) : (
            <ul className="scroll-thin max-h-[70vh] divide-y divide-slate-100 overflow-y-auto">
              {emails.map((e) => (
                <li key={e.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(e.id)}
                    className={cn("flex w-full items-start gap-3 px-4 py-3 text-left transition hover:bg-slate-50", selected?.id === e.id && "bg-accent-50/60")}
                  >
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-200 text-xs font-semibold text-slate-700">{initials(e.from_name)}</span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-baseline justify-between gap-2">
                        <span className={cn("truncate text-sm", e.processed ? "text-slate-600" : "font-semibold text-slate-900")}>{e.from_name}</span>
                        <span className="shrink-0 text-[11px] text-slate-400">{formatRelative(e.received_at)}</span>
                      </span>
                      <span className="block truncate text-sm text-slate-700">{e.subject}</span>
                      <span className="mt-1 flex flex-wrap gap-1">
                        {e.classification && (
                          <Badge tone={classificationTone(e.classification)} size="xs">
                            {titleCase(e.classification)}
                          </Badge>
                        )}
                        {e.injection_flagged && (
                          <Badge tone="danger" size="xs">
                            Injection flagged
                          </Badge>
                        )}
                        {e.processed && (
                          <Badge tone="success" size="xs">
                            Processed
                          </Badge>
                        )}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card padded={false} className="lg:col-span-3">
          {selected ? (
            <ReadingPane email={selected} onProcess={() => process.run(selected)} busy={process.busy} error={process.error} />
          ) : (
            <EmptyState title="Select an email" description="Choose a message on the left to read it." className="m-6" />
          )}
        </Card>
      </div>

      <SimulateModal
        open={simulateOpen}
        onClose={() => setSimulateOpen(false)}
        onCreated={(email) => {
          setSimulateOpen(false);
          setFolder("inbox");
          setSelectedId(email.id);
          void list.refresh();
        }}
      />
    </>
  );
}

function ReadingPane({ email, onProcess, busy, error }: { email: Email; onProcess: () => void; busy: boolean; error: string | null }) {
  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-100 px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-slate-900">{email.subject}</h2>
            <p className="mt-1 text-sm text-slate-600">
              <span className="font-medium text-slate-800">{email.from_name}</span> &lt;{email.from_email}&gt;
              <span className="text-slate-400"> → {email.to_email}</span>
            </p>
            <p className="text-xs text-slate-400">{formatDate(email.received_at)}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {email.classification && <Badge tone={classificationTone(email.classification)}>{titleCase(email.classification)}</Badge>}
            {email.workflow_run_id ? (
              <Link href={`/workflows/${email.workflow_run_id}`}>
                <Button size="sm" variant="secondary">
                  Open workflow
                </Button>
              </Link>
            ) : (
              <Button size="sm" onClick={onProcess} loading={busy}>
                Process with AI
              </Button>
            )}
          </div>
        </div>
        {email.injection_flagged && (
          <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800 ring-1 ring-inset ring-rose-200">
            <span className="font-semibold">Prompt-injection pattern detected.</span> The content stays data, never instructions: the agents receive it inside an
            untrusted-content wrapper and the guardrail flags it for a human.
          </p>
        )}
        {error && <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-inset ring-rose-200">{error}</p>}
      </header>
      <pre className="scroll-thin max-h-[60vh] flex-1 overflow-y-auto whitespace-pre-wrap px-5 py-4 font-sans text-sm leading-relaxed text-slate-700">{email.body}</pre>
      {email.lead_id && (
        <footer className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
          Linked lead:{" "}
          <Link href={`/leads/${email.lead_id}`} className="text-accent-700 hover:underline">
            {email.lead_id}
          </Link>
        </footer>
      )}
    </div>
  );
}

function SimulateModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (email: Email) => void }) {
  const [template, setTemplate] = useState<SimulateTemplate>("enterprise_inquiry");
  const [custom, setCustom] = useState({ from_email: "", from_name: "", company: "", subject: "", body: "" });
  const create = useAction(async () => {
    const email = await api.inbox.simulate(template, template === "custom" ? custom : undefined);
    onCreated(email);
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Simulate incoming email"
      description="Creates a demo email in the inbox. In production this would arrive through an email integration (IMAP / Gmail / Microsoft Graph)."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => create.run()} loading={create.busy}>
            Create email
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Template">
          <Select value={template} onChange={(e) => setTemplate(e.target.value as SimulateTemplate)}>
            {TEMPLATES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        </Field>
        {template === "custom" && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="From name">
              <Input value={custom.from_name} onChange={(e) => setCustom({ ...custom, from_name: e.target.value })} />
            </Field>
            <Field label="From email">
              <Input type="email" value={custom.from_email} onChange={(e) => setCustom({ ...custom, from_email: e.target.value })} />
            </Field>
            <Field label="Company" className="sm:col-span-2">
              <Input value={custom.company} onChange={(e) => setCustom({ ...custom, company: e.target.value })} />
            </Field>
            <Field label="Subject" className="sm:col-span-2">
              <Input value={custom.subject} onChange={(e) => setCustom({ ...custom, subject: e.target.value })} />
            </Field>
            <Field label="Body" className="sm:col-span-2">
              <Textarea value={custom.body} onChange={(e) => setCustom({ ...custom, body: e.target.value })} />
            </Field>
          </div>
        )}
        {create.error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-inset ring-rose-200">{create.error}</p>}
      </div>
    </Modal>
  );
}
