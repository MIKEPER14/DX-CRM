import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Bot, KeyRound } from "lucide-react";
import { Badge, Card, Empty, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";
import { useSession } from "@/state/session";

interface AgentRow {
  agent: string; keys: number; active_keys: number; last_used_at: string | null;
  actions: Record<string, number>; conversations: number; paused: number; leads_30d: number; scopes: string[];
}

export default function AgentsPage() {
  const { tenantId, isAdmin } = useSession();
  const q = useQuery({
    queryKey: ["agents-overview", tenantId],
    queryFn: () => api<AgentRow[]>("/agents/overview"),
    enabled: isAdmin,
  });
  return (
    <div className="space-y-4">
      <PageHeader
        title="Agentes Virtuais"
        subtitle="Agentes externos ligados ao CRM por API (como o Rafael). Cada agente usa chaves próprias com permissões limitadas, todas as ações ficam registadas e nenhum agente acede diretamente à base de dados."
      />
      {!isAdmin ? (
        <Card><Empty title="Disponível apenas para administradores" /></Card>
      ) : q.isLoading ? (
        <Spinner />
      ) : (q.data ?? []).length === 0 ? (
        <Card>
          <Empty title="Nenhum agente ligado" icon={<Bot className="h-8 w-8" />}>
            <p className="text-sm text-muted">Crie uma chave de API em <Link className="underline" to="/rafael">Rafael IA › Chaves de API</Link>.</p>
          </Empty>
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {q.data!.map((a) => {
            const total = Object.values(a.actions).reduce((s, n) => s + n, 0);
            return (
              <Card key={a.agent} className="space-y-3 p-4">
                <div className="flex items-center gap-2">
                  <Bot className="h-5 w-5 text-brand" />
                  <span className="text-lg font-semibold capitalize">{a.agent}</span>
                  {a.active_keys > 0 ? (
                    <Badge className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">Ativo</Badge>
                  ) : (
                    <Badge>Sem chaves ativas</Badge>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
                  <Stat label="Leads (30 dias)" value={fmtNum(a.leads_30d)} />
                  <Stat label="Ações (30 dias)" value={fmtNum(total)} />
                  <Stat label="Conversas" value={fmtNum(a.conversations)} />
                  <Stat label="Assumidas por pessoas" value={fmtNum(a.paused)} />
                </div>
                <div className="flex flex-wrap gap-2 text-xs">
                  <Badge className="bg-emerald-500/15 text-emerald-700">OK: {a.actions.ok ?? 0}</Badge>
                  <Badge className="bg-amber-500/15 text-amber-700">Recusadas: {a.actions.denied ?? 0}</Badge>
                  <Badge className="bg-red-500/15 text-red-700">Erros: {a.actions.error ?? 0}</Badge>
                </div>
                <p className="flex items-center gap-1 text-xs text-muted">
                  <KeyRound className="h-3.5 w-3.5" /> {a.active_keys} de {a.keys} chaves ativas · última utilização {fmtDateTime(a.last_used_at)}
                </p>
                <p className="text-xs text-muted">Permissões: {a.scopes.length ? a.scopes.join(", ") : "—"}</p>
                <Link to="/rafael" className="inline-block text-sm text-brand hover:underline">Gerir chaves, conversas e registo de ações</Link>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border p-2">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="font-semibold">{value}</p>
    </div>
  );
}
