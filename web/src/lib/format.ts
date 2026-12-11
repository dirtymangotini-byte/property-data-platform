import type { ListingSummary } from "../api/types";

const gbp = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "GBP",
  maximumFractionDigits: 0,
});

const gbpExact = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "GBP",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function money(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? "—" : gbp.format(value);
}

export function moneyExact(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? "—" : gbpExact.format(value);
}

export function compactMoney(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  if (value >= 1_000_000) return `£${(value / 1_000_000).toFixed(2)}m`;
  return `£${Math.round(value / 1_000)}k`;
}

export function pct(value: number | null | undefined, digits = 2): string {
  return value == null || !Number.isFinite(value) ? "—" : `${value.toFixed(digits)}%`;
}

export function signedMoney(value: number): string {
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${sign}${money(Math.abs(value))}`;
}

export function signedPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

export function pricePerBed(listing: ListingSummary): number | null {
  if (!listing.price_amount || !listing.bedrooms) return null;
  return listing.price_amount / listing.bedrooms;
}

export function perBedLabel(listing: ListingSummary): string {
  const value = pricePerBed(listing);
  if (value == null) return "—";
  return `${money(value)}${listing.channel === "rent" ? " pcm" : ""}`;
}

export function isRental(listing: ListingSummary): boolean {
  return listing.channel === "rent";
}

export function propertyLabel(listing: ListingSummary): string {
  const beds = listing.bedrooms ? `${listing.bedrooms} bed` : "Bedrooms not stated";
  const type = listing.property_type ? listing.property_type.toLowerCase() : "property";
  return `${beds} ${type}`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

export function formatShortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
  }).format(date);
}

export function plural(count: number, singular: string, pluralWord = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : pluralWord}`;
}
