import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Plug, Star } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Card, Empty, PageHeader, Select, Spinner } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { PALETTE } from "@/components/dashboard/widgets";
import { api } from "@/lib/api";
import { SOURCE_LABELS, fmtDate, fmtDateTime, fmtEUR, fmtNum, fmtPct, label } from "@/lib/format";
import { PERIOD_LABELS, periodRange, type PeriodKey } from "@/lib/periods";
import type { AdsReport, Ga4Report, GbpReport, GscReport, MarketingAssetRef, MarketingOverview, SocialReport } from "@/lib/types";
import { useSession } from "@/state/session";
import { ReviewReply, SeoRecommendations } from "@/components/ai/ReviewReply";

// ---------------------------------------------------------------- Peças comuns

const PERIODS: PeriodKey[] = ["7d", "30d", "month", "prev_month", "quarter", "year"];
const tooltipStyle = { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, fontSize: 12, color: "var(--text)" };
const axis = { stroke: "var(--muted)", fontSize: 11, tickLine: false, axisLine: false } as const;
const dayTick = (d: string) => fmtDate(d).slice(0, 5);

function usePeriod() {
  const [period, setPeriod] = useState<PeriodKey>("30d");
  const range = periodRange(period);
  const picker = (
    <Select className="h-9 w-48" value={period} onChange={(e) => setPeriod(e.target.value as PeriodKey)} aria-label="Período">
      {PERIODS.map((p) => <option key={p} value={p}>{PERIOD_LABELS[p]}</option>)}
    </Select>
  );
  return { range, picker, query: { date_from: range.from, date_to: range.to } };
}

function useMarketing<T>(path: string, query: Record<string, string>) {
  const { tenantId } = useSession();
  return useQuery({ queryKey: ["marketing", path, tenantId, query], queryFn: () => api<T>(`/marketing/${path}`, { query }) });
}

function NotConnected({ what }: { what: string }) {
  const { isAdmin } = useSession();
  return (
    <Card>
      <Empty title={`${what} não está ligado a esta empresa`} icon={<Plug className="h-8 w-8" />}>
        Os dados vêm diretamente da API oficial, depois de a conta do cliente ser ligada e o recurso ser escolhido.
        {isAdmin ? (
          <div className="mt-3"><Link to="/integracoes" className="font-medium text-brand hover:underline">Ligar a conta em Integrações →</Link></div>
        ) : (
          <div className="mt-2">Peça a um administrador para ligar a conta em Integrações.</div>
        )}
      </Empty>
    </Card>
  );
}

function Tile({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border surface p-3" title={hint}>
      <div className="text-xs text-muted">{title}</div>
      <div className="mt-1 text-xl font-semibold tracking-tight">{value}</div>
    </div>
  );
}

function Frame({ title, children, note }: { title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <Card className="p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {note && <span className="text-[11px] text-muted">{note}</span>}
      </div>
      {children}
    </Card>
  );
}

function Sources({ assets }: { assets: MarketingAssetRef[] }) {
  if (!assets.length) return null;
  return (
    <p className="text-xs text-muted">
      Fonte: {assets.map((a) => `${a.name} (${a.last_sync_at ? `sincronizado ${fmtDateTime(a.last_sync_at)}` : "ainda não sincronizado"}${a.last_status === "error" ? " · erro na última sincronização" : ""})`).join(" · ")}
    </p>
  );
}

function Layout({ title, subtitle, picker, children }: { title: string; subtitle: string; picker?: ReactNode; children: ReactNode }) {
  return (
    <RequireTenant>
      <div className="space-y-4">
        <PageHeader title={title} subtitle={subtitle} actions={picker} />
        {children}
      </div>
    </RequireTenant>
  );
}

// ---------------------------------------------------------------- Anúncios (Google Ads e Meta Ads)

