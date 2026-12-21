// Cliente HTTP: sessão por cookie httpOnly, cabeçalho CSRF e empresa ativa.
let activeTenant: string | null = null;
export const setActiveTenantHeader = (id: string | null) => {
  activeTenant = id;
};

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

function qs(params?: Query) {
  if (!params) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

export async function api<T = unknown>(
  path: string,
  opts: { method?: string; body?: unknown; query?: Query; tenant?: string | null } = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-DX-CSRF": "1" };
  const tenant = opts.tenant !== undefined ? opts.tenant : activeTenant;
  if (tenant) headers["X-DX-Tenant"] = tenant;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api/v1${path}${qs(opts.query)}`, {
    method: opts.method ?? "GET",
    headers,
    credentials: "same-origin",
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    let msg = "Ocorreu um erro inesperado.";
    if (typeof detail === "string") msg = detail;
    else if (detail?.message) msg = detail.message;
    else if (Array.isArray(detail)) msg = "Verifique os dados introduzidos.";
    if (res.status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/password/")) window.dispatchEvent(new Event("dx:unauthorized"));
    throw new ApiError(res.status, msg, detail);
  }
  return data as T;
}

export function headersFor(tenant?: string | null) {
  const headers: Record<string, string> = { "X-DX-CSRF": "1" };
  const t = tenant !== undefined ? tenant : activeTenant;
  if (t) headers["X-DX-Tenant"] = t;
  return headers;
}

async function fail(res: Response): Promise<never> {
  const data = await res.json().catch(() => null);
  const detail = data?.detail;
  const msg = typeof detail === "string" ? detail : detail?.message ?? "Ocorreu um erro inesperado.";
  if (res.status === 401) window.dispatchEvent(new Event("dx:unauthorized"));
  throw new ApiError(res.status, msg, detail);
}

/** Envio de ficheiros (multipart). */
export async function apiUpload<T = unknown>(path: string, form: FormData): Promise<T> {
  const res = await fetch(`/api/v1${path}`, { method: "POST", headers: headersFor(), credentials: "same-origin", body: form });
  if (!res.ok) return fail(res);
  return (await res.json()) as T;
}

/** Descarrega um ficheiro gerado pela API (exportações), mantendo a empresa ativa. */
export async function apiDownload(path: string, query?: Query, body?: unknown) {
  const headers = headersFor();
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api/v1${path}${qs(query)}`, {
    method: body !== undefined ? "POST" : "GET",
    headers,
    credentials: "same-origin",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) return fail(res);
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") ?? "";
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd)?.[1];
  const name = (star ? decodeURIComponent(star) : /filename="([^"]+)"/.exec(cd)?.[1]) ?? "exportacao";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
