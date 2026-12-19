"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import type { ApprovalRequest } from "@/lib/types";
import { approvalTone, formatDate, formatRelative, riskTone, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Input, JsonBlock, PageHeader, SkeletonRows, StatusPill, Tabs } from "@/components/ui";

const ACTION_LABELS: Record<ApprovalRequest["action_type"], string> = {
  send_email: "Send external email",
  crm_update: "Update CRM record",
  create_meeting: "Create calendar meeting",
  send_proposal: "Send proposal",
  high_value_lead: "High-value lead action",
};

export default function ApprovalsPage() {
  const [tab, setTab] = useState<"pending" | "history">("pending");
  const pending = useAsync(() => api.approvals.list("pending"));
  const history = useAsync(() => api.approvals.list(), []);

  const items = tab === "pending" ? pending.data ?? [] : (history.data ?? []).filter((a) => a.status !== "pending");
  const state = tab === "pending" ? pending : history;

  function refreshAll() {
    void pending.refresh();
    void history.refresh();
  }

  return (
    <>
      <PageHeader
        title="Approvals"
        description="Human-in-the-loop gate. External emails, CRM mutations, meetings and proposals wait here until a person decides."
        actions={
          <Tabs
            items={[
              { key: "pending", label: "Pending", count: pending.data?.length },
              { key: "history", label: "History" },
            ]}
            value={tab}
            onChange={setTab}
          />
        }
      />
      {state.error && !state.data && <ErrorState message={state.error} onRetry={state.refresh} />}
      {state.loading && !state.data ? (
        <SkeletonRows rows={4} />
      ) : items.length === 0 ? (
        <EmptyState title={tab === "pending" ? "Nothing waiting for approval" : "No decisions yet"} description={tab === "pending" ? "Workflows that reach a gated action will appear here." : undefined} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {items.map((a) => (
            <ApprovalCard key={a.id} approval={a} onDecided={refreshAll} />
          ))}
        </div>
      )}
    </>
  );
}

function ApprovalCard({ approval, onDecided }: { approval: ApprovalRequest; onDecided: () => void }) {
  const [note, setNote] = useState("");
  const [workflowStatus, setWorkflowStatus] = useState<string | null>(null);
  const approve = useAction(async () => {
    const res = await api.approvals.approve(approval.id, { note: note || undefined });
    setWorkflowStatus(res.workflow.status);
    onDecided();
  });
  const reject = useAction(async () => {
    const res = await api.approvals.reject(approval.id, note || undefined);
    setWorkflowStatus(res.workflow.status);
    onDecided();
  });
  const payload = approval.payload as { subject?: string; body?: string };
  const isEmail = approval.action_type === "send_email" || approval.action_type === "send_proposal";

  return (
    <Card
      title={
        <span className="flex flex-wrap items-center gap-2">
          {ACTION_LABELS[approval.action_type] ?? titleCase(approval.action_type)}
          <Badge tone={riskTone(approval.risk_level)} size="xs">
            {approval.risk_level} risk
          </Badge>
          <StatusPill label={approval.status} tone={approvalTone(approval.status)} pulse={approval.status === "pending"} />
        </span>
      }
      description={
        <>
          {approval.company_name} · requested by <span className="font-mono">{approval.requested_by}</span> {formatRelative(approval.created_at)} ·{" "}
          <Link href={`/workflows/${approval.workflow_run_id}`} className="text-accent-700 hover:underline">
            open workflow
          </Link>
        </>
      }
    >
      <p className="text-sm text-slate-700">{approval.summary}</p>
      <div className="mt-3">
        <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Payload preview</p>
        {isEmail && payload.body ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50">
            <p className="border-b border-slate-200 px-3 py-1.5 text-xs text-slate-500">
              Subject: <span className="font-medium text-slate-800">{payload.subject}</span>
            </p>
            <pre className="max-h-48 overflow-y-auto whitespace-pre-wrap px-3 py-2 font-sans text-xs text-slate-700">{payload.body}</pre>
          </div>
        ) : (
          <JsonBlock value={approval.payload} maxHeight="max-h-48" />
        )}
      </div>
      {approval.status === "pending" ? (
        <div className="mt-4 space-y-2">
          <Input placeholder="Decision note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">
            <Button variant="success" size="sm" onClick={() => approve.run()} loading={approve.busy}>
              Approve
            </Button>
            <Button variant="danger" size="sm" onClick={() => reject.run()} disabled={approve.busy} loading={reject.busy}>
              Reject
            </Button>
          </div>
          {(approve.error || reject.error) && <p className="text-xs text-rose-600">{approve.error || reject.error}</p>}
          {workflowStatus && <p className="text-xs text-emerald-700">Workflow resumed → {titleCase(workflowStatus)}</p>}
        </div>
      ) : (
        <p className="mt-4 text-xs text-slate-500">
          {titleCase(approval.status)} by {approval.decided_by ?? "—"} · {formatDate(approval.decided_at)}
          {approval.decision_note && <span className="ml-1 italic">“{approval.decision_note}”</span>}
        </p>
      )}
    </Card>
  );
}
