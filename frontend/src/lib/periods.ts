import { todayLisbon } from "./format";

export type PeriodKey =
  | "today"
  | "yesterday"
  | "7d"
  | "30d"
  | "month"
  | "prev_month"
  | "quarter"
  | "year"
  | "custom";

export const PERIOD_LABELS: Record<PeriodKey, string> = {
  today: "Hoje",
  yesterday: "Ontem",
  "7d": "Últimos 7 dias",
  "30d": "Últimos 30 dias",
  month: "Mês atual",
  prev_month: "Mês anterior",
  quarter: "Trimestre atual",
  year: "Ano atual",
  custom: "Personalizado",
};

const iso = (d: Date) => d.toISOString().slice(0, 10);
const parse = (s: string) => new Date(`${s}T00:00:00Z`);
const addDays = (s: string, n: number) => {
  const d = parse(s);
  d.setUTCDate(d.getUTCDate() + n);
  return iso(d);
};

/** Intervalo [de, até] (inclusivo) em datas de Lisboa. */
export function periodRange(key: PeriodKey, today = todayLisbon()): { from: string; to: string } {
  const t = parse(today);
  const y = t.getUTCFullYear();
  const m = t.getUTCMonth();
  switch (key) {
    case "today":
      return { from: today, to: today };
    case "yesterday":
      return { from: addDays(today, -1), to: addDays(today, -1) };
    case "7d":
      return { from: addDays(today, -6), to: today };
    case "30d":
      return { from: addDays(today, -29), to: today };
    case "month":
      return { from: iso(new Date(Date.UTC(y, m, 1))), to: today };
    case "prev_month":
      return { from: iso(new Date(Date.UTC(y, m - 1, 1))), to: iso(new Date(Date.UTC(y, m, 0))) };
    case "quarter":
      return { from: iso(new Date(Date.UTC(y, Math.floor(m / 3) * 3, 1))), to: today };
    case "year":
      return { from: iso(new Date(Date.UTC(y, 0, 1))), to: today };
    default:
      return { from: addDays(today, -29), to: today };
  }
}
