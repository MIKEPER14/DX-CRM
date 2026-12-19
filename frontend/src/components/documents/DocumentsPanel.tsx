import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Eye, FileText, Files, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Empty, Select, Spinner } from "@/components/ui";
import { api, ApiError, apiDownload, apiUpload, headersFor } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { DxDocument } from "@/lib/types";
import { useSession } from "@/state/session";

export interface DocTarget {
  contact_id?: string | null;
  company_id?: string | null;
  opportunity_id?: string | null;
}

export const fmtSize = (n: number) =>
  n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;

export function useDocMeta() {
  return useQuery({
    queryKey: ["doc-meta"],
    queryFn: () => api<{ categories: string[]; max_mb: number; extensions: string[] }>("/documents/categories"),
    staleTime: Infinity,
  });
}

export async function uploadDocument(file: File, target: DocTarget, category?: string | null) {
  const fd = new FormData();
  fd.append("file", file);
  for (const [k, v] of Object.entries(target)) if (v) fd.append(k, v);
  if (category) fd.append("category", category);
  return apiUpload<DxDocument>("/documents", fd);
}

/** Abre PDF/imagem num separador (descarregado com a sessão e a empresa ativa). */
export async function openDocument(d: DxDocument) {
  const w = window.open("", "_blank");
  try {
    const res = await fetch(`/api/v1/documents/${d.id}/download?inline=true`, { headers: headersFor(), credentials: "same-origin" });
    if (!res.ok) throw new Error();
    const url = URL.createObjectURL(await res.blob());
    if (w) w.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch {
    w?.close();
    toast.error("Não foi possível abrir o documento.");
  }
}

const PREVIEWABLE = ["application/pdf", "image/png", "image/jpeg", "image/webp"];

/** Lista e carregamento de documentos de um contacto, empresa ou oportunidade. */
export function DocumentsPanel({ target, query, opportunities }: {
  target: DocTarget;
  query: Record<string, string>;
  opportunities?: { id: string; title: string }[];
}) {
  const { canWrite, isAdmin, me } = useSession();
  const qc = useQueryClient();
  const { data: meta } = useDocMeta();
  const key = ["documents", query];
  const { data, isLoading } = useQuery({ queryKey: key, queryFn: () => api<DxDocument[]>("/documents", { query }) });
  const [category, setCategory] = useState("");
  const [oppId, setOppId] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      for (const f of files) await uploadDocument(f, { ...target, ...(oppId ? { opportunity_id: oppId } : {}) }, category || null);
      return files.length;
    },
    onSuccess: (n) => {
      toast.success(n === 1 ? "Documento carregado." : `${n} documentos carregados.`);
      qc.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
    onSettled: () => { if (input.current) input.current.value = ""; },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Documento eliminado.");
      qc.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  return (
    <div className="space-y-3">
      {canWrite && (
        <div className="flex flex-wrap items-end gap-2 rounded-xl border p-3">
          <label className="flex flex-col text-xs text-muted">
            Categoria
            <Select className="mt-1 h-9 w-40" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Sem categoria</option>
              {meta?.categories.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </label>
          {opportunities && opportunities.length > 0 && (
            <label className="flex flex-col text-xs text-muted">
              Oportunidade
              <Select className="mt-1 h-9 w-56" value={oppId} onChange={(e) => setOppId(e.target.value)}>
                <option value="">Só o contacto</option>
                {opportunities.map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
              </Select>
            </label>
          )}
          <input ref={input} type="file" multiple hidden accept={meta?.extensions.map((e) => `.${e}`).join(",")}
            onChange={(e) => e.target.files?.length && upload.mutate(Array.from(e.target.files))} />
          <Button size="sm" loading={upload.isPending} onClick={() => input.current?.click()}><Upload className="h-4 w-4" /> Carregar ficheiros</Button>
          <span className="text-xs text-muted">Até {meta?.max_mb ?? 15} MB · {meta?.extensions.join(", ")}</span>
        </div>
      )}
      {isLoading ? <Spinner /> : !data?.length ? (
        <Empty title="Sem documentos" icon={<Files className="h-8 w-8" />}>Contratos, briefings e outros ficheiros deste registo aparecem aqui.</Empty>
      ) : (
        <ul className="divide-y rounded-xl border">
          {data.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-3 py-2.5 text-sm">
              <FileText className="h-5 w-5 shrink-0 text-brand" />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{d.filename}</div>
                <div className="text-xs text-muted">
                  {fmtSize(d.size)} · {fmtDateTime(d.created_at)}{d.uploaded_by_name ? ` · ${d.uploaded_by_name}` : ""}
                  {d.opportunity_id && opportunities?.find((o) => o.id === d.opportunity_id) ? ` · ${opportunities.find((o) => o.id === d.opportunity_id)!.title}` : ""}
                </div>
              </div>
              {d.category && <Badge>{d.category}</Badge>}
              {PREVIEWABLE.includes(d.content_type) && (
                <Button size="icon" variant="ghost" onClick={() => openDocument(d)} aria-label={`Abrir ${d.filename}`}><Eye className="h-4 w-4" /></Button>
              )}
              <Button size="icon" variant="ghost" onClick={() => apiDownload(`/documents/${d.id}/download`).catch((e: ApiError) => toast.error(e.message))} aria-label={`Descarregar ${d.filename}`}><Download className="h-4 w-4" /></Button>
              {canWrite && (isAdmin || d.uploaded_by === me?.id) && (
                <Button size="icon" variant="ghost" className="text-red-600" loading={remove.isPending && remove.variables === d.id}
                  onClick={() => { if (window.confirm(`Eliminar «${d.filename}»?`)) remove.mutate(d.id); }} aria-label={`Eliminar ${d.filename}`}><Trash2 className="h-4 w-4" /></Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
