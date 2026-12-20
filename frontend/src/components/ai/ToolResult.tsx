import { AlertTriangle, Bot, CheckCircle2, Cpu } from "lucide-react";
import { Badge } from "@/components/ui";
import { aiReady, type AiStatus, type ToolColumn, type ToolResult } from "@/lib/ai";
import { fmtEUR, fmtNum, fmtPct } from "@/lib/format";

export function fmtValue(v: unknown, format: ToolColumn["format"] | string = "text"): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "number") {
    if (format === "eur") return fmtEUR(v, Math.abs(v) < 100 && !Number.isInteger(v));
    if (format === "pct") return fmtPct(v);
    if (format === "int") return fmtNum(Math.round(v));
    return fmtNum(Math.round(v * 100) / 100);
  }
  if (typeof v === "boolean") return v ? "Sim" : "Não";
  if (/^\d{4}-\d{2}-\d{2}$/.test(String(v))) {
    const [y, m, d] = String(v).split("-");
    return `${d}/${m}/${y}`;
  }
  return String(v);
}

const SUMMARY_LABEL = (k: string) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** Tabela com o resultado de uma consulta pré-definida (dados reais do CRM, nunca gerados pela IA). */
export function ToolResultView({ data, compact }: { data: ToolResult; compact?: boolean }) {
  const summary = Object.entries(data.summary ?? {});
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{data.title}</span>
        <Badge>Dados do CRM</Badge>
      </div>
      {summary.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {summary.map(([k, v]) => (
            <div key={k} className="rounded-md border px-2 py-1 text-xs">
              <span className="text-muted">{SUMMARY_LABEL(k)}: </span>
              <span className="font-medium">{typeof v === "number" ? fmtNum(Math.round(v * 100) / 100) : (v ?? "—")}</span>
            </div>
          ))}
        </div>
      )}
      {data.empty || data.rows.length === 0 ? (
        <p className="text-sm text-muted">Sem resultados para este período.</p>
      ) : (
        <div className={`overflow-auto rounded-md border scroll-thin ${compact ? "max-h-64" : "max-h-[28rem]"}`}>
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-[var(--surface)]">
              <tr className="border-b text-left text-muted">
                {data.columns.map((c) => (
                  <th key={c.key} className={`px-2 py-1.5 font-medium ${c.format === "text" ? "" : "text-right"}`}>{c.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r, i) => (
                <tr key={i} className="border-b last:border-0">
                  {data.columns.map((c) => (
                    <td key={c.key} className={`px-2 py-1.5 ${c.format === "text" ? "" : "text-right tabular-nums"}`}>
                      {fmtValue(r[c.key], c.format)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data.total_rows > data.rows.length && (
        <p className="text-xs text-muted">A mostrar {data.rows.length} de {fmtNum(data.total_rows)} linhas.</p>
      )}
      {data.note && <p className="text-xs text-muted">{data.note}</p>}
    </div>
  );
}

/** Estado do servidor de IA local para a empresa ativa. */
export function AiStatusBanner({ status, loading }: { status?: AiStatus; loading?: boolean }) {
  if (loading || !status) return null;
  if (status.tenant && !status.tenant.enabled)
    return (
      <Banner tone="warn" icon={<AlertTriangle className="h-4 w-4" />}>
        A Inteligência Artificial está desativada para esta empresa. As consultas diretas continuam disponíveis.
      </Banner>
    );
  if (status.external && !status.tenant?.allow_external)
    return (
      <Banner tone="warn" icon={<AlertTriangle className="h-4 w-4" />}>
        O servidor usa um fornecedor de IA externo e esta empresa ainda não autorizou o envio de dados. Um administrador pode autorizar em «Configuração».
      </Banner>
    );
  if (!aiReady(status))
    return (
      <Banner tone="warn" icon={<Cpu className="h-4 w-4" />}>
        IA local indisponível: {status.error ?? "o servidor Ollama não responde."} As consultas diretas abaixo funcionam sem o modelo.
      </Banner>
    );
  return (
    <Banner tone="ok" icon={<CheckCircle2 className="h-4 w-4" />}>
      IA {status.external ? "externa (autorizada)" : "local"} pronta · modelo {status.chat_model}
      {status.embed_ready ? ` · pesquisa semântica ${status.embed_model}` : " · modelo de pesquisa por instalar"}
      {!status.vector_store && " · Qdrant indisponível"}
    </Banner>
  );
}

function Banner({ tone, icon, children }: { tone: "ok" | "warn"; icon: React.ReactNode; children: React.ReactNode }) {
  const cls =
    tone === "ok"
      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
      : "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-200";
  return <div className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-sm ${cls}`}>{icon}<span>{children}</span></div>;
}

export function AiBadge({ model }: { model?: string | null }) {
  return (
    <Badge className="bg-violet-500/15 text-violet-700 dark:text-violet-300">
      <Bot className="h-3 w-3" /> Gerado por IA{model ? ` · ${model}` : ""}
    </Badge>
  );
}
