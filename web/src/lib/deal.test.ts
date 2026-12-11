import { describe, expect, it } from "vitest";
import { calculateDeal, stampDuty } from "./deal";

describe("stamp duty", () => {
  it("matches the known additional-property bill for £315,000", () => {
    const duty = stampDuty(315_000, { additional_property: true });

    expect(duty.total).toBe(21_500);
    expect(duty.band_tax).toBe(5_750);
    expect(duty.surcharge).toBe(15_750);
    expect(duty.bands.map((band) => band.from)).toEqual([0, 125_000, 250_000]);
    expect(duty.effective_rate_pct).toBe(6.83);
  });

  it("gives first-time buyer relief at £300,000", () => {
    const duty = stampDuty(300_000, {
      additional_property: false,
      first_time_buyer: true,
    });

    expect(duty.total).toBe(0);
    expect(duty.first_time_buyer_relief_applied).toBe(true);
  });

  it("refuses first-time buyer relief with the additional-property surcharge", () => {
    expect(() =>
      stampDuty(300_000, { additional_property: true, first_time_buyer: true }),
    ).toThrow(/cannot be combined/);
  });
});

describe("deal calculator", () => {
  it("matches the API result for the Alder Grove deal", () => {
    const result = calculateDeal({
      purchase_price: 315_000,
      monthly_rent: 1_550,
      refurb_cost: 15_000,
      additional_property: true,
      annual_costs: 5_420,
    });

    expect(result.stamp_duty.total).toBe(21_500);
    expect(result.cash_left_in).toBe(351_500);
    expect(result.annual_rent).toBe(18_600);
    expect(result.annual_profit).toBe(13_180);
    expect(result.monthly_profit).toBe(1_098.33);
    expect(result.gross_yield_pct).toBe(5.9);
    expect(result.net_yield_pct).toBe(4.18);
    expect(result.return_on_cash_pct).toBe(3.75);
    expect(result.assumptions.annual_costs).toBe("provided total");
  });

  it("uses 20% of rent when annual costs are blank", () => {
    const result = calculateDeal({
      purchase_price: 300_000,
      monthly_rent: 1_500,
      annual_costs: null,
    });

    expect(result.annual_costs).toBe(3_600);
    expect(result.assumptions.annual_costs).toBe("20% of rent");
  });
});
