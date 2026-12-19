import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { Tone } from "@/lib/format";

const DOT: Record<Tone, string> = {
  neutral: "bg-slate-300",
  info: "bg-sky-500",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-rose-500",
  accent: "bg-accent-500",
};

export interface TimelineItem {
  id: string;
  title: ReactNode;
  meta?: ReactNode;
  body?: ReactNode;
  tone?: Tone;
}

export function Timeline({ items, className }: { items: TimelineItem[]; className?: string }) {
  return (
    <ol className={cn("relative space-y-4 border-l border-slate-200 pl-5", className)}>
      {items.map((item) => (
        <li key={item.id} className="relative">
          <span className={cn("absolute -left-[26px] top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-white", DOT[item.tone ?? "neutral"])} />
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-sm font-medium text-slate-900">{item.title}</p>
            {item.meta && <span className="text-xs text-slate-500">{item.meta}</span>}
          </div>
          {item.body && <div className="mt-1 text-sm text-slate-600">{item.body}</div>}
        </li>
      ))}
    </ol>
  );
}
