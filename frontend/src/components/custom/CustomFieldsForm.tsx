import { useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Paperclip, X } from "lucide-react";
import { toast } from "sonner";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtEUR, fmtNum } from "@/lib/format";
import type { CustomField, CustomValue, CustomValues, DxDocument } from "@/lib/types";
import { type DocTarget, openDocument, uploadDocument, useDocMeta } from "@/components/documents/DocumentsPanel";

const MAX_FILES = 10;

/** Campo «Ficheiros»: guarda ids de documentos carregados para o registo (contacto, empresa ou oportunidade). */
function FileFieldControl({ value, onChange, disabled, target }: {
  value: CustomValue | undefined;
  onChange: (v: CustomValue) => void;
  disabled?: boolean;
  target?: DocTarget;
}) {
  const ids = Array.isArray(value) ? value : [];
  const qc = useQueryClient();
  const { data: meta } = useDocMeta();
  const input = useRef<HTMLInputElement>(null);
  const { data: docs } = useQuery({
    queryKey: ["documents", { ids: ids.join(",") }],
    queryFn: () => api<DxDocument[]>("/documents", { query: { ids: ids.join(",") } }),
    enabled: ids.length > 0,
  });
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const out: string[] = [];
      for (const f of files) out.push((await uploadDocument(f, target!)).id);
      return out;
    },
    onSuccess: (newIds) => {
      onChange([...ids, ...newIds].slice(0, MAX_FILES));
      qc.invalidateQueries({ queryKey: ["documents"] });
      toast.success("Ficheiro carregado. Guarde o registo para manter a alteração.");
    },
    onError: (e: ApiError) => toast.error(e.message),
    onSettled: () => { if (input.current) input.current.value = ""; },
  });
  if (!target) return <div className="flex h-10 items-center text-xs text-muted">Guarde o registo para anexar ficheiros.</div>;
  const byId = new Map((docs ?? []).map((d) => [d.id, d]));
  return (
    <div className="space-y-1.5 rounded-lg border p-2">
      {ids.length === 0 && <div className="text-xs text-muted">Sem ficheiros.</div>}
      {ids.map((id) => {
        const d = byId.get(id);
        return (
          <div key={id} className="flex items-center gap-2 text-sm">
            <Paperclip className="h-3.5 w-3.5 shrink-0 text-muted" />
            {d ? (
              <button type="button" className="truncate text-left hover:text-brand" onClick={() => openDocument(d)}>{d.filename}</button>
            ) : (
              <span className="truncate text-muted">{docs ? "Documento indisponível" : "…"}</span>
            )}
            {!disabled && (
              <button type="button" className="ml-auto text-muted hover:text-red-600" aria-label="Retirar ficheiro do campo"
                onClick={() => onChange(ids.filter((x) => x !== id))}><X className="h-3.5 w-3.5" /></button>
            )}
          </div>
        );
      })}
      {!disabled && ids.length < MAX_FILES && (
        <>
          <input ref={input} type="file" multiple hidden accept={meta?.extensions.map((e) => `.${e}`).join(",")}
            onChange={(e) => e.target.files?.length && upload.mutate(Array.from(e.target.files).slice(0, MAX_FILES - ids.length))} />
          <Button type="button" size="sm" variant="outline" loading={upload.isPending} onClick={() => input.current?.click()}>
            <Paperclip className="h-4 w-4" /> Anexar
          </Button>
        </>
      )}
    </div>
  );
}

/** Valor apresentado em leitura (tabelas, fichas). */
export function formatCustom(f: CustomField, v: CustomValue | undefined): string {
  if (v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) return "—";
  switch (f.type) {
    case "currency":
      return fmtEUR(Number(v), true);
    case "number":
    case "formula":
      return fmtNum(Number(v));
    case "date":
      return fmtDate(String(v));
    case "checkbox":
      return v ? "Sim" : "Não";
    case "multiselect":
      return (v as string[]).join(", ");
    case "file": {
      const n = Array.isArray(v) ? v.length : 1;
      return n === 1 ? "1 ficheiro" : `${n} ficheiros`;
    }
    default:
      return String(v);
  }
}

