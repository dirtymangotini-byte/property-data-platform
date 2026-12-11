import type {
  AreaSummary,
  DealRequest,
  DealResult,
  ListingDetail,
  ListingList,
  SearchFilters,
} from "./types";
import { calculateDeal } from "../lib/deal";
import { filterListings, paginateListings, PAGE_SIZE } from "../lib/listings";

const configuredUrl = (import.meta.env.VITE_API_URL ?? "").trim();
export const API_URL = configuredUrl || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");
export const IS_STATIC = API_URL.length === 0;
export const STATIC_DATA_ROOT = new URL(
  `${import.meta.env.BASE_URL}demo-api/`,
  document.baseURI,
);

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let message = `Request failed with status ${response.status}.`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") message = body.detail;
      if (Array.isArray(body.detail)) {
        message = body.detail
          .map((item) => {
            if (typeof item === "object" && item !== null && "msg" in item) {
              return String((item as { msg: unknown }).msg);
            }
            return String(item);
          })
          .join(" ");
      }
    } catch {
      // Keep the status message when the body is not JSON.
    }
    throw new ApiError(response.status, message);
  }
  return (await response.json()) as T;
}

async function fetchText(url: string): Promise<string> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new ApiError(response.status, `Request failed with status ${response.status}.`);
  }
  return response.text();
}

function staticUrl(path: string): string {
  return new URL(path, STATIC_DATA_ROOT).toString();
}

let listingsPromise: Promise<ListingList> | null = null;
let areasPromise: Promise<AreaSummary[]> | null = null;

function getStaticListings(): Promise<ListingList> {
  if (!listingsPromise) {
    listingsPromise = fetchJson<ListingList>(staticUrl("listings.json"));
  }
  return listingsPromise;
}

function getStaticAreas(): Promise<AreaSummary[]> {
  if (!areasPromise) {
    areasPromise = fetchJson<AreaSummary[]>(staticUrl("areas.json"));
  }
  return areasPromise;
}

export async function getListings(filters: SearchFilters): Promise<ListingList> {
  if (IS_STATIC) {
    const all = await getStaticListings();
    const filtered = filterListings(all.items, filters);
    return paginateListings(filtered, filters.limit, filters.offset);
  }

  const params = new URLSearchParams();
  if (filters.area) params.set("area", filters.area);
  if (filters.minPrice != null) params.set("min_price", String(filters.minPrice));
  if (filters.maxPrice != null) params.set("max_price", String(filters.maxPrice));
  if (filters.beds != null) params.set("beds", String(filters.beds));
  if (filters.propertyType) params.set("property_type", filters.propertyType);
  params.set("limit", String(filters.limit));
  params.set("offset", String(filters.offset));
  return fetchJson<ListingList>(`${API_URL}/api/listings?${params.toString()}`);
}

export async function getAllListings(): Promise<ListingList> {
  if (IS_STATIC) return getStaticListings();

  const limit = 200;
  let offset = 0;
  let total = 0;
  const items: ListingList["items"] = [];
  for (let page = 0; page < 100; page += 1) {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    const data = await fetchJson<ListingList>(`${API_URL}/api/listings?${params.toString()}`);
    total = data.total;
    items.push(...data.items);
    offset += data.items.length;
    if (data.items.length === 0 || offset >= total) break;
  }
  return { items, total, limit: items.length, offset: 0 };
}

export async function getListing(listingId: string): Promise<ListingDetail> {
  if (IS_STATIC) {
    return fetchJson<ListingDetail>(
      staticUrl(`listings/${encodeURIComponent(listingId)}.json`),
    );
  }
  return fetchJson<ListingDetail>(`${API_URL}/api/listings/${encodeURIComponent(listingId)}`);
}

export async function getAreas(): Promise<AreaSummary[]> {
  if (IS_STATIC) return getStaticAreas();
  return fetchJson<AreaSummary[]>(`${API_URL}/api/areas`);
}

export async function getReport(): Promise<string> {
  if (IS_STATIC) return fetchText(staticUrl("report.md"));
  return fetchText(`${API_URL}/api/report.md`);
}

export async function postDeal(input: DealRequest): Promise<DealResult> {
  if (IS_STATIC) return calculateDeal(input);
  return fetchJson<DealResult>(`${API_URL}/api/deal`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export function reportUrl(): string {
  return IS_STATIC ? staticUrl("report.md") : `${API_URL}/api/report.md`;
}

export const defaultSearchFilters: SearchFilters = {
  limit: PAGE_SIZE,
  offset: 0,
};
