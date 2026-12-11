import { describe, expect, it } from "vitest";
import type { ListingSummary } from "../api/types";
import {
  filterListings,
  medianSalePrice,
  pageCount,
  paginateListings,
  totalPriceCuts,
} from "./listings";

function listing(overrides: Partial<ListingSummary>): ListingSummary {
  return {
    listing_id: "1",
    url: null,
    channel: "buy",
    status: "available",
    price: "£300,000",
    price_amount: 300_000,
    display_address: "1 Demo Road",
    postcode: "SM4 1AA",
    outcode: "SM4",
    area: "Morden",
    property_type: "Flat",
    bedrooms: 2,
    bathrooms: 1,
    receptions: 1,
    agent_name: null,
    agent_company: null,
    first_seen: null,
    last_seen: null,
    days_on_market: 10,
    size_sqft: 700,
    size_sqm: 65,
    price_per_sqft: 428,
    price_change_count: 0,
    latitude: 51.4,
    longitude: -0.19,
    is_active: true,
    ...overrides,
  };
}

const listings = [
  listing({ listing_id: "a", price_amount: 300_000, bedrooms: 2 }),
  listing({
    listing_id: "b",
    price_amount: 600_000,
    bedrooms: 3,
    property_type: "Terraced",
    area: "Mitcham",
    price_change_count: 2,
  }),
  listing({
    listing_id: "c",
    channel: "rent",
    price: "£1,650 pcm",
    price_amount: 1_650,
    bedrooms: 2,
    price_change_count: 1,
  }),
];

describe("listing filters", () => {
  it("filters by area, price, beds and type", () => {
    const result = filterListings(listings, {
      area: "Morden",
      minPrice: 250_000,
      maxPrice: 400_000,
      beds: 2,
      propertyType: "flat",
    });

    expect(result.map((item) => item.listing_id)).toEqual(["a"]);
  });

  it("sorts by price and paginates with the pre-slice total", () => {
    const filtered = filterListings(listings, {});
    expect(filtered.map((item) => item.listing_id)).toEqual(["c", "a", "b"]);

    const page = paginateListings(filtered, 2, 2);
    expect(page.total).toBe(3);
    expect(page.items.map((item) => item.listing_id)).toEqual(["b"]);
    expect(pageCount(3, 2)).toBe(2);
  });

  it("counts cuts and ignores rentals in the median sale price", () => {
    expect(totalPriceCuts(listings)).toBe(3);
    expect(medianSalePrice(listings)).toBe(450_000);
  });
});
