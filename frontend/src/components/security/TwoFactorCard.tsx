import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, Dialog, Field, Input } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useSession } from "@/state/session";

interface Status {
  enabled: boolean;
  enabled_at: string | null;
  recovery_codes_left: number;
  required: boolean;
}
interface Setup {
  secret: string;
  otpauth_uri: string;
  qr: string;
}

export function RecoveryCodes({ codes }: { codes: string[] }) {
  const text = codes.join("\n");
  const download = () => {
    const url = URL.createObjectURL(new Blob([`DX-CRM — códigos de recuperação\n\n${text}\n`], { type: "text/plain" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "dx-crm-codigos-recuperacao.txt" });
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="space-y-3">
      <p className="text-sm">
        Guarde estes códigos num local seguro (por exemplo, um gestor de palavras-passe). Cada um permite entrar <strong>uma vez</strong> se
        perder o telemóvel. Não voltam a ser mostrados.
      </p>
      <div className="grid grid-cols-2 gap-2 rounded-lg border p-3 font-mono text-sm" data-testid="recovery-codes">
        {codes.map((c) => <span key={c}>{c}</span>)}
      </div>
      <div className="flex gap-2">
        <Button size="sm" variant="outline" onClick={() => navigator.clipboard.writeText(text).then(() => toast.success("Códigos copiados."))}>
          <Copy className="h-4 w-4" /> Copiar
        </Button>
        <Button size="sm" variant="outline" onClick={download}><Download className="h-4 w-4" /> Descarregar</Button>
      </div>
    </div>
  );
}

/** Ativação da 2FA: QR + confirmação com código. Usado nas Configurações e no ecrã de 2FA obrigatória. */
export function TwoFactorSetup({ onDone }: { onDone: (codes: string[]) => void }) {
  const [setup, setSetup] = useState<Setup | null>(null);
  const [code, setCode] = useState("");
  const start = useMutation({
    mutationFn: () => api<Setup>("/auth/2fa/setup", { method: "POST", tenant: null }),
    onSuccess: setSetup,
    onError: (e: ApiError) => toast.error(e.message),
  });
  const enable = useMutation({
    mutationFn: () => api<{ recovery_codes: string[] }>("/auth/2fa/enable", { method: "POST", body: { code: code.trim() }, tenant: null }),
    onSuccess: (r) => onDone(r.recovery_codes),
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (!setup)
    return <Button loading={start.isPending} onClick={() => start.mutate()}><ShieldCheck className="h-4 w-4" /> Ativar autenticação de dois fatores</Button>;
  return (
    <div className="grid gap-4 sm:grid-cols-[auto_1fr]">
      <img src={setup.qr} alt="Código QR para a aplicação de autenticação" className="h-44 w-44 rounded-lg border bg-white p-1" />
      <div className="space-y-3 text-sm">
        <ol className="list-decimal space-y-1 pl-5">
          <li>Abra a aplicação de autenticação no telemóvel (Google Authenticator, Microsoft Authenticator, 1Password…).</li>
          <li>Leia o código QR ou introduza a chave manualmente.</li>
          <li>Escreva o código de 6 dígitos que aparece na aplicação.</li>
        </ol>
        <p className="break-all text-xs text-muted">Chave: <span className="font-mono">{setup.secret}</span></p>
        <div className="flex items-end gap-2">
          <Field label="Código da aplicação" className="w-40">
            <Input inputMode="numeric" autoComplete="one-time-code" placeholder="000000" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          <Button disabled={code.trim().length < 6} loading={enable.isPending} onClick={() => enable.mutate()}>Confirmar</Button>
        </div>
      </div>
    </div>
  );
}

export function TwoFactorCard() {
  const { refresh } = useSession();
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["2fa"], queryFn: () => api<Status>("/auth/2fa", { tenant: null }) });
  const [codes, setCodes] = useState<string[] | null>(null);
  const [action, setAction] = useState<"disable" | "regen" | null>(null);
  const [form, setForm] = useState({ password: "", code: "" });
  const done = (c: string[]) => {
    setCodes(c);
    qc.invalidateQueries({ queryKey: ["2fa"] });
    qc.invalidateQueries({ queryKey: ["my-sessions"] });
    refresh();
  };
  const manage = useMutation({
    mutationFn: () =>
      api<{ recovery_codes?: string[] }>(action === "disable" ? "/auth/2fa/disable" : "/auth/2fa/recovery-codes", {
        method: "POST", body: form, tenant: null,
      }),
    onSuccess: (r) => {
      setAction(null);
      setForm({ password: "", code: "" });
      if (r.recovery_codes) setCodes(r.recovery_codes);
      else toast.success("Autenticação de dois fatores desativada.");
      qc.invalidateQueries({ queryKey: ["2fa"] });
      refresh();
    },
    onError: (e: ApiError) => toast.error(e.message),
  });
  if (!data) return null;
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-semibold">Autenticação de dois fatores (2FA)</h2>
        {data.enabled ? <Badge className="bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300">Ativa</Badge>
          : <Badge className="bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300">Inativa</Badge>}
      </div>
      <p className="mt-1 text-sm text-muted">
        Além da palavra-passe, o início de sessão pede um código temporário gerado no seu telemóvel.
        {data.required && " É obrigatória para o seu perfil."}
      </p>
      <div className="mt-4">
        {data.enabled ? (
          <div className="space-y-3 text-sm">
            <p>Ativa desde {fmtDateTime(data.enabled_at)} · {data.recovery_codes_left} códigos de recuperação disponíveis.</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={() => setAction("regen")}>Gerar novos códigos de recuperação</Button>
              {!data.required && <Button size="sm" variant="ghost" className="text-red-600" onClick={() => setAction("disable")}>Desativar 2FA</Button>}
            </div>
          </div>
        ) : (
          <TwoFactorSetup onDone={done} />
        )}
      </div>
      <Dialog open={!!codes} onOpenChange={(o) => !o && setCodes(null)} title="Códigos de recuperação"
        footer={<Button onClick={() => setCodes(null)}>Já guardei os códigos</Button>}>
        {codes && <RecoveryCodes codes={codes} />}
      </Dialog>
      <Dialog
        open={!!action}
        onOpenChange={(o) => !o && setAction(null)}
        title={action === "disable" ? "Desativar a 2FA?" : "Gerar novos códigos?"}
        description={action === "disable" ? "A conta fica protegida apenas pela palavra-passe." : "Os códigos de recuperação anteriores deixam de funcionar."}
        footer={<><Button variant="ghost" onClick={() => setAction(null)}>Cancelar</Button>
          <Button variant={action === "disable" ? "danger" : "primary"} disabled={!form.password || !form.code} loading={manage.isPending} onClick={() => manage.mutate()}>Confirmar</Button></>}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Palavra-passe"><Input type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
          <Field label="Código da aplicação ou de recuperação"><Input autoComplete="one-time-code" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} /></Field>
        </div>
      </Dialog>
    </Card>
  );
}
