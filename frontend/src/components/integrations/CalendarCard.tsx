import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck, RefreshCw, Unplug } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { IntegrationConnection, ProviderKey } from "@/lib/types";
import { useSession } from "@/state/session";
import { startOAuth } from "@/pages/Integrations";

interface CalendarState {
  providers: Record<"google" | "microsoft", { configured: boolean; missing: string[] }>;
  connections: IntegrationConnection[];
}

const NAMES: Record<"google" | "microsoft", string> = { google: "Google Calendar", microsoft: "Outlook / Microsoft 365" };

/** Ligação do calendário pessoal: as reuniões do CRM em que é responsável passam para o seu calendário. */
export function CalendarCard() {
  const { tenantId } = useSession();
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const { data } = useQuery({ queryKey: ["my-calendars", tenantId], queryFn: () => api<CalendarState>("/integrations/calendar") });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["my-calendars"] }); qc.invalidateQueries({ queryKey: ["catalog"] }); };
  const sync = useMutation({
    mutationFn: () => api<{ synced: number; errors: number }>("/integrations/calendar/sync", { method: "POST" }),
    onSuccess: (r) => {
      if (r.errors) toast.error(`${r.synced} reunião(ões) enviada(s), ${r.errors} com erro.`);
      else toast.success(r.synced ? `${r.synced} reunião(ões) enviada(s) para o calendário.` : "O calendário já está atualizado.");
      refresh();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => { setBusy(id); return api(`/integrations/calendar/${id}`, { method: "DELETE" }); },
    onSuccess: () => { toast.success("Calendário desligado."); refresh(); },
    onError: (e: ApiError) => toast.error(e.message),
    onSettled: () => setBusy(null),
  });
  if (!data) return null;
  const mine = data.connections;
  return (
    <Card className="p-5">
      <h2 className="flex items-center gap-2 font-semibold"><CalendarCheck className="h-4 w-4 text-brand" /> O meu calendário</h2>
      <p className="mt-1 text-sm text-muted">
        As reuniões do CRM em que é responsável são copiadas para o seu calendário (só num sentido, CRM → calendário) e atualizadas a cada poucos minutos.
        Os eventos são criados sem convidados: nunca são enviados convites nem emails aos contactos.
      </p>
      {!tenantId && <p className="mt-2 text-sm text-amber-700">Escolha uma empresa no seletor do topo: a ligação fica associada às reuniões dessa empresa.</p>}
      <div className="mt-3 space-y-2">
        {mine.map((c) => (
          <div key={c.id} className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm">
            <div className="min-w-0 flex-1">
              <div className="font-medium">{c.provider === "google" ? NAMES.google : NAMES.microsoft} · {c.account_email ?? c.account_name}</div>
              <div className="text-xs text-muted">Ligado em {fmtDateTime(c.created_at)}</div>
              {c.last_error && <div className="text-xs text-red-600">{c.last_error}</div>}
            </div>
            <Badge className={c.status === "active" ? "bg-emerald-500/15 text-emerald-700" : "bg-red-500/15 text-red-700"}>{c.status === "active" ? "Ativo" : "Requer nova autorização"}</Badge>
            <Button size="sm" variant="ghost" loading={busy === c.id} onClick={() => remove.mutate(c.id)}><Unplug className="h-4 w-4" /> Desligar</Button>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {(["google", "microsoft"] as const).map((p) => {
          const st = data.providers[p];
          const has = mine.some((c) => c.provider === p);
          if (has) return null;
          return st.configured ? (
            <Button key={p} variant="outline" disabled={!tenantId} onClick={() => startOAuth(p as ProviderKey, "calendar")}>Ligar {NAMES[p]}</Button>
          ) : (
            <span key={p} className="rounded-lg border border-dashed px-3 py-2 text-xs text-muted">{NAMES[p]}: pendente (faltam {st.missing.join(", ")} no .env)</span>
          );
        })}
        {mine.some((c) => c.status === "active") && (
          <Button variant="outline" loading={sync.isPending} onClick={() => sync.mutate()}><RefreshCw className="h-4 w-4" /> Sincronizar agora</Button>
        )}
      </div>
    </Card>
  );
}
