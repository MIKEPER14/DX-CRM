import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Pipeline } from "./types";
import { useSession } from "@/state/session";

export function usePipelines(includeArchived = false) {
  const { tenantId } = useSession();
  return useQuery({
    queryKey: ["pipelines", tenantId, includeArchived],
    queryFn: () => api<Pipeline[]>("/pipelines", { query: { include_archived: includeArchived } }),
    enabled: !!tenantId,
  });
}

export function useFacets() {
  const { tenantId } = useSession();
  return useQuery({
    queryKey: ["facets", tenantId],
    queryFn: () =>
      api<{ platforms: string[]; campaigns: string[]; owners: { id: string; name: string }[] }>("/dashboard/facets"),
  });
}

export function useLeadFacets() {
  const { tenantId } = useSession();
  return useQuery({
    queryKey: ["lead-facets", tenantId],
    queryFn: () => api<{ sources: string[]; channels: string[]; campaigns: string[] }>("/leads/facets"),
  });
}

export function useRequirable() {
  return useQuery({
    queryKey: ["requirable"],
    queryFn: () => api<{ requirable_fields: Record<string, string> }>("/pipelines/meta"),
    staleTime: Infinity,
  });
}
