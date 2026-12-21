import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, RefreshCw, XCircle } from "lucide-react";
import { Button, Card, Empty, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";

interface Component { ok: boolean; ms: number; detail: unknown }
interface Status {
  version: string;
  environment: string;
  checked_at: string;
  components: Record<string, Component>;
  queues: Record<string, number>;
  backups: {
    configured: boolean;
    status?: { status?: string; finished_at?: string; error?: string } | null;
    last: { name: string; size: number; at: string } | null;
    count?: number;
    files: { name: string; size: number; at: string }[];
  };
}

const NAMES: Record<string, string> = {
  database: "Base de dados (PostgreSQL)",
  redis: "Redis (filas e limites)",
  worker: "Worker (tarefas periódicas e automações)",
  qdrant: "Qdrant (base de conhecimento)",
  ollama: "Ollama (IA local)",
};
const QUEUES: Record<string, string> = {
  automation_pending: "Eventos de automação por processar",
  automation_errors_24h: "Erros de automação (24 h)",
  failed_logins_24h: "Inícios de sessão falhados (24 h)",
  active_sessions: "Sessões ativas",
};
const size = (b: number) => (b > 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round(b / 1e3)} kB`);

function detailText(key: string, d: unknown): string {
  if (typeof d === "string") return d;
  if (!d || typeof d !== "object") return "";
  const o = d as Record<string, unknown>;
  if (key === "database") return `Migração ${o.migration} · ${size(Number(o.size_bytes))}`;
  if (key === "redis") return `Memória ${o.used_memory}`;
  if (key === "worker") return `Último sinal ${fmtDateTime(String(o.last_seen))}`;
  if (key === "ollama") return o.chat_ready && o.embed_ready ? "Modelos prontos" : "Servidor ativo; faltam modelos (ver Integrações)";
  return "";
}

export default function SystemPage() {
  const { data, isLoading, refetch, isFetching, error } = useQuery({
    queryKey: ["system-status"],
    queryFn: () => api<Status>("/admin/system/status", { tenant: null }),
    refetchInterval: 60_000,
    retry: false,
  });
  if (error) return <Card className="mx-auto max-w-xl"><Empty title="Sem acesso">{(error as Error).message}</Empty></Card>;
  if (isLoading || !data) return <Spinner />;
  const backupAge = data.backups.last ? (Date.now() - new Date(data.backups.last.at).getTime()) / 36e5 : null;
  return (
    <div className="max-w-4xl space-y-4">
      <PageHeader
        title="Monitorização do sistema"
        subtitle={`DX-CRM ${data.version} · ambiente ${data.environment} · verificado ${fmtDateTime(data.checked_at)}`}
        actions={<Button variant="outline" loading={isFetching} onClick={() => refetch()}><RefreshCw className="h-4 w-4" /> Atualizar</Button>}
      />
      <Card className="divide-y">
        {Object.entries(data.components).map(([k, c]) => (
          <div key={k} className="flex items-center gap-3 p-4 text-sm">
            {c.ok ? <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" /> : <XCircle className="h-5 w-5 shrink-0 text-red-600" />}
            <div className="min-w-0 flex-1">
              <div className="font-medium">{NAMES[k] ?? k}</div>
              <div className="truncate text-xs text-muted">{detailText(k, c.detail)}</div>
            </div>
            <span className="text-xs text-muted tabular-nums">{c.ms} ms</span>
          </div>
        ))}
      </Card>
      <div className="grid gap-3 sm:grid-cols-4">
        {Object.entries(data.queues).map(([k, v]) => (
          <Card key={k} className="p-4"><div className="text-xs text-muted">{QUEUES[k] ?? k}</div><div className="mt-1 text-2xl font-semibold">{fmtNum(v)}</div></Card>
        ))}
      </div>
      <Card className="p-5 text-sm">
        <h2 className="font-semibold">Cópias de segurança</h2>
        {!data.backups.configured ? (
          <p className="mt-1 text-muted">A pasta de cópias não está montada neste servidor. Ative o serviço «backup» do Docker (ver docs/backups.md).</p>
        ) : !data.backups.last ? (
          <p className="mt-1 text-amber-700 dark:text-amber-400">Ainda não existe nenhuma cópia de segurança da base de dados.</p>
        ) : (
          <>
            <p className={`mt-1 ${backupAge !== null && backupAge > 30 ? "text-amber-700 dark:text-amber-400" : "text-muted"}`}>
              Última cópia: {data.backups.last.name} · {size(data.backups.last.size)} · {fmtDateTime(data.backups.last.at)}
              {backupAge !== null && backupAge > 30 && " · há mais de 30 horas"}
              {data.backups.status?.status === "error" && ` · último erro: ${data.backups.status.error ?? "desconhecido"}`}
            </p>
            <ul className="mt-3 divide-y rounded-lg border text-xs">
              {data.backups.files.map((f) => (
                <li key={f.name} className="flex justify-between gap-3 px-3 py-2"><span className="font-mono">{f.name}</span><span className="text-muted">{size(f.size)} · {fmtDateTime(f.at)}</span></li>
              ))}
            </ul>
          </>
        )}
      </Card>
    </div>
  );
}
