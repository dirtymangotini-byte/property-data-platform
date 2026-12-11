import { useQuery } from "@tanstack/react-query";
import {
  getAllListings,
  getAreas,
  getListing,
  getListings,
  getReport,
} from "./client";
import type { SearchFilters } from "./types";

export function useListings(filters: SearchFilters) {
  return useQuery({
    queryKey: ["listings", filters],
    queryFn: () => getListings(filters),
  });
}

export function useAllListings() {
  return useQuery({
    queryKey: ["listings", "all"],
    queryFn: getAllListings,
  });
}

export function useAreas() {
  return useQuery({
    queryKey: ["areas"],
    queryFn: getAreas,
  });
}

export function useListing(listingId: string | undefined) {
  return useQuery({
    queryKey: ["listing", listingId],
    queryFn: () => getListing(listingId as string),
    enabled: Boolean(listingId),
  });
}

export function useReport() {
  return useQuery({
    queryKey: ["report"],
    queryFn: getReport,
  });
}
