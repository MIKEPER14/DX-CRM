import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button, Card, Select } from "@/components/ui";
import { fmtEUR, TZ } from "@/lib/format";
import type { Board, Opportunity, Stage } from "@/lib/types";

type DateField = "expected_close_date" | "next_action_at";
const WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
const monthFmt = new Intl.DateTimeFormat("pt-PT", { month: "long", year: "numeric", timeZone: TZ });
/** "dezembro de 2026" → "Dezembro de 2026" (só a primeira letra em maiúscula). */
const monthLabel = (y: number, m: number) => {
  const t = monthFmt.format(new Date(Date.UTC(y, m - 1, 15)));
  return t.charAt(0).toUpperCase() + t.slice(1);
};

/** Dia (AAAA-MM-DD) no fuso de Lisboa. */
const dayKey = (iso: string, field: DateField) =>
  field === "expected_close_date" ? iso.slice(0, 10) : new Intl.DateTimeFormat("sv-SE", { timeZone: TZ }).format(new Date(iso));

/** Vista de calendário mensal: oportunidades por data prevista de fecho ou data da próxima ação. */
export function OpportunityCalendar({ board, onOpen }: { board: Board; onOpen: (o: Opportunity) => void }) {
  const [field, setField] = useState<DateField>("expected_close_date");
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: TZ }).format(new Date());
  const [month, setMonth] = useState(() => today.slice(0, 7)); // AAAA-MM
  const [y, m] = month.split("-").map(Number);
  const items = useMemo(() => {
    const map = new Map<string, { o: Opportunity; s: Stage }[]>();
    for (const c of board.columns)
      for (const o of c.cards) {
        const v = o[field];
        if (!v) continue;
        const k = dayKey(v, field);
        if (!map.has(k)) map.set(k, []);
        map.get(k)!.push({ o, s: c.stage });
      }
    return map;
  }, [board, field]);
  const withoutDate = board.columns.reduce((a, c) => a + c.cards.filter((o) => !o[field]).length, 0);

  const first = new Date(Date.UTC(y, m - 1, 1));
  const offset = (first.getUTCDay() + 6) % 7; // segunda-feira = 0
  const daysInMonth = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const cells = Array.from({ length: Math.ceil((offset + daysInMonth) / 7) * 7 }, (_, i) => {
    const d = i - offset + 1;
    return d >= 1 && d <= daysInMonth ? `${month}-${String(d).padStart(2, "0")}` : null;
  });
  const shift = (n: number) => {
    const d = new Date(Date.UTC(y, m - 1 + n, 1));
    setMonth(`${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`);
  };
  const monthTotal = cells.reduce((a, k) => a + (k ? (items.get(k) ?? []).reduce((s, x) => s + x.o.value, 0) : 0), 0);

  return (
    <Card className="flex h-full flex-col overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <Button variant="ghost" size="icon" onClick={() => shift(-1)} aria-label="Mês anterior"><ChevronLeft className="h-4 w-4" /></Button>
        <div className="min-w-40 text-center font-semibold">{monthLabel(y, m)}</div>
        <Button variant="ghost" size="icon" onClick={() => shift(1)} aria-label="Mês seguinte"><ChevronRight className="h-4 w-4" /></Button>
        <Button variant="ghost" size="sm" onClick={() => setMonth(today.slice(0, 7))}>Hoje</Button>
        <Select value={field} onChange={(e) => setField(e.target.value as DateField)} className="h-8 w-auto" aria-label="Data a apresentar">
          <option value="expected_close_date">Data prevista de fecho</option>
          <option value="next_action_at">Data da próxima ação</option>
        </Select>
        <span className="ml-auto text-xs text-muted">Valor no mês: <b>{fmtEUR(monthTotal)}</b> · {withoutDate} oportunidade(s) sem data</span>
      </div>
      <div className="grid grid-cols-7 border-b surface-2 text-center text-xs text-muted">
        {WEEKDAYS.map((d) => <div key={d} className="py-1.5">{d}</div>)}
      </div>
      <div className="grid flex-1 auto-rows-fr grid-cols-7 overflow-y-auto">
        {cells.map((k, i) => (
          <div key={i} className={`min-h-24 border-b border-r p-1 ${k ? "" : "surface-2"} ${k === today ? "bg-brand/5" : ""}`}>
            {k && <div className={`mb-1 text-right text-xs ${k === today ? "font-bold text-brand" : "text-muted"}`}>{Number(k.slice(8))}</div>}
            <div className="space-y-1">
              {(k ? items.get(k) ?? [] : []).map(({ o, s }) => (
                <button key={o.id} onClick={() => onOpen(o)} title={`${o.title} · ${s.name} · ${fmtEUR(o.value)}`}
                  className="block w-full truncate rounded px-1.5 py-0.5 text-left text-xs hover:opacity-80"
                  style={{ background: `${s.color}22`, borderLeft: `3px solid ${s.color}` }}>
                  {o.contact_name ?? o.title}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
