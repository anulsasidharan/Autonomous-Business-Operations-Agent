import { render } from "@testing-library/react";
import { normaliseSteps, STEP_ORDER, WorkflowSteps } from "@/components/workflows/WorkflowSteps";
import type { WorkflowStep } from "@/lib/types";

const partial: WorkflowStep[] = [
  { name: "lead_received", label: "Lead received", status: "completed", agent: "supervisor", summary: "Email parsed", duration_ms: 12 },
  { name: "understand_inquiry", label: "Understand inquiry", status: "completed", agent: "email_agent", summary: null, duration_ms: 400 },
  { name: "research_company", label: "Research company", status: "completed", agent: "research_agent", summary: "Acme is a 200-person fintech", duration_ms: 900 },
  { name: "crm_check", label: "CRM check", status: "completed", agent: "crm_agent", summary: null },
  { name: "qualify_lead", label: "Qualification", status: "completed", agent: "supervisor", summary: "Score 82" },
  { name: "draft_response", label: "Response drafted", status: "completed", agent: "email_agent", summary: null },
  { name: "approval", label: "Human approval", status: "waiting", agent: "human", summary: "Waiting for operator" },
];

describe("normaliseSteps", () => {
  it("returns every step in canonical order with pending defaults", () => {
    const steps = normaliseSteps(null);
    expect(steps.map((s) => s.name)).toEqual(STEP_ORDER.map((s) => s.name));
    expect(steps.every((s) => s.status === "pending")).toBe(true);
  });

  it("keeps backend-reported statuses and fills the rest as pending", () => {
    const steps = normaliseSteps(partial);
    const byName = Object.fromEntries(steps.map((s) => [s.name, s.status]));
    expect(byName.lead_received).toBe("completed");
    expect(byName.approval).toBe("waiting");
    expect(byName.crm_update).toBe("pending");
    expect(byName.schedule_meeting).toBe("pending");
    expect(steps).toHaveLength(STEP_ORDER.length);
  });
});

describe("WorkflowSteps", () => {
  it("renders one item per step with data-status attributes", () => {
    const { container } = render(<WorkflowSteps steps={partial} />);
    const items = container.querySelectorAll("li[data-step]");
    expect(items).toHaveLength(STEP_ORDER.length);
    expect(container.querySelector('li[data-step="approval"]')?.getAttribute("data-status")).toBe("waiting");
    expect(container.querySelector('li[data-step="crm_update"]')?.getAttribute("data-status")).toBe("pending");
  });

  it("shows the Complete / Waiting / Pending labels", () => {
    const { getAllByText } = render(<WorkflowSteps steps={partial} />);
    expect(getAllByText("Complete").length).toBeGreaterThan(0);
    expect(getAllByText("Waiting")).toHaveLength(1);
    expect(getAllByText("Pending").length).toBeGreaterThan(0);
  });
});
