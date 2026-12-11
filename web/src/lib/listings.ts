import type { AreaSummary, ListingList, ListingSummary, SearchFilters } from "../api/types";

export const PAGE_SIZE = 6;

export function filterListings(
  listings: ListingSummary[],
  filters: Omit<SearchFilters, "limit" | "offset">,
): ListingSummary[] {
  const area = filters.area?.trim().toLowerCase();
  const type = filters.propertyType?.trim().toLowerCase();
  return listings
    .filter((listing) => {
      if (area) {
        const candidates = [listing.area, listing.outcode, listing.postcode];
        if (!candidates.some((value) => value?.toLowerCase() === area)) return false;
      }
      if (filters.minPrice != null) {
        if (listing.price_amount == null || listing.price_amount < filters.minPrice) return false;
      }
      if (filters.maxPrice != null) {
        if (listing.price_amount == null || listing.price_amount > filters.maxPrice) return false;
      }
      if (filters.beds != null && listing.bedrooms !== filters.beds) return false;
      if (type && (listing.property_type ?? "").toLowerCase() !== type) return false;
      return true;
    })
    .sort((a, b) => {
      if (a.price_amount == null && b.price_amount == null) {
        return a.listing_id.localeCompare(b.listing_id);
      }
      if (a.price_amount == null) return 1;
      if (b.price_amount == null) return -1;
      if (a.price_amount !== b.price_amount) return a.price_amount - b.price_amount;
      return a.listing_id.localeCompare(b.listing_id);
    });
}

export function paginateListings(
  listings: ListingSummary[],
  limit: number,
  offset: number,
): ListingList {
  return {
    items: listings.slice(offset, offset + limit),
    total: listings.length,
    limit,
    offset,
  };
}

export function median(values: number[]): number | null {
  const clean = values.filter((value) => Number.isFinite(value)).sort((a, b) => a - b);
  if (clean.length === 0) return null;
  const middle = Math.floor(clean.length / 2);
  if (clean.length % 2 === 1) return clean[middle];
  return (clean[middle - 1] + clean[middle]) / 2;
}

export function medianSalePrice(listings: ListingSummary[]): number | null {
  return median(
    listings
      .filter((listing) => listing.channel !== "rent" && listing.price_amount != null)
      .map((listing) => listing.price_amount as number),
  );
}

export function totalPriceCuts(listings: ListingSummary[]): number {
  return listings.reduce((sum, listing) => sum + (listing.price_change_count ?? 0), 0);
}

export function propertyTypes(listings: ListingSummary[]): string[] {
  return [...new Set(listings.map((listing) => listing.property_type).filter(Boolean))]
    .map((value) => value as string)
    .sort((a, b) => a.localeCompare(b));
}

export function topAreas(areas: AreaSummary[]): AreaSummary[] {
  return [...areas].sort((a, b) => {
    if (b.listings !== a.listings) return b.listings - a.listings;
    return (b.median_price ?? 0) - (a.median_price ?? 0);
  });
}

export function pageCount(total: number, limit: number): number {
  return Math.max(1, Math.ceil(total / limit));
}

export function buildSearchParams(filters: SearchFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.area) params.set("area", filters.area);
  if (filters.minPrice != null) params.set("min_price", String(filters.minPrice));
  if (filters.maxPrice != null) params.set("max_price", String(filters.maxPrice));
  if (filters.beds != null) params.set("beds", String(filters.beds));
  if (filters.propertyType) params.set("property_type", filters.propertyType);
  if (filters.limit !== PAGE_SIZE) params.set("limit", String(filters.limit));
  if (filters.offset > 0) params.set("offset", String(filters.offset));
  return params;
}

function numberParam(value: string | null): number | undefined {
  if (!value) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

export function parseSearchParams(params: URLSearchParams): SearchFilters {
  return {
    area: params.get("area") || undefined,
    minPrice: numberParam(params.get("min_price")),
    maxPrice: numberParam(params.get("max_price")),
    beds: numberParam(params.get("beds")),
    propertyType: params.get("property_type") || undefined,
    limit: numberParam(params.get("limit")) ?? PAGE_SIZE,
    offset: numberParam(params.get("offset")) ?? 0,
  };
}
