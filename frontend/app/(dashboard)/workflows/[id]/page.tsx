"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { WorkflowDetail } from "@/components/workflows/WorkflowDetail";

export default function WorkflowPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <>
      <PageHeader
        breadcrumb={
          <Link href="/workflows" className="hover:text-accent-700">
            ← Workflows
          </Link>
        }
        title="Lead workflow"
        description="Live view of the LangGraph run: process steps on the left, inspectable agent output on the right. No hidden reasoning is shown — only decisions, tool calls, evidence and timings."
      />
      <WorkflowDetail workflowId={id} />
    </>
  );
}
