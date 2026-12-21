import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, Card, Dialog, Field, Input, PageHeader } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { ROLE_LABELS } from "@/lib/format";
import { useSession, useTheme } from "@/state/session";
import { CalendarCard } from "@/components/integrations/CalendarCard";
import { SessionsCard } from "@/components/security/SessionsCard";
import { TwoFactorCard } from "@/components/security/TwoFactorCard";
import { OAuthResult, useOAuthReturn } from "./Integrations";

export default function SettingsPage() {
  const { me, refresh, logout, hasModule } = useSession();
  const { dark, toggle } = useTheme();
  const qc = useQueryClient();
  const [pw, setPw] = useState({ current: "", next: "", confirm: "" });
  const [confirmRemove, setConfirmRemove] = useState(false);
  const isSuper = me?.role === "super_admin";
  const oauthResult = useOAuthReturn();
  const change = useMutation({
    mutationFn: () => api("/auth/password", { method: "POST", body: { current_password: pw.current, new_password: pw.next } }),
    onSuccess: () => { toast.success("Palavra-passe alterada. As outras sessões foram terminadas."); setPw({ current: "", next: "", confirm: "" }); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const logoutAll = useMutation({
    mutationFn: () => api("/auth/logout-all", { method: "POST" }),
    onSuccess: () => logout(),
  });
  const { data: demo } = useQuery({ queryKey: ["demo-status"], queryFn: () => api<{ present: boolean }>("/demo/status", { tenant: null }), enabled: isSuper });
  const seed = useMutation({
    mutationFn: () => api<Record<string, number>>("/demo/seed", { method: "POST", tenant: null }),
    onSuccess: (r) => { toast.success(`Demonstração criada: ${r.tenants} empresas, ${r.leads} leads, ${r.opportunities} oportunidades.`); qc.invalidateQueries(); refresh(); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => api<Record<string, number>>("/demo/remove", { method: "POST", body: { confirm: true }, tenant: null }),
    onSuccess: (r) => { toast.success(`Removidas ${r.tenants_removed} empresas de demonstração.`); setConfirmRemove(false); qc.invalidateQueries(); refresh(); },
    onError: (e: ApiError) => toast.error(e.message),
  });

  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader title="Configurações" />
      <OAuthResult result={oauthResult} />
      <Card className="p-5">
        <h2 className="font-semibold">A minha conta</h2>
        <p className="mt-1 text-sm text-muted">{me?.name} · {me?.email} · {me ? ROLE_LABELS[me.role] : ""}</p>
        <div className="mt-4 flex items-center justify-between rounded-lg border p-3 text-sm">
          <span>Modo {dark ? "escuro" : "claro"}</span>
          <Button size="sm" variant="outline" onClick={toggle}>Alternar</Button>
        </div>
      </Card>
      <Card className="p-5">
        <h2 className="font-semibold">Palavra-passe</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          <Field label="Palavra-passe atual"><Input type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
          <Field label="Nova palavra-passe"><Input type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
          <Field label="Confirmar"><Input type="password" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></Field>
        </div>
        {pw.confirm && pw.next !== pw.confirm && <p className="mt-2 text-sm text-red-600">As palavras-passe não coincidem.</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button disabled={!pw.current || !pw.next || pw.next !== pw.confirm} loading={change.isPending} onClick={() => change.mutate()}>Alterar palavra-passe</Button>
          <Button variant="outline" loading={logoutAll.isPending} onClick={() => logoutAll.mutate()}>Terminar todas as sessões</Button>
        </div>
        <p className="mt-3 text-xs text-muted">Se se esquecer da palavra-passe, use «Esqueci-me da palavra-passe» no ecrã de entrada ou peça uma ligação de redefinição ao administrador.</p>
      </Card>
      <TwoFactorCard />
      <SessionsCard />
      {me?.role !== "viewer" && hasModule("tarefas") && <CalendarCard />}
      {isSuper && (
        <Card className="p-5">
          <h2 className="font-semibold">Ambiente de demonstração</h2>
          <p className="mt-1 text-sm text-muted">
            5 empresas fictícias, 10 utilizadores, 200 leads, funis, oportunidades e métricas de marketing simuladas. Todos os registos estão marcados como DEMONSTRAÇÃO e podem ser removidos sem afetar dados reais.
          </p>
          <div className="mt-3 flex gap-2">
            {demo?.present ? (
              <Button variant="danger" onClick={() => setConfirmRemove(true)}>Remover dados de demonstração</Button>
            ) : (
              <Button loading={seed.isPending} onClick={() => seed.mutate()}>Criar dados de demonstração</Button>
            )}
          </div>
        </Card>
      )}
      <Dialog
        open={confirmRemove}
        onOpenChange={setConfirmRemove}
        title="Remover dados de demonstração?"
        description="Serão eliminadas as 5 empresas de demonstração e os respetivos utilizadores, leads e oportunidades. Os dados reais não são afetados."
        footer={<><Button variant="ghost" onClick={() => setConfirmRemove(false)}>Cancelar</Button><Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>Remover</Button></>}
      >
        <span />
      </Dialog>
    </div>
  );
}
