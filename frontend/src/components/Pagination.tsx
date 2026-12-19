import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui";
import { fmtNum } from "@/lib/format";

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between border-t px-3 py-2 text-sm text-muted">
      <span>{fmtNum(total)} registo(s)</span>
      <div className="flex items-center gap-2">
        <Button variant="ghost" size="icon" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Página anterior"><ChevronLeft className="h-4 w-4" /></Button>
        <span>Página {page} de {pages}</span>
        <Button variant="ghost" size="icon" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Página seguinte"><ChevronRight className="h-4 w-4" /></Button>
      </div>
    </div>
  );
}
