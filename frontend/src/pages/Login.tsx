import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Button, Field, Input } from "@/components/ui";
import { useSession } from "@/state/session";

export default function LoginPage() {
  const { login } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      toast.success("Sessão iniciada.");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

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
      <div className="flex items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm space-y-5">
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
          {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">{error}</p>}
          <Button type="submit" loading={busy} className="w-full">
            Entrar
          </Button>
          <p className="text-xs text-muted">
            Esqueceu-se da palavra-passe? Peça a reposição ao administrador da sua conta.
          </p>
        </form>
      </div>
    </div>
  );
}
