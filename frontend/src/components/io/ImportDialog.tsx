import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import { toast } from "sonner";
import { Button, Dialog, Field, Input, Select } from "@/components/ui";
import { apiUpload, ApiError } from "@/lib/api";
import { fmtNum } from "@/lib/format";
import { usePipelines } from "@/lib/hooks";

interface Preview {
  headers: string[];
  rows: string[][];
  total_rows: number;
  suggested_mapping: Record<string, string>;
  targets: Record<string, string>;
}
interface Result {
  total: number;
  created: number;
  updated: number;
  opportunities_created: number;
  errors: { row: number; message: string }[];
  warnings: { row: number; message: string }[];
  dry_run: boolean;
}

/** Importação de contactos a partir de CSV ou Excel: pré-visualização, mapeamento, simulação e gravação. */
export function ImportDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const { data: pipelines } = usePipelines();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [pipelineId, setPipelineId] = useState("");
  const [stageId, setStageId] = useState("");
  const [tags, setTags] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);

  const reset = () => {
    setFile(null);
    setPreview(null);
    setMapping({});
    setResult(null);
    setPipelineId("");
    setStageId("");
    setTags("");
  };
  const close = (o: boolean) => {
    if (!o) reset();
    onOpenChange(o);
  };

  const loadPreview = async (f: File) => {
    setFile(f);
    setResult(null);
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", f);
      const p = await apiUpload<Preview>("/import/contacts/preview", fd);
      setPreview(p);
      setMapping(p.suggested_mapping);
    } catch (e) {
      toast.error((e as ApiError).message);
      setFile(null);
    } finally {
      setBusy(false);
    }
  };

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("mapping", JSON.stringify(Object.fromEntries(Object.entries(mapping).filter(([, v]) => v))));
      fd.append("dry_run", String(dryRun));
      if (pipelineId) fd.append("pipeline_id", pipelineId);
      if (pipelineId && stageId) fd.append("stage_id", stageId);
      if (tags.trim()) fd.append("tags", tags);
      const r = await apiUpload<Result>("/import/contacts", fd);
      setResult(r);
      if (!dryRun) {
        toast.success(`Importação concluída: ${r.created} criado(s), ${r.updated} atualizado(s).`);
        qc.invalidateQueries({ queryKey: ["contacts"] });
        qc.invalidateQueries({ queryKey: ["leads"] });
        qc.invalidateQueries({ queryKey: ["companies"] });
        qc.invalidateQueries({ queryKey: ["board"] });
      }
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const used = new Set(Object.values(mapping).filter(Boolean));
  const hasKey = used.has("email") || used.has("phone");
  const stages = pipelines?.find((p) => p.id === pipelineId)?.stages ?? [];

  return (
    <Dialog
      open={open}
      onOpenChange={close}
      wide
      title="Importar contactos"
      description="Ficheiros .csv (separador ; ou ,) ou .xlsx, até 5 MB e 5000 linhas. A primeira linha tem de ter os nomes das colunas."
      footer={
        preview && (
          <>
            <Button variant="ghost" onClick={() => close(false)}>{result && !result.dry_run ? "Fechar" : "Cancelar"}</Button>
            {!(result && !result.dry_run) && (
              <>
                <Button variant="outline" loading={busy} disabled={!hasKey} onClick={() => run(true)}>Simular importação</Button>
                <Button loading={busy} disabled={!hasKey || !result?.dry_run} title={!result?.dry_run ? "Simule primeiro a importação" : undefined} onClick={() => run(false)}>
                  <Upload className="h-4 w-4" /> Importar {result?.dry_run ? fmtNum(result.created + result.updated) : ""} registo(s)
                </Button>
              </>
            )}
          </>
        )
      }
    >
      {!preview ? (
        <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed p-8 text-center text-sm text-muted hover:border-brand">
          <FileSpreadsheet className="h-8 w-8" />
          {busy ? "A ler o ficheiro…" : "Clique para escolher um ficheiro CSV ou Excel"}
          <input type="file" accept=".csv,.txt,.xlsx" className="sr-only" disabled={busy} onChange={(e) => e.target.files?.[0] && loadPreview(e.target.files[0])} />
        </label>
      ) : (
        <div className="space-y-4">
          <div className="text-sm"><b>{file?.name}</b> · {fmtNum(preview.total_rows)} linha(s) de dados</div>
          <div className="overflow-hidden rounded-xl border">
            <table className="w-full text-sm">
              <thead className="surface-2 text-left text-xs text-muted">
                <tr><th className="px-3 py-2">Coluna do ficheiro</th><th className="px-3 py-2">Exemplo</th><th className="px-3 py-2">Campo no CRM</th></tr>
              </thead>
              <tbody>
                {preview.headers.map((h, i) => (
                  <tr key={h} className="border-t">
                    <td className="px-3 py-1.5 font-medium">{h}</td>
                    <td className="max-w-48 truncate px-3 py-1.5 text-xs text-muted">{preview.rows.find((r) => r[i])?.[i] ?? "—"}</td>
                    <td className="px-3 py-1.5">
                      <Select className="h-8" value={mapping[h] ?? ""} aria-label={`Destino de ${h}`}
                        onChange={(e) => { setMapping({ ...mapping, [h]: e.target.value }); setResult(null); }}>
                        <option value="">Ignorar</option>
                        {Object.entries(preview.targets).map(([k, lbl]) => (
                          <option key={k} value={k} disabled={used.has(k) && mapping[h] !== k}>{lbl}</option>
                        ))}
                      </Select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!hasKey && <p className="text-sm text-red-600">Associe pelo menos a coluna de email ou de telefone (os contactos são deduplicados por estes campos).</p>}
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Criar também lead e oportunidade no funil" hint="Opcional. Sem funil, só são criados ou completados contactos.">
              <Select value={pipelineId} onChange={(e) => { setPipelineId(e.target.value); setStageId(""); setResult(null); }}>
                <option value="">Não criar oportunidades</option>
                {pipelines?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Coluna de entrada">
              <Select value={stageId} disabled={!pipelineId} onChange={(e) => { setStageId(e.target.value); setResult(null); }}>
                <option value="">Primeira coluna</option>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            </Field>
            <Field label="Tags a adicionar"><Input value={tags} placeholder="ex.: feira-2026" onChange={(e) => { setTags(e.target.value); setResult(null); }} /></Field>
          </div>
          {result && (
            <div className={`rounded-xl border p-4 text-sm ${result.errors.length ? "border-amber-300" : "border-green-300"}`}>
              <div className="mb-2 flex items-center gap-2 font-medium">
                {result.errors.length ? <AlertTriangle className="h-4 w-4 text-amber-600" /> : <CheckCircle2 className="h-4 w-4 text-green-600" />}
                {result.dry_run ? "Simulação (nada foi gravado)" : "Importação concluída"}
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div>Novos contactos: <b>{result.created}</b></div>
                <div>Atualizados: <b>{result.updated}</b></div>
                <div>Oportunidades: <b>{result.opportunities_created}</b></div>
                <div>Com erro: <b>{result.errors.length}</b></div>
              </div>
              <p className="mt-2 text-xs text-muted">Contactos existentes (mesmo email ou telefone) só têm os campos vazios completados; nada é substituído.</p>
              {(result.errors.length > 0 || result.warnings.length > 0) && (
                <ul className="mt-2 max-h-40 space-y-0.5 overflow-y-auto text-xs">
                  {result.errors.map((e, i) => <li key={`e${i}`} className="text-red-600">Linha {e.row}: {e.message}</li>)}
                  {result.warnings.map((w, i) => <li key={`w${i}`} className="text-amber-700">Linha {w.row}: {w.message}</li>)}
                </ul>
              )}
            </div>
          )}
          {!result && <Button variant="ghost" size="sm" onClick={reset}>Escolher outro ficheiro</Button>}
        </div>
      )}
    </Dialog>
  );
}
