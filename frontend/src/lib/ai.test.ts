import { describe, expect, it } from "vitest";
import { fmtValue } from "@/components/ai/ToolResult";
import { aiReady, type AiStatus } from "./ai";

const base: AiStatus = {
  provider: "ollama", chat_model: "qwen3:14b", embed_model: "bge-m3", reachable: true, chat_ready: true, embed_ready: true,
  models: [], error: null, external: false, vector_store: true, tenant: { enabled: true, allow_external: false },
};

describe("aiReady", () => {
  it("só fica pronta com o modelo instalado e a IA ativa na empresa", () => {
    expect(aiReady(base)).toBe(true);
    expect(aiReady({ ...base, chat_ready: false })).toBe(false);
    expect(aiReady({ ...base, tenant: { enabled: false, allow_external: false } })).toBe(false);
    expect(aiReady(undefined)).toBe(false);
  });
  it("fornecedor externo exige autorização da empresa", () => {
    expect(aiReady({ ...base, external: true })).toBe(false);
    expect(aiReady({ ...base, external: true, tenant: { enabled: true, allow_external: true } })).toBe(true);
  });
});

describe("fmtValue", () => {
  it("formata valores das consultas em pt-PT", () => {
    expect(fmtValue(null, "eur")).toBe("—");
    expect(fmtValue(12.5, "pct")).toBe("12,5%");
    expect(fmtValue("2026-12-01", "text")).toBe("01/12/2026");
    expect(fmtValue(true, "bool")).toBe("Sim");
    expect(fmtValue(1500, "eur")).toMatch(/1\s?500\s€/);
  });
});
