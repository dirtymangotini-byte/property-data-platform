import { useEffect, useState } from "react";
import type { SearchFilters } from "../api/types";

type FilterValues = Omit<SearchFilters, "limit" | "offset">;

interface FilterBarProps {
  value: FilterValues;
  areas: string[];
  propertyTypes: string[];
  onApply: (filters: FilterValues) => void;
  onReset: () => void;
}

interface Draft {
  area: string;
  minPrice: string;
  maxPrice: string;
  beds: string;
  propertyType: string;
}

function toDraft(value: FilterValues): Draft {
  return {
    area: value.area ?? "",
    minPrice: value.minPrice == null ? "" : String(value.minPrice),
    maxPrice: value.maxPrice == null ? "" : String(value.maxPrice),
    beds: value.beds == null ? "" : String(value.beds),
    propertyType: value.propertyType ?? "",
  };
}

function parseNumber(value: string): number | undefined {
  if (!value.trim()) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

export function FilterBar({ value, areas, propertyTypes, onApply, onReset }: FilterBarProps) {
  const [draft, setDraft] = useState<Draft>(() => toDraft(value));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(toDraft(value));
  }, [value.area, value.minPrice, value.maxPrice, value.beds, value.propertyType]);

  function update(key: keyof Draft, next: string) {
    setDraft((current) => ({ ...current, [key]: next }));
    setError(null);
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const minPrice = parseNumber(draft.minPrice);
    const maxPrice = parseNumber(draft.maxPrice);
    if (draft.minPrice.trim() && minPrice === undefined) {
      setError("Enter a whole number for the minimum price.");
      return;
    }
    if (draft.maxPrice.trim() && maxPrice === undefined) {
      setError("Enter a whole number for the maximum price.");
      return;
    }
    if (minPrice != null && maxPrice != null && minPrice > maxPrice) {
      setError("The minimum price must be below the maximum price.");
      return;
    }
    onApply({
      area: draft.area || undefined,
      minPrice,
      maxPrice,
      beds: draft.beds ? Number(draft.beds) : undefined,
      propertyType: draft.propertyType || undefined,
    });
  }

  function reset() {
    setDraft({ area: "", minPrice: "", maxPrice: "", beds: "", propertyType: "" });
    setError(null);
    onReset();
  }

  return (
    <form className="filter-panel" onSubmit={submit} aria-label="Filter listings">
      <div className="filter-grid">
        <div className="field">
          <label htmlFor="filter-area">Area</label>
          <select
            id="filter-area"
            value={draft.area}
            onChange={(event) => update("area", event.target.value)}
          >
            <option value="">All areas</option>
            {areas.map((area) => (
              <option key={area} value={area}>
                {area}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="filter-min">Min price</label>
          <input
            id="filter-min"
            inputMode="numeric"
            type="number"
            min="0"
            step="1000"
            placeholder="No min"
            value={draft.minPrice}
            onChange={(event) => update("minPrice", event.target.value)}
            aria-invalid={Boolean(error && draft.minPrice)}
          />
        </div>

        <div className="field">
          <label htmlFor="filter-max">Max price</label>
          <input
            id="filter-max"
            inputMode="numeric"
            type="number"
            min="0"
            step="1000"
            placeholder="No max"
            value={draft.maxPrice}
            onChange={(event) => update("maxPrice", event.target.value)}
            aria-invalid={Boolean(error && draft.maxPrice)}
          />
        </div>

        <div className="field">
          <label htmlFor="filter-beds">Beds</label>
          <select
            id="filter-beds"
            value={draft.beds}
            onChange={(event) => update("beds", event.target.value)}
          >
            <option value="">Any</option>
            {[1, 2, 3, 4, 5].map((beds) => (
              <option key={beds} value={beds}>
                {beds}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="filter-type">Property type</label>
          <select
            id="filter-type"
            value={draft.propertyType}
            onChange={(event) => update("propertyType", event.target.value)}
          >
            <option value="">All types</option>
            {propertyTypes.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>
        </div>

        <div className="filter-actions">
          <button className="button" type="submit">
            Apply filters
          </button>
          <button className="button button-secondary" type="button" onClick={reset}>
            Reset
          </button>
        </div>
      </div>
      {error ? (
        <p className="field-error" role="alert">
          {error}
        </p>
      ) : null}
    </form>
  );
}
