import { render, screen } from "@testing-library/react";
import { AgentMessageCard } from "@/components/workflows/AgentMessageCard";

describe("AgentMessageCard", () => {
  it("renders from/to agents, the task and the structured context", () => {
    render(
      <AgentMessageCard
        message={{
          id: "m1",
          workflow_run_id: "wf1",
          from_agent: "research_agent",
          to_agent: "crm_agent",
          task: "check_existing_relationship",
          context: { company: "Acme" },
          result: { is_existing_customer: false },
          created_at: new Date().toISOString(),
        }}
      />,
    );
    const card = screen.getByTestId("agent-message");
    expect(card).toHaveTextContent("research_agent");
    expect(card).toHaveTextContent("crm_agent");
    expect(card).toHaveTextContent("check_existing_relationship");
    expect(card).toHaveTextContent('"company": "Acme"');
    expect(card).toHaveTextContent('"is_existing_customer": false');
  });

  it("shows a placeholder while the result is missing", () => {
    render(
      <AgentMessageCard
        message={{ id: "m2", workflow_run_id: "wf1", from_agent: "a", to_agent: "b", task: "t", context: {}, result: null, created_at: new Date().toISOString() }}
      />,
    );
    expect(screen.getByText(/Awaiting result/)).toBeInTheDocument();
  });
});
