import { useState } from "react";
import { Button } from "@/components/ui";
import { RecoveryCodes, TwoFactorSetup } from "@/components/security/TwoFactorCard";
import { AuthLayout } from "@/pages/Login";
import { useSession } from "@/state/session";

/** Ecrã mostrado quando o perfil exige 2FA (MFA_REQUIRED_ROLES) e a conta ainda não a ativou. */
export default function MfaRequiredPage() {
  const { me, refresh, logout } = useSession();
  const [codes, setCodes] = useState<string[] | null>(null);
  return (
    <AuthLayout>
      <div className="w-full max-w-lg space-y-5">
        <div>
          <h2 className="text-2xl font-semibold">Ative a autenticação de dois fatores</h2>
          <p className="mt-1 text-sm text-muted">
            Por segurança, o perfil de {me?.name} exige um segundo fator. Só precisa de o configurar uma vez.
          </p>
        </div>
        {codes ? (
          <>
            <RecoveryCodes codes={codes} />
            <Button className="w-full" onClick={() => refresh()}>Já guardei os códigos, continuar</Button>
          </>
        ) : (
          <TwoFactorSetup onDone={setCodes} />
        )}
        <p className="text-center text-sm"><button className="text-muted hover:underline" onClick={() => logout()}>Terminar sessão</button></p>
      </div>
    </AuthLayout>
  );
}
