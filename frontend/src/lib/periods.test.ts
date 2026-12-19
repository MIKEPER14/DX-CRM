import { describe, expect, it } from "vitest";
import { periodRange } from "./periods";
import { fmtDate } from "./format";

describe("periodRange", () => {
  it("calcula os períodos a partir da data de Lisboa", () => {
    expect(periodRange("7d", "2026-12-19")).toEqual({ from: "2026-12-13", to: "2026-12-19" });
    expect(periodRange("prev_month", "2026-03-10")).toEqual({ from: "2026-02-01", to: "2026-02-28" });
    expect(periodRange("quarter", "2026-12-19")).toEqual({ from: "2026-10-01", to: "2026-12-19" });
    expect(periodRange("yesterday", "2026-01-01")).toEqual({ from: "2025-12-31", to: "2025-12-31" });
  });
  it("formata datas como DD/MM/AAAA", () => {
    expect(fmtDate("2026-12-19")).toBe("19/12/2026");
  });
});
