import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAllListings, useAreas, useListings } from "../api/hooks";
import type { SearchFilters } from "../api/types";
import { FilterBar } from "../components/FilterBar";
import { PriceCutBadge } from "../components/PriceCutBadge";
import { EmptyState, ErrorState } from "../components/States";
import { money, perBedLabel, propertyLabel } from "../lib/format";
import {
  PAGE_SIZE,
  pageCount,
  parseSearchParams,
  propertyTypes,
} from "../lib/listings";

type FilterValues = Omit<SearchFilters, "limit" | "offset">;

export function SearchPage() {
  const [params, setParams] = useSearchParams();
  const paramString = params.toString();
  const filters = useMemo(
    () => parseSearchParams(new URLSearchParams(paramString)),
    [paramString],
  );

  const listingsQuery = useListings(filters);
  const areasQuery = useAreas();
  const allQuery = useAllListings();

  const applied: FilterValues = {
    area: filters.area,
    minPrice: filters.minPrice,
    maxPrice: filters.maxPrice,
    beds: filters.beds,
    propertyType: filters.propertyType,
  };

  function apply(next: FilterValues) {
    const nextParams = new URLSearchParams();
    if (next.area) nextParams.set("area", next.area);
    if (next.minPrice != null) nextParams.set("min_price", String(next.minPrice));
    if (next.maxPrice != null) nextParams.set("max_price", String(next.maxPrice));
    if (next.beds != null) nextParams.set("beds", String(next.beds));
    if (next.propertyType) nextParams.set("property_type", next.propertyType);
    setParams(nextParams);
  }

  function reset() {
    setParams(new URLSearchParams());
  }

  function goToOffset(offset: number) {
    const next = new URLSearchParams(params);
    if (offset > 0) next.set("offset", String(offset));
    else next.delete("offset");
    setParams(next);
  }

  const data = listingsQuery.data;
  const total = data?.total ?? 0;
  const offset = data?.offset ?? filters.offset;
  const limit = data?.limit ?? PAGE_SIZE;
  const items = data?.items ?? [];
  const page = Math.floor(offset / limit) + 1;
  const pages = pageCount(total, limit);
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + items.length, total);

  return (
    <div className="page shell">
      <section className="page-head">
        <div>
          <p className="eyebrow">Search · Demo stock</p>
          <h1 className="display">Find the next one.</h1>
          <p className="lede">
            Filter the eight fictional listings by area, price, bedrooms and property
            type. Every row opens the stored record, its history and its deal numbers.
          </p>
        </div>
        <div className="as-of">
          <span className="status-dot" aria-hidden="true" />
          <strong>{total} active {total === 1 ? "listing" : "listings"}</strong>
          Sorted by asking price, low to high. Rentals show a monthly price.
        </div>
      </section>

      <FilterBar
        value={applied}
        areas={(areasQuery.data ?? []).map((area) => area.area)}
        propertyTypes={propertyTypes(allQuery.data?.items ?? [])}
        onApply={apply}
        onReset={reset}
      />

      {listingsQuery.isError ? (
        <ErrorState
          message={listingsQuery.error.message}
          onRetry={() => void listingsQuery.refetch()}
        />
      ) : null}

      {!listingsQuery.isError && listingsQuery.isLoading ? (
        <div className="panel" aria-busy="true" aria-label="Loading listings">
          <div className="skeleton skeleton-line" style={{ width: "24%" }} />
          <div className="skeleton skeleton-line" style={{ width: "100%" }} />
          <div className="skeleton skeleton-line" style={{ width: "100%" }} />
          <div className="skeleton skeleton-line" style={{ width: "100%" }} />
          <div className="skeleton skeleton-line" style={{ width: "86%" }} />
        </div>
      ) : null}

      {!listingsQuery.isError && !listingsQuery.isLoading && data ? (
        total === 0 ? (
          <EmptyState
            title="No listing matches those filters."
            message="Try a wider price range, a different area, or clear the filters to see all eight demo listings."
            action={
              <button className="button button-secondary" type="button" onClick={reset}>
                Clear filters
              </button>
            }
          />
        ) : (
          <>
            <div className="results-head">
              <p className="results-count" aria-live="polite">
                Showing <strong>{first}–{last}</strong> of <strong>{total}</strong>
              </p>
              <span className="results-sort">Price, low to high</span>
            </div>

            <div className="table-wrap">
              <table className="results-table">
                <thead>
                  <tr>
                    <th scope="col">Property</th>
                    <th scope="col">Price</th>
                    <th scope="col">Per bed</th>
                    <th scope="col">Days</th>
                    <th scope="col">Cut</th>
                    <th scope="col">
                      <span className="sr-only">Open</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((listing) => (
                    <tr key={listing.listing_id}>
                      <td data-label="Property">
                        <Link
                          className="address-link"
                          to={`/listing/${encodeURIComponent(listing.listing_id)}`}
                        >
                          {listing.display_address ?? "Address not stated"}
                        </Link>
                        <span className="row-meta">
                          {propertyLabel(listing)} · {listing.area ?? "Area not stated"}
                        </span>
                      </td>
                      <td data-label="Price">
                        <span className="price-cell">{listing.price ?? money(listing.price_amount)}</span>
                      </td>
                      <td data-label="Per bed">
                        <span className="subtle-number">{perBedLabel(listing)}</span>
                      </td>
                      <td data-label="Days">
                        <span className="subtle-number">{listing.days_on_market ?? "—"}</span>
                      </td>
                      <td data-label="Cut">
                        <PriceCutBadge count={listing.price_change_count} />
                      </td>
                      <td>
                        <Link
                          className="row-arrow"
                          to={`/listing/${encodeURIComponent(listing.listing_id)}`}
                          aria-label={`View ${listing.display_address ?? "listing"}`}
                        >
                          →
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="pagination">
              <span>
                Page {page} of {pages}
              </span>
              <div className="pagination-actions">
                <button
                  className="button button-secondary button-small"
                  type="button"
                  disabled={offset === 0}
                  onClick={() => goToOffset(Math.max(0, offset - limit))}
                >
                  Previous
                </button>
                <button
                  className="button button-secondary button-small"
                  type="button"
                  disabled={offset + items.length >= total}
                  onClick={() => goToOffset(offset + limit)}
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )
      ) : null}

      <p className="note-line">
        Price cuts come from the stored price history. Days on market use the demo
        observation date. Rentals show a monthly price and a monthly price per bed.
      </p>
    </div>
  );
}
