import { Field, Input, Select, Textarea } from "@/components/ui";
import { fmtDate, fmtEUR, fmtNum } from "@/lib/format";
import type { CustomField, CustomValue, CustomValues } from "@/lib/types";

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
}: {
  fields: CustomField[];
  values: CustomValues;
  onChange: (key: string, value: CustomValue) => void;
  disabled?: boolean;
  errors?: Record<string, string>;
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
          case "formula":
            control = <div className="flex h-10 items-center rounded-lg surface-2 px-3 text-sm" title={f.formula ?? ""}>{formatCustom(f, v)}</div>;
            break;
          default:
            control = <Input value={(v as string) ?? ""} disabled={disabled} maxLength={255} onChange={(e) => onChange(f.key, e.target.value)} />;
        }
        const errNode = err && <span className="block text-xs text-red-600" role="alert">{err}</span>;
        if (f.type === "multiselect") {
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
