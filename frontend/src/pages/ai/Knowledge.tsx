import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, FilePlus2, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { AiStatusBanner } from "@/components/ai/ToolResult";
import { RequireTenant } from "@/components/RequireTenant";
import { Badge, Button, Card, Dialog, Empty, Field, Input, PageHeader, Spinner, Textarea } from "@/components/ui";
import { useAiStatus } from "@/lib/ai";
import { api, ApiError, apiUpload } from "@/lib/api";
import { fmtDateTime, fmtNum } from "@/lib/format";
import { useSession } from "@/state/session";

interface Source {
  id: string; title: string; kind: "text" | "file"; filename: string | null; status: "pending" | "indexed" | "error";
  error: string | null; chunk_count: number; characters: number; embed_model: string | null; created_at: string;
  indexed_at: string | null; is_demo: boolean;
}
interface SourceDetail extends Source { preview: string; chunks: { idx: number; text: string }[] }
interface Hit { source_id: string; title: string; chunk: number; text: string; score: number }

const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : "Ocorreu um erro.");
const STATUS: Record<Source["status"], { label: string; cls: string }> = {
  pending: { label: "Por indexar", cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300" },
  indexed: { label: "Indexado", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" },
  error: { label: "Erro", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
};

export default function KnowledgePage() {
  const status = useAiStatus();
  return (
    <div className="space-y-4">
      <PageHeader
        title="Base de Conhecimento"
        subtitle="Documentos da empresa (serviços, preços, perguntas frequentes, políticas) indexados localmente para o assistente e para o agente Rafael. Cada empresa só pesquisa os seus documentos."
      />
      <RequireTenant>
        <AiStatusBanner status={status.data} loading={status.isLoading} />
        <Sources />
        <SearchTest />
      </RequireTenant>
    </div>
  );
}

function Sources() {
  const { tenantId, isAdmin } = useSession();
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [view, setView] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const list = useQuery({
    queryKey: ["kb", tenantId],
    queryFn: () => api<Source[]>("/knowledge"),
    refetchInterval: (q) => ((q.state.data ?? []).some((s) => s.status === "pending") ? 5000 : false),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["kb"] });
  const upload = useMutation({
    mutationFn: (f: File) => {
      const fd = new FormData();
      fd.append("file", f);
      fd.append("title", f.name.replace(/\.[^.]+$/, ""));
      return apiUpload<Source>("/knowledge/upload", fd);
    },
    onSuccess: () => {
      toast.success("Documento carregado. A indexação corre em segundo plano.");
      refresh();
    },
    onError: (e) => toast.error(errMsg(e)),
    onSettled: () => {
      if (fileRef.current) fileRef.current.value = "";
    },
  });
  const reindex = useMutation({
    mutationFn: (id: string) => api(`/knowledge/${id}/reindex`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Marcado para indexar de novo.");
      refresh();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/knowledge/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Documento removido da base de conhecimento.");
      refresh();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Card className="p-0">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b p-3">
        <h3 className="font-semibold">Documentos</h3>
        {isAdmin && (
          <div className="flex gap-2">
            <input
              ref={fileRef}
              type="file"
              hidden
              accept=".pdf,.docx,.txt,.md,.csv"
              onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])}
            />
            <Button variant="outline" size="sm" loading={upload.isPending} onClick={() => fileRef.current?.click()}>
              <Upload className="h-4 w-4" /> Carregar PDF, DOCX ou TXT
            </Button>
            <Button size="sm" onClick={() => setAdding(true)}><FilePlus2 className="h-4 w-4" /> Escrever texto</Button>
          </div>
        )}
      </div>
      {list.isLoading ? (
        <div className="p-6"><Spinner /></div>
      ) : (list.data ?? []).length === 0 ? (
        <Empty title="Ainda não há documentos" icon={<BookOpen className="h-8 w-8" />}>
          <p className="text-sm text-muted">Adicione descrições de serviços, tabelas de preços ou respostas a perguntas frequentes.</p>
        </Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-xs text-muted">
                <th className="px-3 py-2 font-medium">Título</th>
                <th className="px-3 py-2 font-medium">Origem</th>
                <th className="px-3 py-2 font-medium">Estado</th>
                <th className="px-3 py-2 text-right font-medium">Excertos</th>
                <th className="px-3 py-2 font-medium">Indexado em</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {list.data!.map((s) => (
                <tr key={s.id} className="border-b last:border-0">
                  <td className="px-3 py-2">
                    <button className="text-left font-medium hover:underline" onClick={() => setView(s.id)}>{s.title}</button>
                    {s.is_demo && <Badge className="ml-2">DEMONSTRAÇÃO</Badge>}
                    {s.error && <p className="text-xs text-red-600">{s.error}</p>}
                  </td>
                  <td className="px-3 py-2 text-muted">{s.filename ?? "Texto"} · {fmtNum(s.characters)} caracteres</td>
                  <td className="px-3 py-2"><Badge className={STATUS[s.status].cls}>{STATUS[s.status].label}</Badge></td>
                  <td className="px-3 py-2 text-right">{fmtNum(s.chunk_count)}</td>
                  <td className="px-3 py-2 text-muted">{fmtDateTime(s.indexed_at)}</td>
                  <td className="px-3 py-2 text-right">
                    {isAdmin && (
                      <div className="flex justify-end gap-1">
                        <Button size="icon" variant="ghost" aria-label="Indexar de novo" title="Indexar de novo" onClick={() => reindex.mutate(s.id)}>
                          <RefreshCw className="h-4 w-4" />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label="Remover"
                          title="Remover"
                          onClick={() => window.confirm(`Remover «${s.title}» da base de conhecimento?`) && del.mutate(s.id)}
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <AddTextDialog open={adding} onOpenChange={setAdding} onDone={refresh} />
      <SourceDialog id={view} onClose={() => setView(null)} />
    </Card>
  );
}

function AddTextDialog({ open, onOpenChange, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const save = useMutation({
    mutationFn: () => api("/knowledge/text", { method: "POST", body: { title, text } }),
    onSuccess: () => {
      toast.success("Texto guardado. A indexação corre em segundo plano.");
      setTitle("");
      setText("");
      onOpenChange(false);
      onDone();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Novo texto na base de conhecimento"
      wide
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={title.trim().length < 2 || text.trim().length < 10}>Guardar</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Título"><Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} /></Field>
        <Field label="Texto" hint="Não inclua passwords, dados pessoais de clientes nem informação confidencial.">
          <Textarea rows={14} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
      </div>
    </Dialog>
  );
}

function SourceDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const d = useQuery({ queryKey: ["kb-source", id], queryFn: () => api<SourceDetail>(`/knowledge/${id}`), enabled: !!id });
  return (
    <Dialog open={!!id} onOpenChange={(o) => !o && onClose()} title={d.data?.title ?? "Documento"} wide>
      {!d.data ? (
        <Spinner />
      ) : (
        <div className="max-h-[60vh] space-y-3 overflow-y-auto text-sm scroll-thin">
          <p className="text-xs text-muted">{d.data.chunk_count} excertos indexados{d.data.embed_model ? ` com ${d.data.embed_model}` : ""}.</p>
          <pre className="whitespace-pre-wrap rounded-md bg-black/5 p-3 font-sans text-xs dark:bg-white/5">{d.data.preview}</pre>
        </div>
      )}
    </Dialog>
  );
}

function SearchTest() {
  const [q, setQ] = useState("");
  const search = useMutation({
    mutationFn: () => api<{ results: Hit[] }>("/knowledge/search", { method: "POST", body: { query: q, limit: 5 } }),
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Card className="space-y-3 p-4">
      <h3 className="font-semibold">Testar pesquisa</h3>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (q.trim().length >= 2) search.mutate();
        }}
      >
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ex.: Qual é o preço do plano de SEO?" />
        <Button type="submit" loading={search.isPending} disabled={q.trim().length < 2}><Search className="h-4 w-4" /> Pesquisar</Button>
      </form>
      {search.data && (search.data.results.length === 0 ? (
        <p className="text-sm text-muted">Nenhum excerto relevante encontrado.</p>
      ) : (
        <ul className="space-y-2">
          {search.data.results.map((h) => (
            <li key={`${h.source_id}-${h.chunk}`} className="rounded-md border p-3 text-sm">
              <div className="mb-1 flex items-center gap-2 text-xs text-muted">
                <span className="font-medium text-[var(--text)]">{h.title}</span> · excerto {h.chunk + 1} · relevância {(h.score * 100).toFixed(0)}%
              </div>
              <p className="whitespace-pre-wrap">{h.text}</p>
            </li>
          ))}
        </ul>
      ))}
    </Card>
  );
}
