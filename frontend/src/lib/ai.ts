import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSession } from "@/state/session";

export interface AiStatus {
  provider: "ollama" | "openai";
  chat_model: string;
  embed_model: string;
  reachable: boolean;
  chat_ready: boolean;
  embed_ready: boolean;
  models: string[];
  error: string | null;
  external: boolean;
  vector_store: boolean;
  tenant?: { enabled: boolean; allow_external: boolean };
}

export interface ToolColumn {
  key: string;
  label: string;
  format: "text" | "int" | "number" | "eur" | "pct" | "bool";
}

export interface ToolResult {
  title: string;
  summary: Record<string, string | number | null>;
  rows: Record<string, unknown>[];
  columns: ToolColumn[];
  total_rows: number;
  note: string | null;
  empty: boolean;
}

export interface AiMessageT {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  tool_name: string | null;
  tool_args: Record<string, unknown>;
  data: ToolResult | Record<string, never>;
  error: string | null;
  model: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface AiConversationT {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  is_demo: boolean;
}

export interface SuggestionT {
  id: string;
  kind: "contact_summary" | "meeting_summary" | "followup" | "review_reply" | "seo";
  content: string;
  data: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  status: "draft" | "approved" | "published" | "rejected" | "applied";
  model: string | null;
  created_at: string;
  decided_at: string | null;
  contact_id: string | null;
  opportunity_id: string | null;
  meeting_id: string | null;
  review_id: string | null;
  is_demo: boolean;
}

export const SUGGESTION_STATUS: Record<SuggestionT["status"], string> = {
  draft: "Rascunho",
  approved: "Aprovada",
  published: "Publicada",
  rejected: "Rejeitada",
  applied: "Aplicada",
};

export function useAiStatus(enabled = true) {
  const { tenantId } = useSession();
  return useQuery({
    queryKey: ["ai-status", tenantId],
    queryFn: () => api<AiStatus>("/ai/status"),
    enabled,
    staleTime: 30000,
  });
}

/** A IA generativa está pronta para ser usada nesta empresa. */
export function aiReady(s?: AiStatus) {
  return !!s && s.chat_ready && (s.tenant?.enabled ?? true) && (!s.external || !!s.tenant?.allow_external);
}
