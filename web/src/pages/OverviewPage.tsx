import { lazy, Suspense } from "react";
import { Link } from "react-router-dom";
import { useAllListings, useAreas } from "../api/hooks";
import { ErrorState, LoadingPage } from "../components/States";

const MapPanel = lazy(() =>
  import("../components/MapPanel").then((module) => ({ default: module.MapPanel })),
);
import { formatDate, money, plural } from "../lib/format";
import { medianSalePrice, topAreas, totalPriceCuts } from "../lib/listings";

export function OverviewPage() {
  const listingsQuery = useAllListings();
  const areasQuery = useAreas();

  if (listingsQuery.isLoading || areasQuery.isLoading) {
    return <LoadingPage label="Loading the market overview" />;
  }

  if (listingsQuery.isError || areasQuery.isError) {
    return (
      <div className="page shell">
        <ErrorState
          message={
            listingsQuery.error?.message ??
            areasQuery.error?.message ??
            "The API did not return the demo data."
          }
          onRetry={() => {
            void listingsQuery.refetch();
            void areasQuery.refetch();
          }}
        />
      </div>
    );
  }

  if (!listingsQuery.data || !areasQuery.data) {
    return <LoadingPage label="Loading the market overview" />;
  }

  const listings = listingsQuery.data.items;
  const areas = areasQuery.data;
  const sale = listings.filter((listing) => listing.channel !== "rent");
  const rent = listings.filter((listing) => listing.channel === "rent");
  const saleCuts = sale.reduce((sum, listing) => sum + (listing.price_change_count ?? 0), 0);
  const rentCuts = rent.reduce((sum, listing) => sum + (listing.price_change_count ?? 0), 0);
  const cuts = totalPriceCuts(listings);
  const median = medianSalePrice(listings);
  const ranked = topAreas(areas);
  const latest = listings
    .map((listing) => listing.last_seen)
    .filter(Boolean)
    .sort()
    .at(-1);

  return (
    <div className="page shell">
      <section className="page-head">
        <div>
          <p className="eyebrow">South London · Demo stock</p>
          <h1 className="display hero-title">
            {listings.length} listings.
            <br />
            <em>One clear read.</em>
          </h1>
          <p className="lede">
            A fictional snapshot of the flats and houses in the demo database. Prices,
            cuts and yields are calculated from the same records the API serves.
          </p>
        </div>
        <div className="as-of">
          <span className="status-dot" aria-hidden="true" />
          <strong>Data as of {formatDate(latest)}</strong>
          Fictional demo data. No live listings, no private search criteria.
        </div>
      </section>

      <div className="stats">
        <div className="stat">
          <span className="stat-label">Active listings</span>
          <div className="stat-value">{listings.length}</div>
          <span className="stat-detail">
            {sale.length} for sale · {rent.length} to rent
          </span>
        </div>
        <div className="stat">
          <span className="stat-label">Areas covered</span>
          <div className="stat-value">{areas.length}</div>
          <span className="stat-detail">
            {ranked[0] ? `${ranked[0].area} has the deepest stock` : "No area data"}
          </span>
        </div>
        <div className="stat">
          <span className="stat-label">Median asking price</span>
          <div className="stat-value">{money(median)}</div>
          <span className="stat-detail">Sale listings only · {sale.length} prices</span>
        </div>
        <div className="stat">
          <span className="stat-label">Price cuts recorded</span>
          <div className="stat-value">{cuts}</div>
          <span className="stat-detail">
            {saleCuts} sale · {rentCuts} rent
          </span>
        </div>
      </div>

      <div className="overview-split">
        <section className="panel map-panel" aria-labelledby="map-title">
          <div className="panel-head">
            <h2 className="panel-title" id="map-title">
              Where the stock is
            </h2>
            <span className="panel-note">{plural(listings.length, "active listing")}</span>
          </div>
          <Suspense
            fallback={
              <div className="map-frame map-loading" role="status">
                Loading map…
              </div>
            }
          >
            <MapPanel listings={listings} />
          </Suspense>
        </section>

        <section className="panel" aria-labelledby="areas-title">
          <div className="panel-head">
            <h2 className="panel-title" id="areas-title">
              Top areas
            </h2>
            <span className="panel-note">By active stock</span>
          </div>
          <table className="area-table">
            <thead>
              <tr>
                <th scope="col">Area</th>
                <th scope="col" className="num">
                  Stock
                </th>
                <th scope="col" className="num">
                  Median
                </th>
                <th scope="col" className="num">
                  Cuts
                </th>
              </tr>
            </thead>
            <tbody>
              {ranked.map((area) => (
                <tr key={area.area}>
                  <td>
                    <Link
                      className="table-link"
                      to={`/search?area=${encodeURIComponent(area.area)}`}
                    >
                      <span className="area-name">{area.area}</span>
                      <span className="area-sub">
                        {area.for_sale} sale · {area.for_rent} rent
                      </span>
                    </Link>
                  </td>
                  <td className="num area-number">{area.listings}</td>
                  <td className="num area-number">{money(area.median_price)}</td>
                  <td className="num area-number">
                    {area.price_cuts + area.rent_cuts}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {ranked.length === 0 ? (
            <p className="note-line">No areas have active listings in this demo.</p>
          ) : null}
        </section>
      </div>

      <p className="note-line">
        Source: the fictional demo SQLite database. Yields use planning rent assumptions,
        not market data. Median price excludes the one rental listing.
      </p>
    </div>
  );
}
