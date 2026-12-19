// Conversões entre ISO (UTC) e campos <input type="datetime-local"> no fuso Europe/Lisbon,
// independentemente do fuso do computador.
import { TZ } from "./format";

const partsFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

function lisbonParts(d: Date) {
  const p = Object.fromEntries(partsFmt.formatToParts(d).map((x) => [x.type, x.value]));
  return { y: +p.year, m: +p.month, d: +p.day, h: +p.hour, min: +p.minute, s: +p.second };
}

/** Diferença (ms) entre a hora de Lisboa e UTC num instante. */
function offsetAt(ts: number) {
  const p = lisbonParts(new Date(ts));
  return Date.UTC(p.y, p.m - 1, p.d, p.h, p.min, p.s) - Math.floor(ts / 1000) * 1000;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO → "AAAA-MM-DDTHH:MM" (hora de Lisboa). */
export function toLisbonInput(iso?: string | null): string {
  if (!iso) return "";
  const p = lisbonParts(new Date(iso));
  return `${p.y}-${pad(p.m)}-${pad(p.d)}T${pad(p.h)}:${pad(p.min)}`;
}

/** "AAAA-MM-DDTHH:MM" (hora de Lisboa) → ISO UTC. */
export function fromLisbonInput(local: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(local);
  if (!m) return null;
  const guess = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  let ts = guess - offsetAt(guess);
  ts = guess - offsetAt(ts);
  return new Date(ts).toISOString();
}

/** Data de Lisboa (AAAA-MM-DD) de um instante ISO. */
export function lisbonDate(iso: string): string {
  const p = lisbonParts(new Date(iso));
  return `${p.y}-${pad(p.m)}-${pad(p.d)}`;
}

/** Hora de Lisboa "HH:MM" de um instante ISO. */
export function lisbonTime(iso: string): string {
  const p = lisbonParts(new Date(iso));
  return `${pad(p.h)}:${pad(p.min)}`;
}

/** Minutos desde a meia-noite (Lisboa). */
export function lisbonMinutes(iso: string): number {
  const p = lisbonParts(new Date(iso));
  return p.h * 60 + p.min;
}

export const addDaysISO = (day: string, n: number) => {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

/** Segunda-feira da semana (AAAA-MM-DD). */
export const weekStart = (day: string) => {
  const d = new Date(`${day}T00:00:00Z`);
  const wd = (d.getUTCDay() + 6) % 7;
  return addDaysISO(day, -wd);
};
