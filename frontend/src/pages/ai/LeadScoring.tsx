import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Gauge, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Empty, Field, Input, PageHeader, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtEUR, fmtNum } from "@/lib/format";
import { useSession } from "@/state/session";

interface ScoreItem { criterio: string; label: string; pontos: number }
interface Details { rules_score?: number; agent_score?: number | null; agent_weight?: number; items?: ScoreItem[]; band?: string }
interface TopRow {
  id: string; title: string; contact: string; contact_id: string; stage: string; value: number; lead_score: number;
  band: Band | null; details: Details; updated_at: string | null;
}
type Band = "quente" | "morna" | "fria";
interface Overview {
  distribution: { buckets: { faixa: string; total: number }[]; bands: Record<Band | "sem", number>; total: number };
  enabled: boolean;
  top: TopRow[];
}
interface Config { enabled: boolean; agent_weight: number; criteria: Record<string, number>; sources: Record<string, number> }
interface ConfigResp { config: Config; defaults: Config; labels: Record<string, string>; bands: { min: number; name: Band }[] }

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
export const BAND: Record<Band, { label: string; cls: string }> = {
  quente: { label: "Quente", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
  morna: { label: "Morna", cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300" },
  fria: { label: "Fria", cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300" },
};
const SOURCE_LABELS: Record<string, string> = {
  referencia: "Referência", organico: "Orgânico", google_ads: "Google Ads", meta_ads: "Meta Ads", linkedin_ads: "LinkedIn Ads",
  direto: "Direto", email: "Email", meta_organico: "Meta orgânico", linkedin_organico: "LinkedIn orgânico",
};

export default function LeadScoringPage() {
  const { isAdmin } = useSession();
  return (
    <div className="space-y-4">
      <PageHeader
        title="Lead Scoring"
        subtitle="Pontuação de 0 a 100 das oportunidades abertas, calculada por regras transparentes e, quando existe, combinada com a qualificação feita pelo agente Rafael."
      />
      <RequireTenant>
        <OverviewSection />
        {isAdmin && <ConfigSection />}
      </RequireTenant>
    </div>
  );
}

function OverviewSection() {
  const { tenantId } = useSession();
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["lead-scoring", tenantId], queryFn: () => api<Overview>("/lead-scoring/overview") });
  if (q.isLoading) return <Spinner />;
  const d = q.data!;
  const bands = d.distribution.bands;
  return (
    <>
      {!d.enabled && (
        <Card className="border-amber-500/30 bg-amber-500/10 p-3 text-sm">O lead scoring está desativado nesta empresa.</Card>
      )}
      <div className="grid gap-3 sm:grid-cols-4">
        {(["quente", "morna", "fria"] as Band[]).map((b) => (
          <Card key={b} className="p-4">
            <p className="text-xs text-muted">{BAND[b].label} {b === "quente" ? "(≥ 70)" : b === "morna" ? "(40 a 69)" : "(< 40)"}</p>
            <p className="text-2xl font-semibold">{fmtNum(bands[b])}</p>
          </Card>
        ))}
        <Card className="p-4">
          <p className="text-xs text-muted">Oportunidades abertas</p>
          <p className="text-2xl font-semibold">{fmtNum(d.distribution.total)}</p>
          {bands.sem > 0 && <p className="text-xs text-muted">{bands.sem} sem pontuação</p>}
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
        <Card className="p-4">
          <h3 className="mb-3 font-semibold">Distribuição das pontuações</h3>
          {d.distribution.total === 0 ? (
            <Empty title="Sem oportunidades abertas" />
          ) : (
            <div className="h-64">
              <ResponsiveContainer>
                <BarChart data={d.distribution.buckets}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
                  <XAxis dataKey="faixa" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={30} />
                  <Tooltip formatter={(v) => [fmtNum(Number(v)), "Oportunidades"]} />
                  <Bar dataKey="total" fill="var(--color-brand)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
        <Card className="p-0">
          <h3 className="border-b p-3 font-semibold">Oportunidades com maior pontuação</h3>
          {d.top.length === 0 ? (
            <Empty title="Ainda não há pontuações" icon={<Gauge className="h-8 w-8" />} />
          ) : (
            <ul className="max-h-[28rem] divide-y overflow-y-auto scroll-thin">
              {d.top.map((r) => (
                <li key={r.id} className="p-3 text-sm">
                  <button className="flex w-full items-center gap-3 text-left" onClick={() => setOpen(open === r.id ? null : r.id)}>
                    <span className="w-9 text-lg font-semibold tabular-nums">{r.lead_score}</span>
                    <span className="flex-1">
                      <span className="font-medium">{r.title}</span>
                      <span className="block text-xs text-muted">{r.contact} · {r.stage} · {fmtEUR(r.value)}</span>
                    </span>
                    {r.band && <Badge className={BAND[r.band].cls}>{BAND[r.band].label}</Badge>}
                  </button>
                  {open === r.id && <ScoreBreakdown details={r.details} />}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

export function ScoreBreakdown({ details }: { details: Details }) {
  const items = details.items ?? [];
  return (
    <div className="mt-2 rounded-md bg-black/5 p-3 text-xs dark:bg-white/5">
      <ul className="space-y-0.5">
        {items.map((i) => (
          <li key={i.criterio} className="flex justify-between gap-2">
            <span>{i.label}</span>
            <span className={`tabular-nums ${i.pontos < 0 ? "text-red-600" : ""}`}>{i.pontos > 0 ? "+" : ""}{i.pontos}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 border-t pt-2 text-muted">
        Regras: {details.rules_score ?? "—"} pontos
        {details.agent_score !== null && details.agent_score !== undefined
          ? ` · Agente Rafael: ${details.agent_score} (peso ${Math.round((details.agent_weight ?? 0) * 100)}%)`
          : " · Sem qualificação do agente"}
      </p>
    </div>
  );
}

function ConfigSection() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["lead-scoring-config", tenantId], queryFn: () => api<ConfigResp>("/lead-scoring/config") });
  const [cfg, setCfg] = useState<Config | null>(null);
  useEffect(() => {
    setCfg(q.data?.config ?? null);
  }, [q.data]);
  const done = (r: { updated: number; total: number }) => {
    toast.success(`Pontuações recalculadas: ${r.updated} de ${r.total} oportunidades alteradas.`);
    qc.invalidateQueries({ queryKey: ["lead-scoring"] });
  };
  const save = useMutation({
    mutationFn: () => api<{ updated: number; total: number }>("/lead-scoring/config", { method: "PUT", body: cfg }),
    onSuccess: (r) => {
      done(r);
      qc.invalidateQueries({ queryKey: ["lead-scoring-config"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const recalc = useMutation({
    mutationFn: () => api<{ updated: number; total: number }>("/lead-scoring/recalculate", { method: "POST" }),
    onSuccess: done,
    onError: (e) => toast.error(errMsg(e)),
  });
  if (!cfg || !q.data) return null;
  const setC = (k: string, v: string) => setCfg({ ...cfg, criteria: { ...cfg.criteria, [k]: Number(v) } });
  const setS = (k: string, v: string) => setCfg({ ...cfg, sources: { ...cfg.sources, [k]: Number(v) } });
  return (
    <Card className="space-y-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Regras de pontuação</h3>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => setCfg(q.data.defaults)}>Repor valores por omissão</Button>
          <Button variant="outline" size="sm" loading={recalc.isPending} onClick={() => recalc.mutate()}>
            <RefreshCw className="h-4 w-4" /> Recalcular agora
          </Button>
          <Button size="sm" loading={save.isPending} onClick={() => save.mutate()}>Guardar e recalcular</Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-6 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={cfg.enabled} onChange={(e) => setCfg({ ...cfg, enabled: e.target.checked })} />
          Lead scoring ativo
        </label>
        <label className="flex items-center gap-2">
          Peso da qualificação do agente Rafael
          <Input
            type="number" min={0} max={100} step={5} className="h-8 w-20"
            value={Math.round(cfg.agent_weight * 100)}
            onChange={(e) => setCfg({ ...cfg, agent_weight: Number(e.target.value) / 100 })}
          />
          %
        </label>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Object.keys(q.data.labels).map((k) => (
          <Field key={k} label={q.data.labels[k]}>
            <Input type="number" step={k === "stage_factor" ? 0.05 : 1} value={cfg.criteria[k] ?? 0} onChange={(e) => setC(k, e.target.value)} />
          </Field>
        ))}
        <Field label="Orçamento mínimo (€)">
          <Input type="number" value={cfg.criteria.budget_min ?? 0} onChange={(e) => setC("budget_min", e.target.value)} />
        </Field>
        <Field label="Valor mínimo da oportunidade (€)">
          <Input type="number" value={cfg.criteria.high_value_min ?? 0} onChange={(e) => setC("high_value_min", e.target.value)} />
        </Field>
      </div>
      <div>
        <h4 className="mb-2 text-sm font-medium">Pontos por origem da lead</h4>
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {Object.keys(cfg.sources).map((k) => (
            <Field key={k} label={SOURCE_LABELS[k] ?? k}>
              <Input type="number" value={cfg.sources[k]} onChange={(e) => setS(k, e.target.value)} />
            </Field>
          ))}
        </div>
      </div>
      <p className="text-xs text-muted">
        A pontuação final = regras × (1 − peso) + qualificação do agente × peso, limitada a 0–100. Alterações de 10 ou mais pontos
        ou de faixa ficam no histórico da oportunidade e podem disparar workflows («Alteração de Lead Scoring»).
      </p>
    </Card>
  );
}
