import type { DealRequest, DealResult, StampDuty, StampDutyBand } from "../api/types";

const STANDARD_BANDS = [
  { upTo: 125_000, rate: 0 },
  { upTo: 250_000, rate: 0.02 },
  { upTo: 925_000, rate: 0.05 },
  { upTo: 1_500_000, rate: 0.1 },
  { upTo: null, rate: 0.12 },
] as const;

const FIRST_TIME_BUYER_BANDS = [
  { upTo: 300_000, rate: 0 },
  { upTo: 500_000, rate: 0.05 },
] as const;

const ADDITIONAL_PROPERTY_SURCHARGE = 0.05;
const NON_UK_RESIDENT_SURCHARGE = 0.02;
const HIGHER_RATE_THRESHOLD = 40_000;
const FIRST_TIME_BUYER_LIMIT = 500_000;
const OPERATING_COST_RATE = 0.2;
const STAMP_DUTY_SOURCE =
  "GOV.UK residential SDLT rates and Budget 2026 Annex A; rates from 1 April 2025";

export const DEFAULT_DEAL: DealRequest = {
  purchase_price: 315_000,
  monthly_rent: 1_550,
  refurb_cost: 15_000,
  additional_property: true,
  first_time_buyer: false,
  non_uk_resident: false,
  annual_costs: 5_420,
};

function round2(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

function bandTax(
  price: number,
  bands: readonly { upTo: number | null; rate: number }[],
): { tax: number; rows: StampDutyBand[] } {
  let lower = 0;
  let tax = 0;
  const rows: StampDutyBand[] = [];
  for (const band of bands) {
    const upper = band.upTo;
    if (price <= lower) break;
    const sliceTop = upper == null ? price : Math.min(price, upper);
    const taxable = Math.max(0, sliceTop - lower);
    const amount = taxable * band.rate;
    rows.push({
      from: lower,
      to: upper,
      rate: band.rate,
      taxable: round2(taxable),
      tax: round2(amount),
    });
    tax += amount;
    if (upper == null || price <= upper) break;
    lower = upper;
  }
  return { tax: round2(tax), rows };
}

export function stampDuty(
  price: number,
  options: {
    additional_property?: boolean;
    first_time_buyer?: boolean;
    non_uk_resident?: boolean;
  } = {},
): StampDuty {
  const additionalProperty = options.additional_property ?? true;
  const firstTimeBuyer = options.first_time_buyer ?? false;
  const nonUkResident = options.non_uk_resident ?? false;

  if (!Number.isFinite(price) || price < 0) {
    throw new Error("Purchase price must be zero or more.");
  }
  if (firstTimeBuyer && additionalProperty) {
    throw new Error(
      "First-time buyer relief cannot be combined with the additional-property surcharge.",
    );
  }

  const additionalApplied = additionalProperty && price >= HIGHER_RATE_THRESHOLD;
  const nonUkApplied = nonUkResident && price >= HIGHER_RATE_THRESHOLD;
  const reliefApplied = firstTimeBuyer && price <= FIRST_TIME_BUYER_LIMIT;
  const bands = reliefApplied ? FIRST_TIME_BUYER_BANDS : STANDARD_BANDS;
  const { tax: bandTaxTotal, rows } = bandTax(price, bands);

  let surchargeRate = 0;
  if (additionalApplied) surchargeRate += ADDITIONAL_PROPERTY_SURCHARGE;
  if (nonUkApplied) surchargeRate += NON_UK_RESIDENT_SURCHARGE;
  const surcharge = round2(price * surchargeRate);
  const total = round2(bandTaxTotal + surcharge);

  let reliefNote: string | null = null;
  if (firstTimeBuyer && !reliefApplied) {
    reliefNote = "Relief not available above £500,000; standard rates used.";
  } else if (reliefApplied) {
    reliefNote = "First-time buyer relief applied.";
  }

  return {
    price: round2(price),
    additional_property: additionalProperty,
    additional_property_applied: additionalApplied,
    first_time_buyer: firstTimeBuyer,
    first_time_buyer_relief_applied: reliefApplied,
    non_uk_resident: nonUkResident,
    non_uk_resident_applied: nonUkApplied,
    surcharge_rate: surchargeRate,
    band_tax: bandTaxTotal,
    surcharge,
    total,
    effective_rate_pct: price ? round2((total / price) * 100) : 0,
    bands: rows,
    relief_note: reliefNote,
    source: STAMP_DUTY_SOURCE,
  };
}

export function calculateDeal(input: DealRequest): DealResult {
  const price = Number(input.purchase_price);
  const rent = Number(input.monthly_rent);
  const refurb = Number(input.refurb_cost ?? 0);
  const annualCostsInput =
    input.annual_costs == null || Number.isNaN(Number(input.annual_costs))
      ? null
      : Number(input.annual_costs);

  if (!Number.isFinite(price) || price <= 0) {
    throw new Error("Purchase price must be more than zero.");
  }
  if (!Number.isFinite(rent) || rent < 0) {
    throw new Error("Monthly rent must be zero or more.");
  }
  if (!Number.isFinite(refurb) || refurb < 0) {
    throw new Error("Refurbishment cost must be zero or more.");
  }
  if (annualCostsInput != null && (!Number.isFinite(annualCostsInput) || annualCostsInput < 0)) {
    throw new Error("Annual costs must be zero or more.");
  }

  const annualRent = rent * 12;
  const duty = stampDuty(price, {
    additional_property: input.additional_property ?? true,
    first_time_buyer: input.first_time_buyer ?? false,
    non_uk_resident: input.non_uk_resident ?? false,
  });
  const annualCosts =
    annualCostsInput == null ? annualRent * OPERATING_COST_RATE : annualCostsInput;
  const cashLeftIn = price + duty.total + refurb;
  const annualProfit = annualRent - annualCosts;

  return {
    purchase_price: round2(price),
    stamp_duty: duty,
    refurb_cost: round2(refurb),
    cash_left_in: round2(cashLeftIn),
    annual_rent: round2(annualRent),
    annual_costs: round2(annualCosts),
    annual_profit: round2(annualProfit),
    monthly_profit: round2(annualProfit / 12),
    gross_yield_pct: round2((annualRent / price) * 100),
    net_yield_pct: round2((annualProfit / price) * 100),
    return_on_cash_pct: cashLeftIn ? round2((annualProfit / cashLeftIn) * 100) : null,
    assumptions: {
      cash_left_in: "purchase price + stamp duty + refurbishment",
      gross_yield: "annual rent / purchase price",
      net_yield: "(annual rent - annual costs) / purchase price",
      return_on_cash: "annual profit / cash left in",
      annual_costs:
        annualCostsInput == null ? "20% of rent" : "provided total",
      finance: "cash purchase; no mortgage, refinance or sale modelled",
      tax: "before income tax",
    },
  };
}
