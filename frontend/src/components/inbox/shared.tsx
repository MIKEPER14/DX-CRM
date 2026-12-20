import { Camera, Globe, Mail, MessageCircle, MessagesSquare, type LucideIcon } from "lucide-react";
import type { ChannelKind } from "@/lib/types";
import { cn } from "@/lib/utils";

export const KIND_META: Record<ChannelKind, { label: string; icon: LucideIcon; cls: string; path: string }> = {
  whatsapp: { label: "WhatsApp", icon: MessageCircle, cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400", path: "whatsapp" },
  messenger: { label: "Messenger", icon: MessagesSquare, cls: "bg-blue-500/15 text-blue-700 dark:text-blue-400", path: "messenger" },
  instagram: { label: "Instagram", icon: Camera, cls: "bg-pink-500/15 text-pink-700 dark:text-pink-400", path: "instagram" },
  email: { label: "Email", icon: Mail, cls: "bg-amber-500/15 text-amber-700 dark:text-amber-400", path: "email" },
  webchat: { label: "Chat do site", icon: Globe, cls: "bg-violet-500/15 text-violet-700 dark:text-violet-400", path: "chat" },
};
export const PATH_TO_KIND: Record<string, ChannelKind> = Object.fromEntries(
  Object.entries(KIND_META).map(([k, v]) => [v.path, k as ChannelKind]),
);

export function ChannelIcon({ kind, className }: { kind?: ChannelKind | null; className?: string }) {
  const m = kind ? KIND_META[kind] : null;
  if (!m) return null;
  const I = m.icon;
  return (
    <span title={m.label} className={cn("inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full", m.cls, className)}>
      <I className="h-3.5 w-3.5" />
    </span>
  );
}

export const MSG_STATUS: Record<string, string> = {
  received: "Recebida",
  test: "Modo de teste (não enviada)",
  sent: "Enviada",
  delivered: "Entregue",
  read: "Lida",
  failed: "Falhou",
  blocked: "Bloqueada",
  note: "Nota interna",
};

export const CONV_STATUS: Record<string, string> = { open: "Aberta", pending: "Pendente", closed: "Fechada" };
