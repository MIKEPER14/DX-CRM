import { useState } from "react";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { Button, Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui";
import { apiDownload, ApiError } from "@/lib/api";

/** Exportação CSV/Excel dos registos visíveis para o utilizador (respeita empresa ativa e permissões). */
export function ExportMenu({ path, query, label = "Exportar" }: { path: string; query?: Record<string, string | undefined>; label?: string }) {
  const [busy, setBusy] = useState(false);
  const run = async (format: "csv" | "xlsx") => {
    setBusy(true);
    try {
      await apiDownload(path, { ...query, format });
      toast.success("Exportação concluída.");
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="outline" loading={busy}><Download className="h-4 w-4" /> {label}</Button>
      </MenuTrigger>
      <MenuContent>
        <MenuItem onSelect={() => run("xlsx")}>Excel (.xlsx)</MenuItem>
        <MenuItem onSelect={() => run("csv")}>CSV (separado por ;)</MenuItem>
      </MenuContent>
    </Menu>
  );
}
