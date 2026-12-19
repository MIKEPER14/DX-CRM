import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { Badge, Card } from "@/components/ui";
import { formatCustom } from "@/components/custom/CustomFieldsForm";
import { SOURCE_LABELS, fmtDate, fmtEUR, label } from "@/lib/format";
import { useCustomFields } from "@/lib/hooks";
import type { Board, CustomField, Opportunity, Stage } from "@/lib/types";

type Col = { key: string; label: string; get: (o: Opportunity, s: Stage) => string | number | null; render?: (o: Opportunity, s: Stage) => React.ReactNode; num?: boolean };

const PRIORITY: Record<string, string> = { alta: "Alta", media: "Média", baixa: "Baixa" };

/** Vista de tabela: todas as colunas, incluindo campos personalizados, com ordenação por coluna. */
export function OpportunityGrid({ board, onOpen }: { board: Board; onOpen: (o: Opportunity) => void }) {
  const { data: allCustom } = useCustomFields("opportunity");
  const custom: CustomField[] = (allCustom ?? []).filter((f) => !f.hidden && (!f.pipeline_id || f.pipeline_id === board.pipeline.id));
  const rows = useMemo(() => board.columns.flatMap((c) => c.cards.map((o) => ({ o, s: c.stage }))), [board]);
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 }>({ key: "stage", dir: 1 });

  const cols: Col[] = [
    { key: "title", label: "Oportunidade", get: (o) => o.title, render: (o) => <span className="font-medium">{o.title}</span> },
    { key: "contact", label: "Contacto", get: (o) => o.contact_name },
    { key: "company", label: "Empresa", get: (o) => o.company_name },
    { key: "stage", label: "Fase", get: (_o, s) => s.position, render: (_o, s) => <Badge style={{ background: `${s.color}22`, color: s.color }}>{s.name}</Badge> },
    { key: "value", label: "Valor", num: true, get: (o) => o.value, render: (o) => fmtEUR(o.value) },
    { key: "weighted", label: "Ponderado", num: true, get: (o) => o.weighted_value, render: (o) => fmtEUR(o.weighted_value) },
    { key: "owner", label: "Responsável", get: (o) => o.owner_name },
    { key: "priority", label: "Prioridade", get: (o) => ({ alta: 0, media: 1, baixa: 2 })[o.priority], render: (o) => PRIORITY[o.priority] },
    { key: "score", label: "Scoring", num: true, get: (o) => o.lead_score },
    { key: "source", label: "Origem", get: (o) => o.source, render: (o) => label(SOURCE_LABELS, o.source) },
    { key: "campaign", label: "Campanha", get: (o) => o.campaign },
    { key: "next", label: "Próxima ação", get: (o) => o.next_action_at, render: (o) => (o.next_action ? `${o.next_action}${o.next_action_at ? ` · ${fmtDate(o.next_action_at)}` : ""}` : "—") },
    { key: "close", label: "Fecho previsto", get: (o) => o.expected_close_date, render: (o) => fmtDate(o.expected_close_date) },
    { key: "days", label: "Dias na fase", num: true, get: (o) => o.days_in_stage, render: (o) => (o.days_in_stage ?? 0).toFixed(0) },
    ...custom.map<Col>((f) => ({
      key: `custom:${f.key}`,
      label: f.label,
      num: ["number", "currency", "formula"].includes(f.type),
      get: (o) => {
        const v = o.custom?.[f.key];
        return v === undefined || v === null ? null : Array.isArray(v) ? v.join(", ") : typeof v === "boolean" ? Number(v) : v;
      },
      render: (o) => (f.type === "formula" ? "—" : formatCustom(f, o.custom?.[f.key])),
    })),
  ];
  const col = cols.find((c) => c.key === sort.key) ?? cols[0];
  const sorted = [...rows].sort((a, b) => {
    const x = col.get(a.o, a.s);
    const y = col.get(b.o, b.s);
    if (x === y) return 0;
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    return (x < y ? -1 : 1) * sort.dir;
  });

  return (
    <Card className="h-full overflow-auto">
      <table className="w-full whitespace-nowrap text-sm">
        <thead className="sticky top-0 z-10 surface-2 text-left text-xs text-muted">
          <tr>
            {cols.map((c) => (
              <th key={c.key} className={`px-3 py-2 ${c.num ? "text-right" : ""}`}>
                <button className="inline-flex items-center gap-1 hover:text-[var(--text)]" onClick={() => setSort({ key: c.key, dir: sort.key === c.key ? (sort.dir === 1 ? -1 : 1) : 1 })}>
                  {c.label}
                  {sort.key === c.key && (sort.dir === 1 ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map(({ o, s }) => (
            <tr key={o.id} onClick={() => onOpen(o)} className={`cursor-pointer border-t hover:bg-black/[0.02] dark:hover:bg-white/[0.03] ${o.overdue ? "bg-red-50/60 dark:bg-red-950/20" : ""}`}>
              {cols.map((c) => (
                <td key={c.key} className={`max-w-64 truncate px-3 py-2 ${c.num ? "text-right" : ""}`}>
                  {c.render ? c.render(o, s) : (c.get(o, s) ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {sorted.length === 0 && <div className="p-8 text-center text-sm text-muted">Sem oportunidades com os filtros atuais.</div>}
      <p className="border-t px-3 py-2 text-xs text-muted">Os campos de fórmula são calculados na ficha da oportunidade. Linhas a vermelho estão em atraso.</p>
    </Card>
  );
}
