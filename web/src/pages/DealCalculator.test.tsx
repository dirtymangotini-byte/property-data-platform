import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { calculateDeal, DEFAULT_DEAL } from "../lib/deal";
import { DealCalculator } from "./DealCalculator";

function renderCalculator(initial = DEFAULT_DEAL) {
  return render(
    <DealCalculator
      initial={initial}
      calculate={async (input) => calculateDeal(input)}
      modeLabel="Test mode"
      autoRun={false}
    />,
  );
}

describe("DealCalculator", () => {
  it("shows the stamp duty breakdown and the known Alder Grove deal", async () => {
    renderCalculator();

    fireEvent.submit(screen.getByRole("form", { name: "Deal calculator" }));

    expect(await screen.findByText("£13,180")).toBeInTheDocument();
    expect(screen.getAllByText("£21,500").length).toBeGreaterThan(0);
    expect(screen.getByText("3.75%")).toBeInTheDocument();
    expect(screen.getByText("Up to £125,000")).toBeInTheDocument();
    expect(screen.getByText("£125,001 to £250,000")).toBeInTheDocument();
    expect(screen.getByText("Additional-property surcharge applied.")).toBeInTheDocument();
    expect(screen.queryByText("20% of rent")).not.toBeInTheDocument();
    expect(screen.getByText("provided total")).toBeInTheDocument();
  });

  it("clears additional property when first-time buyer relief is selected", async () => {
    const user = userEvent.setup();
    renderCalculator();

    const additional = screen.getByRole("checkbox", { name: /Additional property/ });
    const firstTime = screen.getByRole("checkbox", { name: /First-time buyer/ });
    expect(additional).toBeChecked();

    await user.click(firstTime);
    expect(firstTime).toBeChecked();
    expect(additional).not.toBeChecked();
    expect(screen.queryByText(/Additional-property surcharge applied/)).not.toBeInTheDocument();

    await user.clear(screen.getByLabelText("Purchase price"));
    await user.type(screen.getByLabelText("Purchase price"), "300000");
    await user.clear(screen.getByLabelText("Monthly rent"));
    await user.type(screen.getByLabelText("Monthly rent"), "1500");
    await user.clear(screen.getByLabelText("Annual costs"));
    await user.type(screen.getByLabelText("Annual costs"), "0");
    fireEvent.submit(screen.getByRole("form", { name: "Deal calculator" }));

    expect(
      await screen.findByText("First-time buyer relief applied."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("£0").length).toBeGreaterThan(0);
  });

  it("clears first-time buyer when additional property is selected again", async () => {
    const user = userEvent.setup();
    renderCalculator();

    const additional = screen.getByRole("checkbox", { name: /Additional property/ });
    const firstTime = screen.getByRole("checkbox", { name: /First-time buyer/ });
    await user.click(firstTime);
    expect(firstTime).toBeChecked();
    await user.click(additional);

    expect(additional).toBeChecked();
    expect(firstTime).not.toBeChecked();
  });

  it("rejects a missing purchase price", async () => {
    const user = userEvent.setup();
    renderCalculator();

    await user.clear(screen.getByLabelText("Purchase price"));
    fireEvent.submit(screen.getByRole("form", { name: "Deal calculator" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter a purchase price above zero.",
    );
  });
});
