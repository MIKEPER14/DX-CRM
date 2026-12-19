import { useEffect, useState } from "react";
import { GripVertical } from "lucide-react";
import { DndContext, closestCenter, KeyboardSensor, PointerSensor, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Button, Dialog, Field, Input, Select, Textarea } from "@/components/ui";
import { useCustomFields, useFacets, useRequirable, useTenantUsers } from "@/lib/hooks";
import type { Stage } from "@/lib/types";

export const MILESTONES: Record<string, string> = {
  contacted: "Contacto efetuado",
  qualified: "Lead qualificada",
  meeting: "Reunião agendada",
  proposal: "Proposta enviada",
  negotiation: "Em negociação",
};
export const KIND_LABELS = { open: "Aberta", won: "Ganha", lost: "Perdida" } as const;

export type StageForm = {
  name: string;
  color: string;
  kind: Stage["kind"];
  milestone: string;
  probability: number;
  max_days: string;
  required_fields: string[];
  loss_reasons: string;
  default_owner_id: string;
};

export function StageDialog({
  open,
  onOpenChange,
  stage,
  onSubmit,
  busy,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  stage?: Stage | null;
  onSubmit: (f: StageForm) => void;
  busy?: boolean;
}) {
  const { data: meta } = useRequirable();
  const { data: users } = useTenantUsers(open);
  const [f, setF] = useState<StageForm>({ name: "", color: "#FF6600", kind: "open", milestone: "", probability: 10, max_days: "", required_fields: [], loss_reasons: "", default_owner_id: "" });
  useEffect(() => {
    if (open)
      setF(
        stage
          ? {
              name: stage.name,
              color: stage.color,
              kind: stage.kind,
              milestone: stage.milestone ?? "",
              probability: stage.probability,
              max_days: stage.max_days?.toString() ?? "",
              required_fields: stage.required_fields,
              loss_reasons: stage.loss_reasons.join("\n"),
              default_owner_id: stage.default_owner_id ?? "",
            }
          : { name: "", color: "#FF6600", kind: "open", milestone: "", probability: 10, max_days: "", required_fields: [], loss_reasons: "", default_owner_id: "" },
      );
  }, [open, stage]);
  const toggleReq = (k: string) =>
    setF((s) => ({ ...s, required_fields: s.required_fields.includes(k) ? s.required_fields.filter((x) => x !== k) : [...s.required_fields, k] }));
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={stage ? "Editar coluna" : "Nova coluna"}
      description="O nome é apenas visual; o significado interno (aberta, ganha ou perdida) é definido em separado."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={busy} disabled={!f.name.trim()} onClick={() => onSubmit(f)}>Guardar</Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Nome da coluna" className="sm:col-span-2">
          <Input value={f.name} maxLength={120} onChange={(e) => setF({ ...f, name: e.target.value })} autoFocus />
        </Field>
        <Field label="Cor">
          <div className="flex items-center gap-2">
            <input type="color" value={f.color} onChange={(e) => setF({ ...f, color: e.target.value.toUpperCase() })} className="h-10 w-12 cursor-pointer rounded-lg border bg-transparent" aria-label="Cor da coluna" />
            <Input value={f.color} onChange={(e) => setF({ ...f, color: e.target.value })} />
          </div>
        </Field>
        <Field label="Significado interno">
          <Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Stage["kind"] })}>
            <option value="open">Aberta (em curso)</option>
            <option value="won">Ganha (negócio fechado)</option>
            <option value="lost">Perdida</option>
          </Select>
        </Field>
        <Field label="Probabilidade de venda (%)">
          <Input type="number" min={0} max={100} value={f.probability} onChange={(e) => setF({ ...f, probability: Math.max(0, Math.min(100, Number(e.target.value))) })} />
        </Field>
        <Field label="Tempo máximo na fase (dias)" hint="Ultrapassado, o cartão é assinalado em atraso.">
          <Input type="number" min={1} value={f.max_days} placeholder="Sem limite" onChange={(e) => setF({ ...f, max_days: e.target.value })} />
        </Field>
        <Field label="Responsável automático" hint="Atribuído às oportunidades sem comercial que entrem nesta coluna.">
          <Select value={f.default_owner_id} onChange={(e) => setF({ ...f, default_owner_id: e.target.value })}>
            <option value="">Nenhum</option>
            {users?.filter((u) => u.role !== "viewer").map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </Select>
        </Field>
        <Field label="Marco comercial (para indicadores)">
          <Select value={f.milestone} onChange={(e) => setF({ ...f, milestone: e.target.value })}>
            <option value="">Nenhum</option>
            {Object.entries(MILESTONES).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </Select>
        </Field>
        <div className="sm:col-span-2">
          <div className="mb-1.5 text-xs font-medium text-muted">Campos obrigatórios ao entrar nesta coluna</div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(meta?.requirable_fields ?? {}).map(([k, v]) => (
              <label key={k} className="flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-1 text-sm">
                <input type="checkbox" checked={f.required_fields.includes(k)} onChange={() => toggleReq(k)} className="accent-[#FF6600]" />
                {v}
              </label>
            ))}
          </div>
        </div>
        {f.kind === "lost" && (
          <Field label="Motivos de perda (um por linha)" className="sm:col-span-2">
            <Textarea rows={5} value={f.loss_reasons} onChange={(e) => setF({ ...f, loss_reasons: e.target.value })} />
          </Field>
        )}
      </div>
    </Dialog>
  );
}

