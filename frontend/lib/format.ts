import type {
  ApprovalStatus,
  EmailClassification,
  Fit,
  LeadStatus,
  OpportunityStage,
  StepStatus,
  WorkflowStatus,
} from "./types";

export function formatDate(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDay(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export function formatTime(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function formatRelative(value?: string | null): string {
  if (!value) return "—";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return value;
  const diff = Date.now() - then;
  const minutes = Math.round(diff / 60000);
  if (Math.abs(minutes) < 1) return "just now";
  if (Math.abs(minutes) < 60) return minutes > 0 ? `${minutes} min ago` : `in ${-minutes} min`;
  const hours = Math.round(minutes / 60);
  if (Math.abs(hours) < 24) return hours > 0 ? `${hours} h ago` : `in ${-hours} h`;
  const days = Math.round(hours / 24);
  return days > 0 ? `${days} d ago` : `in ${-days} d`;
}

export function formatDuration(ms?: number | null): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`;
  return `${(ms / 60000).toFixed(1)} min`;
}

export function formatCurrency(value?: number | null, currency = "USD"): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(value);
}

export function formatCost(value?: number | null): string {
  if (value === null || value === undefined) return "—";
  return `$${value.toFixed(4)}`;
}

export function formatNumber(value?: number | null): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat().format(value);
}

export function titleCase(value?: string | null): string {
  if (!value) return "—";
  return value.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function truncate(value: string, max = 120): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

export function initials(name?: string | null): string {
  if (!name) return "?";
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");
}

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

export const LEAD_STATUS_LABELS: Record<LeadStatus, string> = {
  new: "New",
  researching: "Researching",
  qualified: "Qualified",
  disqualified: "Disqualified",
  contacted: "Contacted",
  meeting_booked: "Meeting booked",
  won: "Won",
  lost: "Lost",
};

export function leadStatusTone(status?: LeadStatus | null): Tone {
  switch (status) {
    case "new":
      return "info";
    case "researching":
      return "accent";
    case "qualified":
    case "meeting_booked":
    case "won":
      return "success";
    case "contacted":
      return "info";
    case "disqualified":
    case "lost":
      return "danger";
    default:
      return "neutral";
  }
}

export function fitTone(fit?: Fit | null): Tone {
  if (fit === "high") return "success";
  if (fit === "medium") return "warning";
  if (fit === "low") return "danger";
  return "neutral";
}

export function workflowTone(status?: WorkflowStatus | null): Tone {
  switch (status) {
    case "running":
      return "accent";
    case "waiting_for_approval":
      return "warning";
    case "completed":
      return "success";
    case "failed":
      return "danger";
    case "needs_intervention":
      return "danger";
    case "cancelled":
      return "neutral";
    default:
      return "neutral";
  }
}

export function stepTone(status?: StepStatus | null): Tone {
  switch (status) {
    case "completed":
      return "success";
    case "running":
      return "accent";
    case "waiting":
      return "warning";
    case "failed":
      return "danger";
    default:
      return "neutral";
  }
}

export function approvalTone(status?: ApprovalStatus | "pending" | "approved" | "rejected" | null): Tone {
  switch (status) {
    case "pending":
      return "warning";
    case "approved":
      return "success";
    case "rejected":
      return "danger";
    default:
      return "neutral";
  }
}

export function riskTone(level?: "low" | "medium" | "high" | null): Tone {
  if (level === "high") return "danger";
  if (level === "medium") return "warning";
  if (level === "low") return "success";
  return "neutral";
}

export function classificationTone(value?: EmailClassification | null): Tone {
  switch (value) {
    case "sales_inquiry":
      return "success";
    case "partnership":
      return "info";
    case "support":
      return "warning";
    case "spam":
      return "danger";
    default:
      return "neutral";
  }
}

export const STAGE_ORDER: OpportunityStage[] = ["discovery", "proposal", "negotiation", "closed_won", "closed_lost"];

export function stageTone(stage?: OpportunityStage | null): Tone {
  switch (stage) {
    case "discovery":
      return "info";
    case "proposal":
      return "accent";
    case "negotiation":
      return "warning";
    case "closed_won":
      return "success";
    case "closed_lost":
      return "danger";
    default:
      return "neutral";
  }
}
