import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Textarea } from "@/components/ui";
import { SUGGESTION_STATUS, type SuggestionT } from "@/lib/ai";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { AiBadge } from "./ToolResult";

export type SuggestionAction = "reject" | "save_notes" | "create_task" | "save_meeting" | "create_tasks" | "approve" | "publish";

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const KIND: Record<SuggestionT["kind"], string> = {
  contact_summary: "Resumo do contacto",
  followup: "Sugestão de follow-up",
  meeting_summary: "Resumo da reunião",
  review_reply: "Resposta à avaliação",
  seo: "Recomendações SEO",
};
const WHEN: Record<string, string> = { hoje: "hoje", amanha: "amanhã", esta_semana: "esta semana", proxima_semana: "na próxima semana" };
const CHANNEL: Record<string, string> = { telefone: "Telefone", email: "Email", whatsapp: "WhatsApp", reuniao: "Reunião" };

/**
 * Sugestão gerada pela IA. Nada é aplicado sem uma pessoa rever o texto e escolher uma ação.
 * `actions` define os botões disponíveis neste contexto (o backend valida de novo).
 */
export function SuggestionCard({
  s, actions, invalidate, publishLabel, onApplied,
}: {
  s: SuggestionT;
  actions: { action: SuggestionAction; label: string; primary?: boolean }[];
  invalidate: unknown[][];
  publishLabel?: string;
  onApplied?: (action: SuggestionAction) => void;
}) {
  const qc = useQueryClient();
  const [text, setText] = useState(s.content);
  const open = s.status === "draft" || s.status === "approved";
  const apply = useMutation({
    mutationFn: (action: SuggestionAction) =>
      api<{ suggestion: SuggestionT }>(`/ai/suggestions/${s.id}/apply`, { method: "POST", body: { action, content: text } }),
    onSuccess: (_, action) => {
      toast.success(
        action === "reject" ? "Sugestão rejeitada." : action === "approve" ? "Resposta aprovada." : action === "publish" ? (publishLabel ?? "Publicada.") : "Aplicado.",
      );
      invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k }));
      onApplied?.(action);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const d = s.data ?? {};
  return (
    <div className="space-y-2 rounded-xl border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{KIND[s.kind]}</span>
        <AiBadge model={s.model} />
        <Badge>{SUGGESTION_STATUS[s.status]}</Badge>
        <span className="ml-auto text-[11px] text-muted">{fmtDateTime(s.created_at)}</span>
      </div>
      {s.kind === "followup" && (
        <p className="text-sm">
          <b>{d.acao}</b> · {CHANNEL[d.canal] ?? d.canal} · {WHEN[d.quando] ?? d.quando}
          {d.motivo && <span className="block text-xs text-muted">{d.motivo}</span>}
        </p>
      )}
      {open ? (
        <Textarea rows={Math.min(12, Math.max(3, text.split("\n").length + 1))} value={text} onChange={(e) => setText(e.target.value)} />
      ) : (
        <p className="whitespace-pre-wrap text-sm">{s.content}</p>
      )}
      {open && (
        <div className="flex flex-wrap gap-2">
          {actions.map((a) => (
            <Button
              key={a.action}
              size="sm"
              variant={a.primary ? "primary" : "outline"}
              loading={apply.isPending && apply.variables === a.action}
              disabled={apply.isPending || !text.trim()}
              onClick={() => apply.mutate(a.action)}
            >
              <Check className="h-3.5 w-3.5" /> {a.label}
            </Button>
          ))}
          <Button size="sm" variant="ghost" disabled={apply.isPending} onClick={() => apply.mutate("reject")}>
            <X className="h-3.5 w-3.5" /> Rejeitar
          </Button>
        </div>
      )}
      {open && <p className="text-[11px] text-muted">Reveja o texto antes de aplicar. A IA pode errar; nada é enviado a clientes automaticamente.</p>}
    </div>
  );
}