export function ArchiveStageDialog({
  open,
  onOpenChange,
  stage,
  stages,
  count,
  onConfirm,
  busy,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  stage: Stage | null;
  stages: Stage[];
  count: number;
  onConfirm: (transferTo: string | null) => void;
  busy?: boolean;
}) {
  const others = stages.filter((s) => s.id !== stage?.id);
  const [target, setTarget] = useState("");
  useEffect(() => setTarget(others[0]?.id ?? ""), [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Arquivar a coluna "${stage?.name ?? ""}"`}
      description="A coluna deixa de aparecer no funil. O histórico mantém-se."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button variant="danger" loading={busy} onClick={() => onConfirm(count ? target : null)} disabled={count > 0 && !target}>
            Arquivar coluna
          </Button>
        </>
      }
    >
      {count > 0 ? (
        <Field label={`Esta coluna tem ${count} oportunidade(s). Transferir para:`}>
          <Select value={target} onChange={(e) => setTarget(e.target.value)}>
            {others.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </Select>
        </Field>
      ) : (
        <p className="text-sm text-muted">A coluna está vazia.</p>
      )}
    </Dialog>
  );
}

/** Pedido de campos obrigatórios ao mover um cartão. */
export function RequiredFieldsDialog({
  open,
  stage,
  missing,
  onCancel,
  onSubmit,
  busy,
}: {
  open: boolean;
  stage: Stage | null;
  missing: string[];
  onCancel: () => void;
  onSubmit: (updates: Record<string, string>) => void;
  busy?: boolean;
}) {
  const { data: meta } = useRequirable();
  const { data: facets } = useFacets();
  const [v, setV] = useState<Record<string, string>>({});
  useEffect(() => setV(missing.includes("lost_reason") && stage?.loss_reasons[0] ? { lost_reason: stage.loss_reasons[0] } : {}), [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const complete = missing.every((k) => (v[k] ?? "").toString().trim() !== "");
  const input = (k: string) => {
    const set = (val: string) => setV((s) => ({ ...s, [k]: val }));
    if (k === "lost_reason" && stage?.loss_reasons.length)
      return (
        <Select value={v[k] ?? ""} onChange={(e) => set(e.target.value)}>
          {stage.loss_reasons.map((r) => (<option key={r}>{r}</option>))}
        </Select>
      );
    if (k === "owner_id")
      return (
        <Select value={v[k] ?? ""} onChange={(e) => set(e.target.value)}>
          <option value="">Escolher…</option>
          {facets?.owners.map((o) => (<option key={o.id} value={o.id}>{o.name}</option>))}
        </Select>
      );
    const type = k === "value" ? "number" : k === "next_action_at" ? "datetime-local" : k === "expected_close_date" ? "date" : k === "email" ? "email" : "text";
    return <Input type={type} min={k === "value" ? 0 : undefined} value={v[k] ?? ""} onChange={(e) => set(e.target.value)} />;
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onCancel()}
      title={`Mover para "${stage?.name ?? ""}"`}
      description="Esta fase exige os seguintes dados."
      footer={
        <>
          <Button variant="ghost" onClick={onCancel}>Cancelar</Button>
          <Button
            loading={busy}
            disabled={!complete}
            onClick={() => {
              const out = { ...v };
              if (out.next_action_at) out.next_action_at = new Date(out.next_action_at).toISOString();
              onSubmit(out);
            }}
          >
            Confirmar
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {missing.map((k) => (
          <Field key={k} label={meta?.requirable_fields[k] ?? k}>
            {input(k)}
          </Field>
        ))}
      </div>
    </Dialog>
  );
}

function SortableRow({ stage }: { stage: Stage }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: stage.id });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={`flex items-center gap-2 rounded-lg border surface px-2 py-2 ${isDragging ? "shadow-lg ring-2 ring-brand/40" : ""}`}
    >
      <button {...attributes} {...listeners} className="cursor-grab rounded p-1 text-muted hover:bg-black/5 active:cursor-grabbing" aria-label={`Arrastar ${stage.name}`}>
        <GripVertical className="h-4 w-4" />
      </button>
      <span className="h-3 w-3 rounded-full" style={{ background: stage.color }} />
      <span className="text-sm">{stage.name}</span>
      <span className="ml-auto text-xs text-muted">{KIND_LABELS[stage.kind]}</span>
    </div>
  );
}

export function ReorderStagesDialog({
  open,
  onOpenChange,
  stages,
  onSave,
  busy,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  stages: Stage[];
  onSave: (ids: string[]) => void;
  busy?: boolean;
}) {
  const [items, setItems] = useState<Stage[]>(stages);
  useEffect(() => setItems(stages), [open, stages]);
  const sensors = useSensors(useSensor(PointerSensor), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const onEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const from = items.findIndex((s) => s.id === e.active.id);
    const to = items.findIndex((s) => s.id === e.over!.id);
    setItems(arrayMove(items, from, to));
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Organizar colunas"
      description="Arraste para alterar a ordem (também funciona com teclado: espaço e setas)."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={busy} onClick={() => onSave(items.map((s) => s.id))}>Guardar ordem</Button>
        </>
      }
    >
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onEnd}>
        <SortableContext items={items.map((s) => s.id)} strategy={verticalListSortingStrategy}>
          <div className="space-y-1.5">
            {items.map((s) => (
              <SortableRow key={s.id} stage={s} />
            ))}
          </div>
        </SortableContext>
      </DndContext>
    </Dialog>
  );
}

export const CARD_FIELDS: Record<string, string> = {
  company: "Empresa",
  phone: "Telefone",
  email: "Email",
  value: "Valor potencial",
  owner: "Comercial responsável",
  source: "Origem",
  campaign: "Campanha",
  lead_score: "Lead Scoring",
  tags: "Tags",
  priority: "Prioridade",
  last_interaction: "Última interação",
  next_action: "Próxima ação",
  days_in_stage: "Tempo na fase",
};

export function CardFieldsDialog({
  open,
  onOpenChange,
  value,
  onSave,
  busy,
  pipelineId,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  value: string[];
  onSave: (v: string[]) => void;
  busy?: boolean;
  pipelineId?: string;
}) {
  const [sel, setSel] = useState<string[]>(value);
  useEffect(() => setSel(value), [open, value]);
  const { data: custom } = useCustomFields("opportunity");
  const options: [string, string][] = [
    ...Object.entries(CARD_FIELDS),
    ...(custom ?? []).filter((f) => f.type !== "formula" && (!pipelineId || !f.pipeline_id || f.pipeline_id === pipelineId))
      .map((f) => [`custom:${f.key}`, `${f.label} (personalizado)`] as [string, string]),
  ];
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Campos visíveis nos cartões"
      description="O nome, as iniciais e os indicadores de atraso e mensagens são sempre apresentados."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={busy} onClick={() => onSave(sel)}>Guardar</Button>
        </>
      }
    >
      <div className="grid grid-cols-2 gap-2">
        {options.map(([k, v]) => (
          <label key={k} className="flex cursor-pointer items-center gap-2 rounded-lg border px-2 py-1.5 text-sm">
            <input type="checkbox" className="accent-[#FF6600]" checked={sel.includes(k)} onChange={() => setSel(sel.includes(k) ? sel.filter((x) => x !== k) : [...sel, k])} />
            {v}
          </label>
        ))}
      </div>
    </Dialog>
  );
}
