import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Users } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { ROLE_LABELS, fmtDateTime } from "@/lib/format";
import type { Role } from "@/lib/types";
import { useSession } from "@/state/session";

interface U {
  id: string;
  email: string;
  name: string;
  role: Role;
  tenant_id: string | null;
  is_active: boolean;
  is_demo: boolean;
  last_login_at: string | null;
  assigned_tenant_ids: string[];
}

export default function UsersPage() {
  const { me, tenantId } = useSession();
  const qc = useQueryClient();
  const isSuper = me?.role === "super_admin";
  const { data, isLoading } = useQuery({ queryKey: ["users", tenantId], queryFn: () => api<U[]>("/users") });
  const tenantName = (id: string | null) => me?.tenants.find((t) => t.id === id)?.name ?? (id ? "—" : "Digital Xperience");
  const roles: Role[] = isSuper ? ["super_admin", "account_manager", "client_admin", "sales", "viewer"] : ["client_admin", "sales", "viewer"];
  const blank = { open: false, u: null as U | null, name: "", email: "", role: "sales" as Role, password: "", tenant_id: tenantId ?? "", assigned: [] as string[] };
  const [f, setF] = useState(blank);
  const dxRole = f.role === "super_admin" || f.role === "account_manager";
  const save = useMutation({
    mutationFn: () => {
      if (f.u)
        return api(`/users/${f.u.id}`, {
          method: "PATCH",
          body: { name: f.name, role: f.role, ...(f.password ? { password: f.password } : {}), ...(isSuper && f.role === "account_manager" ? { assigned_tenant_ids: f.assigned } : {}) },
        });
      return api("/users", {
        method: "POST",
        body: { name: f.name, email: f.email, role: f.role, password: f.password, tenant_id: dxRole ? null : f.tenant_id || null, assigned_tenant_ids: f.role === "account_manager" ? f.assigned : [] },
      });
    },
    onSuccess: () => {
      toast.success("Utilizador guardado.");
      setF(blank);
      qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const toggle = useMutation({
    mutationFn: (u: U) => api(`/users/${u.id}`, { method: "PATCH", body: { is_active: !u.is_active } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div>
      <PageHeader title="Utilizadores" subtitle="Perfis: Super Administrador, Gestor de Conta DX, Administrador do Cliente, Comercial e Consulta." actions={<Button onClick={() => setF({ ...blank, open: true })}><Plus className="h-4 w-4" /> Novo utilizador</Button>} />
      {isLoading ? (
        <Spinner />
      ) : !data?.length ? (
        <Card><Empty title="Sem utilizadores" icon={<Users className="h-8 w-8" />} /></Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr><th className="px-3 py-2">Nome</th><th className="px-3 py-2">Email</th><th className="px-3 py-2">Perfil</th><th className="px-3 py-2">Empresa</th><th className="px-3 py-2">Último acesso</th><th /></tr>
            </thead>
            <tbody>
              {data.map((u) => (
                <tr key={u.id} className="border-t">
                  <td className="px-3 py-2 font-medium">{u.name} {!u.is_active && <Badge className="ml-1 bg-red-100 text-red-700">Inativo</Badge>}</td>
                  <td className="px-3 py-2 text-xs">{u.email}</td>
                  <td className="px-3 py-2"><Badge>{ROLE_LABELS[u.role]}</Badge></td>
                  <td className="px-3 py-2 text-xs">{u.role === "account_manager" ? `${u.assigned_tenant_ids.length} cliente(s)` : tenantName(u.tenant_id)}</td>
                  <td className="px-3 py-2 text-xs">{fmtDateTime(u.last_login_at)}</td>
                  <td className="space-x-1 whitespace-nowrap px-3 py-2 text-right">
                    {(isSuper || !(u.role === "super_admin" || u.role === "account_manager")) && (
                      <>
                        <Button size="sm" variant="outline" onClick={() => setF({ open: true, u, name: u.name, email: u.email, role: u.role, password: "", tenant_id: u.tenant_id ?? "", assigned: u.assigned_tenant_ids })}>Editar</Button>
                        {u.id !== me?.id && <Button size="sm" variant="ghost" onClick={() => toggle.mutate(u)}>{u.is_active ? "Desativar" : "Ativar"}</Button>}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <Dialog
        open={f.open}
        onOpenChange={(o) => setF({ ...f, open: o })}
        title={f.u ? "Editar utilizador" : "Novo utilizador"}
        description="Palavra-passe com pelo menos 10 caracteres, maiúsculas, minúsculas e números."
        footer={<><Button variant="ghost" onClick={() => setF(blank)}>Cancelar</Button><Button loading={save.isPending} disabled={!f.name || (!f.u && (!f.email || !f.password))} onClick={() => save.mutate()}>Guardar</Button></>}
      >
        <div className="space-y-3">
          <Field label="Nome"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Email"><Input type="email" value={f.email} disabled={!!f.u} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Perfil">
            <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>
              {roles.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
            </Select>
          </Field>
          {!f.u && !dxRole && (isSuper || (me?.tenants.length ?? 0) > 1) && (
            <Field label="Empresa">
              <Select value={f.tenant_id} onChange={(e) => setF({ ...f, tenant_id: e.target.value })}>
                <option value="">Escolher…</option>
                {me?.tenants.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </Select>
            </Field>
          )}
          {isSuper && f.role === "account_manager" && (
            <div>
              <div className="mb-1.5 text-xs font-medium text-muted">Clientes atribuídos</div>
              <div className="flex max-h-40 flex-wrap gap-2 overflow-y-auto">
                {me?.tenants.map((t) => (
                  <label key={t.id} className="flex items-center gap-1.5 rounded-lg border px-2 py-1 text-sm">
                    <input type="checkbox" className="accent-[#FF6600]" checked={f.assigned.includes(t.id)} onChange={() => setF({ ...f, assigned: f.assigned.includes(t.id) ? f.assigned.filter((x) => x !== t.id) : [...f.assigned, t.id] })} />
                    {t.name}
                  </label>
                ))}
              </div>
            </div>
          )}
          <Field label={f.u ? "Nova palavra-passe (opcional)" : "Palavra-passe inicial"}>
            <Input type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
          </Field>
        </div>
      </Dialog>
    </div>
  );
}
