import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Eye, EyeOff, GripVertical, ListPlus, Pencil, Plus, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { DndContext, closestCenter, KeyboardSensor, PointerSensor, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { RequireTenant } from "@/components/RequireTenant";
import { api, ApiError } from "@/lib/api";
import { useCustomFields, usePipelines } from "@/lib/hooks";
import type { CustomEntity, CustomField, CustomFieldType } from "@/lib/types";
import { useSession } from "@/state/session";

interface Meta {
  entities: Record<CustomEntity, string>;
  types: Record<CustomFieldType, string>;
  builtin_numeric: Record<CustomEntity, Record<string, string>>;
}

type FormState = {
  label: string;
  key: string;
  type: CustomFieldType;
  options: string;
  formula: string;
  required: boolean;
  hidden: boolean;
  pipeline_id: string;
};
const EMPTY: FormState = { label: "", key: "", type: "text", options: "", formula: "", required: false, hidden: false, pipeline_id: "" };

function FieldDialog({ open, onOpenChange, entity, field, fields, meta }: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  entity: CustomEntity;
  field: CustomField | null;
  fields: CustomField[];
  meta?: Meta;
}) {
  const qc = useQueryClient();
  const { data: pipelines } = usePipelines();
  const [f, setF] = useState<FormState>(EMPTY);
  useEffect(() => {
    if (!open) return;
    setF(field ? {
      label: field.label, key: field.key, type: field.type, options: field.options.join("\n"), formula: field.formula ?? "",
      required: field.required, hidden: field.hidden, pipeline_id: field.pipeline_id ?? "",
    } : EMPTY);
  }, [open, field]);
  const save = useMutation({
    mutationFn: () => {
      const options = f.options.split("\n").map((o) => o.trim()).filter(Boolean);
      const common = { label: f.label.trim(), options, formula: f.type === "formula" ? f.formula : null, required: f.required, hidden: f.hidden };
      if (field) {
        return api(`/custom-fields/${field.id}`, {
          method: "PATCH",
          body: { ...common, ...(f.pipeline_id ? { pipeline_id: f.pipeline_id } : { clear_pipeline: true }) },
        });
      }
      return api("/custom-fields", {
        method: "POST",
        body: { ...common, entity, type: f.type, key: f.key.trim() || null, pipeline_id: f.pipeline_id || null },
      });
    },
    onSuccess: () => {
      toast.success(field ? "Campo atualizado." : "Campo criado.");
      qc.invalidateQueries({ queryKey: ["custom-fields"] });
      onOpenChange(false);
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const numeric = [
    ...Object.entries(meta?.builtin_numeric[entity] ?? {}).map(([k, l]) => ({ key: k, label: l })),
    ...fields.filter((x) => (x.type === "number" || x.type === "currency") && x.id !== field?.id).map((x) => ({ key: x.key, label: x.label })),
  ];
  const needsOptions = f.type === "select" || f.type === "multiselect";
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={field ? `Editar campo "${field.label}"` : `Novo campo · ${meta?.entities[entity] ?? ""}`}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={save.isPending} disabled={!f.label.trim() || (needsOptions && !f.options.trim()) || (f.type === "formula" && !f.formula.trim())} onClick={() => save.mutate()}>Guardar</Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nome do campo"><Input autoFocus value={f.label} maxLength={120} onChange={(e) => setF({ ...f, label: e.target.value })} /></Field>
          <Field label="Tipo" hint={field ? "O tipo não pode ser alterado depois de criado." : undefined}>
            <Select value={f.type} disabled={!!field} onChange={(e) => setF({ ...f, type: e.target.value as CustomFieldType })}>
              {Object.entries(meta?.types ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </Select>
          </Field>
          {!field && (
            <Field label="Identificador (opcional)" hint="Gerado a partir do nome. Usado em fórmulas, importações e na API.">
              <Input value={f.key} placeholder="ex.: valor_mensal" maxLength={60} onChange={(e) => setF({ ...f, key: e.target.value.toLowerCase() })} />
            </Field>
          )}
          {entity === "opportunity" && (
            <Field label="Disponível em">
              <Select value={f.pipeline_id} onChange={(e) => setF({ ...f, pipeline_id: e.target.value })}>
                <option value="">Todos os funis</option>
                {pipelines?.map((p) => <option key={p.id} value={p.id}>Só no funil {p.name}</option>)}
              </Select>
            </Field>
          )}
        </div>
        {needsOptions && (
          <Field label="Opções (uma por linha)"><Textarea rows={5} value={f.options} onChange={(e) => setF({ ...f, options: e.target.value })} /></Field>
        )}
        {f.type === "formula" && (
          <div className="space-y-2">
            <Field label="Fórmula" hint="Use + − × ÷ com parênteses e os identificadores abaixo. Divisões por zero ficam sem resultado.">
              <Input value={f.formula} placeholder="ex.: mensalidade * duracao_meses" onChange={(e) => setF({ ...f, formula: e.target.value })} className="font-mono" />
            </Field>
            {numeric.length ? (
              <div className="flex flex-wrap gap-1.5">
                {numeric.map((n) => (
                  <button key={n.key} type="button" className="rounded-full border px-2 py-0.5 font-mono text-xs hover:border-brand" title={n.label}
                    onClick={() => setF({ ...f, formula: `${f.formula}${f.formula && !f.formula.endsWith(" ") ? " " : ""}${n.key}` })}>
                    {n.key}
                  </button>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted">Crie primeiro campos do tipo Número ou Moeda para os usar na fórmula.</p>
            )}
          </div>
        )}
        <div className="flex flex-wrap gap-4 text-sm">
          {f.type !== "formula" && (
            <label className="flex items-center gap-2"><input type="checkbox" className="accent-[#FF6600]" checked={f.required} onChange={(e) => setF({ ...f, required: e.target.checked })} /> Obrigatório ao editar a ficha</label>
          )}
          <label className="flex items-center gap-2"><input type="checkbox" className="accent-[#FF6600]" checked={f.hidden} onChange={(e) => setF({ ...f, hidden: e.target.checked })} /> Oculto nas fichas</label>
        </div>
      </div>
    </Dialog>
  );
}

function Row({ field, meta, pipelineName, onEdit, onToggle, onArchive, canEdit }: {
  field: CustomField;
  meta?: Meta;
  pipelineName?: string;
  onEdit: () => void;
  onToggle: () => void;
  onArchive: () => void;
  canEdit: boolean;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: field.id, disabled: !canEdit });
  return (
    <div ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }}
      className={`flex items-center gap-3 border-t px-3 py-2.5 surface ${isDragging ? "relative z-10 shadow-lg" : ""}`}>
      {canEdit && (
        <button className="cursor-grab text-muted active:cursor-grabbing" aria-label={`Arrastar ${field.label}`} {...attributes} {...listeners}>
          <GripVertical className="h-4 w-4" />
        </button>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {field.label}
          {field.required && <Badge>Obrigatório</Badge>}
          {field.hidden && <Badge className="bg-black/5 text-muted dark:bg-white/10">Oculto</Badge>}
          {pipelineName && <Badge>Funil: {pipelineName}</Badge>}
          {field.is_demo && <Badge className="bg-brand/15 text-brand-600">DEMO</Badge>}
        </div>
        <div className="truncate text-xs text-muted">
          <span className="font-mono">{field.key}</span> · {meta?.types[field.type] ?? field.type}
          {field.options.length > 0 && ` · ${field.options.join(", ")}`}
          {field.formula && <> · <span className="font-mono">= {field.formula}</span></>}
        </div>
      </div>
      {canEdit && (
        <div className="flex gap-1">
          <Button variant="ghost" size="icon" onClick={onToggle} aria-label={field.hidden ? "Mostrar" : "Ocultar"} title={field.hidden ? "Mostrar nas fichas" : "Ocultar nas fichas"}>
            {field.hidden ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
          </Button>
          <Button variant="ghost" size="icon" onClick={onEdit} aria-label="Editar"><Pencil className="h-4 w-4" /></Button>
          <Button variant="ghost" size="icon" onClick={onArchive} aria-label="Arquivar" title="Arquivar (os valores guardados mantêm-se)"><Archive className="h-4 w-4" /></Button>
        </div>
      )}
    </div>
  );
}

function CustomFieldsInner() {
  const { isAdmin } = useSession();
  const qc = useQueryClient();
  const [entity, setEntity] = useState<CustomEntity>("contact");
  const [dialog, setDialog] = useState<{ open: boolean; field: CustomField | null }>({ open: false, field: null });
  const { data: meta } = useQuery({ queryKey: ["custom-fields-meta"], queryFn: () => api<Meta>("/custom-fields/meta"), staleTime: Infinity });
  const { data: all, isLoading } = useCustomFields(entity, true);
  const { data: pipelines } = usePipelines();
  const active = (all ?? []).filter((f) => !f.archived);
  const archived = (all ?? []).filter((f) => f.archived);
  const [items, setItems] = useState<CustomField[]>([]);
  useEffect(() => setItems(active), [all]); // eslint-disable-line react-hooks/exhaustive-deps
  const sensors = useSensors(useSensor(PointerSensor), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const refresh = () => qc.invalidateQueries({ queryKey: ["custom-fields"] });
  const err = (e: ApiError) => toast.error(e.message);

  const reorder = useMutation({
    mutationFn: (ids: string[]) => api("/custom-fields/reorder", { method: "POST", body: { entity, field_ids: ids } }),
    onSuccess: refresh,
    onError: (e: ApiError) => { err(e); refresh(); },
  });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) => api(`/custom-fields/${id}`, { method: "PATCH", body }),
    onSuccess: refresh,
    onError: err,
  });
  const archive = useMutation({
    mutationFn: ({ id, restore }: { id: string; restore?: boolean }) => api(`/custom-fields/${id}/${restore ? "restore" : "archive"}`, { method: "POST" }),
    onSuccess: (_r, v) => { toast.success(v.restore ? "Campo restaurado." : "Campo arquivado."); refresh(); },
    onError: err,
  });
  const onEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const next = arrayMove(items, items.findIndex((x) => x.id === e.active.id), items.findIndex((x) => x.id === e.over!.id));
    setItems(next);
    reorder.mutate(next.map((x) => x.id));
  };
  const pipelineName = (id: string | null) => (id ? pipelines?.find((p) => p.id === id)?.name ?? "—" : undefined);

  return (
    <div>
      <PageHeader
        title="Campos personalizados"
        subtitle="Campos próprios desta empresa para contactos, empresas e oportunidades. Arraste para ordenar como aparecem nas fichas."
        actions={isAdmin && <Button onClick={() => setDialog({ open: true, field: null })}><Plus className="h-4 w-4" /> Novo campo</Button>}
      />
      <div className="mb-3">
        <Tabs<CustomEntity>
          value={entity}
          onChange={setEntity}
          tabs={(Object.entries(meta?.entities ?? { contact: "Contactos", company: "Empresas", opportunity: "Oportunidades" }) as [CustomEntity, string][]).map(([k, l]) => ({ key: k, label: l }))}
        />
      </div>
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="p-8"><Spinner /></div>
        ) : items.length === 0 ? (
          <Empty title="Sem campos personalizados" icon={<ListPlus className="h-8 w-8" />}>
            {isAdmin ? "Crie campos de texto, número, moeda, data, lista, seleção múltipla, checkbox, URL ou fórmula." : "Ainda não foram definidos campos."}
          </Empty>
        ) : (
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onEnd}>
            <SortableContext items={items.map((x) => x.id)} strategy={verticalListSortingStrategy}>
              <div className="-mt-px">
                {items.map((f) => (
                  <Row key={f.id} field={f} meta={meta} pipelineName={pipelineName(f.pipeline_id)} canEdit={isAdmin}
                    onEdit={() => setDialog({ open: true, field: f })}
                    onToggle={() => patch.mutate({ id: f.id, body: { hidden: !f.hidden } })}
                    onArchive={() => window.confirm(`Arquivar o campo "${f.label}"? Os valores já guardados mantêm-se e voltam a aparecer se o restaurar.`) && archive.mutate({ id: f.id })} />
                ))}
              </div>
            </SortableContext>
          </DndContext>
        )}
      </Card>
      {archived.length > 0 && (
        <div className="mt-6">
          <h3 className="mb-2 text-sm font-semibold text-muted">Arquivados</h3>
          <Card className="divide-y">
            {archived.map((f) => (
              <div key={f.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <span className="flex-1">{f.label} <span className="font-mono text-xs text-muted">{f.key}</span></span>
                {isAdmin && <Button variant="ghost" size="sm" onClick={() => archive.mutate({ id: f.id, restore: true })}><RotateCcw className="h-4 w-4" /> Restaurar</Button>}
              </div>
            ))}
          </Card>
        </div>
      )}
      <p className="mt-4 text-xs text-muted">O tipo "Ficheiros" fica disponível com o módulo de Documentos (Fase 3), que inclui armazenamento seguro de anexos.</p>
      <FieldDialog open={dialog.open} onOpenChange={(o) => setDialog({ open: o, field: o ? dialog.field : null })} entity={entity} field={dialog.field} fields={active} meta={meta} />
    </div>
  );
}

export default function CustomFieldsPage() {
  return (
    <RequireTenant>
      <CustomFieldsInner />
    </RequireTenant>
  );
}