function AdsView({ platform, name }: { platform: "google_ads" | "meta_ads"; name: string }) {
  const { picker, query } = usePeriod();
  const { data, isLoading } = useMarketing<AdsReport>("ads", { ...query, platform });
  return (
    <Layout title={name} subtitle={`Investimento e resultados das campanhas, diretamente da API do ${name}. Só leitura: o CRM não altera campanhas.`} picker={picker}>
      {isLoading || !data ? <Spinner /> : !data.connected && !data.total.has_demo ? <NotConnected what={name} /> : (
        <>
          {data.total.has_demo && <Badge className="bg-brand/15 text-brand-600">Inclui dados de DEMONSTRAÇÃO</Badge>}
          <Sources assets={data.assets} />
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
            <Tile title="Investimento" value={fmtEUR(data.total.spend, true)} />
            <Tile title="Impressões" value={fmtNum(data.total.impressions)} />
            <Tile title="Cliques" value={fmtNum(data.total.clicks)} />
            <Tile title="CTR" value={fmtPct(data.total.ctr, 2)} />
            <Tile title="CPC médio" value={fmtEUR(data.total.cpc, true)} />
            <Tile title="Conversões (plataforma)" value={fmtNum(data.total.conversions)} hint="Conversões declaradas pela plataforma" />
            <Tile title="Leads no CRM" value={fmtNum(data.total.crm_leads)} hint="Leads recebidas no CRM com esta origem, no mesmo período" />
            <Tile title="Custo por lead (CRM)" value={fmtEUR(data.total.cpl_crm, true)} hint="Investimento ÷ leads reais registadas no CRM" />
          </div>
          <Frame title="Investimento e cliques por dia">
            {!data.daily.length ? <p className="text-sm text-muted">Sem dados no período.</p> : (
              <div className="h-64">
                <ResponsiveContainer>
                  <LineChart data={data.daily}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="day" tickFormatter={dayTick} {...axis} />
                    <YAxis yAxisId="l" {...axis} />
                    <YAxis yAxisId="r" orientation="right" {...axis} />
                    <Tooltip contentStyle={tooltipStyle} labelFormatter={(d) => fmtDate(String(d))}
                      formatter={(v, n) => (n === "Investimento" ? fmtEUR(Number(v), true) : fmtNum(Number(v)))} />
                    <Legend />
                    <Line yAxisId="l" type="monotone" dataKey="spend" name="Investimento" stroke={PALETTE[0]} dot={false} strokeWidth={2} />
                    <Line yAxisId="r" type="monotone" dataKey="clicks" name="Cliques" stroke={PALETTE[1]} dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Frame>
          <Card className="p-0">
            <h3 className="border-b p-3 text-sm font-semibold">Campanhas</h3>
            {!data.campaigns.length ? <p className="p-3 text-sm text-muted">Sem campanhas com dados no período.</p> : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="surface-2 text-left text-xs text-muted">
                    <tr>
                      <th className="px-3 py-2">Campanha</th><th className="px-3 py-2 text-right">Investimento</th><th className="px-3 py-2 text-right">Impressões</th>
                      <th className="px-3 py-2 text-right">Cliques</th><th className="px-3 py-2 text-right">CTR</th><th className="px-3 py-2 text-right">CPC</th>
                      <th className="px-3 py-2 text-right">Conversões</th><th className="px-3 py-2 text-right">Custo/conv.</th><th className="px-3 py-2 text-right">ROAS</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.campaigns.map((c) => (
                      <tr key={`${c.platform}-${c.campaign}`} className="border-t">
                        <td className="px-3 py-2">{c.campaign}{c.is_demo && <Badge className="ml-1 bg-brand/15 text-brand-600">DEMO</Badge>}</td>
                        <td className="px-3 py-2 text-right">{fmtEUR(c.spend, true)}</td>
                        <td className="px-3 py-2 text-right">{fmtNum(c.impressions)}</td>
                        <td className="px-3 py-2 text-right">{fmtNum(c.clicks)}</td>
                        <td className="px-3 py-2 text-right">{fmtPct(c.ctr, 2)}</td>
                        <td className="px-3 py-2 text-right">{fmtEUR(c.cpc, true)}</td>
                        <td className="px-3 py-2 text-right">{fmtNum(c.conversions)}</td>
                        <td className="px-3 py-2 text-right">{fmtEUR(c.cost_per_conversion, true)}</td>
                        <td className="px-3 py-2 text-right">{c.roas != null ? c.roas.toLocaleString("pt-PT", { maximumFractionDigits: 2 }) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </Layout>
  );
}

export const GoogleAdsPage = () => <AdsView platform="google_ads" name="Google Ads" />;
export const MetaAdsPage = () => <AdsView platform="meta_ads" name="Meta Ads" />;

// ---------------------------------------------------------------- Google Analytics 4

export function AnalyticsPage() {
  const { picker, query } = usePeriod();
  const { data, isLoading } = useMarketing<Ga4Report>("ga4", query);
  return (
    <Layout title="Google Analytics" subtitle="Tráfego e conversões do site (GA4 Data API), por canal." picker={picker}>
      {isLoading || !data ? <Spinner /> : !data.connected ? <NotConnected what="O Google Analytics" /> : (
        <>
          <Sources assets={data.assets} />
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            <Tile title="Sessões" value={fmtNum(data.total.sessions)} />
            <Tile title="Utilizadores" value={fmtNum(data.total.users)} hint="Soma diária por canal (um utilizador pode contar em vários dias)" />
            <Tile title="Novos utilizadores" value={fmtNum(data.total.new_users)} />
            <Tile title="Taxa de envolvimento" value={fmtPct(data.total.engagement_rate != null ? data.total.engagement_rate * 100 : null)} />
            <Tile title="Eventos-chave" value={fmtNum(data.total.key_events)} />
            <Tile title="Receita" value={fmtEUR(data.total.revenue, true)} />
          </div>
          <Frame title="Sessões por dia">
            {!data.daily.length ? <p className="text-sm text-muted">Sem dados no período.</p> : (
              <div className="h-64">
                <ResponsiveContainer>
                  <AreaChart data={data.daily}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="day" tickFormatter={dayTick} {...axis} />
                    <YAxis {...axis} />
                    <Tooltip contentStyle={tooltipStyle} labelFormatter={(d) => fmtDate(String(d))} formatter={(v) => fmtNum(Number(v))} />
                    <Area type="monotone" dataKey="sessions" name="Sessões" stroke={PALETTE[0]} fill={PALETTE[0]} fillOpacity={0.15} strokeWidth={2} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </Frame>
          <Card className="p-0">
            <h3 className="border-b p-3 text-sm font-semibold">Canais</h3>
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr><th className="px-3 py-2">Canal</th><th className="px-3 py-2 text-right">Sessões</th><th className="px-3 py-2 text-right">Envolvimento</th><th className="px-3 py-2 text-right">Eventos-chave</th><th className="px-3 py-2 text-right">Receita</th></tr>
              </thead>
              <tbody>
                {data.channels.map((c) => (
                  <tr key={c.channel} className="border-t">
                    <td className="px-3 py-2">{c.channel}</td>
                    <td className="px-3 py-2 text-right">{fmtNum(c.sessions)}</td>
                    <td className="px-3 py-2 text-right">{fmtPct(c.engagement_rate != null ? c.engagement_rate * 100 : null)}</td>
                    <td className="px-3 py-2 text-right">{fmtNum(c.key_events)}</td>
                    <td className="px-3 py-2 text-right">{fmtEUR(c.revenue, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </Layout>
  );
}

// ---------------------------------------------------------------- Search Console

export function SearchConsolePage() {
  const { hasModule } = useSession();
  const { picker, query } = usePeriod();
  const { data, isLoading } = useMarketing<GscReport>("search-console", query);
  return (
    <Layout title="Search Console e SEO" subtitle="Desempenho orgânico na Pesquisa Google: cliques, impressões, CTR, posição média e pesquisas. Os dados têm 2 a 3 dias de atraso." picker={picker}>
      {isLoading || !data ? <Spinner /> : !data.connected ? <NotConnected what="O Search Console" /> : (
        <>
          <Sources assets={data.assets} />
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Tile title="Cliques" value={fmtNum(data.total.clicks)} />
            <Tile title="Impressões" value={fmtNum(data.total.impressions)} />
            <Tile title="CTR" value={fmtPct(data.total.ctr, 2)} />
            <Tile title="Posição média" value={data.total.position != null ? data.total.position.toLocaleString("pt-PT", { maximumFractionDigits: 1 }) : "—"} />
          </div>
          {hasModule("ia") && (
            <Frame title="Recomendações SEO com IA">
              <SeoRecommendations />
            </Frame>
          )}
          <Frame title="Cliques e impressões por dia">
            {!data.daily.length ? <p className="text-sm text-muted">Sem dados no período.</p> : (
              <div className="h-64">
                <ResponsiveContainer>
                  <LineChart data={data.daily}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="day" tickFormatter={dayTick} {...axis} />
                    <YAxis yAxisId="l" {...axis} />
                    <YAxis yAxisId="r" orientation="right" {...axis} />
                    <Tooltip contentStyle={tooltipStyle} labelFormatter={(d) => fmtDate(String(d))} formatter={(v) => fmtNum(Number(v))} />
                    <Legend />
                    <Line yAxisId="l" type="monotone" dataKey="clicks" name="Cliques" stroke={PALETTE[0]} dot={false} strokeWidth={2} />
                    <Line yAxisId="r" type="monotone" dataKey="impressions" name="Impressões" stroke={PALETTE[1]} dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Frame>
          <Card className="p-0">
            <h3 className="border-b p-3 text-sm font-semibold">Pesquisas principais</h3>
            {!data.queries.length ? <p className="p-3 text-sm text-muted">Sem pesquisas no período.</p> : (
              <div className="max-h-[32rem] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="surface-2 sticky top-0 text-left text-xs text-muted">
                    <tr><th className="px-3 py-2">Pesquisa</th><th className="px-3 py-2 text-right">Cliques</th><th className="px-3 py-2 text-right">Impressões</th><th className="px-3 py-2 text-right">CTR</th><th className="px-3 py-2 text-right">Posição</th></tr>
                  </thead>
                  <tbody>
                    {data.queries.map((q) => (
                      <tr key={q.query} className="border-t">
                        <td className="px-3 py-2">{q.query}</td>
                        <td className="px-3 py-2 text-right">{fmtNum(q.clicks)}</td>
                        <td className="px-3 py-2 text-right">{fmtNum(q.impressions)}</td>
                        <td className="px-3 py-2 text-right">{fmtPct(q.ctr, 2)}</td>
                        <td className="px-3 py-2 text-right">{q.position != null ? q.position.toLocaleString("pt-PT", { maximumFractionDigits: 1 }) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </Layout>
  );
}

// ---------------------------------------------------------------- Google Business Profile

const GBP_GROUPS: { key: string; label: string; metrics: string[] }[] = [
  { key: "views", label: "Visualizações da ficha", metrics: ["BUSINESS_IMPRESSIONS_DESKTOP_MAPS", "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH", "BUSINESS_IMPRESSIONS_MOBILE_MAPS", "BUSINESS_IMPRESSIONS_MOBILE_SEARCH"] },
  { key: "CALL_CLICKS", label: "Chamadas", metrics: ["CALL_CLICKS"] },
  { key: "WEBSITE_CLICKS", label: "Cliques no website", metrics: ["WEBSITE_CLICKS"] },
  { key: "BUSINESS_DIRECTION_REQUESTS", label: "Pedidos de direções", metrics: ["BUSINESS_DIRECTION_REQUESTS"] },
];

function Stars({ n }: { n: number }) {
  return (
    <span className="inline-flex" aria-label={`${n} estrelas`}>
      {[1, 2, 3, 4, 5].map((i) => <Star key={i} className={`h-3.5 w-3.5 ${i <= n ? "fill-amber-400 text-amber-400" : "text-slate-300"}`} />)}
    </span>
  );
}

export function BusinessProfilePage() {
  const { hasModule } = useSession();
  const { picker, query } = usePeriod();
  const { data, isLoading } = useMarketing<GbpReport>("business-profile", query);
  const sum = (ms: string[]) => ms.reduce((t, m) => t + (data?.totals[m] ?? 0), 0);
  const daily = (data?.daily ?? []).map((d) => ({ day: d.day, ...Object.fromEntries(GBP_GROUPS.map((g) => [g.key, g.metrics.reduce((t, m) => t + Number(d[m] ?? 0), 0)])) }));
  return (
    <Layout title="Google Business Profile" subtitle="Visualizações, chamadas, pedidos de direções e avaliações da ficha no Google. As respostas sugeridas pela IA só são publicadas depois de aprovadas por um administrador." picker={picker}>
      {isLoading || !data ? <Spinner /> : !data.connected ? <NotConnected what="O Google Business Profile" /> : (
        <>
          <Sources assets={data.assets} />
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            {GBP_GROUPS.map((g) => <Tile key={g.key} title={g.label} value={fmtNum(sum(g.metrics))} />)}
            <Tile title="Classificação média" value={data.reviews_summary.average != null ? `${data.reviews_summary.average.toLocaleString("pt-PT")} ★` : "—"} />
            <Tile title="Avaliações" value={fmtNum(data.reviews_summary.count)} />
          </div>
          <Frame title="Interações por dia">
            {!daily.length ? <p className="text-sm text-muted">Sem dados no período.</p> : (
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={daily}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="day" tickFormatter={dayTick} {...axis} />
                    <YAxis {...axis} />
                    <Tooltip contentStyle={tooltipStyle} labelFormatter={(d) => fmtDate(String(d))} formatter={(v) => fmtNum(Number(v))} />
                    <Legend />
                    {GBP_GROUPS.slice(1).map((g, i) => <Bar key={g.key} dataKey={g.key} name={g.label} stackId="a" fill={PALETTE[i]} />)}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Frame>
          <Card className="p-0">
            <h3 className="border-b p-3 text-sm font-semibold">Avaliações recentes</h3>
            {!data.reviews.length ? <p className="p-3 text-sm text-muted">Sem avaliações (ou a ficha ainda não está verificada).</p> : (
              <ul>
                {data.reviews.map((r) => (
                  <li key={r.id} className="border-t p-3 text-sm first:border-t-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Stars n={r.rating} />
                      <b>{r.reviewer ?? "Anónimo"}</b>
                      <span className="text-xs text-muted">{fmtDate(r.created_at)}{r.location ? ` · ${r.location}` : ""}</span>
                    </div>
                    {r.comment && <p className="mt-1">{r.comment}</p>}
                    {r.reply && <p className="mt-1 border-l-2 pl-2 text-muted">Resposta: {r.reply}</p>}
                    {hasModule("ia") && <ReviewReply reviewId={r.id} replied={!!r.reply} />}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </Layout>
  );
}

// ---------------------------------------------------------------- Redes sociais (seguidores)

export function SocialPage() {
  const { data, isLoading } = useMarketing<SocialReport>("social", {});
  return (
    <Layout title="Facebook e Instagram" subtitle="Seguidores das páginas e contas ligadas, registados em cada sincronização diária.">
      {isLoading || !data ? <Spinner /> : !data.connected ? <NotConnected what="Nenhuma página ou conta de Instagram" /> : (
        <div className="grid gap-3 lg:grid-cols-2">
          {data.accounts.map((a) => (
            <Frame key={a.id} title={`${a.kind === "fb_page" ? "Facebook" : "Instagram"} · ${a.name}`} note={a.last_sync_at ? `Atualizado ${fmtDateTime(a.last_sync_at)}` : "Ainda não sincronizado"}>
              <div className="text-2xl font-semibold">{fmtNum(a.followers)} <span className="text-sm font-normal text-muted">seguidores</span></div>
              {a.history.length > 1 ? (
                <div className="mt-2 h-40">
                  <ResponsiveContainer>
                    <LineChart data={a.history}>
                      <XAxis dataKey="day" tickFormatter={dayTick} {...axis} />
                      <YAxis {...axis} domain={["auto", "auto"]} />
                      <Tooltip contentStyle={tooltipStyle} labelFormatter={(d) => fmtDate(String(d))} formatter={(v) => fmtNum(Number(v))} />
                      <Line type="monotone" dataKey="followers" name="Seguidores" stroke={PALETTE[0]} dot={false} strokeWidth={2} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : <p className="mt-2 text-xs text-muted">A evolução aparece a partir do segundo dia de sincronização.</p>}
            </Frame>
          ))}
        </div>
      )}
    </Layout>
  );
}

// ---------------------------------------------------------------- Visão geral

function Section({ title, to, connected, children }: { title: string; to: string; connected: boolean; children: ReactNode }) {
  return (
    <Card className="p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold">{title}</h3>
        <Link to={to} className="text-xs font-medium text-brand hover:underline">Ver detalhe →</Link>
      </div>
      {connected ? children : <p className="text-sm text-muted">Não ligado. <Link to="/integracoes" className="text-brand hover:underline">Integrações</Link></p>}
    </Card>
  );
}

export function MarketingOverviewPage() {
  const { picker, query } = usePeriod();
  const { data, isLoading } = useMarketing<MarketingOverview>("overview", query);
  return (
    <Layout title="Marketing Overview" subtitle="Resumo de todas as plataformas ligadas a esta empresa, lado a lado com as leads reais do CRM." picker={picker}>
      {isLoading || !data ? <Spinner /> : (
        <div className="grid gap-3 lg:grid-cols-2">
          <Section title="Publicidade (Google Ads + Meta Ads)" to="/marketing/google-ads" connected={data.ads.connected || data.ads.total.has_demo}>
            {data.ads.total.has_demo && <Badge className="mb-2 bg-brand/15 text-brand-600">Inclui dados de DEMONSTRAÇÃO</Badge>}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Tile title="Investimento" value={fmtEUR(data.ads.total.spend, true)} />
              <Tile title="Cliques" value={fmtNum(data.ads.total.clicks)} />
              <Tile title="Leads no CRM" value={fmtNum(data.ads.total.crm_leads)} />
              <Tile title="Custo por lead" value={fmtEUR(data.ads.total.cpl_crm, true)} />
            </div>
            <ul className="mt-2 text-xs text-muted">
              {data.ads.by_platform.map((p) => <li key={p.platform}>{p.platform_label}: {fmtEUR(p.spend, true)} · {fmtNum(p.clicks)} cliques{p.is_demo ? " · DEMO" : ""}</li>)}
            </ul>
          </Section>
          <Section title="Google Analytics" to="/marketing/google-analytics" connected={data.ga4.connected}>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Tile title="Sessões" value={fmtNum(data.ga4.total.sessions)} />
              <Tile title="Novos utilizadores" value={fmtNum(data.ga4.total.new_users)} />
              <Tile title="Eventos-chave" value={fmtNum(data.ga4.total.key_events)} />
              <Tile title="Receita" value={fmtEUR(data.ga4.total.revenue, true)} />
            </div>
          </Section>
          <Section title="Search Console" to="/marketing/search-console" connected={data.search_console.connected}>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Tile title="Cliques" value={fmtNum(data.search_console.total.clicks)} />
              <Tile title="Impressões" value={fmtNum(data.search_console.total.impressions)} />
              <Tile title="CTR" value={fmtPct(data.search_console.total.ctr, 2)} />
              <Tile title="Posição média" value={data.search_console.total.position != null ? data.search_console.total.position.toLocaleString("pt-PT", { maximumFractionDigits: 1 }) : "—"} />
            </div>
          </Section>
          <Section title="Google Business Profile" to="/marketing/google-business" connected={data.business_profile.connected}>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Tile title="Chamadas" value={fmtNum(data.business_profile.totals.CALL_CLICKS)} />
              <Tile title="Cliques no website" value={fmtNum(data.business_profile.totals.WEBSITE_CLICKS)} />
              <Tile title="Direções" value={fmtNum(data.business_profile.totals.BUSINESS_DIRECTION_REQUESTS)} />
              <Tile title="Avaliação média" value={data.business_profile.reviews_summary.average != null ? `${data.business_profile.reviews_summary.average.toLocaleString("pt-PT")} ★` : "—"} />
            </div>
          </Section>
          <Card className="p-4 lg:col-span-2">
            <h3 className="mb-2 text-sm font-semibold">Leads no CRM por origem (período)</h3>
            {!data.leads_by_source.length ? <p className="text-sm text-muted">Sem leads no período.</p> : (
              <div className="flex flex-wrap gap-2">
                {data.leads_by_source.map((s) => <Badge key={s.source}>{label(SOURCE_LABELS, s.source)}: {fmtNum(s.count)}</Badge>)}
              </div>
            )}
          </Card>
        </div>
      )}
    </Layout>
  );
}
