import { cn } from "@/lib/cn";
import type { Tone } from "@/lib/format";
import { titleCase } from "@/lib/format";

const DOT: Record<Tone, string> = {
  neutral: "bg-slate-400",
  info: "bg-sky-500",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-rose-500",
  accent: "bg-accent-500",
};

const TEXT: Record<Tone, string> = {
  neutral: "text-slate-700 bg-slate-50 ring-slate-200",
  info: "text-sky-700 bg-sky-50 ring-sky-200",
  success: "text-emerald-700 bg-emerald-50 ring-emerald-200",
  warning: "text-amber-700 bg-amber-50 ring-amber-200",
  danger: "text-rose-700 bg-rose-50 ring-rose-200",
  accent: "text-accent-700 bg-accent-50 ring-accent-200",
};

/** A status chip with a coloured dot. `pulse` animates the dot for live states. */
export function StatusPill({
  label,
  tone = "neutral",
  pulse = false,
  className,
}: {
  label: string;
  tone?: Tone;
  pulse?: boolean;
  className?: string;
}) {
  return (
    <span
      data-testid="status-pill"
      data-tone={tone}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset",
        TEXT[tone],
        className,
      )}
    >
      <span className="relative flex h-1.5 w-1.5">
        {pulse && <span className={cn("absolute inline-flex h-full w-full animate-ping rounded-full opacity-75", DOT[tone])} />}
        <span className={cn("relative inline-flex h-1.5 w-1.5 rounded-full", DOT[tone])} />
      </span>
      {titleCase(label)}
    </span>
  );
}
