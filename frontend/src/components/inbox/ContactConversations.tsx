import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import { MessagesSquare, Send } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Empty, Select, Spinner } from "@/components/ui";
import { ChannelIcon, CONV_STATUS } from "@/components/inbox/shared";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime, label } from "@/lib/format";
import type { ChannelBrief, ConversationRow } from "@/lib/types";
import { useSession } from "@/state/session";

/** Separador «Conversas» da ficha do contacto: conversas em todos os canais e início de nova conversa. */
export function ContactConversations({ contactId }: { contactId: string }) {
  const { canWrite, tenantId } = useSession();
  const nav = useNavigate();
  const [channel, setChannel] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["contact-conversations", contactId],
    queryFn: () => api<{ items: ConversationRow[] }>("/inbox/conversations", { query: { contact_id: contactId, limit: 50 } }),
  });
  const { data: channels } = useQuery({ queryKey: ["inbox-channels", tenantId], queryFn: () => api<ChannelBrief[]>("/inbox/channels") });
  const startable = channels?.filter((c) => c.kind === "whatsapp" || c.kind === "email") ?? [];
  const start = useMutation({
    mutationFn: () => api<{ id: string }>("/inbox/conversations", { method: "POST", body: { channel_id: channel, contact_id: contactId } }),
    onSuccess: (r) => nav(`/caixa-entrada?c=${r.id}`),
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (isLoading) return <Spinner />;
  return (
    <div className="space-y-3">
      {canWrite && startable.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border p-2 text-sm">
          <span className="text-muted">Iniciar conversa por</span>
          <Select className="h-8 w-56 text-xs" value={channel} onChange={(e) => setChannel(e.target.value)} aria-label="Canal">
            <option value="">Escolha o canal…</option>
            {startable.map((c) => <option key={c.id} value={c.id}>{c.name}{c.mode === "test" ? " (teste)" : ""}</option>)}
          </Select>
          <Button size="sm" disabled={!channel} loading={start.isPending} onClick={() => start.mutate()}><Send className="h-3.5 w-3.5" /> Abrir</Button>
          <span className="w-full text-xs text-muted">No WhatsApp, a primeira mensagem tem de ser um modelo aprovado. No Messenger e Instagram só é possível responder a quem escreveu.</span>
        </div>
      )}
      {!data?.items.length ? (
        <Empty title="Sem conversas" icon={<MessagesSquare className="h-8 w-8" />}>As mensagens deste contacto em qualquer canal aparecem aqui.</Empty>
      ) : (
        data.items.map((c) => (
          <Link key={c.id} to={`/caixa-entrada?c=${c.id}`} className="flex items-start gap-2 rounded-lg border p-3 hover:border-brand">
            <ChannelIcon kind={c.channel?.kind} />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-sm font-medium">
                {c.channel?.name}
                <Badge>{label(CONV_STATUS, c.status)}</Badge>
                {c.unread_count > 0 && <span className="rounded-full bg-brand px-1.5 text-[10px] font-semibold text-white">{c.unread_count}</span>}
                <span className="ml-auto text-xs text-muted">{fmtDateTime(c.last_message_at)}</span>
              </div>
              <div className="truncate text-sm text-muted">{c.subject ? `${c.subject} · ` : ""}{c.last_preview ?? "—"}</div>
            </div>
          </Link>
        ))
      )}
    </div>
  );
}
