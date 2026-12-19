import { cn } from "@/lib/cn";
import { formatDuration } from "@/lib/format";
import type { StepName, StepStatus, WorkflowStep } from "@/lib/types";

/**
 * Canonical step order and display labels for the lead workflow (agents/graph.py).
 * The backend sends `steps[]` already ordered; this list is the fallback when a
 * run has no steps yet (e.g. the first poll after creation) and drives the tests.
 */
export const STEP_ORDER: { name: StepName; label: string; agent: string }[] = [
  { name: "lead_received", label: "Lead received", agent: "supervisor" },
  { name: "understand_inquiry", label: "Understand inquiry", agent: "email_agent" },
  { name: "research_company", label: "Research company", agent: "research_agent" },
  { name: "knowledge_lookup", label: "Product knowledge", agent: "knowledge_agent" },
  { name: "crm_check", label: "CRM check", agent: "crm_agent" },
  { name: "qualify_lead", label: "Qualification", agent: "supervisor" },
  { name: "draft_response", label: "Response drafted", agent: "email_agent" },
  { name: "approval", label: "Human approval", agent: "human" },
  { name: "crm_update", label: "CRM update", agent: "crm_agent" },
  { name: "create_follow_up", label: "Follow-up created", agent: "follow_up_agent" },
  { name: "schedule_meeting", label: "Meeting scheduled", agent: "calendar_agent" },
  { name: "memory_update", label: "Customer remembered", agent: "memory" },
  { name: "completed", label: "Workflow completed", agent: "supervisor" },
];

/** Pure helper: fill in any steps the backend has not reported yet as `pending`. Exported for tests. */
export function normaliseSteps(steps: WorkflowStep[] | null | undefined): WorkflowStep[] {
  const byName = new Map((steps ?? []).map((s) => [s.name, s]));
  return STEP_ORDER.map(
    (def) =>
      byName.get(def.name) ?? {
        name: def.name,
        label: def.label,
        status: "pending" as StepStatus,
        agent: def.agent,
        summary: null,
      },
  );
}

const STATUS_STYLES: Record<StepStatus, { dot: string; text: string; label: string; glyph: string }> = {
  completed: { dot: "bg-emerald-500 text-white", text: "text-slate-800", label: "Complete", glyph: "✓" },
  running: { dot: "bg-accent-600 text-white", text: "text-slate-900 font-medium", label: "Running", glyph: "" },
  waiting: { dot: "bg-amber-500 text-white", text: "text-amber-800 font-medium", label: "Waiting", glyph: "●" },
  failed: { dot: "bg-rose-500 text-white", text: "text-rose-700 font-medium", label: "Failed", glyph: "!" },
  pending: { dot: "bg-white ring-1 ring-slate-300 text-slate-400", text: "text-slate-400", label: "Pending", glyph: "○" },
  skipped: { dot: "bg-slate-100 text-slate-400", text: "text-slate-400 line-through", label: "Skipped", glyph: "–" },
};

/**
 * Vertical visual process:
 *   Lead        ✓ Received
 *   Research    ✓ Complete
 *   Approval    ● Waiting
 *   CRM Update  ○ Pending
 */
export function WorkflowSteps({ steps, compact = false }: { steps: WorkflowStep[] | null | undefined; compact?: boolean }) {
  const list = normaliseSteps(steps);
  return (
    <ol className="space-y-0.5" data-testid="workflow-steps">
      {list.map((step, idx) => {
        const s = STATUS_STYLES[step.status] ?? STATUS_STYLES.pending;
        const last = idx === list.length - 1;
        return (
          <li key={step.name} className="relative flex gap-3" data-step={step.name} data-status={step.status}>
            <span className="flex flex-col items-center">
              <span className={cn("z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold", s.dot)}>
                {step.status === "running" ? <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-white" /> : s.glyph}
              </span>
              {!last && <span className={cn("w-px flex-1", step.status === "completed" ? "bg-emerald-200" : "bg-slate-200")} style={{ minHeight: compact ? 10 : 18 }} />}
            </span>
            <div className={cn("min-w-0 flex-1", compact ? "pb-2" : "pb-4")}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <p className={cn("text-sm", s.text)}>{step.label}</p>
                <span className="flex items-center gap-2 text-[10px] uppercase tracking-wide text-slate-400">
                  {step.duration_ms !== null && step.duration_ms !== undefined && step.status === "completed" && (
                    <span className="normal-case tabular-nums">{formatDuration(step.duration_ms)}</span>
                  )}
                  <span className={step.status === "waiting" ? "text-amber-600" : step.status === "failed" ? "text-rose-600" : undefined}>{s.label}</span>
                </span>
              </div>
              {!compact && (step.agent || step.summary) && (
                <p className="mt-0.5 text-xs text-slate-500">
                  {step.agent && <span className="font-mono text-[11px] text-slate-400">{step.agent}</span>}
                  {step.agent && step.summary && <span className="mx-1.5 text-slate-300">·</span>}
                  {step.summary && <span className="line-clamp-2">{step.summary}</span>}
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
