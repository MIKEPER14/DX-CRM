import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, setActiveTenantHeader } from "@/lib/api";
import type { Me, TenantSummary } from "@/lib/types";

interface SessionCtx {
  me: Me | null;
  loading: boolean;
  tenantId: string | null;
  tenant: TenantSummary | null;
  setTenantId: (id: string | null) => void;
  /** Devolve o token do passo 2FA quando a conta o exige; caso contrário a sessão fica iniciada. */
  login: (email: string, password: string) => Promise<string | null>;
  loginMfa: (mfaToken: string, code: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  isStaff: boolean;
  isAdmin: boolean;
  canWrite: boolean;
  /** Módulos contratados da empresa ativa; null = sem restrições (vista global da equipa DX). */
  modules: string[] | null;
  hasModule: (key?: string) => boolean;
}

const Ctx = createContext<SessionCtx | null>(null);
const TENANT_KEY = "dx-tenant";

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [tenantId, setTenantIdState] = useState<string | null>(null);

  const applyMe = useCallback((m: Me) => {
    setMe(m);
    const stored = localStorage.getItem(TENANT_KEY);
    let t: string | null = null;
    if (m.role === "super_admin" || m.role === "account_manager") {
      t = m.tenants.some((x) => x.id === stored) ? stored : m.tenants.length === 1 ? m.tenants[0].id : null;
    } else {
      t = m.tenant_id;
    }
    setActiveTenantHeader(t);
    setTenantIdState(t);
  }, []);

  const refresh = useCallback(async () => {
    try {
      applyMe(await api<Me>("/auth/me", { tenant: null }));
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, [applyMe]);

  useEffect(() => {
    refresh();
    const onUnauth = () => {
      setMe(null);
      qc.clear();
    };
    window.addEventListener("dx:unauthorized", onUnauth);
    return () => window.removeEventListener("dx:unauthorized", onUnauth);
  }, [refresh, qc]);

  const setTenantId = useCallback(
    (id: string | null) => {
      if (id) localStorage.setItem(TENANT_KEY, id);
      else localStorage.removeItem(TENANT_KEY);
      setActiveTenantHeader(id);
      setTenantIdState(id);
      qc.removeQueries();
    },
    [qc],
  );

  const login = useCallback(
    async (email: string, password: string) => {
      const m = await api<Me | { mfa_required: true; mfa_token: string }>("/auth/login", {
        method: "POST", body: { email, password }, tenant: null,
      });
      if ("mfa_required" in m) return m.mfa_token;
      qc.clear();
      applyMe(m);
      return null;
    },
    [applyMe, qc],
  );

  const loginMfa = useCallback(
    async (mfaToken: string, code: string) => {
      const m = await api<Me>("/auth/login/mfa", { method: "POST", body: { mfa_token: mfaToken, code }, tenant: null });
      qc.clear();
      applyMe(m);
    },
    [applyMe, qc],
  );

  const logout = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    setMe(null);
    qc.clear();
  }, [qc]);

  const value = useMemo<SessionCtx>(() => {
    const role = me?.role;
    const tenant = me?.tenants.find((t) => t.id === tenantId) ?? null;
    const modules = tenant?.modules ?? null;
    return {
      me,
      loading,
      tenantId,
      tenant,
      modules,
      hasModule: (key?: string) => !key || key === "crm" || modules === null || modules.includes(key),
      setTenantId,
      login,
      loginMfa,
      logout,
      refresh,
      isStaff: role === "super_admin" || role === "account_manager",
      isAdmin: role === "super_admin" || role === "account_manager" || role === "client_admin",
      canWrite: !!role && role !== "viewer",
    };
  }, [me, loading, tenantId, setTenantId, login, loginMfa, logout, refresh]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useSession fora do SessionProvider");
  return c;
}

export function useTheme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("dx-theme", next ? "dark" : "light");
    setDark(next);
  };
  return { dark, toggle };
}
