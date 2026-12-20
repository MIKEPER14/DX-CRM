// Formatação em Português de Portugal, EUR e fuso Europe/Lisbon.
export const TZ = "Europe/Lisbon";

const eur = new Intl.NumberFormat("pt-PT", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const eur2 = new Intl.NumberFormat("pt-PT", { style: "currency", currency: "EUR", minimumFractionDigits: 2 });
const num = new Intl.NumberFormat("pt-PT");
const dateFmt = new Intl.DateTimeFormat("pt-PT", { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("pt-PT", {
  timeZone: TZ,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export const fmtEUR = (v?: number | null, cents = false) =>
  v === null || v === undefined ? "—" : (cents ? eur2 : eur).format(v);
export const fmtNum = (v?: number | null) => (v === null || v === undefined ? "—" : num.format(v));
export const fmtPct = (v?: number | null, digits = 1) =>
  v === null || v === undefined ? "—" : `${v.toLocaleString("pt-PT", { maximumFractionDigits: digits })}%`;

/** DD/MM/AAAA */
export const fmtDate = (iso?: string | null) => {
  if (!iso) return "—";
  // Datas simples (AAAA-MM-DD) não devem ser deslocadas pelo fuso horário.
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    const [y, m, d] = iso.split("-");
    return `${d}/${m}/${y}`;
  }
  return dateFmt.format(new Date(iso));
};
export const fmtDateTime = (iso?: string | null) => (iso ? dateTimeFmt.format(new Date(iso)) : "—");

export function fmtRelativeDays(days?: number | null) {
  if (days === null || days === undefined) return "—";
  if (days < 1) return `${Math.max(1, Math.round(days * 24))} h`;
  return `${Math.round(days)} d`;
}

/** Data de hoje em Lisboa no formato AAAA-MM-DD. */
export function todayLisbon(): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(new Date());
  return parts; // en-CA produz AAAA-MM-DD
}

export const SOURCE_LABELS: Record<string, string> = {
  google_ads: "Google Ads",
  meta_ads: "Meta Ads",
  linkedin_ads: "LinkedIn Ads",
  meta_organico: "Meta (orgânico)",
  linkedin_organico: "LinkedIn (orgânico)",
  organico: "Pesquisa orgânica",
  direto: "Direto",
  referencia: "Referência",
  email: "Email",
  manual: "Manual",
  desconhecida: "Desconhecida",
};
export const CHANNEL_LABELS: Record<string, string> = {
  website: "Formulário website",
  whatsapp: "WhatsApp",
  messenger: "Facebook Messenger",
  instagram: "Instagram Direct",
  chat: "Chat / Agente",
  telefone: "Telefone",
  email: "Email",
  manual: "Manual",
};
export const label = (map: Record<string, string>, v?: string | null) => (v ? (map[v] ?? v) : "—");

export const ROLE_LABELS: Record<string, string> = {
  super_admin: "Super Administrador",
  account_manager: "Gestor de Conta DX",
  client_admin: "Administrador do Cliente",
  sales: "Comercial",
  viewer: "Consulta",
};
export const LEAD_STATUS: Record<string, { label: string; cls: string }> = {
  nova: { label: "Nova", cls: "bg-orange-100 text-orange-800 dark:bg-orange-500/15 dark:text-orange-300" },
  contactada: { label: "Contactada", cls: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300" },
  qualificada: { label: "Qualificada", cls: "bg-lime-100 text-lime-800 dark:bg-lime-500/15 dark:text-lime-300" },
  convertida: { label: "Convertida", cls: "bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300" },
  perdida: { label: "Perdida", cls: "bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300" },
};
