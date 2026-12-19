import { JsonBlock } from "@/components/ui/KeyValue";
import { formatRelative } from "@/lib/format";
import type { AgentMessage } from "@/lib/types";

/**
 * Renders one structured agent-to-agent message:
 *   { from_agent, to_agent, task, context, result }
 * TEACHING POINT: agents do not chat in free text; they exchange typed
 * messages with an explicit task and context, which makes the collaboration
 * inspectable and testable.
 */
export function AgentMessageCard({ message }: { message: AgentMessage }) {
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-3 text-sm" data-testid="agent-message">
      <header className="flex flex-wrap items-center gap-2">
        <AgentChip name={message.from_agent} />
        <svg viewBox="0 0 24 24" className="h-4 w-4 text-slate-400" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <path strokeLinecap="round" strokeLinejoin="round" d="M5 12h14m-5-5 5 5-5 5" />
        </svg>
        <AgentChip name={message.to_agent} />
        <span className="ml-auto text-xs text-slate-400">{formatRelative(message.created_at)}</span>
      </header>
      <p className="mt-2">
        <span className="text-xs uppercase tracking-wide text-slate-400">Task</span>{" "}
        <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">{message.task}</code>
      </p>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <div>
          <p className="mb-1 text-xs uppercase tracking-wide text-slate-400">Context</p>
          <JsonBlock value={message.context} maxHeight="max-h-40" />
        </div>
        <div>
          <p className="mb-1 text-xs uppercase tracking-wide text-slate-400">Result</p>
          {message.result ? <JsonBlock value={message.result} maxHeight="max-h-40" /> : <p className="rounded-lg bg-slate-50 p-3 text-xs text-slate-400">Awaiting result…</p>}
        </div>
      </div>
    </article>
  );
}

export function AgentChip({ name }: { name: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
      <span className="h-1.5 w-1.5 rounded-full bg-accent-500" />
      {name}
    </span>
  );
}
