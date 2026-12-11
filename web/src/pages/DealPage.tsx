import { useSearchParams } from "react-router-dom";
import { IS_STATIC, postDeal } from "../api/client";
import type { DealRequest } from "../api/types";
import { DEFAULT_DEAL } from "../lib/deal";
import { DealCalculator } from "./DealCalculator";

function numberParam(value: string | null, fallback: number): number {
  if (!value) return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function DealPage() {
  const [params] = useSearchParams();
  const initial: DealRequest = {
    ...DEFAULT_DEAL,
    purchase_price: numberParam(params.get("price"), DEFAULT_DEAL.purchase_price),
    monthly_rent: numberParam(params.get("rent"), DEFAULT_DEAL.monthly_rent),
    refurb_cost: numberParam(params.get("refurb"), DEFAULT_DEAL.refurb_cost ?? 0),
    annual_costs: numberParam(
      params.get("costs"),
      DEFAULT_DEAL.annual_costs ?? 5_420,
    ),
  };

  return (
    <div className="page shell">
      <section className="page-head">
        <div>
          <p className="eyebrow">Deal calculator · Cash purchase</p>
          <h1 className="display">Run the numbers.</h1>
          <p className="lede">
            The same stamp duty rules and cost assumptions as the API. Start with the
            Alder Grove deal, or change the price, rent and refurbishment.
          </p>
        </div>
        <div className="as-of">
          <span className="status-dot" aria-hidden="true" />
          <strong>England SDLT · rates from 1 April 2025</strong>
          Additional property +5 points. Non-UK resident +2 points. First-time buyer
          relief up to £500,000.
        </div>
      </section>

      <DealCalculator
        initial={initial}
        calculate={postDeal}
        modeLabel={
          IS_STATIC
            ? "Static demo · calculated in the browser"
            : "Live API · calculated by FastAPI"
        }
      />

      <p className="note-line">
        First-time buyer relief and the additional-property surcharge cannot be
        combined; selecting one clears the other. This is a planning tool, not tax
        advice. It models a cash purchase and ignores mortgage payments, refinancing,
        selling costs and income tax.
      </p>
    </div>
  );
}
