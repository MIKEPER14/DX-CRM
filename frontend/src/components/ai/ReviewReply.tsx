import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Button, Select, Spinner } from "@/components/ui";
import { aiReady, useAiStatus, type SuggestionT } from "@/lib/ai";
import { api, ApiError } from "@/lib/api";
import { useSession } from "@/state/session";
import { SuggestionCard, type SuggestionAction } from "./SuggestionCard";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");

/** Sugestão de resposta a uma avaliação: rascunho → aprovação → publicação (só administradores, nunca em demo). */
export function ReviewReply({ reviewId, replied }: { reviewId: string; replied: boolean }) {
  const { canWrite, isAdmin } = useSession();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [tone, setTone] = useState("cordial");
  const status = useAiStatus(open);
  const key = ["ai-suggestions", "review", reviewId];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<SuggestionT[]>("/ai/suggestions", { query: { review_id: reviewId } }),
    enabled: open,
  });
  const gen = useMutation({
    mutationFn: () => api<SuggestionT>(`/ai/reviews/${reviewId}/reply`, { method: "POST", body: { tone } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errMsg(e)),
  });
  if (!canWrite) return null;
  if (!open)
    return (
      <Button size="sm" variant="ghost" className="mt-1" onClick={() => setOpen(true)}>
        <Sparkles className="h-3.5 w-3.5" /> {replied ? "Nova resposta com IA" : "Sugerir resposta com IA"}
      </Button>
    );
  const latest = (list.data ?? [])[0];
  const actions: { action: SuggestionAction; label: string; primary?: boolean }[] =
    latest?.status === "approved"
      ? isAdmin && !latest.is_demo ? [{ action: "publish", label: "Publicar no Google", primary: true }] : []
      : [{ action: "approve", label: "Aprovar", primary: true }];
  return (
    <div className="mt-2 space-y-2 rounded-lg bg-black/5 p-3 dark:bg-white/5">
      <div className="flex flex-wrap items-center gap-2">
        <Select className="h-8 w-36" value={tone} onChange={(e) => setTone(e.target.value)} aria-label="Tom da resposta">
          <option value="cordial">Tom cordial</option>
          <option value="formal">Tom formal</option>
          <option value="caloroso">Tom caloroso</option>
        </Select>
        <Button size="sm" variant="outline" disabled={!aiReady(status.data)} loading={gen.isPending} onClick={() => gen.mutate()}>
          <Sparkles className="h-3.5 w-3.5" /> {latest ? "Gerar outra" : "Gerar sugestão"}
        </Button>
        {!status.isLoading && !aiReady(status.data) && <span className="text-xs text-muted">IA indisponível.</span>}
      </div>
      {list.isLoading ? <Spinner /> : latest && (
        <SuggestionCard
          s={latest}
          actions={actions}
          invalidate={[key, ["marketing"]]}
          publishLabel="Resposta publicada no Google Business Profile."
        />
      )}
      {latest?.status === "approved" && latest.is_demo && (
        <p className="text-xs text-muted">Empresa de demonstração: a resposta aprovada nunca é publicada no Google.</p>
      )}
      {latest?.status === "approved" && !isAdmin && !latest.is_demo && (
        <p className="text-xs text-muted">Aprovada. Um administrador tem de a publicar.</p>
      )}
      <p className="text-[11px] text-muted">A publicação exige aprovação humana e permissão de administrador. Em empresas de demonstração nunca é publicada.</p>
    </div>
  );
}

/** Recomendações SEO geradas a partir dos dados reais do Search Console. */
export function SeoRecommendations() {
  const { tenantId, canWrite } = useSession();
  const qc = useQueryClient();
  const status = useAiStatus();
  const key = ["ai-suggestions", "seo", tenantId];
  const list = useQuery({ queryKey: key, queryFn: () => api<SuggestionT[]>("/ai/suggestions", { query: { kind: "seo" } }) });
  const gen = useMutation({
    mutationFn: () => api<SuggestionT>("/ai/seo", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast.error(errMsg(e)),
  });
  const latest = (list.data ?? [])[0];
  const recs: { titulo: string; detalhe: string; consultas: string[]; prioridade: "alta" | "media" | "baixa" }[] = latest?.data?.recomendacoes ?? [];
  const PRI = { alta: "bg-red-500/15 text-red-700", media: "bg-amber-500/15 text-amber-700", baixa: "bg-sky-500/15 text-sky-700" };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {canWrite && (
          <Button size="sm" disabled={!aiReady(status.data)} loading={gen.isPending} onClick={() => gen.mutate()}>
            <Sparkles className="h-3.5 w-3.5" /> Gerar recomendações (últimos 28 dias)
          </Button>
        )}
        {!status.isLoading && !aiReady(status.data) && <span className="text-xs text-muted">IA indisponível.</span>}
        {latest && <span className="text-xs text-muted">Gerado por IA{latest.model ? ` · ${latest.model}` : ""} · {new Date(latest.created_at).toLocaleString("pt-PT", { timeZone: "Europe/Lisbon" })}</span>}
      </div>
      {list.isLoading ? <Spinner /> : !recs.length ? (
        <p className="text-sm text-muted">Baseadas exclusivamente nos dados do Search Console desta empresa (pesquisas quase na 1.ª página, CTR baixo no topo, pesquisas em perda e em crescimento).</p>
      ) : (
        <ul className="space-y-2">
          {recs.map((r, i) => (
            <li key={i} className="rounded-lg border p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <b>{r.titulo}</b>
                <span className={`rounded-md px-1.5 py-0.5 text-[11px] font-medium ${PRI[r.prioridade]}`}>Prioridade {r.prioridade === "media" ? "média" : r.prioridade}</span>
              </div>
              <p className="mt-1 whitespace-pre-wrap">{r.detalhe}</p>
              {r.consultas.length > 0 && <p className="mt-1 text-xs text-muted">Pesquisas: {r.consultas.join(" · ")}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
