import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface KeyValueItem {
  label: string;
  value: ReactNode;
}

/** Compact definition list used in detail panels. */
export function KeyValue({ items, className, columns = 1 }: { items: KeyValueItem[]; className?: string; columns?: 1 | 2 }) {
  return (
    <dl className={cn("text-sm", columns === 2 ? "grid gap-x-6 sm:grid-cols-2" : "", className)}>
      {items.map((item) => (
        <div key={item.label} className="flex items-start justify-between gap-4 border-b border-slate-100 py-2 last:border-b-0">
          <dt className="shrink-0 text-slate-500">{item.label}</dt>
          <dd className="text-right font-medium text-slate-800">{item.value ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Pretty-printed JSON block used to show structured agent data without hiding anything. */
export function JsonBlock({ value, className, maxHeight = "max-h-64" }: { value: unknown; className?: string; maxHeight?: string }) {
  return (
    <pre className={cn("scroll-thin overflow-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] leading-relaxed text-slate-100", maxHeight, className)}>
      {JSON.stringify(value ?? null, null, 2)}
    </pre>
  );
}
