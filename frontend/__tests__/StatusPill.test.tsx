import { render, screen } from "@testing-library/react";
import { StatusPill } from "@/components/ui/StatusPill";

describe("StatusPill", () => {
  it("renders a title-cased label with the tone attribute", () => {
    render(<StatusPill label="waiting_on_approval" tone="warning" />);
    const pill = screen.getByTestId("status-pill");
    expect(pill).toHaveTextContent("Waiting On Approval");
    expect(pill).toHaveAttribute("data-tone", "warning");
  });

  it("shows a pulsing dot for live states", () => {
    const { container } = render(<StatusPill label="running" tone="accent" pulse />);
    expect(container.querySelector(".animate-ping")).not.toBeNull();
  });
});
