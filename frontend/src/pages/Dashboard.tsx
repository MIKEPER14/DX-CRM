import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, rectSortingStrategy, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Check, GripVertical, LayoutGrid, Plus, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button, Dialog, Field, Input, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, PageHeader, Select } from "@/components/ui";
import { DEFAULT_LAYOUT, WIDGETS, type Charts, type Summary } from "@/components/dashboard/widgets";
import { api, ApiError } from "@/lib/api";
import { LEAD_STATUS, SOURCE_LABELS, fmtDate, label } from "@/lib/format";
import { useFacets, useLeadFacets, usePipelines } from "@/lib/hooks";
import { PERIOD_LABELS, periodRange, type PeriodKey } from "@/lib/periods";
import { cn } from "@/lib/utils";
import { useSession } from "@/state/session";

type Item = { id: string; w: number };
interface Layout {
  id: string;
  name: string;
  layout: Item[];
  is_default: boolean;
}

const span = (w: number) => (w >= 3 ? "lg:col-span-3" : w === 2 ? "lg:col-span-2" : "lg:col-span-1");

function SortableWidget({ item, editing, children, onRemove, onResize }: { item: Item; editing: boolean; children: React.ReactNode; onRemove: () => void; onResize: (w: number) => void }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: item.id, disabled: !editing });
  return (
    <div ref={setNodeRef} style={{ transform: CSS.Translate.toString(transform), transition }} className={cn("relative min-w-0", span(item.w), isDragging && "z-10 opacity-80")}>
      {editing && (
        <div className="absolute -top-3 right-3 z-10 flex items-center gap-1 rounded-lg border surface px-1 py-0.5 shadow-md">
          <button {...attributes} {...listeners} className="cursor-grab rounded p-1 hover:bg-black/5" aria-label="Arrastar widget"><GripVertical className="h-4 w-4" /></button>
          {[1, 2, 3].map((w) => (
            <button key={w} onClick={() => onResize(w)} className={cn("rounded px-1.5 text-xs", item.w === w ? "bg-brand text-white" : "hover:bg-black/5")} aria-label={`Largura ${w}/3`}>
              {w}/3
            </button>
          ))}
          <button onClick={onRemove} className="rounded p-1 text-red-600 hover:bg-red-50" aria-label="Remover widget"><X className="h-4 w-4" /></button>
        </div>
      )}
      <div className={cn(editing && "pointer-events-none select-none rounded-xl ring-2 ring-dashed ring-brand/30")}>{children}</div>
    </div>
  );
}

