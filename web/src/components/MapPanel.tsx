import { useEffect, useRef } from "react";
import L from "leaflet";
import type { ListingSummary } from "../api/types";
import { money } from "../lib/format";

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function MapPanel({ listings }: { listings: ListingSummary[] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      scrollWheelZoom: false,
      zoomControl: true,
      attributionControl: true,
    }).setView([51.395, -0.18], 12);

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      subdomains: "abc",
      maxZoom: 19,
      className: "map-tiles",
    }).addTo(map);

    mapRef.current = map;
    layerRef.current = L.layerGroup().addTo(map);

    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    const points: L.LatLngExpression[] = [];
    for (const listing of listings) {
      if (listing.latitude == null || listing.longitude == null) continue;
      const point: L.LatLngExpression = [listing.latitude, listing.longitude];
      points.push(point);
      const rental = listing.channel === "rent";
      const colour = rental ? "#9fc3a8" : "#e0a45e";
      const marker = L.circleMarker(point, {
        radius: 7,
        color: colour,
        weight: 2,
        fillColor: colour,
        fillOpacity: 0.88,
      });
      const address = escapeHtml(listing.display_address ?? "Demo listing");
      const price = escapeHtml(listing.price ?? "Price not stated");
      marker.bindPopup(
        `<a href="#/listing/${encodeURIComponent(listing.listing_id)}">${address}</a>` +
          `<div class="popup-price">${price}</div>` +
          `<div>${rental ? "To rent" : "For sale"}${listing.bedrooms ? ` · ${listing.bedrooms} bed` : ""}</div>`,
      );
      marker.addTo(layer);
    }

    if (points.length > 0) {
      map.fitBounds(L.latLngBounds(points).pad(0.22), { maxZoom: 13 });
    } else {
      map.setView([51.395, -0.18], 12);
    }
  }, [listings]);

  const mapped = listings.filter(
    (listing) => listing.latitude != null && listing.longitude != null,
  ).length;

  return (
    <>
      <div
        className="map-frame"
        ref={containerRef}
        role="application"
        aria-label={`Map of ${mapped} demo listings`}
      />
      <div className="map-legend">
        <span className="legend-item">
          <span className="legend-dot" aria-hidden="true" /> For sale
        </span>
        <span className="legend-item">
          <span className="legend-dot rent" aria-hidden="true" /> To rent
        </span>
        <span className="legend-item">{mapped} mapped listings</span>
        <span className="legend-item">Morden · Mitcham · Wimbledon</span>
      </div>
    </>
  );
}

export function mapPriceLabel(listing: ListingSummary): string {
  return listing.price_amount == null ? "—" : `${money(listing.price_amount)}`;
}
