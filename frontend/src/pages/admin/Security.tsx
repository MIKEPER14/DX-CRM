import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Copy, Lock, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, MenuContent, MenuItem, Menu, MenuTrigger, PageHeader, Spinner, Tabs } from "@/components/ui";
import { SessionList, type SessionRow } from "@/components/security/SessionsCard";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, ROLE_LABELS } from "@/lib/format";
import { useSession } from "@/state/session";

interface Overview {
  checks: { key: string; label: string; ok: boolean }[];
  settings: {
    session_minutes: number;
    session_idle_minutes: number;
    login_lockout_attempts: number;
    login_lockout_minutes: number;
    password_reset_minutes: number;
    mfa_required_roles: string[];
    audit_retention_days: number;
  };
}
interface SecUser {
  id: string;
  name: string;
  email: string;
  role: string;
  is_active: boolean;
  is_demo: boolean;
  mfa_enabled: boolean;
  mfa_required: boolean;
  last_login_at: string | null;
  password_changed_at: string | null;
  locked: boolean;
  locked_until: string | null;
  active_sessions: number;
  manageable: boolean;
}
interface SecEvent {
  id: string;
  action: string;
  user_name: string | null;
  ip: string | null;
  entity_id: string | null;
  data: Record<string, unknown>;
  created_at: string;
}

export const SECURITY_ACTIONS: Record<string, string> = {
  login_failed: "Tentativa de sessão falhada",
  login_blocked: "Tentativa numa conta bloqueada",
  account_locked: "Conta bloqueada (tentativas falhadas)",
  account_unlocked: "Conta desbloqueada",
  mfa_failed: "Código 2FA errado",
  mfa_enabled: "2FA ativada",
  mfa_disabled: "2FA desativada",
  mfa_reset: "2FA reposta pelo administrador",
  mfa_recovery_code_used: "Código de recuperação usado",
  password_reset_requested: "Pedido de recuperação de palavra-passe",
  password_reset: "Palavra-passe redefinida",
  password_reset_link_created: "Ligação de redefinição criada",
  password_changed: "Palavra-passe alterada",
  sessions_revoked: "Sessões terminadas pelo administrador",
  session_revoked: "Sessão terminada",
  logout_all: "Todas as sessões terminadas",
  gdpr_export: "Exportação de dados pessoais (RGPD)",
  gdpr_erasure: "Eliminação de dados pessoais (RGPD)",
};

type Tab = "users" | "events" | "settings";