export default function DashboardPage() {
  const { tenantId, tenant, isStaff } = useSession();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [period, setPeriod] = useState<PeriodKey>("30d");
  const [custom, setCustom] = useState(periodRange("30d"));
  const [compare, setCompare] = useState<"previous" | "yoy" | "none">("previous");
  const [flt, setFlt] = useState({ source: "", campaign: "", owner_id: "", pipeline_id: "", platform: "", status: "" });
  const range = period === "custom" ? custom : periodRange(period);
  const { data: facets } = useFacets();
  const { data: leadFacets } = useLeadFacets();
  const { data: pipelines } = usePipelines();

  const query = { date_from: range.from, date_to: range.to, ...flt };
  const { data: summary, isFetching: f1 } = useQuery({
    queryKey: ["summary", tenantId, query, compare],
    queryFn: () => api<Summary>("/dashboard/summary", { query: { ...query, compare } }),
    placeholderData: (p) => p,
  });
  const { data: charts, isFetching: f2 } = useQuery({
    queryKey: ["charts", tenantId, query],
    queryFn: () => api<Charts>("/dashboard/charts", { query }),
    placeholderData: (p) => p,
  });

  // Layouts personalizados
  const { data: layouts } = useQuery({ queryKey: ["layouts"], queryFn: () => api<Layout[]>("/dashboard/layouts") });
  const [activeId, setActiveId] = useState<string | null>(null);
  const active = layouts?.find((l) => l.id === activeId) ?? layouts?.find((l) => l.is_default) ?? layouts?.[0];
  const [items, setItems] = useState<Item[]>(DEFAULT_LAYOUT);
  const [editing, setEditing] = useState(false);
  const [nameDialog, setNameDialog] = useState<{ mode: "create" | "rename"; name: string } | null>(null);
  useEffect(() => {
    if (!editing) setItems(active?.layout?.length ? active.layout.filter((i) => WIDGETS[i.id]) : DEFAULT_LAYOUT);
  }, [active, editing]);

  const saveLayout = useMutation({
    mutationFn: async (p: { name?: string; layout: Item[]; create?: boolean }) => {
      if (p.create || !active)
        return api<Layout>("/dashboard/layouts", { method: "POST", body: { name: p.name ?? "Dashboard principal", layout: p.layout, is_default: !layouts?.length } });
      return api<Layout>(`/dashboard/layouts/${active.id}`, { method: "PUT", body: { name: p.name ?? active.name, layout: p.layout, is_default: active.is_default } });
    },
    onSuccess: (l) => {
      qc.invalidateQueries({ queryKey: ["layouts"] });
      setActiveId(l.id);
      setEditing(false);
      setNameDialog(null);
      toast.success("Dashboard guardado.");
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  const removeLayout = useMutation({
    mutationFn: (id: string) => api(`/dashboard/layouts/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setActiveId(null);
      qc.invalidateQueries({ queryKey: ["layouts"] });
      toast.success("Dashboard eliminado.");
    },
  });

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const onEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    setItems((it) => arrayMove(it, it.findIndex((x) => x.id === e.active.id), it.findIndex((x) => x.id === e.over!.id)));
  };
  const available = useMemo(() => Object.keys(WIDGETS).filter((k) => !items.some((i) => i.id === k)), [items]);

  const drill = (path: string, params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    nav(qs ? `${path}?${qs}` : path);
  };
  const ctx = { summary, charts, drill };

  return (
    <div>
      <PageHeader
        title={tenant ? `Dashboard · ${tenant.name}` : isStaff ? "Dashboard · Todas as empresas" : "Dashboard"}
        subtitle={<>Período {fmtDate(range.from)} – {fmtDate(range.to)}{(f1 || f2) && " · a atualizar…"}</>}
        actions={
          editing ? (
            <>
              <Menu>
                <MenuTrigger asChild><Button variant="outline" disabled={!available.length}><Plus className="h-4 w-4" /> Adicionar widget</Button></MenuTrigger>
                <MenuContent>
                  {available.map((k) => <MenuItem key={k} onSelect={() => setItems([...items, { id: k, w: WIDGETS[k].defaultW }])}>{WIDGETS[k].title}</MenuItem>)}
                </MenuContent>
              </Menu>
              <Button variant="ghost" onClick={() => setEditing(false)}>Cancelar</Button>
              <Button loading={saveLayout.isPending} onClick={() => saveLayout.mutate({ layout: items })}><Check className="h-4 w-4" /> Guardar layout</Button>
            </>
          ) : (
            <>
              {layouts && layouts.length > 0 && (
                <Select value={active?.id} onChange={(e) => setActiveId(e.target.value)} className="w-48" aria-label="Dashboard">
                  {layouts.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                </Select>
              )}
              <Menu>
                <MenuTrigger asChild><Button variant="outline"><LayoutGrid className="h-4 w-4" /> Personalizar</Button></MenuTrigger>
                <MenuContent>
                  <MenuItem onSelect={() => setEditing(true)}>Editar widgets e ordem</MenuItem>
                  <MenuItem onSelect={() => setNameDialog({ mode: "create", name: "" })}>Novo dashboard</MenuItem>
                  {active && <MenuItem onSelect={() => setNameDialog({ mode: "rename", name: active.name })}>Renomear</MenuItem>}
                  {active && layouts && layouts.length > 1 && (
                    <>
                      <MenuSeparator />
                      <MenuItem danger onSelect={() => removeLayout.mutate(active.id)}><Trash2 className="h-4 w-4" /> Eliminar este dashboard</MenuItem>
                    </>
                  )}
                </MenuContent>
              </Menu>
            </>
          )
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Select value={period} onChange={(e) => setPeriod(e.target.value as PeriodKey)} className="h-9 w-auto max-w-60" aria-label="Período">
          {Object.entries(PERIOD_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        {period === "custom" && (
          <>
            <Input type="date" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Data inicial" />
            <Input type="date" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Data final" />
          </>
        )}
        <Select value={compare} onChange={(e) => setCompare(e.target.value as typeof compare)} className="h-9 w-auto max-w-60" aria-label="Comparação">
          <option value="previous">Comparar com período anterior</option>
          <option value="yoy">Comparar com período homólogo</option>
          <option value="none">Sem comparação</option>
        </Select>
        {tenantId && pipelines && pipelines.length > 1 && (
          <Select value={flt.pipeline_id} onChange={(e) => setFlt({ ...flt, pipeline_id: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Funil">
            <option value="">Todos os funis</option>
            {pipelines.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
        <Select value={flt.source} onChange={(e) => setFlt({ ...flt, source: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Origem">
          <option value="">Todas as origens</option>
          {leadFacets?.sources.map((s) => <option key={s} value={s}>{label(SOURCE_LABELS, s)}</option>)}
        </Select>
        <Select value={flt.campaign} onChange={(e) => setFlt({ ...flt, campaign: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Campanha">
          <option value="">Todas as campanhas</option>
          {facets?.campaigns.map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
        <Select value={flt.platform} onChange={(e) => setFlt({ ...flt, platform: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Plataforma">
          <option value="">Todas as plataformas</option>
          {facets?.platforms.map((s) => <option key={s} value={s}>{label(SOURCE_LABELS, s)}</option>)}
        </Select>
        <Select value={flt.status} onChange={(e) => setFlt({ ...flt, status: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Estado da lead">
          <option value="">Todos os estados da lead</option>
          {Object.entries(LEAD_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
        {facets && facets.owners.length > 0 && (
          <Select value={flt.owner_id} onChange={(e) => setFlt({ ...flt, owner_id: e.target.value })} className="h-9 w-auto max-w-60" aria-label="Comercial">
            <option value="">Todos os comerciais</option>
            {facets.owners.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </Select>
        )}
      </div>

      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onEnd}>
        <SortableContext items={items.map((i) => i.id)} strategy={rectSortingStrategy}>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {items.map((it) => (
              <SortableWidget
                key={it.id}
                item={it}
                editing={editing}
                onRemove={() => setItems(items.filter((x) => x.id !== it.id))}
                onResize={(w) => setItems(items.map((x) => (x.id === it.id ? { ...x, w } : x)))}
              >
                {WIDGETS[it.id].render(ctx)}
              </SortableWidget>
            ))}
          </div>
        </SortableContext>
      </DndContext>

      <Dialog
        open={!!nameDialog}
        onOpenChange={(o) => !o && setNameDialog(null)}
        title={nameDialog?.mode === "create" ? "Novo dashboard" : "Renomear dashboard"}
        footer={
          <>
            <Button variant="ghost" onClick={() => setNameDialog(null)}>Cancelar</Button>
            <Button
              loading={saveLayout.isPending}
              disabled={!nameDialog?.name.trim()}
              onClick={() => nameDialog && saveLayout.mutate(nameDialog.mode === "create" ? { name: nameDialog.name.trim(), layout: DEFAULT_LAYOUT, create: true } : { name: nameDialog.name.trim(), layout: items })}
            >
              Guardar
            </Button>
          </>
        }
      >
        <Field label="Nome"><Input autoFocus value={nameDialog?.name ?? ""} onChange={(e) => nameDialog && setNameDialog({ ...nameDialog, name: e.target.value })} /></Field>
      </Dialog>
    </div>
  );
}
