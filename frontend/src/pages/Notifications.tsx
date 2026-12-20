import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { AlertTriangle, Bell, CheckCheck, CheckCircle2, Info, XCircle } from "lucide-react";
import { Badge, Button, Card, Empty, PageHeader, Select, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

export interface NotificationT {
  id: string;
  tenant_id: string;
  tenant_name: string | null;
  kind: string;
  severity: "info" | "warning" | "error" | "success";
  title: string;
  body: string | null;
  link: string | null;
  read: boolean;
  is_demo: boolean;
  created_at: string;
}

const KIND: Record<string, string> = { workflow: "Workflow", alerta: "Alerta", marketing: "Marketing", relatorio: "Relatório", sistema: "Sistema" };
const ICON = {
  info: <Info className="h-4 w-4 text-sky-500" />,
  success: <CheckCircle2 className="h-4 w-4 text-emerald-500" />,
  warning: <AlertTriangle className="h-4 w-4 text-amber-500" />,
  error: <XCircle className="h-4 w-4 text-red-500" />,
};

function useNotifications(unreadOnly = false, kind = "") {
  const { tenantId } = useSession();
  return useQuery({
    queryKey: ["notifications", tenantId, unreadOnly, kind],
    queryFn: () => api<{ items: NotificationT[]; unread: number }>("/notifications", { query: { unread_only: unreadOnly, kind, limit: 100 } }),
    refetchInterval: 30000,
  });
}

function useActions() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["notifications"] });
  return {
    read: useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/read`, { method: "POST" }), onSuccess: done }),
    readAll: useMutation({ mutationFn: () => api("/notifications/read-all", { method: "POST" }), onSuccess: done }),
  };
}

function Item({ n, onOpen, compact }: { n: NotificationT; onOpen: (n: NotificationT) => void; compact?: boolean }) {
  return (
    <button
      onClick={() => onOpen(n)}
      className={cn("flex w-full gap-3 px-3 py-2.5 text-left hover:bg-black/[0.03] dark:hover:bg-white/[0.04]", !n.read && "bg-brand/[0.04]")}
    >
      <span className="mt-0.5">{ICON[n.severity] ?? ICON.info}</span>
      <span className="min-w-0 flex-1">
        <span className={cn("block text-sm", !n.read && "font-semibold")}>{n.title}</span>
        {n.body && <span className={cn("block text-xs text-muted", compact && "line-clamp-2")}>{n.body}</span>}
        <span className="mt-0.5 block text-[11px] text-muted">
          {fmtDateTime(n.created_at)} · {KIND[n.kind] ?? n.kind}
          {n.tenant_name ? ` · ${n.tenant_name}` : ""}
          {n.is_demo ? " · DEMONSTRAÇÃO" : ""}
        </span>
      </span>
      {!n.read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-brand" />}
    </button>
  );
}

export default function NotificationsPage() {
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [kind, setKind] = useState("");
  const q = useNotifications(unreadOnly, kind);
  const { read, readAll } = useActions();
  const nav = useNavigate();
  const open = (n: NotificationT) => {
    if (!n.read) read.mutate(n.id);
    if (n.link) nav(n.link);
  };
  return (
    <div className="space-y-4">
      <PageHeader
        title="Centro de notificações"
        subtitle="Avisos dos workflows, alertas de colunas do Kanban e de marketing, relatórios agendados e falhas de automações."
        actions={
          <Button variant="outline" size="sm" onClick={() => readAll.mutate()} disabled={!q.data?.unread}>
            <CheckCheck className="h-4 w-4" /> Marcar todas como lidas
          </Button>
        }
      />
      <div className="flex flex-wrap items-center gap-2">
        <Select className="w-48" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Tipo">
          <option value="">Todos os tipos</option>
          {Object.entries(KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} /> Só não lidas
        </label>
        {!!q.data?.unread && <Badge className="bg-brand/15 text-brand">{q.data.unread} por ler</Badge>}
      </div>
      <Card className="overflow-hidden p-0">
        {q.isLoading ? (
          <div className="p-6"><Spinner /></div>
        ) : !q.data?.items.length ? (
          <Empty title="Sem notificações" icon={<Bell className="h-8 w-8" />}>Quando um workflow enviar um aviso, aparece aqui.</Empty>
        ) : (
          <div className="divide-y" data-testid="notifications">
            {q.data.items.map((n) => <Item key={n.id} n={n} onOpen={open} />)}
          </div>
        )}
      </Card>
    </div>
  );
}

/** Sino no cabeçalho com o número de notificações por ler. */
export function NotificationBell() {
  const { tenantId } = useSession();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  const count = useQuery({
    queryKey: ["notifications", tenantId, "count"],
    queryFn: () => api<{ unread: number }>("/notifications/count"),
    refetchInterval: 30000,
  });
  const list = useNotifications(false, "");
  const { read } = useActions();
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as globalThis.Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  const unread = count.data?.unread ?? 0;
  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        className="relative rounded-lg p-2 hover:bg-black/5 dark:hover:bg-white/10"
        aria-label={`Notificações${unread ? ` (${unread} por ler)` : ""}`}
      >
        <Bell className="h-4 w-4" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand px-1 text-[10px] font-bold text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-50 mt-2 w-[360px] max-w-[calc(100vw-1rem)] overflow-hidden rounded-xl border surface shadow-xl">
          <div className="flex items-center justify-between border-b px-3 py-2 text-sm font-semibold">
            Notificações
            <button className="text-xs font-normal text-brand hover:underline" onClick={() => { setOpen(false); nav("/notificacoes"); }}>Ver todas</button>
          </div>
          <div className="max-h-96 divide-y overflow-y-auto">
            {(list.data?.items ?? []).slice(0, 8).map((n) => (
              <Item
                key={n.id}
                n={n}
                compact
                onOpen={(x) => {
                  if (!x.read) read.mutate(x.id);
                  setOpen(false);
                  nav(x.link ?? "/notificacoes");
                }}
              />
            ))}
            {!list.data?.items.length && <div className="p-4 text-center text-sm text-muted">Sem notificações.</div>}
          </div>
        </div>
      )}
    </div>
  );
}
