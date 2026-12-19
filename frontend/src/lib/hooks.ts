import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { CustomEntity, CustomField, Pipeline, UserRow } from "./types";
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

export function useCustomFields(entity: CustomEntity, includeArchived = false) {
  const { tenantId } = useSession();
  return useQuery({
    queryKey: ["custom-fields", tenantId, entity, includeArchived],
    queryFn: () => api<CustomField[]>("/custom-fields", { query: { entity, include_archived: includeArchived } }),
    enabled: !!tenantId,
  });
}

/** Utilizadores ativos da empresa ativa (apenas perfis de administração). */
export function useTenantUsers(enabled = true) {
  const { tenantId, isAdmin } = useSession();
  return useQuery({
    queryKey: ["tenant-users", tenantId],
    queryFn: () => api<UserRow[]>("/users"),
    enabled: enabled && isAdmin && !!tenantId,
    select: (rows) => rows.filter((u) => u.is_active && u.tenant_id === tenantId),
  });
}
