import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";
import { Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/state/session";

const errBox = "rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300";

/** Moldura comum às páginas de acesso (iniciar sessão, recuperar e redefinir palavra-passe). */
export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-full lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-ink p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-brand/25 blur-3xl" />
        <div className="relative flex items-center gap-3">
          <svg viewBox="0 0 64 64" className="h-10 w-10">
            <rect width="64" height="64" rx="14" fill="#303030" />
            <path d="M16 18h12c9 0 15 6 15 14s-6 14-15 14H16z" fill="none" stroke="#FF6600" strokeWidth="6" />
            <path d="M38 18l12 28M50 18L38 46" stroke="#FFFFFF" strokeWidth="5" strokeLinecap="round" />
          </svg>
          <div>
            <div className="text-lg font-semibold">DX-CRM</div>
            <div className="text-xs uppercase tracking-[0.16em] text-white/50">by Digital Xperience</div>
          </div>
        </div>
        <div className="relative max-w-md">
          <h1 className="text-4xl font-semibold leading-tight">
            Leads, funis e resultados de marketing <span className="text-brand">num só lugar.</span>
          </h1>
          <p className="mt-4 text-white/60">
            Plataforma da Digital Xperience para acompanhar cada oportunidade, da primeira visita ao negócio ganho.
          </p>
        </div>
        <div className="relative text-xs text-white/40">© Digital Xperience</div>
      </div>
      <div className="flex items-center justify-center p-6">{children}</div>
    </div>
  );
}

export default function LoginPage() {
  const { login, loginMfa } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mfaToken) {
        await loginMfa(mfaToken, code.trim());
        toast.success("Sessão iniciada.");
      } else {
        const token = await login(email, password);
        if (token) {
          setMfaToken(token);
          setCode("");
        } else toast.success("Sessão iniciada.");
      }
    } catch (err) {
      const msg = (err as Error).message;
      setError(msg);
      if (mfaToken && msg.includes("expirou")) setMfaToken(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout>
      <form onSubmit={submit} className="w-full max-w-sm space-y-5">
        {mfaToken ? (
          <>
            <div>
              <h2 className="text-2xl font-semibold">Verificação em dois passos</h2>
              <p className="mt-1 text-sm text-muted">
                {useRecovery
                  ? "Introduza um dos códigos de recuperação que guardou quando ativou a 2FA. Cada código só pode ser usado uma vez."
                  : "Introduza o código de 6 dígitos da sua aplicação de autenticação (Google Authenticator, Microsoft Authenticator, 1Password…)."}
              </p>
            </div>
            <Field label={useRecovery ? "Código de recuperação" : "Código"}>
              <Input
                autoFocus
                required
                autoComplete="one-time-code"
                inputMode={useRecovery ? "text" : "numeric"}
                placeholder={useRecovery ? "abc123-def456" : "000000"}
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </Field>
            {error && <p className={errBox}>{error}</p>}
            <Button type="submit" loading={busy} className="w-full">Confirmar</Button>
            <div className="flex justify-between text-xs">
              <button type="button" className="text-brand hover:underline" onClick={() => { setUseRecovery(!useRecovery); setCode(""); setError(null); }}>
                {useRecovery ? "Usar o código da aplicação" : "Perdi o acesso à aplicação"}
              </button>
              <button type="button" className="text-muted hover:underline" onClick={() => { setMfaToken(null); setError(null); }}>Voltar</button>
            </div>
          </>
        ) : (
          <>
            <div>
              <h2 className="text-2xl font-semibold">Iniciar sessão</h2>
              <p className="mt-1 text-sm text-muted">Aceda à sua área do DX-CRM.</p>
            </div>
            <Field label="Email">
              <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label="Palavra-passe">
              <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {error && <p className={errBox}>{error}</p>}
            <Button type="submit" loading={busy} className="w-full">Entrar</Button>
            <p className="text-center text-sm">
              <Link to="/recuperar-palavra-passe" className="text-brand hover:underline">Esqueci-me da palavra-passe</Link>
            </p>
          </>
        )}
      </form>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ message: string }>("/auth/password/forgot", { method: "POST", body: { email }, tenant: null });
      setDone(r.message);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthLayout>
      <form onSubmit={submit} className="w-full max-w-sm space-y-5">
        <div>
          <h2 className="text-2xl font-semibold">Recuperar palavra-passe</h2>
          <p className="mt-1 text-sm text-muted">Indique o email da sua conta. Se existir, enviamos uma ligação de uso único e válida por tempo limitado.</p>
        </div>
        {done ? (
          <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-300">{done}</p>
        ) : (
          <>
            <Field label="Email">
              <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            {error && <p className={errBox}>{error}</p>}
            <Button type="submit" loading={busy} className="w-full">Enviar ligação</Button>
          </>
        )}
        <p className="text-center text-sm"><Link to="/" className="text-brand hover:underline">Voltar a iniciar sessão</Link></p>
      </form>
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token") ?? "";
  const [pw, setPw] = useState({ next: "", confirm: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/reset", { method: "POST", body: { token, new_password: pw.next }, tenant: null });
      toast.success("Palavra-passe redefinida. Inicie sessão com a nova palavra-passe.");
      navigate("/", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <AuthLayout>
      <form onSubmit={submit} className="w-full max-w-sm space-y-5">
        <div>
          <h2 className="text-2xl font-semibold">Nova palavra-passe</h2>
          <p className="mt-1 text-sm text-muted">Mínimo de 10 caracteres, com maiúsculas, minúsculas e números. Todas as sessões abertas serão terminadas.</p>
        </div>
        {!token ? (
          <p className={errBox}>Ligação incompleta. Peça uma nova ligação de recuperação.</p>
        ) : (
          <>
            <Field label="Nova palavra-passe"><Input type="password" autoComplete="new-password" required value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
            <Field label="Confirmar"><Input type="password" autoComplete="new-password" required value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></Field>
            {pw.confirm && pw.next !== pw.confirm && <p className="text-sm text-red-600">As palavras-passe não coincidem.</p>}
            {error && <p className={errBox}>{error}</p>}
            <Button type="submit" loading={busy} disabled={!pw.next || pw.next !== pw.confirm} className="w-full">Guardar palavra-passe</Button>
          </>
        )}
        <p className="text-center text-sm"><Link to="/recuperar-palavra-passe" className="text-brand hover:underline">Pedir nova ligação</Link></p>
      </form>
    </AuthLayout>
  );
}
