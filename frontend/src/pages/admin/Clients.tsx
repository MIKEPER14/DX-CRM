import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Layers, Plus } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtNum } from "@/lib/format";
import { useSession } from "@/state/session";

interface Tenant {
  id: string;
  name: string;
  sector: string | null;
  plan: string;
  plan_label: string;
  modules: string[];
  restricted: boolean;
  logo_url: string | null;
  is_demo: boolean;
  archived: boolean;
  created_at: string;
  contacts: number;
  users: number;
}

export default function ClientsPage() {
  const { me, setTenantId, refresh } = useSession();
  const qc = useQueryClient();
  const isSuper = me?.role === "super_admin";
  const { data, isLoading } = useQuery({ queryKey: ["tenants-admin"], queryFn: () => api<Tenant[]>("/tenants", { tenant: null }) });
  const { data: catalog } = useQuery({ queryKey: ["plans-catalog"], queryFn: () => api<PlanCatalog>("/tenants/plans", { tenant: null }) });
  const catalogSize = catalog?.modules.length ?? 11;
  const [planFor, setPlanFor] = useState<Tenant | null>(null);
  const [form, setForm] = useState<{ open: boolean; t: Tenant | null; name: string; sector: string; plan: string; logo_url: string }>({ open: false, t: null, name: "", sector: "", plan: "standard", logo_url: "" });
  const save = useMutation({
    mutationFn: () => {
      const body = { name: form.name.trim(), sector: form.sector || null, logo_url: form.logo_url || null, ...(isSuper && !form.t ? { plan: form.plan } : {}) };
      return form.t ? api(`/tenants/${form.t.id}`, { method: "PATCH", body, tenant: null }) : api("/tenants", { method: "POST", body, tenant: null });
    },
    onSuccess: () => {
      toast.success(form.t ? "Empresa atualizada." : "Empresa criada com o Funil Comercial Geral.");
      setForm({ ...form, open: false });
      qc.invalidateQueries({ queryKey: ["tenants-admin"] });
      refresh();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const archive = useMutation({
    mutationFn: (t: Tenant) => api(`/tenants/${t.id}`, { method: "PATCH", body: { archived: !t.archived }, tenant: null }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["tenants-admin"] }); refresh(); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div>
      <PageHeader
        title="Clientes"
        subtitle="Empresas com dados, utilizadores, funis e integrações isolados entre si."
        actions={isSuper && <Button onClick={() => setForm({ open: true, t: null, name: "", sector: "", plan: "standard", logo_url: "" })}><Plus className="h-4 w-4" /> Nova empresa</Button>}
      />
      {isLoading ? (
        <Spinner />
      ) : !data?.length ? (
        <Card><Empty title="Sem empresas" icon={<Building2 className="h-8 w-8" />} /></Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr><th className="px-3 py-2">Empresa</th><th className="px-3 py-2">Setor</th><th className="px-3 py-2">Plano</th><th className="px-3 py-2 text-right">Contactos</th><th className="px-3 py-2 text-right">Utilizadores</th><th className="px-3 py-2">Criada</th><th /></tr>
            </thead>
            <tbody>
              {data.map((t) => (
                <tr key={t.id} className="border-t">
                  <td className="px-3 py-2 font-medium">{t.name} {t.is_demo && <Badge className="ml-1 bg-brand/15">Demo</Badge>} {t.archived && <Badge className="ml-1">Arquivada</Badge>}</td>
                  <td className="px-3 py-2">{t.sector ?? "—"}</td>
                  <td className="px-3 py-2">
                    <div className="font-medium">{t.plan_label}</div>
                    <div className="text-xs text-muted">{t.restricted ? `${t.modules.length} de ${catalogSize} módulos` : "Todos os módulos"}</div>
                  </td>
                  <td className="px-3 py-2 text-right">{fmtNum(t.contacts)}</td>
                  <td className="px-3 py-2 text-right">{fmtNum(t.users)}</td>
                  <td className="px-3 py-2 text-xs">{fmtDate(t.created_at)}</td>
                  <td className="space-x-1 whitespace-nowrap px-3 py-2 text-right">
                    {!t.archived && me?.role !== "client_admin" && <Button size="sm" variant="ghost" onClick={() => setTenantId(t.id)}>Abrir</Button>}
                    <Button size="sm" variant="outline" onClick={() => setForm({ open: true, t, name: t.name, sector: t.sector ?? "", plan: t.plan, logo_url: t.logo_url ?? "" })}>Editar</Button>
                    {isSuper && <Button size="sm" variant="outline" onClick={() => setPlanFor(t)}><Layers className="h-4 w-4" /> Plano e módulos</Button>}
                    {isSuper && <Button size="sm" variant="ghost" onClick={() => archive.mutate(t)}>{t.archived ? "Restaurar" : "Arquivar"}</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <Dialog
        open={form.open}
        onOpenChange={(o) => setForm({ ...form, open: o })}
        title={form.t ? "Editar empresa" : "Nova empresa"}
        footer={<><Button variant="ghost" onClick={() => setForm({ ...form, open: false })}>Cancelar</Button><Button loading={save.isPending} disabled={form.name.trim().length < 2} onClick={() => save.mutate()}>Guardar</Button></>}
      >
        <div className="space-y-3">
          <Field label="Nome"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></Field>
          <Field label="Setor de atividade"><Input value={form.sector} onChange={(e) => setForm({ ...form, sector: e.target.value })} /></Field>
          <Field label="URL do logótipo" hint="Imagem pública (https) com o logótipo do cliente."><Input value={form.logo_url} onChange={(e) => setForm({ ...form, logo_url: e.target.value })} placeholder="https://…" /></Field>
          {isSuper && !form.t && (
            <Field label="Plano comercial" hint="Pode escolher módulos à medida depois de criar a empresa (Plano e módulos).">
              <Select value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value })}>
                <option value="standard">Sem restrições (todos os módulos)</option>
                {catalog?.plans.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
              </Select>
            </Field>
          )}
        </div>
      </Dialog>
      {planFor && catalog && <PlanDialog tenant={planFor} catalog={catalog} onClose={() => setPlanFor(null)} />}
    </div>
  );
}

interface PlanCatalog {
  modules: { key: string; name: string; description: string; always?: boolean }[];
  plans: { key: string; name: string; modules: string[] }[];
  custom: string;
}

/** Super Administrador: plano predefinido (Base/Pro/Premium) ou módulos à medida (Personalizado). */
function PlanDialog({ tenant, catalog, onClose }: { tenant: Tenant; catalog: PlanCatalog; onClose: () => void }) {
  const qc = useQueryClient();
  const { refresh } = useSession();
  const all = catalog.modules.map((m) => m.key);
  const initialPlan = tenant.restricted ? tenant.plan : "standard";
  const [plan, setPlan] = useState(catalog.plans.some((p) => p.key === initialPlan) || initialPlan === "standard" ? initialPlan : catalog.custom);
  const [custom, setCustom] = useState<string[]>(tenant.modules);
  const preset = catalog.plans.find((p) => p.key === plan);
  const selected = plan === "standard" ? all : preset ? preset.modules : custom;
  const removed = tenant.modules.filter((m) => !selected.includes(m));
  const save = useMutation({
    mutationFn: () =>
      api(`/tenants/${tenant.id}`, {
        method: "PATCH",
        tenant: null,
        body: plan === catalog.custom ? { plan, modules: custom } : { plan },
      }),
    onSuccess: () => {
      toast.success("Plano atualizado. O menu e o acesso da empresa já refletem os módulos escolhidos.");
      qc.invalidateQueries({ queryKey: ["tenants-admin"] });
      refresh();
      onClose();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const options = [
    { key: "standard", name: "Sem restrições", hint: "Todos os módulos (estado das empresas antigas)." },
    ...catalog.plans.map((p) => ({ key: p.key, name: p.name, hint: `${p.modules.length} módulos` })),
    { key: catalog.custom, name: "Personalizado", hint: "Escolha os módulos à medida." },
  ];
  return (
    <Dialog
      open
      wide
      onOpenChange={(o) => !o && onClose()}
      title={`Plano e módulos · ${tenant.name}`}
      description="Os utilizadores do cliente só veem no menu os módulos contratados, e o servidor recusa o acesso aos restantes."
      footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button loading={save.isPending} onClick={() => save.mutate()}>Guardar plano</Button></>}
    >
      <div className="grid gap-2 sm:grid-cols-5">
        {options.map((o) => (
          <button
            key={o.key}
            type="button"
            onClick={() => setPlan(o.key)}
            className={`rounded-xl border p-3 text-left transition-colors ${plan === o.key ? "border-brand bg-brand/5" : "hover:border-brand/50"}`}
          >
            <div className="text-sm font-semibold">{o.name}</div>
            <div className="text-xs text-muted">{o.hint}</div>
          </button>
        ))}
      </div>
      <div className="mt-4 grid gap-2 sm:grid-cols-2">
        {catalog.modules.map((m) => {
          const on = selected.includes(m.key) || !!m.always;
          const editable = plan === catalog.custom && !m.always;
          return (
            <label key={m.key} className={`flex gap-2 rounded-lg border p-2.5 ${editable ? "cursor-pointer hover:border-brand/50" : "opacity-90"}`}>
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 accent-[#FF6600]"
                checked={on}
                disabled={!editable}
                onChange={(e) => setCustom(e.target.checked ? [...custom, m.key] : custom.filter((x) => x !== m.key))}
              />
              <span>
                <span className="text-sm font-medium">{m.name}{m.always ? " · sempre incluído" : ""}</span>
                <span className="block text-xs text-muted">{m.description}</span>
              </span>
            </label>
          );
        })}
      </div>
      {removed.length > 0 && (
        <p className="mt-3 rounded-lg bg-amber-500/10 p-2.5 text-xs text-amber-800 dark:text-amber-300">
          Vai retirar o acesso a: {removed.map((k) => catalog.modules.find((m) => m.key === k)?.name ?? k).join(", ")}. Os dados não são apagados e voltam a ficar visíveis se o módulo for reativado.
        </p>
      )}
    </Dialog>
  );
}
