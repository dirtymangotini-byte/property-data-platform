import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FilterBar } from "./FilterBar";

const baseProps = {
  value: {},
  areas: ["Morden", "Mitcham"],
  propertyTypes: ["Flat", "Terraced"],
  onApply: vi.fn(),
  onReset: vi.fn(),
};

describe("FilterBar", () => {
  it("builds a filter object from the controls", async () => {
    const user = userEvent.setup();
    const onApply = vi.fn();
    render(<FilterBar {...baseProps} onApply={onApply} />);

    await user.selectOptions(screen.getByLabelText("Area"), "Morden");
    await user.type(screen.getByLabelText("Min price"), "300000");
    await user.type(screen.getByLabelText("Max price"), "500000");
    await user.selectOptions(screen.getByLabelText("Beds"), "2");
    await user.selectOptions(screen.getByLabelText("Property type"), "Flat");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(onApply).toHaveBeenCalledWith({
      area: "Morden",
      minPrice: 300000,
      maxPrice: 500000,
      beds: 2,
      propertyType: "Flat",
    });
  });

  it("rejects a reversed price range", async () => {
    const user = userEvent.setup();
    const onApply = vi.fn();
    render(<FilterBar {...baseProps} onApply={onApply} />);

    await user.type(screen.getByLabelText("Min price"), "500000");
    await user.type(screen.getByLabelText("Max price"), "300000");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(
      screen.getByText("The minimum price must be below the maximum price."),
    ).toBeInTheDocument();
    expect(onApply).not.toHaveBeenCalled();
  });

  it("resets the controls and reports the reset", async () => {
    const user = userEvent.setup();
    const onReset = vi.fn();
    render(
      <FilterBar
        {...baseProps}
        value={{ area: "Morden", beds: 2 }}
        onReset={onReset}
      />,
    );

    expect(screen.getByLabelText("Area")).toHaveValue("Morden");
    await user.click(screen.getByRole("button", { name: "Reset" }));

    expect(screen.getByLabelText("Area")).toHaveValue("");
    expect(onReset).toHaveBeenCalledTimes(1);
  });
});