/** Formulário dos campos personalizados visíveis. As fórmulas aparecem só em leitura. */
export function CustomFieldsForm({
  fields,
  values,
  onChange,
  disabled,
  errors,
  docTarget,
}: {
  fields: CustomField[];
  values: CustomValues;
  onChange: (key: string, value: CustomValue) => void;
  disabled?: boolean;
  errors?: Record<string, string>;
  /** Registo a que os ficheiros carregados ficam associados; sem ele, o campo «Ficheiros» pede para guardar primeiro. */
  docTarget?: DocTarget;
}) {
  const visible = fields.filter((f) => !f.hidden && !f.archived);
  if (!visible.length) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {visible.map((f) => {
        const v = values[f.key];
        const lbl = `${f.label}${f.required ? " *" : ""}`;
        const err = errors?.[f.key];
        let control;
        switch (f.type) {
          case "textarea":
            control = <Textarea rows={3} value={(v as string) ?? ""} disabled={disabled} onChange={(e) => onChange(f.key, e.target.value)} />;
            break;
          case "number":
          case "currency":
            control = (
              <Input type="number" step={f.type === "currency" ? "0.01" : "any"} value={v === null || v === undefined ? "" : String(v)} disabled={disabled}
                onChange={(e) => onChange(f.key, e.target.value === "" ? null : Number(e.target.value))} />
            );
            break;
          case "date":
            control = <Input type="date" value={(v as string) ?? ""} disabled={disabled} onChange={(e) => onChange(f.key, e.target.value || null)} />;
            break;
          case "url":
            control = <Input type="url" placeholder="https://" value={(v as string) ?? ""} disabled={disabled} onChange={(e) => onChange(f.key, e.target.value)} />;
            break;
          case "select":
            control = (
              <Select value={(v as string) ?? ""} disabled={disabled} onChange={(e) => onChange(f.key, e.target.value || null)}>
                <option value="">—</option>
                {f.options.map((o) => <option key={o} value={o}>{o}</option>)}
              </Select>
            );
            break;
          case "multiselect": {
            const arr = Array.isArray(v) ? v : [];
            control = (
              <div className="flex flex-wrap gap-1.5 rounded-lg border p-2">
                {f.options.map((o) => {
                  const on = arr.includes(o);
                  return (
                    <button key={o} type="button" disabled={disabled}
                      onClick={() => onChange(f.key, on ? arr.filter((x) => x !== o) : [...arr, o])}
                      className={`rounded-full border px-2.5 py-0.5 text-xs ${on ? "border-brand bg-brand text-white" : "text-muted hover:border-brand"}`}
                      aria-pressed={on}>
                      {o}
                    </button>
                  );
                })}
              </div>
            );
            break;
          }
          case "checkbox":
            control = (
              <label className="flex h-10 items-center gap-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-[#FF6600]" checked={!!v} disabled={disabled} onChange={(e) => onChange(f.key, e.target.checked)} />
                {v ? "Sim" : "Não"}
              </label>
            );
            break;
          case "file":
            control = <FileFieldControl value={v} disabled={disabled} target={docTarget} onChange={(nv) => onChange(f.key, nv)} />;
            break;
          case "formula":
            control = <div className="flex h-10 items-center rounded-lg surface-2 px-3 text-sm" title={f.formula ?? ""}>{formatCustom(f, v)}</div>;
            break;
          default:
            control = <Input value={(v as string) ?? ""} disabled={disabled} maxLength={255} onChange={(e) => onChange(f.key, e.target.value)} />;
        }
        const errNode = err && <span className="block text-xs text-red-600" role="alert">{err}</span>;
        if (f.type === "multiselect" || f.type === "file") {
          // Não usar <label> à volta de botões: um clique no rótulo ativaria a primeira opção.
          return (
            <div key={f.id} className="space-y-1.5 sm:col-span-2" role="group" aria-label={f.label}>
              <span className="text-xs font-medium text-muted">{lbl}</span>
              {control}
              {errNode}
            </div>
          );
        }
        return (
          <Field key={f.id} label={lbl} hint={f.type === "formula" ? `Calculado: ${f.formula}` : undefined}
            className={f.type === "textarea" ? "sm:col-span-2" : undefined}>
            {control}
            {errNode}
          </Field>
        );
      })}
    </div>
  );
}

/** Só os valores editáveis (exclui fórmulas) para enviar à API. */
export function editableValues(fields: CustomField[], values: CustomValues): CustomValues {
  const out: CustomValues = {};
  for (const f of fields) {
    if (f.type === "formula" || f.archived) continue;
    if (f.hidden && !(f.key in values)) continue;
    const v = values[f.key];
    out[f.key] = v === "" || v === undefined ? null : v;
  }
  return out;
}

/** Extrai mensagens por campo de um erro 422 da API. */
export function fieldErrors(detail: unknown): Record<string, string> | undefined {
  const d = detail as { field_errors?: Record<string, string> } | undefined;
  return d?.field_errors;
}
