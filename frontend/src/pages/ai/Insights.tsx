import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bot, CheckCheck, Info, Lightbulb, RefreshCw, TrendingUp, X } from "lucide-react";
import { toast } from "sonner";
import { AiStatusBanner } from "@/components/ai/ToolResult";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Empty, PageHeader, Spinner, Tabs } from "@/components/ui";
import { useAiStatus } from "@/lib/ai";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useSession } from "@/state/session";

interface Insight {
  id: string; kind: string; severity: "info" | "positive" | "warning" | "critical"; title: string; body: string;
  data: Record<string, unknown>; source: "regras" | "ia"; link: string | null; status: "new" | "read" | "dismissed";
  model: string | null; created_at: string; is_demo: boolean;
}
type Filter = "active" | "new" | "dismissed";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const SEV: Record<Insight["severity"], { cls: string; icon: React.ReactNode; label: string }> = {
  critical: { cls: "border-l-red-500", icon: <AlertTriangle className="h-4 w-4 text-red-600" />, label: "Crítico" },
  warning: { cls: "border-l-amber-500", icon: <AlertTriangle className="h-4 w-4 text-amber-600" />, label: "Atenção" },
  positive: { cls: "border-l-emerald-500", icon: <TrendingUp className="h-4 w-4 text-emerald-600" />, label: "Positivo" },
  info: { cls: "border-l-sky-500", icon: <Info className="h-4 w-4 text-sky-600" />, label: "Informação" },
};

export default function InsightsPage() {
  const { tenantId, canWrite } = useSession();
  const qc = useQueryClient();
  const [filter, setFilter] = useState<Filter>("active");
  const status = useAiStatus();
  const list = useQuery({
    queryKey: ["ai-insights", tenantId, filter],
    queryFn: () => api<Insight[]>("/ai/insights", { query: { status: filter } }),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["ai-insights"] });
  const gen = useMutation({
    mutationFn: () => api<{ created: number; ai: boolean }>("/ai/insights/generate", { method: "POST" }),
    onSuccess: (r) => {
      toast.success(r.created ? `${r.created} insights novos.` : "Sem insights novos: nada mudou desde a última análise.");
      refresh();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const setStatus = useMutation({
    mutationFn: ({ id, s }: { id: string; s: Insight["status"] }) => api(`/ai/insights/${id}/status`, { method: "POST", body: { status: s } }),
    onSuccess: refresh,
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <div className="space-y-4">
      <PageHeader
        title="Insights de IA"
        subtitle="Alertas de desempenho e recomendações calculados sobre os dados reais do CRM e do marketing. Cada insight indica se veio de regras ou do modelo de IA."
        actions={
          canWrite && (
            <Button loading={gen.isPending} onClick={() => gen.mutate()}>
              <RefreshCw className="h-4 w-4" /> Analisar agora
            </Button>
          )
        }
      />
      <RequireTenant>
        <AiStatusBanner status={status.data} loading={status.isLoading} />
        <Tabs<Filter>
          tabs={[
            { key: "active", label: "Ativos" },
            { key: "new", label: "Por ler" },
            { key: "dismissed", label: "Arquivados" },
          ]}
          value={filter}
          onChange={setFilter}
        />
        {list.isLoading ? (
          <Spinner />
        ) : (list.data ?? []).length === 0 ? (
          <Card>
            <Empty title="Sem insights" icon={<Lightbulb className="h-8 w-8" />}>
              <p className="text-sm text-muted">A análise corre automaticamente uma vez por dia. Pode também clicar em «Analisar agora».</p>
            </Empty>
          </Card>
        ) : (
          <div className="space-y-2">
            {list.data!.map((i) => (
              <Card key={i.id} className={`border-l-4 p-4 ${SEV[i.severity]?.cls ?? ""} ${i.status === "new" ? "" : "opacity-90"}`}>
                <div className="flex items-start gap-3">
                  <div className="mt-0.5">{i.source === "ia" ? <Bot className="h-4 w-4 text-violet-600" /> : SEV[i.severity]?.icon}</div>
                  <div className="flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{i.title}</span>
                      {i.status === "new" && <Badge className="bg-brand/15 text-brand">Novo</Badge>}
                      <Badge>{i.source === "ia" ? `Gerado por IA${i.model ? ` · ${i.model}` : ""}` : "Regra automática"}</Badge>
                      {i.is_demo && <Badge>DEMONSTRAÇÃO</Badge>}
                    </div>
                    <p className="whitespace-pre-wrap text-sm">{i.body}</p>
                    <p className="text-xs text-muted">{fmtDateTime(i.created_at)}</p>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    {i.link && (
                      <Link to={i.link} className="rounded-md border px-2 py-1 text-xs hover:bg-black/5 dark:hover:bg-white/5">Ver</Link>
                    )}
                    {i.status === "new" && (
                      <Button size="icon" variant="ghost" title="Marcar como lido" aria-label="Marcar como lido" onClick={() => setStatus.mutate({ id: i.id, s: "read" })}>
                        <CheckCheck className="h-4 w-4" />
                      </Button>
                    )}
                    {i.status !== "dismissed" ? (
                      <Button size="icon" variant="ghost" title="Arquivar" aria-label="Arquivar" onClick={() => setStatus.mutate({ id: i.id, s: "dismissed" })}>
                        <X className="h-4 w-4" />
                      </Button>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => setStatus.mutate({ id: i.id, s: "read" })}>Restaurar</Button>
                    )}
                  </div>
                </div>
              </Card>
            ))}
          </div>
        )}
      </RequireTenant>
    </div>
  );
}
