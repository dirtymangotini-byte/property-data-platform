export interface ListingSummary {
  listing_id: string;
  url: string | null;
  channel: string | null;
  status: string | null;
  price: string | null;
  price_amount: number | null;
  display_address: string | null;
  postcode: string | null;
  outcode: string | null;
  area: string | null;
  property_type: string | null;
  bedrooms: number | null;
  bathrooms: number | null;
  receptions: number | null;
  agent_name: string | null;
  agent_company: string | null;
  first_seen: string | null;
  last_seen: string | null;
  days_on_market: number | null;
  size_sqft: number | null;
  size_sqm: number | null;
  price_per_sqft: number | null;
  price_change_count: number | null;
  latitude: number | null;
  longitude: number | null;
  is_active: boolean;
}

export interface ListingList {
  items: ListingSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface PricePoint {
  date: string;
  observed_at: string | null;
  price: string | null;
  price_amount: number | null;
  event: string | null;
}

export interface PriceChange {
  date: string;
  observed_at: string | null;
  old_price: string | null;
  new_price: string | null;
  old_amount: number;
  new_amount: number;
  change_amount: number;
  percent: number | null;
  direction: string;
}

export interface PriceHistory {
  prices: PricePoint[];
  price_changes: PriceChange[];
}

export interface StampDutyBand {
  from: number;
  to: number | null;
  rate: number;
  taxable: number;
  tax: number;
}

export interface StampDuty {
  price: number;
  additional_property: boolean;
  additional_property_applied: boolean;
  first_time_buyer: boolean;
  first_time_buyer_relief_applied: boolean;
  non_uk_resident: boolean;
  non_uk_resident_applied: boolean;
  surcharge_rate: number;
  band_tax: number;
  surcharge: number;
  total: number;
  effective_rate_pct: number;
  bands: StampDutyBand[];
  relief_note: string | null;
  source: string;
}

export interface RentAssumption {
  area: string | null;
  bedrooms: number | null;
  monthly_rent: number | null;
  source: string | null;
  note: string | null;
}

export interface CostBreakdown {
  operating: number;
  service_charge: number;
  ground_rent: number;
  total: number;
}

export interface YieldResult {
  available: boolean;
  reason: string | null;
  listing_id: string | null;
  address: string | null;
  area: string | null;
  bedrooms: number | null;
  channel: string | null;
  price: number | null;
  monthly_rent: number | null;
  annual_rent: number | null;
  gross_yield_pct: number | null;
  annual_costs: number | null;
  net_annual_income: number | null;
  net_yield_pct: number | null;
  rent: RentAssumption | null;
  costs: CostBreakdown | null;
  assumptions: Record<string, string> | null;
}

export interface DealRequest {
  purchase_price: number;
  monthly_rent: number;
  refurb_cost?: number;
  additional_property?: boolean;
  first_time_buyer?: boolean;
  non_uk_resident?: boolean;
  annual_costs?: number | null;
}

export interface DealResult {
  purchase_price: number;
  stamp_duty: StampDuty;
  refurb_cost: number;
  cash_left_in: number;
  annual_rent: number;
  annual_costs: number;
  annual_profit: number;
  monthly_profit: number;
  gross_yield_pct: number;
  net_yield_pct: number;
  return_on_cash_pct: number | null;
  assumptions: Record<string, string>;
}

export interface AreaSummary {
  area: string;
  listings: number;
  for_sale: number;
  for_rent: number;
  median_price: number | null;
  median_price_per_bed: number | null;
  price_cuts: number;
  rent_cuts: number;
  listings_with_price_cuts: number;
  average_days_on_market: number | null;
}

export interface ListingDetail extends ListingSummary {
  price_qualifier: string | null;
  price_period: string | null;
  title: string | null;
  property_phrase: string | null;
  description: string | null;
  key_features: string[];
  size_source: string | null;
  size_method: string | null;
  size_confidence: number | null;
  floorplan_rooms: Record<string, unknown>[];
  tenure: string | null;
  lease_years_remaining: number | null;
  ground_rent: string | null;
  service_charge: string | null;
  council_tax_band: string | null;
  epc_current: string | null;
  epc_potential: string | null;
  agent_address: string | null;
  agent_phone: string | null;
  agent_branch_id: string | null;
  uk_country: string | null;
  country_code: string | null;
  first_visible_date: string | null;
  let_available_date: string | null;
  furnish_type: string | null;
  deposit: string | null;
  image_count: number | null;
  nearest_stations: unknown[];
  tags: string[];
  first_price: string | null;
  first_price_amount: number | null;
  last_changed: string | null;
  delisted_at: string | null;
  price_history: PriceHistory;
  yield: YieldResult;
  deal: DealResult | null;
}

export interface SearchFilters {
  area?: string;
  minPrice?: number;
  maxPrice?: number;
  beds?: number;
  propertyType?: string;
  limit: number;
  offset: number;
}