export default function SecurityPage() {
  const { me, tenantId } = useSession();
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("users");
  const [sessionsOf, setSessionsOf] = useState<SecUser | null>(null);
  const [link, setLink] = useState<{ user: string; link: string; minutes: number } | null>(null);
  const [confirm, setConfirm] = useState<{ user: SecUser; action: "revoke" | "reset-2fa" } | null>(null);
  const overview = useQuery({ queryKey: ["sec-overview"], queryFn: () => api<Overview>("/admin/security/overview") });
  const users = useQuery({ queryKey: ["sec-users", tenantId], queryFn: () => api<SecUser[]>("/admin/security/users") });
  const events = useQuery({ queryKey: ["sec-events", tenantId], queryFn: () => api<SecEvent[]>("/admin/security/events", { query: { limit: 200 } }), enabled: tab === "events" });
  const sessions = useQuery({
    queryKey: ["sec-sessions", sessionsOf?.id],
    queryFn: () => api<SessionRow[]>(`/admin/security/users/${sessionsOf!.id}/sessions`),
    enabled: !!sessionsOf,
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: string }) => api<Record<string, unknown>>(`/admin/security/users/${id}/${action}`, { method: "POST" }),
    onSuccess: (r, v) => {
      const msg: Record<string, string> = {
        unlock: "Conta desbloqueada.",
        "revoke-sessions": `Sessões terminadas (${r.revoked ?? 0}).`,
        "reset-2fa": "2FA reposta. A pessoa terá de a configurar de novo ao entrar.",
      };
      if (v.action === "reset-link") {
        const u = users.data?.find((x) => x.id === v.id);
        setLink({ user: u?.name ?? "", link: String(r.link), minutes: Number(r.expires_minutes) });
      } else toast.success(msg[v.action]);
      setConfirm(null);
      qc.invalidateQueries({ queryKey: ["sec-users"] });
      qc.invalidateQueries({ queryKey: ["sec-events"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
  });

  const withoutMfa = users.data?.filter((u) => u.is_active && !u.mfa_enabled).length ?? 0;
  const locked = users.data?.filter((u) => u.locked).length ?? 0;

  return (
    <div className="space-y-4">
      <PageHeader title="Segurança" subtitle="2FA, sessões ativas, bloqueios e recuperação de acesso dos utilizadores." />
      {overview.data && (
        <Card className="p-5">
          <h2 className="font-semibold">Preparação para produção</h2>
          <p className="mt-1 text-sm text-muted">Verificação da configuração do servidor (ficheiro .env). Ver docs/seguranca.md.</p>
          <ul className="mt-3 grid gap-2 sm:grid-cols-2">
            {overview.data.checks.map((c) => (
              <li key={c.key} className="flex items-center gap-2 text-sm">
                {c.ok ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> : <XCircle className="h-4 w-4 shrink-0 text-amber-600" />}
                {c.label}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <Card className="p-4"><div className="text-xs text-muted">Utilizadores ativos sem 2FA</div><div className="mt-1 text-2xl font-semibold">{withoutMfa}</div></Card>
        <Card className="p-4"><div className="text-xs text-muted">Contas bloqueadas agora</div><div className="mt-1 text-2xl font-semibold">{locked}</div></Card>
        <Card className="p-4"><div className="text-xs text-muted">Sessões ativas</div><div className="mt-1 text-2xl font-semibold">{users.data?.reduce((a, u) => a + u.active_sessions, 0) ?? "—"}</div></Card>
      </div>
      <Tabs<Tab> tabs={[{ key: "users", label: "Utilizadores" }, { key: "events", label: "Eventos de segurança" }, { key: "settings", label: "Regras em vigor" }]} value={tab} onChange={setTab} />

      {tab === "users" && (users.isLoading ? <Spinner /> : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr><th className="px-3 py-2">Utilizador</th><th className="px-3 py-2">Perfil</th><th className="px-3 py-2">2FA</th><th className="px-3 py-2">Último acesso</th><th className="px-3 py-2">Sessões</th><th className="px-3 py-2">Estado</th><th className="px-3 py-2" /></tr>
            </thead>
            <tbody>
              {users.data?.map((u) => (
                <tr key={u.id} className="border-t">
                  <td className="px-3 py-2"><div className="font-medium">{u.name}{u.is_demo && <Badge className="ml-2">DEMONSTRAÇÃO</Badge>}</div><div className="text-xs text-muted">{u.email}</div></td>
                  <td className="px-3 py-2 text-xs">{ROLE_LABELS[u.role] ?? u.role}</td>
                  <td className="px-3 py-2">
                    {u.mfa_enabled ? <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400"><ShieldCheck className="h-4 w-4" /> Ativa</span>
                      : <span className={u.mfa_required ? "inline-flex items-center gap-1 text-red-600" : "inline-flex items-center gap-1 text-muted"}><ShieldAlert className="h-4 w-4" /> {u.mfa_required ? "Obrigatória, por ativar" : "Inativa"}</span>}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-xs">{fmtDateTime(u.last_login_at)}</td>
                  <td className="px-3 py-2">
                    {u.active_sessions > 0 ? <button className="text-brand hover:underline" onClick={() => setSessionsOf(u)}>{u.active_sessions}</button> : "0"}
                  </td>
                  <td className="px-3 py-2 text-xs">
                    {!u.is_active ? <Badge>Desativado</Badge> : u.locked ? <Badge className="bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300"><Lock className="h-3 w-3" /> Bloqueado até {fmtDateTime(u.locked_until)}</Badge> : "Normal"}
                  </td>
                  <td className="px-3 py-2 text-right">
                    {u.manageable && u.id !== me?.id && (
                      <Menu>
                        <MenuTrigger asChild><Button size="sm" variant="outline">Ações</Button></MenuTrigger>
                        <MenuContent>
                          {u.locked && <MenuItem onSelect={() => act.mutate({ id: u.id, action: "unlock" })}>Desbloquear conta</MenuItem>}
                          <MenuItem disabled={!u.is_active} onSelect={() => act.mutate({ id: u.id, action: "reset-link" })}>Gerar ligação de redefinição de palavra-passe</MenuItem>
                          <MenuItem disabled={u.active_sessions === 0} onSelect={() => setConfirm({ user: u, action: "revoke" })}>Terminar todas as sessões</MenuItem>
                          <MenuItem danger disabled={!u.mfa_enabled} onSelect={() => setConfirm({ user: u, action: "reset-2fa" })}>Repor 2FA (telemóvel perdido)</MenuItem>
                        </MenuContent>
                      </Menu>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ))}

      {tab === "events" && (events.isLoading ? <Spinner /> : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Evento</th><th className="px-3 py-2">Utilizador</th><th className="px-3 py-2">IP</th></tr>
            </thead>
            <tbody>
              {events.data?.length === 0 && <tr><td colSpan={4} className="px-3 py-6 text-center text-muted">Sem eventos de segurança.</td></tr>}
              {events.data?.map((e) => (
                <tr key={e.id} className="border-t">
                  <td className="whitespace-nowrap px-3 py-2 text-xs">{fmtDateTime(e.created_at)}</td>
                  <td className="px-3 py-2">{SECURITY_ACTIONS[e.action] ?? e.action}{e.action === "login_failed" && typeof e.data.email === "string" && <span className="ml-1 text-xs text-muted">({e.data.email})</span>}</td>
                  <td className="px-3 py-2 text-xs">{e.user_name ?? "—"}</td>
                  <td className="px-3 py-2 text-xs">{e.ip ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ))}

      {tab === "settings" && overview.data && (
        <Card className="p-5 text-sm">
          <dl className="grid gap-3 sm:grid-cols-2">
            <div><dt className="text-xs text-muted">Duração máxima da sessão</dt><dd>{Math.round(overview.data.settings.session_minutes / 60)} horas</dd></div>
            <div><dt className="text-xs text-muted">Sessão termina após inatividade</dt><dd>{overview.data.settings.session_idle_minutes ? `${overview.data.settings.session_idle_minutes} minutos` : "Desligado"}</dd></div>
            <div><dt className="text-xs text-muted">Bloqueio da conta</dt><dd>{overview.data.settings.login_lockout_attempts ? `${overview.data.settings.login_lockout_attempts} tentativas falhadas → ${overview.data.settings.login_lockout_minutes} minutos` : "Desligado"}</dd></div>
            <div><dt className="text-xs text-muted">Validade da ligação de redefinição</dt><dd>{overview.data.settings.password_reset_minutes} minutos</dd></div>
            <div><dt className="text-xs text-muted">2FA obrigatória para</dt><dd>{overview.data.settings.mfa_required_roles.length ? overview.data.settings.mfa_required_roles.map((r) => ROLE_LABELS[r] ?? r).join(", ") : "Nenhum perfil (opcional para todos)"}</dd></div>
            <div><dt className="text-xs text-muted">Retenção do registo de auditoria</dt><dd>{overview.data.settings.audit_retention_days ? `${overview.data.settings.audit_retention_days} dias` : "Sem limite"}</dd></div>
          </dl>
          <p className="mt-4 text-xs text-muted">Estas regras definem-se no ficheiro .env do servidor (SESSION_MINUTES, SESSION_IDLE_MINUTES, LOGIN_LOCKOUT_ATTEMPTS, MFA_REQUIRED_ROLES…). Ver docs/seguranca.md.</p>
        </Card>
      )}

      <Dialog open={!!sessionsOf} onOpenChange={(o) => !o && setSessionsOf(null)} title={`Sessões de ${sessionsOf?.name ?? ""}`} wide>
        {sessions.data ? <SessionList rows={sessions.data} /> : <Spinner />}
      </Dialog>
      <Dialog
        open={!!confirm}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm?.action === "revoke" ? `Terminar as sessões de ${confirm?.user.name}?` : `Repor a 2FA de ${confirm?.user.name}?`}
        description={confirm?.action === "revoke"
          ? "A pessoa terá de voltar a iniciar sessão em todos os dispositivos."
          : "Use só se a pessoa perdeu o telemóvel e os códigos de recuperação. As sessões são terminadas e a 2FA terá de ser configurada de novo."}
        footer={<><Button variant="ghost" onClick={() => setConfirm(null)}>Cancelar</Button>
          <Button variant="danger" loading={act.isPending} onClick={() => confirm && act.mutate({ id: confirm.user.id, action: confirm.action === "revoke" ? "revoke-sessions" : "reset-2fa" })}>Confirmar</Button></>}
      >
        <span />
      </Dialog>
      <Dialog open={!!link} onOpenChange={(o) => !o && setLink(null)} title={`Ligação de redefinição para ${link?.user ?? ""}`}
        description={`Entregue esta ligação à pessoa por um canal seguro. É de uso único e expira em ${link?.minutes ?? 0} minutos.`}
        footer={<Button onClick={() => setLink(null)}>Fechar</Button>}>
        <div className="flex gap-2">
          <input readOnly value={link?.link ?? ""} className="h-10 flex-1 rounded-lg border surface px-3 font-mono text-xs" onFocus={(e) => e.target.select()} />
          <Button variant="outline" onClick={() => link && navigator.clipboard.writeText(link.link).then(() => toast.success("Ligação copiada."))}><Copy className="h-4 w-4" /></Button>
        </div>
      </Dialog>
    </div>
  );
}
