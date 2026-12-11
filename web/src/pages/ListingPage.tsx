import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { useListing } from "../api/hooks";
import { PriceChart } from "../components/PriceChart";
import { PriceCutBadge } from "../components/PriceCutBadge";
import { EmptyState, ErrorState, LoadingPage } from "../components/States";
import {
  formatDate,
  isRental,
  money,
  perBedLabel,
  signedMoney,
  signedPct,
} from "../lib/format";

export function ListingPage() {
  const { id } = useParams<{ id: string }>();
  const listingQuery = useListing(id);

  if (listingQuery.isLoading) return <LoadingPage label="Loading the listing" />;

  if (listingQuery.isError) {
    if (listingQuery.error instanceof ApiError && listingQuery.error.status === 404) {
      return (
        <div className="page shell">
          <EmptyState
            title="This listing is not in the demo."
            message="The record may have been removed, or the link may be wrong. The demo has eight active listings."
            action={
              <Link className="button button-secondary" to="/search">
                Back to search
              </Link>
            }
          />
        </div>
      );
    }
    return (
      <div className="page shell">
        <ErrorState
          message={listingQuery.error.message}
          onRetry={() => void listingQuery.refetch()}
        />
      </div>
    );
  }

  const listing = listingQuery.data;
  if (!listing) return <LoadingPage label="Loading the listing" />;

  const rental = isRental(listing);
  const history = listing.price_history;
  const changeCount = listing.price_change_count ?? history.price_changes.length;
  const areaHref = listing.area
    ? `/search?area=${encodeURIComponent(listing.area)}`
    : "/search";
  const dealParams = new URLSearchParams();
  if (listing.deal) {
    dealParams.set("price", String(listing.deal.purchase_price));
    dealParams.set("rent", String(listing.yield.monthly_rent ?? ""));
    dealParams.set("refurb", String(listing.deal.refurb_cost));
    dealParams.set("costs", String(listing.deal.annual_costs));
  }

  return (
    <div className="page shell">
      <Link className="back-link" to={areaHref}>
        ← Back to {listing.area ?? "search"}
      </Link>

      <section className="detail-head">
        <div>
          <p className="eyebrow">
            {listing.property_type ?? "Property"} · {listing.area ?? "Area"} ·{" "}
            {listing.outcode ?? "Demo"}
          </p>
          <h1 className="display detail-title">
            {listing.display_address ?? "Address not stated"}
          </h1>
          <div className="detail-meta">
            {listing.bedrooms != null ? (
              <span className="meta-chip">{listing.bedrooms} bed</span>
            ) : null}
            {listing.bathrooms != null ? (
              <span className="meta-chip">{listing.bathrooms} bath</span>
            ) : null}
            {listing.receptions != null ? (
              <span className="meta-chip">{listing.receptions} reception</span>
            ) : null}
            {listing.size_sqft != null ? (
              <span className="meta-chip">{Math.round(listing.size_sqft)} sq ft</span>
            ) : null}
            {listing.tenure ? <span className="meta-chip">{listing.tenure}</span> : null}
            {listing.epc_current ? (
              <span className="meta-chip">EPC {listing.epc_current}</span>
            ) : null}
            <Link className="inline-link" to={areaHref}>
              {listing.area} area →
            </Link>
          </div>
        </div>

        <div className="detail-price">
          <span className="price-big">{listing.price ?? money(listing.price_amount)}</span>
          <span className="price-sub">
            {listing.price_qualifier ? `${listing.price_qualifier} · ` : ""}
            {listing.days_on_market != null
              ? `${listing.days_on_market} days on market`
              : "Days on market not stated"}
          </span>
          <PriceCutBadge count={listing.price_change_count} />
          <span className="price-sub">{perBedLabel(listing)} per bed</span>
        </div>
      </section>

      <div className="detail-grid">
        <div className="stack">
          <section className="panel" aria-labelledby="history-title">
            <div className="panel-head">
              <h2 className="panel-title" id="history-title">
                {rental ? "Monthly rent history" : "Price history"}
              </h2>
              <span className="panel-note">
                {changeCount} {changeCount === 1 ? "change" : "changes"}
              </span>
            </div>
            <PriceChart history={history} rental={rental} />
            <p className="chart-note">
              {rental
                ? "Observed monthly rent, not an annual figure."
                : "Observed asking price. Every stored observation is plotted."}
            </p>
            {history.price_changes.length > 0 ? (
              <ul className="change-list">
                {history.price_changes.map((change) => (
                  <li className="change-item" key={`${change.date}-${change.old_amount}`}>
                    <div>
                      <div className="change-values">
                        {change.old_price ?? money(change.old_amount)} →{" "}
                        <strong>{change.new_price ?? money(change.new_amount)}</strong>
                      </div>
                      <div className="change-meta">
                        {signedMoney(change.change_amount)} · {signedPct(change.percent)}
                      </div>
                    </div>
                    <span className="change-date">{formatDate(change.date)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="note-line">No price changes are recorded for this listing.</p>
            )}
          </section>

          <section className="panel" aria-labelledby="property-title">
            <div className="panel-head">
              <h2 className="panel-title" id="property-title">
                The property
              </h2>
              <span className="panel-note">
                {listing.size_sqft != null ? `${Math.round(listing.size_sqft)} sq ft` : "Size not stated"}
              </span>
            </div>
            <p className="property-copy">
              {listing.description ??
                listing.property_phrase ??
                "No description is stored for this demo listing."}
            </p>
            {listing.key_features.length > 0 ? (
              <ul className="feature-list">
                {listing.key_features.map((feature) => (
                  <li key={feature}>{feature}</li>
                ))}
              </ul>
            ) : null}
            <p className="panel-footnote">
              First seen {formatDate(listing.first_seen)} · Last seen{" "}
              {formatDate(listing.last_seen)} · {listing.image_count ?? 0} photos in the
              demo record.
            </p>
          </section>
        </div>

        <div className="stack">
          <section className="panel" aria-labelledby="yield-title">
            <div className="panel-head">
              <h2 className="panel-title" id="yield-title">
                Yield
              </h2>
              <span className="panel-note">Planning rent</span>
            </div>
            {listing.yield.available ? (
              <>
                <div className="metric-grid">
                  <div className="metric">
                    <span className="metric-label">Gross yield</span>
                    <span className="metric-value accent">
                      {listing.yield.gross_yield_pct?.toFixed(2) ?? "—"}%
                    </span>
                    <span className="metric-note">Rent / asking price</span>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Net yield</span>
                    <span className="metric-value">
                      {listing.yield.net_yield_pct?.toFixed(2) ?? "—"}%
                    </span>
                    <span className="metric-note">After annual costs</span>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Monthly rent</span>
                    <span className="metric-value">{money(listing.yield.monthly_rent)}</span>
                    <span className="metric-note">Planning assumption</span>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Annual costs</span>
                    <span className="metric-value">{money(listing.yield.annual_costs)}</span>
                    <span className="metric-note">Operating + charges</span>
                  </div>
                </div>
                {listing.yield.costs ? (
                  <ul className="cost-list">
                    <li>
                      <span>Operating costs</span>
                      <strong>{money(listing.yield.costs.operating)}</strong>
                    </li>
                    <li>
                      <span>Service charge</span>
                      <strong>{money(listing.yield.costs.service_charge)}</strong>
                    </li>
                    <li>
                      <span>Ground rent</span>
                      <strong>{money(listing.yield.costs.ground_rent)}</strong>
                    </li>
                  </ul>
                ) : null}
                <p className="panel-footnote">
                  Rent source: {listing.yield.rent?.source ?? "planning assumption"}.{" "}
                  {listing.yield.rent?.note ?? ""}
                </p>
              </>
            ) : (
              <p className="property-copy">
                {listing.yield.reason ??
                  "Yield is not calculated for this listing. It needs a sale price and a rent estimate."}
              </p>
            )}
          </section>

          <section className="panel" aria-labelledby="deal-title">
            <div className="panel-head">
              <h2 className="panel-title" id="deal-title">
                Deal
              </h2>
              <span className="panel-note">Cash purchase</span>
            </div>
            {listing.deal ? (
              <>
                <div className="metric-grid">
                  <div className="metric">
                    <span className="metric-label">Stamp duty</span>
                    <span className="metric-value">
                      {money(listing.deal.stamp_duty.total)}
                    </span>
                    <span className="metric-note">Additional property</span>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Cash left in</span>
                    <span className="metric-value">
                      {money(listing.deal.cash_left_in)}
                    </span>
                    <span className="metric-note">Price + SDLT + refurb</span>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Annual profit</span>
                    <span className="metric-value">
                      {money(listing.deal.annual_profit)}
                    </span>
                    <span className="metric-note">Before mortgage and tax</span>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Return on cash</span>
                    <span className="metric-value accent">
                      {listing.deal.return_on_cash_pct?.toFixed(2) ?? "—"}%
                    </span>
                    <span className="metric-note">Annual profit / cash in</span>
                  </div>
                </div>
                <p className="panel-footnote">
                  Uses the listing rent estimate, £0 refurbishment and the
                  additional-property SDLT rate. Open the calculator to change the inputs.
                </p>
                <Link className="inline-link" to={`/deal?${dealParams.toString()}`}>
                  Open in the calculator →
                </Link>
              </>
            ) : (
              <>
                <p className="property-copy">
                  No deal is calculated for this listing. The calculator needs a sale
                  price and a rent estimate.
                </p>
                <Link className="inline-link" to="/deal">
                  Open the calculator →
                </Link>
              </>
            )}
          </section>

          <section className="panel" aria-labelledby="agent-title">
            <div className="panel-head">
              <h2 className="panel-title" id="agent-title">
                Agent
              </h2>
              <span className="panel-note">Demo branch</span>
            </div>
            <p className="agent-name">{listing.agent_name ?? "Agent not stated"}</p>
            <p className="agent-line">{listing.agent_company ?? ""}</p>
            <p className="agent-line">{listing.agent_phone ?? ""}</p>
            <p className="agent-line">{listing.agent_address ?? ""}</p>
            <p className="panel-footnote">
              Source record: {listing.listing_id} · {listing.status ?? "status not stated"}
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
