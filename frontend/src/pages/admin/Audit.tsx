import { useQuery } from "@tanstack/react-query";
import { Card, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useSession } from "@/state/session";
import { SECURITY_ACTIONS } from "./Security";

interface Entry {
  id: string;
  action: string;
  entity: string | null;
  entity_id: string | null;
  data: Record<string, unknown>;
  user_name: string | null;
  ip: string | null;
  created_at: string;
}

const ACTIONS: Record<string, string> = {
  login: "Início de sessão",
  login_failed: "Tentativa de sessão falhada",
  password_changed: "Palavra-passe alterada",
  opportunity_moved: "Oportunidade movida",
  opportunities_bulk_moved: "Movimentação em massa",
  pipeline_created: "Funil criado",
  pipeline_updated: "Funil alterado",
  pipeline_archived: "Funil arquivado",
  stage_created: "Coluna criada",
  stage_updated: "Coluna alterada",
  stage_archived: "Coluna arquivada",
  webhook_created: "Webhook criado",
  webhook_updated: "Webhook alterado",
  webhook_disabled: "Webhook desativado",
  webhook_secret_rotated: "Token de webhook regenerado",
  tenant_created: "Empresa criada",
  tenant_updated: "Empresa alterada",
  user_created: "Utilizador criado",
  user_updated: "Utilizador alterado",
  demo_seeded: "Dados de demonstração criados",
  demo_removed: "Dados de demonstração removidos",
  privacy_retention_updated: "Políticas de retenção alteradas",
  privacy_retention_applied: "Políticas de retenção aplicadas",
};

export default function AuditPage() {
  const { tenantId } = useSession();
  const { data, isLoading } = useQuery({ queryKey: ["audit", tenantId], queryFn: () => api<Entry[]>("/audit", { query: { limit: 200 } }) });
  return (
    <div>
      <PageHeader title="Auditoria" subtitle="Registo das ações sensíveis e das alterações comerciais (últimos 200 eventos)." />
      {isLoading ? (
        <Spinner />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="surface-2 text-left text-xs text-muted">
              <tr><th className="px-3 py-2">Data</th><th className="px-3 py-2">Ação</th><th className="px-3 py-2">Utilizador</th><th className="px-3 py-2">Detalhe</th><th className="px-3 py-2">IP</th></tr>
            </thead>
            <tbody>
              {data?.map((e) => (
                <tr key={e.id} className="border-t">
                  <td className="whitespace-nowrap px-3 py-2 text-xs">{fmtDateTime(e.created_at)}</td>
                  <td className="px-3 py-2">{ACTIONS[e.action] ?? SECURITY_ACTIONS[e.action] ?? e.action}</td>
                  <td className="px-3 py-2 text-xs">{e.user_name ?? "—"}</td>
                  <td className="max-w-md truncate px-3 py-2 text-xs text-muted" title={JSON.stringify(e.data)}>{Object.keys(e.data).length ? JSON.stringify(e.data) : "—"}</td>
                  <td className="px-3 py-2 text-xs">{e.ip ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
