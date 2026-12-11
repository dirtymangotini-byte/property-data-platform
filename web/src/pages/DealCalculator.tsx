import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { DealRequest, DealResult, StampDutyBand } from "../api/types";
import { money, pct } from "../lib/format";
import { DEFAULT_DEAL } from "../lib/deal";

interface DealCalculatorProps {
  initial?: Partial<DealRequest>;
  calculate: (input: DealRequest) => Promise<DealResult>;
  modeLabel: string;
  autoRun?: boolean;
}

function bandLabel(band: StampDutyBand): string {
  if (band.to == null) return `Over ${money(band.from)}`;
  if (band.from === 0) return `Up to ${money(band.to)}`;
  return `${money(band.from + 1)} to ${money(band.to)}`;
}

function rateLabel(rate: number): string {
  return `${Math.round(rate * 100)}%`;
}

export function DealCalculator({
  initial,
  calculate,
  modeLabel,
  autoRun = true,
}: DealCalculatorProps) {
  const [purchasePrice, setPurchasePrice] = useState(
    String(initial?.purchase_price ?? DEFAULT_DEAL.purchase_price),
  );
  const [monthlyRent, setMonthlyRent] = useState(
    String(initial?.monthly_rent ?? DEFAULT_DEAL.monthly_rent),
  );
  const [refurbCost, setRefurbCost] = useState(
    String(initial?.refurb_cost ?? DEFAULT_DEAL.refurb_cost ?? 0),
  );
  const [annualCosts, setAnnualCosts] = useState(
    initial?.annual_costs == null ? String(DEFAULT_DEAL.annual_costs ?? "") : String(initial.annual_costs),
  );
  const [additionalProperty, setAdditionalProperty] = useState(
    initial?.additional_property ?? true,
  );
  const [firstTimeBuyer, setFirstTimeBuyer] = useState(
    initial?.first_time_buyer ?? false,
  );
  const [nonUkResident, setNonUkResident] = useState(
    initial?.non_uk_resident ?? false,
  );
  const [result, setResult] = useState<DealResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const autoRan = useRef(false);

  function buildInput(): DealRequest {
    return {
      purchase_price: Number(purchasePrice),
      monthly_rent: Number(monthlyRent),
      refurb_cost: Number(refurbCost || 0),
      additional_property: additionalProperty,
      first_time_buyer: firstTimeBuyer,
      non_uk_resident: nonUkResident,
      annual_costs: annualCosts.trim() === "" ? null : Number(annualCosts),
    };
  }

  function validate(input: DealRequest): string | null {
    if (!Number.isFinite(input.purchase_price) || input.purchase_price <= 0) {
      return "Enter a purchase price above zero.";
    }
    if (!Number.isFinite(input.monthly_rent) || input.monthly_rent < 0) {
      return "Enter a monthly rent of zero or more.";
    }
    if (
      input.refurb_cost != null &&
      (!Number.isFinite(input.refurb_cost) || input.refurb_cost < 0)
    ) {
      return "Enter a refurbishment cost of zero or more.";
    }
    if (
      input.annual_costs != null &&
      (!Number.isFinite(input.annual_costs) || input.annual_costs < 0)
    ) {
      return "Enter annual costs of zero or more, or leave the field blank.";
    }
    if (input.first_time_buyer && input.additional_property) {
      return "First-time buyer relief and the additional-property surcharge cannot be combined.";
    }
    return null;
  }

  async function run(input: DealRequest) {
    const problem = validate(input);
    if (problem) {
      setError(problem);
      return;
    }
    setPending(true);
    setError(null);
    try {
      const next = await calculate(input);
      setResult(next);
    } catch (caught) {
      setResult(null);
      setError(caught instanceof Error ? caught.message : "The deal could not be calculated.");
    } finally {
      setPending(false);
    }
  }

  useEffect(() => {
    if (!autoRun || autoRan.current) return;
    autoRan.current = true;
    void run(buildInput());
    // The form starts with the demo deal; it runs once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRun]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(buildInput());
  }

  function changeFirstTimeBuyer(next: boolean) {
    setFirstTimeBuyer(next);
    if (next) setAdditionalProperty(false);
  }

  function changeAdditionalProperty(next: boolean) {
    setAdditionalProperty(next);
    if (next) setFirstTimeBuyer(false);
  }

  return (
    <div className="deal-layout">
      <form className="panel deal-form" onSubmit={submit} aria-label="Deal calculator">
        <div className="panel-head">
          <h2 className="panel-title">Inputs</h2>
          <span className="panel-note">Cash purchase</span>
        </div>

        <div className="form-grid">
          <div className="field">
            <label htmlFor="deal-price">Purchase price</label>
            <input
              id="deal-price"
              type="number"
              min="0"
              step="1000"
              inputMode="numeric"
              value={purchasePrice}
              onChange={(event) => setPurchasePrice(event.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="deal-rent">Monthly rent</label>
            <input
              id="deal-rent"
              type="number"
              min="0"
              step="25"
              inputMode="numeric"
              value={monthlyRent}
              onChange={(event) => setMonthlyRent(event.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="deal-refurb">Refurbishment</label>
            <input
              id="deal-refurb"
              type="number"
              min="0"
              step="1000"
              inputMode="numeric"
              value={refurbCost}
              onChange={(event) => setRefurbCost(event.target.value)}
            />
            <p className="input-hint">Added to cash left in.</p>
          </div>

          <div className="field">
            <label htmlFor="deal-costs">Annual costs</label>
            <input
              id="deal-costs"
              type="number"
              min="0"
              step="100"
              inputMode="numeric"
              value={annualCosts}
              onChange={(event) => setAnnualCosts(event.target.value)}
            />
            <p className="input-hint">Blank uses 20% of rent.</p>
          </div>

          <div className="field field-wide">
            <span className="field-label">Stamp duty options</span>
            <div className="checkbox-stack">
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={additionalProperty}
                  onChange={(event) => changeAdditionalProperty(event.target.checked)}
                />
                <span>
                  Additional property
                  <small>Adds 5 percentage points to the SDLT rate.</small>
                </span>
              </label>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={firstTimeBuyer}
                  onChange={(event) => changeFirstTimeBuyer(event.target.checked)}
                />
                <span>
                  First-time buyer
                  <small>Adds relief up to £500,000. Clears additional property.</small>
                </span>
              </label>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={nonUkResident}
                  onChange={(event) => setNonUkResident(event.target.checked)}
                />
                <span>
                  Non-UK resident
                  <small>Adds 2 percentage points on top of the other rate.</small>
                </span>
              </label>
            </div>
          </div>
        </div>

        {firstTimeBuyer ? (
          <div className="rule-note">
            <strong>First-time buyer relief selected.</strong> The additional-property
            surcharge is off. Relief applies to purchases up to £500,000.
          </div>
        ) : null}
        {additionalProperty ? (
          <div className="rule-note">
            <strong>Additional-property surcharge applied.</strong> The 5% surcharge
            applies to the whole purchase price.
          </div>
        ) : null}
        {error ? (
          <div className="result-error" role="alert">
            {error}
          </div>
        ) : null}

        <div className="form-actions">
          <button className="button" type="submit" disabled={pending}>
            {pending ? "Calculating…" : "Calculate deal"}
          </button>
          <span className="form-note">{modeLabel}</span>
        </div>
      </form>

      <section className="panel result-panel" aria-labelledby="deal-result-title" aria-live="polite">
        <div className="result-head">
          <h2 className="panel-title" id="deal-result-title">
            The deal
          </h2>
          <span className="panel-note">Before mortgage and tax</span>
        </div>

        {!result && !pending ? (
          <p className="property-copy">
            Enter the purchase price and rent, then calculate. The stamp duty
            breakdown and the visible assumptions appear here.
          </p>
        ) : null}

        {pending && !result ? (
          <div aria-label="Calculating deal">
            <div className="skeleton skeleton-line" style={{ width: "32%" }} />
            <div className="skeleton skeleton-line" style={{ width: "100%" }} />
            <div className="skeleton skeleton-line" style={{ width: "100%" }} />
            <div className="skeleton skeleton-line" style={{ width: "70%" }} />
          </div>
        ) : null}

        {result ? (
          <>
            <div className="metric-grid">
              <div className="metric">
                <span className="metric-label">Stamp duty</span>
                <span className="metric-value accent">{money(result.stamp_duty.total)}</span>
                <span className="metric-note">
                  {result.stamp_duty.additional_property_applied
                    ? "Additional property"
                    : result.stamp_duty.first_time_buyer_relief_applied
                      ? "First-time buyer relief"
                      : "Standard rate"}
                </span>
              </div>
              <div className="metric">
                <span className="metric-label">Cash left in</span>
                <span className="metric-value">{money(result.cash_left_in)}</span>
                <span className="metric-note">Price + SDLT + refurb</span>
              </div>
              <div className="metric">
                <span className="metric-label">Annual profit</span>
                <span className="metric-value">{money(result.annual_profit)}</span>
                <span className="metric-note">Rent minus costs</span>
              </div>
              <div className="metric">
                <span className="metric-label">Return on cash</span>
                <span className="metric-value accent">
                  {pct(result.return_on_cash_pct)}
                </span>
                <span className="metric-note">Annual profit / cash in</span>
              </div>
              <div className="metric">
                <span className="metric-label">Gross yield</span>
                <span className="metric-value">{pct(result.gross_yield_pct)}</span>
                <span className="metric-note">Rent / price</span>
              </div>
              <div className="metric">
                <span className="metric-label">Net yield</span>
                <span className="metric-value">{pct(result.net_yield_pct)}</span>
                <span className="metric-note">After annual costs</span>
              </div>
            </div>

            <div className="result-total">
              <span className="result-total-label">Total stamp duty</span>
              <span className="result-total-value">{money(result.stamp_duty.total)}</span>
            </div>

            <table className="stamp-table">
              <thead>
                <tr>
                  <th scope="col">Band</th>
                  <th scope="col" className="num">
                    Rate
                  </th>
                  <th scope="col" className="num">
                    Tax
                  </th>
                </tr>
              </thead>
              <tbody>
                {result.stamp_duty.bands.map((band) => (
                  <tr key={`${band.from}-${band.to ?? "over"}`}>
                    <td className="band-label">{bandLabel(band)}</td>
                    <td className="num">{rateLabel(band.rate)}</td>
                    <td className="num">{money(band.tax)}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="stamp-summary">
              <div>
                <span>Band tax</span>
                <strong>{money(result.stamp_duty.band_tax)}</strong>
              </div>
              <div>
                <span>Surcharge</span>
                <strong>{money(result.stamp_duty.surcharge)}</strong>
              </div>
              <div>
                <span>Effective rate</span>
                <strong>{pct(result.stamp_duty.effective_rate_pct)}</strong>
              </div>
            </div>

            {result.stamp_duty.relief_note ? (
              <div className="rule-note">
                <strong>{result.stamp_duty.relief_note}</strong>
              </div>
            ) : null}

            <p className="panel-footnote">
              {result.stamp_duty.source}. Annual rent {money(result.annual_rent)} · annual
              costs {money(result.annual_costs)} · monthly profit{" "}
              {money(result.monthly_profit)}.
            </p>

            <div className="result-assumptions">
              <h3>Assumptions</h3>
              <ul className="assumptions">
                {Object.entries(result.assumptions).map(([key, value]) => (
                  <li key={key}>
                    <span className="assumption-key">{key.replaceAll("_", " ")}</span>
                    <span className="assumption-text">{value}</span>
                  </li>
                ))}
              </ul>
            </div>
          </>
        ) : null}
      </section>
    </div>
  );
}
