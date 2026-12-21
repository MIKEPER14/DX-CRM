import { describe, expect, it } from "vitest";
import { describeAgent } from "@/components/security/SessionsCard";

describe("describeAgent", () => {
  it("identifica navegador e sistema", () => {
    expect(describeAgent("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0")).toBe("Edge em Windows");
    expect(describeAgent("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")).toBe("Safari em iOS");
    expect(describeAgent("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0")).toBe("Firefox em Linux");
  });
  it("lida com valores vazios", () => {
    expect(describeAgent(null)).toBe("Dispositivo desconhecido");
  });
});
