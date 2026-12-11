import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PriceCutBadge, priceCutLabel } from "./PriceCutBadge";

describe("price cut logic", () => {
  it("labels zero, one and several cuts", () => {
    expect(priceCutLabel(0)).toBe("");
    expect(priceCutLabel(null)).toBe("");
    expect(priceCutLabel(1)).toBe("1 cut");
    expect(priceCutLabel(3)).toBe("3 cuts");
  });

  it("shows a dash when there is no cut", () => {
    render(<PriceCutBadge count={0} />);
    expect(screen.getByText("—")).toBeInTheDocument();
  });

  it("shows the number of cuts in the badge", () => {
    render(<PriceCutBadge count={2} />);
    expect(screen.getByText("2 cuts")).toBeInTheDocument();
  });
});
