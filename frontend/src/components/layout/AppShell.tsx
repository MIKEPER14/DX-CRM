import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Building, ChevronsLeft, ChevronsRight, LogOut, Menu as MenuIcon, Moon, Search, Sun, UserCircle2, X } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ROLE_LABELS, fmtEUR } from "@/lib/format";
import { useSession, useTheme } from "@/state/session";
import { Avatar, Badge, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui";
import { NAV } from "./nav";
import { NotificationBell } from "@/pages/Notifications";

function Logo({ collapsed }: { collapsed?: boolean }) {
  return (
    <div className="flex items-center gap-2.5 px-1">
      <svg viewBox="0 0 64 64" className="h-8 w-8 shrink-0" aria-hidden>
        <rect width="64" height="64" rx="14" fill="#151515" />
        <path d="M16 18h12c9 0 15 6 15 14s-6 14-15 14H16z" fill="none" stroke="#FF6600" strokeWidth="6" />
        <path d="M38 18l12 28M50 18L38 46" stroke="#FFFFFF" strokeWidth="5" strokeLinecap="round" />
      </svg>
      {!collapsed && (
        <div className="leading-tight">
          <div className="font-semibold tracking-tight text-white">DX-CRM</div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-white/50">by Digital Xperience</div>
        </div>
      )}
    </div>
  );
}

function Sidebar({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const { isAdmin, me, hasModule } = useSession();
  return (
    <nav className="flex-1 space-y-4 overflow-y-auto px-2 pb-6 scroll-thin">
      {NAV.map((section) => {
        const items = section.items.filter(
          (i) => (!i.adminOnly || isAdmin) && (!i.superOnly || me?.role === "super_admin") && hasModule(i.module),
        );
        if (!items.length) return null;
        return (
          <div key={section.title}>
            {!collapsed && (
              <div className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-white/40">{section.title}</div>
            )}
            <div className="space-y-0.5">
              {items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end || item.to === "/" || item.to === "/marketing"}
                  onClick={onNavigate}
                  title={collapsed ? item.label : undefined}
                  className={({ isActive }) =>
                    cn(
                      "group flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm text-white/75 transition-colors hover:bg-white/10 hover:text-white",
                      isActive && "bg-brand text-white hover:bg-brand",
                      collapsed && "justify-center",
                    )
                  }
                >
                  <item.icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                  {!collapsed && item.phase && (
                    <span className="ml-auto rounded bg-white/10 px-1 text-[10px] text-white/50">F{item.phase}</span>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        );
      })}
    </nav>
  );
}

function GlobalSearch() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  const { tenantId } = useSession();
  const { data } = useQuery({
    queryKey: ["search", tenantId, q],
    queryFn: () => api<{ contacts: { id: string; name: string; email: string | null; company: string | null }[]; opportunities: { id: string; title: string; contact_id: string; value: number }[] }>("/search", { query: { q } }),
    enabled: q.trim().length >= 2,
  });
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const go = (contactId: string) => {
    setOpen(false);
    setQ("");
    nav(`/contactos?ficha=${contactId}`);
  };
  return (
    <div ref={ref} className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
      <input
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        placeholder="Pesquisar contactos, empresas, oportunidades…"
        className="h-9 w-full rounded-lg border surface-2 pl-9 pr-3 text-sm focus:border-brand focus:outline-none"
        aria-label="Pesquisa global"
      />
      {open && q.trim().length >= 2 && data && (
        <div className="absolute left-0 right-0 top-11 z-40 max-h-96 overflow-y-auto rounded-xl border surface p-1 shadow-xl">
          {data.contacts.length === 0 && data.opportunities.length === 0 && (
            <div className="p-3 text-sm text-muted">Sem resultados.</div>
          )}
          {data.contacts.length > 0 && <div className="px-2 pt-1 text-[11px] font-semibold uppercase text-muted">Contactos</div>}
          {data.contacts.map((c) => (
            <button key={c.id} onClick={() => go(c.id)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-black/5 dark:hover:bg-white/10">
              <Avatar name={c.name} className="h-6 w-6 text-[10px]" />
              <span className="truncate">{c.name}</span>
              <span className="ml-auto truncate text-xs text-muted">{c.company ?? c.email}</span>
            </button>
          ))}
          {data.opportunities.length > 0 && <div className="px-2 pt-2 text-[11px] font-semibold uppercase text-muted">Oportunidades</div>}
          {data.opportunities.map((o) => (
            <button key={o.id} onClick={() => go(o.contact_id)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-black/5 dark:hover:bg-white/10">
              <span className="truncate">{o.title}</span>
              <span className="ml-auto text-xs text-muted">{fmtEUR(o.value)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function TenantSwitcher() {
  const { me, tenant, tenantId, setTenantId, isStaff } = useSession();
  if (!me) return null;
  if (!isStaff) {
    return (
      <div className="hidden items-center gap-2 text-sm font-medium md:flex">
        <Building className="h-4 w-4 text-muted" />
        {tenant?.name}
      </div>
    );
  }
  return (
    <select
      value={tenantId ?? ""}
      onChange={(e) => setTenantId(e.target.value || null)}
      className="h-9 max-w-56 rounded-lg border surface-2 px-2 text-sm"
      aria-label="Empresa ativa"
    >
      {me.role === "super_admin" && <option value="">Todas as empresas (vista global)</option>}
      {me.role === "account_manager" && me.tenants.length > 1 && <option value="">Todos os meus clientes</option>}
      {me.tenants.map((t) => (
        <option key={t.id} value={t.id}>
          {t.name}
        </option>
      ))}
    </select>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("dx-sidebar") === "1");
  const [mobile, setMobile] = useState(false);
  const { me, logout, tenant } = useSession();
  const { dark, toggle } = useTheme();
  const nav = useNavigate();

  useEffect(() => localStorage.setItem("dx-sidebar", collapsed ? "1" : "0"), [collapsed]);

  return (
    <div className="flex h-full">
      {/* Sidebar desktop */}
      <aside className={cn("hidden flex-col bg-ink transition-[width] duration-200 md:flex", collapsed ? "w-16" : "w-64")}>
        <div className="flex h-16 items-center justify-between px-3">
          <Logo collapsed={collapsed} />
        </div>
        <Sidebar collapsed={collapsed} />
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="m-2 flex items-center justify-center gap-2 rounded-lg py-2 text-xs text-white/50 hover:bg-white/10 hover:text-white"
          aria-label={collapsed ? "Expandir menu" : "Recolher menu"}
        >
          {collapsed ? <ChevronsRight className="h-4 w-4" /> : <><ChevronsLeft className="h-4 w-4" /> Recolher</>}
        </button>
      </aside>

      {/* Sidebar móvel */}
      {mobile && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="absolute inset-0 bg-black/50" onClick={() => setMobile(false)} />
          <aside className="relative flex h-full w-72 flex-col bg-ink">
            <div className="flex h-16 items-center justify-between px-3">
              <Logo />
              <button onClick={() => setMobile(false)} className="rounded p-1 text-white/70" aria-label="Fechar menu">
                <X className="h-5 w-5" />
              </button>
            </div>
            <Sidebar collapsed={false} onNavigate={() => setMobile(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {tenant?.is_demo && (
          <div className="bg-brand px-4 py-1 text-center text-xs font-semibold uppercase tracking-wide text-white">
            Ambiente de DEMONSTRAÇÃO · dados fictícios
          </div>
        )}
        <header className="flex h-16 shrink-0 items-center gap-3 border-b surface px-3 md:px-5">
          <button className="rounded-lg p-2 hover:bg-black/5 md:hidden" onClick={() => setMobile(true)} aria-label="Abrir menu">
            <MenuIcon className="h-5 w-5" />
          </button>
          <GlobalSearch />
          <div className="ml-auto flex items-center gap-2">
            <TenantSwitcher />
            <NotificationBell />
            <button onClick={toggle} className="rounded-lg p-2 hover:bg-black/5 dark:hover:bg-white/10" aria-label="Alternar modo claro/escuro">
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <Menu>
              <MenuTrigger className="flex items-center gap-2 rounded-lg p-1 hover:bg-black/5 dark:hover:bg-white/10" aria-label="Menu do utilizador">
                <Avatar name={me?.name} />
              </MenuTrigger>
              <MenuContent>
                <MenuLabel>{me?.name}</MenuLabel>
                <div className="px-2.5 pb-1.5 text-xs text-muted">
                  {me?.email}
                  <br />
                  <Badge className="mt-1">{me ? ROLE_LABELS[me.role] : ""}</Badge>
                </div>
                <MenuSeparator />
                <MenuItem onSelect={() => nav("/configuracoes")}>
                  <UserCircle2 className="h-4 w-4" /> Conta e segurança
                </MenuItem>
                <MenuItem onSelect={() => logout()} danger>
                  <LogOut className="h-4 w-4" /> Terminar sessão
                </MenuItem>
              </MenuContent>
            </Menu>
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto p-3 md:p-6">{children}</main>
      </div>
    </div>
  );
}
