import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Monitor, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

export interface SessionRow {
  id: string;
  created_at: string | null;
  last_seen_at: string | null;
  expires_at: string;
  ip: string | null;
  user_agent: string | null;
  mfa: boolean;
  current: boolean;
}

/** Descrição curta do navegador a partir do user agent (sem bibliotecas externas). */
export function describeAgent(ua?: string | null) {
  if (!ua) return "Dispositivo desconhecido";
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Navegador";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS X/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} em ${os}` : browser;
}

export function SessionList({ rows, onEnd, pending }: { rows: SessionRow[]; onEnd?: (id: string) => void; pending?: boolean }) {
  return (
    <ul className="divide-y rounded-lg border">
      {rows.map((s) => (
        <li key={s.id} className="flex items-center gap-3 p-3 text-sm">
          <Monitor className="h-4 w-4 shrink-0 text-muted" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 font-medium">
              {describeAgent(s.user_agent)}
              {s.current && <Badge className="bg-brand/10 text-brand">Esta sessão</Badge>}
              {s.mfa && <span title="Iniciada com 2FA"><ShieldCheck className="h-4 w-4 text-emerald-600" /></span>}
            </div>
            <div className="text-xs text-muted">
              IP {s.ip ?? "—"} · iniciada {fmtDateTime(s.created_at)} · última atividade {fmtDateTime(s.last_seen_at)}
            </div>
          </div>
          {onEnd && !s.current && (
            <Button size="sm" variant="outline" loading={pending} onClick={() => onEnd(s.id)}>Terminar</Button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function SessionsCard() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["my-sessions"], queryFn: () => api<SessionRow[]>("/auth/sessions", { tenant: null }) });
  const end = useMutation({
    mutationFn: (id: string) => api(`/auth/sessions/${id}`, { method: "DELETE", tenant: null }),
    onSuccess: () => { toast.success("Sessão terminada."); qc.invalidateQueries({ queryKey: ["my-sessions"] }); },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <Card className="p-5">
      <h2 className="font-semibold">Sessões ativas</h2>
      <p className="mt-1 text-sm text-muted">Dispositivos com sessão iniciada na sua conta. Termine as que não reconhecer e altere a palavra-passe.</p>
      <div className="mt-3">{data && <SessionList rows={data} onEnd={(id) => end.mutate(id)} pending={end.isPending} />}</div>
    </Card>
  );
}
