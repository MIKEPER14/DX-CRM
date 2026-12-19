import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Plus } from "lucide-react";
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
  const [form, setForm] = useState<{ open: boolean; t: Tenant | null; name: string; sector: string; plan: string; logo_url: string }>({ open: false, t: null, name: "", sector: "", plan: "standard", logo_url: "" });
  const save = useMutation({
    mutationFn: () => {
      const body = { name: form.name.trim(), sector: form.sector || null, logo_url: form.logo_url || null, ...(isSuper ? { plan: form.plan } : {}) };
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
                  <td className="px-3 py-2">{t.plan}</td>
                  <td className="px-3 py-2 text-right">{fmtNum(t.contacts)}</td>
                  <td className="px-3 py-2 text-right">{fmtNum(t.users)}</td>
                  <td className="px-3 py-2 text-xs">{fmtDate(t.created_at)}</td>
                  <td className="space-x-1 whitespace-nowrap px-3 py-2 text-right">
                    {!t.archived && me?.role !== "client_admin" && <Button size="sm" variant="ghost" onClick={() => setTenantId(t.id)}>Abrir</Button>}
                    <Button size="sm" variant="outline" onClick={() => setForm({ open: true, t, name: t.name, sector: t.sector ?? "", plan: t.plan, logo_url: t.logo_url ?? "" })}>Editar</Button>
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
          {isSuper && (
            <Field label="Plano comercial">
              <Select value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value })}>
                <option value="standard">Standard</option><option value="pro">Pro</option><option value="enterprise">Enterprise</option><option value="demo">Demo</option>
              </Select>
            </Field>
          )}
        </div>
      </Dialog>
    </div>
  );
}
