import { describe, expect, it } from "vitest";
import { fromLisbonInput, toLisbonInput, weekStart } from "./datetime";

describe("datetime (Europe/Lisbon)", () => {
  it("converte hora de inverno e de verão", () => {
    expect(fromLisbonInput("2027-01-15T10:00")).toBe("2027-01-15T10:00:00.000Z");
    expect(fromLisbonInput("2027-07-15T10:00")).toBe("2027-07-15T09:00:00.000Z");
    expect(toLisbonInput("2027-07-15T09:00:00Z")).toBe("2027-07-15T10:00");
  });
  it("semana começa à segunda-feira", () => {
    expect(weekStart("2026-12-19")).toBe("2026-12-14");
    expect(weekStart("2026-12-14")).toBe("2026-12-14");
  });
});
