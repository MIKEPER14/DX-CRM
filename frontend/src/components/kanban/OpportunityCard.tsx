import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { AlertTriangle, ArrowRightLeft, CalendarClock, ExternalLink, MessageSquare, MoreHorizontal } from "lucide-react";
import { Avatar, Badge, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuSub, MenuSubContent, MenuSubTrigger, MenuTrigger } from "@/components/ui";
import { SOURCE_LABELS, fmtDate, fmtEUR, fmtRelativeDays, label } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Opportunity, Stage } from "@/lib/types";
import { useCustomFields } from "@/lib/hooks";
import { formatCustom } from "@/components/custom/CustomFieldsForm";

const PRIORITY: Record<string, string> = {
  alta: "bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300",
  media: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
  baixa: "bg-neutral-100 text-neutral-600 dark:bg-white/10 dark:text-neutral-300",
};
/** Evita repetir o nome/empresa no título da oportunidade. */
function subtitle(o: Opportunity) {
  let t = o.title;
  for (const prefix of [o.company_name, o.contact_name]) {
    if (prefix && t.startsWith(prefix)) t = t.slice(prefix.length).replace(/^\s*·\s*/, "");
  }
  return t.trim();
}
const PRIORITY_LABEL: Record<string, string> = { alta: "Alta", media: "Média", baixa: "Baixa" };

export function CardBody({
  o,
  fields,
  stages,
  onOpen,
  onMove,
  canWrite,
  dragging,
}: {
  o: Opportunity;
  fields: string[];
  stages: Stage[];
  onOpen: (o: Opportunity) => void;
  onMove?: (o: Opportunity, stageId: string) => void;
  canWrite: boolean;
  dragging?: boolean;
}) {
  const show = (k: string) => fields.includes(k);
  const { data: allCustom } = useCustomFields("opportunity");
  const customDefs = fields.some((k) => k.startsWith("custom:")) ? (allCustom ?? []) : [];
  return (
    <div
      className={cn(
        "group rounded-xl border surface p-3 text-left shadow-[0_1px_2px_rgba(0,0,0,0.05)] transition-shadow hover:shadow-md",
        o.overdue && "border-l-4 border-l-red-500",
        dragging && "rotate-[1.5deg] shadow-xl ring-2 ring-brand/40",
      )}
    >
      <div className="flex items-start gap-2">
        <Avatar name={o.contact_name} />
        <button className="min-w-0 flex-1 text-left" onClick={() => onOpen(o)}>
          <div className="truncate text-sm font-medium hover:text-brand">{o.contact_name}</div>
          {show("company") && o.company_name && <div className="truncate text-xs text-muted">{o.company_name}</div>}
          {subtitle(o) && <div className="truncate text-xs text-muted">{subtitle(o)}</div>}
        </button>
        <div className="flex items-center gap-1">
          {o.unread_messages > 0 && (
            <span title={`${o.unread_messages} mensagem(ns) não lida(s)`} className="flex items-center gap-0.5 rounded-full bg-brand px-1.5 text-[10px] font-semibold text-white">
              <MessageSquare className="h-3 w-3" />
              {o.unread_messages}
            </span>
          )}
          {o.overdue && <AlertTriangle className="h-4 w-4 text-red-500" aria-label="Em atraso" />}
          <Menu>
            <MenuTrigger
              className="rounded-md p-1 text-muted opacity-70 hover:bg-black/5 group-hover:opacity-100 dark:hover:bg-white/10"
              aria-label="Ações do cartão"
              onPointerDown={(e) => e.stopPropagation()}
            >
              <MoreHorizontal className="h-4 w-4" />
            </MenuTrigger>
            <MenuContent>
              <MenuItem onSelect={() => onOpen(o)}>
                <ExternalLink className="h-4 w-4" /> Abrir ficha
              </MenuItem>
              {canWrite && onMove && (
                <>
                  <MenuSeparator />
                  <MenuSub>
                    <MenuSubTrigger>
                      <ArrowRightLeft className="h-4 w-4" /> Mover para…
                    </MenuSubTrigger>
                    <MenuSubContent>
                      <MenuLabel>Fase de destino</MenuLabel>
                      {stages.map((s) => (
                        <MenuItem key={s.id} disabled={s.id === o.stage_id} onSelect={() => onMove(o, s.id)}>
                          <span className="h-2.5 w-2.5 rounded-full" style={{ background: s.color }} /> {s.name}
                        </MenuItem>
                      ))}
                    </MenuSubContent>
                  </MenuSub>
                </>
              )}
            </MenuContent>
          </Menu>
        </div>
      </div>

      <div className="mt-2 space-y-1 text-xs">
        {(show("value") || show("lead_score")) && (
          <div className="flex items-center justify-between">
            {show("value") && <span className="font-semibold">{fmtEUR(o.value)}</span>}
            {show("lead_score") && o.lead_score !== null && (
              <span title="Lead Scoring" className={cn("rounded px-1.5 py-0.5 font-semibold", o.lead_score >= 70 ? "bg-green-100 text-green-700 dark:bg-green-500/15 dark:text-green-300" : o.lead_score >= 40 ? "bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300" : "bg-neutral-100 text-neutral-600 dark:bg-white/10 dark:text-neutral-300")}>
                {o.lead_score}
              </span>
            )}
          </div>
        )}
        {show("phone") && o.phone && <div className="truncate text-muted">{o.phone}</div>}
        {show("email") && o.email && <div className="truncate text-muted">{o.email}</div>}
        {(show("source") || show("campaign")) && (
          <div className="truncate text-muted">
            {show("source") && label(SOURCE_LABELS, o.source)}
            {show("campaign") && o.campaign && ` · ${o.campaign}`}
          </div>
        )}
        {show("next_action") && o.next_action && (
          <div className={cn("flex items-center gap-1 truncate", o.next_action_at && new Date(o.next_action_at) < new Date() ? "text-red-600" : "text-muted")}>
            <CalendarClock className="h-3 w-3 shrink-0" />
            {o.next_action} {o.next_action_at && `· ${fmtDate(o.next_action_at)}`}
          </div>
        )}
        {show("last_interaction") && o.last_interaction_at && <div className="text-muted">Última interação: {fmtDate(o.last_interaction_at)}</div>}
        {customDefs
          .filter((f) => show(`custom:${f.key}`) && o.custom?.[f.key] !== undefined && o.custom?.[f.key] !== null)
          .map((f) => (
            <div key={f.key} className="truncate text-muted">{f.label}: <span className="text-[var(--text)]">{formatCustom(f, o.custom[f.key])}</span></div>
          ))}
        <div className="flex flex-wrap items-center gap-1 pt-1">
          {show("priority") && <Badge className={PRIORITY[o.priority]}>{PRIORITY_LABEL[o.priority]}</Badge>}
          {show("tags") && o.tags.slice(0, 3).map((t) => <Badge key={t}>#{t}</Badge>)}
          <span className="ml-auto flex items-center gap-1.5 text-muted">
            {show("days_in_stage") && <span title="Tempo na fase">{fmtRelativeDays(o.days_in_stage)}</span>}
            {show("owner") && <Avatar name={o.owner_name ?? "—"} className="h-5 w-5 text-[9px]" />}
          </span>
        </div>
      </div>
    </div>
  );
}

export function SortableCard(props: Parameters<typeof CardBody>[0] & { disabled?: boolean }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: props.o.id,
    disabled: props.disabled,
  });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Translate.toString(transform), transition, opacity: isDragging ? 0.35 : 1 }}
      {...attributes}
      {...listeners}
      className="touch-manipulation"
    >
      <CardBody {...props} />
    </div>
  );
}
