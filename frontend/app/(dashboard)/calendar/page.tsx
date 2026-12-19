"use client";

import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import type { Lead, Meeting, Slot } from "@/lib/types";
import { formatDate, formatTime, titleCase } from "@/lib/format";
import { Badge, Button, Card, ErrorState, Field, Input, Modal, PageHeader, Select, Skeleton } from "@/components/ui";
import { cn } from "@/lib/cn";

const HOURS = Array.from({ length: 11 }, (_, i) => 8 + i); // 08:00 – 18:00
const DAY_MS = 24 * 60 * 60 * 1000;

function startOfWeek(d: Date): Date {
  const date = new Date(d);
  const day = (date.getDay() + 6) % 7; // Monday = 0
  date.setDate(date.getDate() - day);
  date.setHours(0, 0, 0, 0);
  return date;
}

export default function CalendarPage() {
  const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
  const weekEnd = useMemo(() => new Date(weekStart.getTime() + 7 * DAY_MS), [weekStart]);
  const range = { from: weekStart.toISOString(), to: weekEnd.toISOString() };

  const meetings = useAsync(() => api.calendar.meetings(range), [weekStart]);
  const slots = useAsync(() => api.calendar.slots({ ...range, duration_minutes: 30 }), [weekStart]);
  const [selected, setSelected] = useState<Meeting | null>(null);
  const [proposeOpen, setProposeOpen] = useState(false);
  const [prefill, setPrefill] = useState<Slot | null>(null);

  const days = Array.from({ length: 7 }, (_, i) => new Date(weekStart.getTime() + i * DAY_MS));

  function place(startIso: string, endIso: string) {
    const start = new Date(startIso);
    const end = new Date(endIso);
    const dayIndex = Math.floor((start.getTime() - weekStart.getTime()) / DAY_MS);
    const top = ((start.getHours() + start.getMinutes() / 60 - HOURS[0]) / HOURS.length) * 100;
    const height = Math.max(4, (((end.getTime() - start.getTime()) / 3600000) / HOURS.length) * 100);
    return { dayIndex, top, height };
  }

  return (
    <>
      <PageHeader
        title="Calendar"
        description="Meetings proposed by the calendar agent and free slots it can offer. Mock provider in demo mode; Google / Microsoft adapters are the production extension."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => setWeekStart(new Date(weekStart.getTime() - 7 * DAY_MS))}>
              ← Previous
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setWeekStart(startOfWeek(new Date()))}>
              This week
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setWeekStart(new Date(weekStart.getTime() + 7 * DAY_MS))}>
              Next →
            </Button>
            <Button
              size="sm"
              onClick={() => {
                setPrefill(null);
                setProposeOpen(true);
              }}
            >
              Propose meeting
            </Button>
          </>
        }
      />
      {meetings.error && !meetings.data && <ErrorState message={meetings.error} onRetry={meetings.refresh} />}

      <Card padded={false}>
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3 text-sm">
          <span className="font-medium text-slate-800">
            {days[0].toLocaleDateString(undefined, { month: "short", day: "numeric" })} – {days[6].toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
          </span>
          <span className="flex items-center gap-3 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm bg-accent-500" /> meeting
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-sm border border-dashed border-emerald-400 bg-emerald-50" /> free slot
            </span>
          </span>
        </div>
        {meetings.loading && !meetings.data ? (
          <Skeleton className="m-4 h-96" />
        ) : (
          <div className="scroll-thin overflow-x-auto">
            <div className="grid min-w-[840px] grid-cols-[56px_repeat(7,1fr)]">
              <div />
              {days.map((d) => (
                <div key={d.toISOString()} className={cn("border-b border-l border-slate-100 px-2 py-2 text-center text-xs font-medium", d.toDateString() === new Date().toDateString() ? "text-accent-700" : "text-slate-600")}>
                  {d.toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}
                </div>
              ))}
              <div className="relative">
                {HOURS.map((h) => (
                  <div key={h} className="h-14 border-b border-slate-100 pr-2 text-right text-[10px] text-slate-400">
                    {String(h).padStart(2, "0")}:00
                  </div>
                ))}
              </div>
              {days.map((d, dayIndex) => (
                <div key={d.toISOString()} className="relative border-l border-slate-100">
                  {HOURS.map((h) => (
                    <div key={h} className="h-14 border-b border-slate-100" />
                  ))}
                  {(slots.data?.slots ?? [])
                    .filter((s) => place(s.start, s.end).dayIndex === dayIndex)
                    .map((s) => {
                      const p = place(s.start, s.end);
                      return (
                        <button
                          key={s.start}
                          type="button"
                          title={`Free ${formatTime(s.start)} – ${formatTime(s.end)}`}
                          onClick={() => {
                            setPrefill(s);
                            setProposeOpen(true);
                          }}
                          className="absolute inset-x-1 rounded-md border border-dashed border-emerald-400 bg-emerald-50/70 hover:bg-emerald-100"
                          style={{ top: `${p.top}%`, height: `${p.height}%` }}
                        />
                      );
                    })}
                  {(meetings.data ?? [])
                    .filter((m) => place(m.start, m.end).dayIndex === dayIndex)
                    .map((m) => {
                      const p = place(m.start, m.end);
                      return (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => setSelected(m)}
                          className={cn(
                            "absolute inset-x-1 overflow-hidden rounded-md px-1.5 py-1 text-left text-[11px] leading-tight text-white shadow-sm",
                            m.status === "cancelled" ? "bg-slate-400 line-through" : m.status === "confirmed" ? "bg-accent-600" : "bg-accent-500/90",
                          )}
                          style={{ top: `${p.top}%`, height: `${p.height}%` }}
                        >
                          <span className="block truncate font-medium">{m.title}</span>
                          <span className="block truncate opacity-90">{formatTime(m.start)}</span>
                        </button>
                      );
                    })}
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>

      <Modal open={!!selected} onClose={() => setSelected(null)} title={selected?.title ?? ""} description={selected ? `${formatDate(selected.start)} – ${formatTime(selected.end)}` : undefined}>
        {selected && (
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between">
              <dt className="text-slate-500">Status</dt>
              <dd>
                <Badge tone={selected.status === "confirmed" ? "success" : selected.status === "cancelled" ? "danger" : "warning"}>{titleCase(selected.status)}</Badge>
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Location</dt>
              <dd>{titleCase(selected.location)}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Provider</dt>
              <dd>
                <Badge size="xs">{selected.provider}</Badge>
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Attendees</dt>
              <dd className="mt-1 flex flex-wrap gap-1">
                {selected.attendees.map((a) => (
                  <Badge key={a} size="xs">
                    {a}
                  </Badge>
                ))}
              </dd>
            </div>
            {selected.lead_id && (
              <p className="text-xs">
                <a href={`/leads/${selected.lead_id}`} className="text-accent-700 hover:underline">
                  Open linked lead
                </a>
              </p>
            )}
          </dl>
        )}
      </Modal>

      <ProposeModal
        open={proposeOpen}
        prefill={prefill}
        onClose={() => setProposeOpen(false)}
        onCreated={() => {
          setProposeOpen(false);
          void meetings.refresh();
          void slots.refresh();
        }}
      />
    </>
  );
}

function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function ProposeModal({ open, prefill, onClose, onCreated }: { open: boolean; prefill: Slot | null; onClose: () => void; onCreated: () => void }) {
  const leads = useAsync(() => api.leads.list({ page_size: 100 }), [open]);
  const [leadId, setLeadId] = useState("");
  const [title, setTitle] = useState("Discovery call");
  const [start, setStart] = useState(prefill ? toLocalInput(prefill.start) : "");
  const [end, setEnd] = useState(prefill ? toLocalInput(prefill.end) : "");
  const [attendees, setAttendees] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  // Keep the form in sync when a slot is clicked after the modal was first mounted.
  const [lastPrefill, setLastPrefill] = useState<Slot | null>(prefill);
  if (prefill !== lastPrefill) {
    setLastPrefill(prefill);
    if (prefill) {
      setStart(toLocalInput(prefill.start));
      setEnd(toLocalInput(prefill.end));
    }
  }

  const create = useAction(async () => {
    const res = await api.calendar.create({
      lead_id: leadId,
      title,
      start: new Date(start).toISOString(),
      end: new Date(end).toISOString(),
      attendees: attendees
        .split(",")
        .map((a) => a.trim())
        .filter(Boolean),
    });
    if ("approval_request_id" in res) {
      setNotice(`Meeting creation needs approval (request ${res.approval_request_id.slice(0, 8)}). See the Approvals page.`);
      return;
    }
    onCreated();
  });

  const leadOptions: Lead[] = leads.data?.items ?? [];

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Propose meeting"
      description="Creates a mock meeting in demo mode. Meeting creation is an approval-gated action."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => create.run()} loading={create.busy} disabled={!leadId || !start || !end}>
            Propose
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Lead">
          <Select value={leadId} onChange={(e) => setLeadId(e.target.value)}>
            <option value="">Select a lead…</option>
            {leadOptions.map((l) => (
              <option key={l.id} value={l.id}>
                {l.company_name} — {l.contact_name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Title">
          <Input value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Start">
            <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
          </Field>
          <Field label="End">
            <Input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} />
          </Field>
        </div>
        <Field label="Attendees" hint="Comma-separated email addresses">
          <Input value={attendees} onChange={(e) => setAttendees(e.target.value)} placeholder="jane@acme.com, sales@meridian.demo" />
        </Field>
        {create.error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-inset ring-rose-200">{create.error}</p>}
        {notice && <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-inset ring-amber-200">{notice}</p>}
      </div>
    </Modal>
  );
}
