import { describe, expect, it } from "vitest";
import { modelCostLabel } from "./spend";

describe("model cost observations", () => {
  it("does not present legacy default zeros or missing observations as free", () => {
    expect(modelCostLabel([])).toBe("No model cost observations");
    expect(modelCostLabel([{ kind: "spend", data: { cost_usd: 0 } }])).toBe(
      "Model cost unmeasured",
    );
    expect(modelCostLabel([{ kind: "spend", data: null }])).toBe(
      "Model cost unmeasured",
    );
  });

  it("shows a measured no-call cache increment separately from unknown cost", () => {
    expect(
      modelCostLabel([
        { kind: "spend", data: { cost_usd: 0, cost_measured: true } },
      ]),
    ).toBe("Measured additional model cost $0.0000");
  });

  it("retains partial observed totals without pretending they cover every step", () => {
    expect(
      modelCostLabel([
        { kind: "spend", data: { cost_usd: 0.03, cost_measured: true } },
        { kind: "spend", data: { cost_usd: null, cost_measured: false } },
        { kind: "agent", data: { cost_usd: 1, cost_measured: true } },
      ]),
    ).toBe("Measured additional model cost $0.0300 · 1 step unmeasured");
  });

  it("rejects invalid or negative costs even when marked measured", () => {
    for (const cost of [NaN, Infinity, -1, "0", true]) {
      expect(
        modelCostLabel([
          { kind: "spend", data: { cost_usd: cost, cost_measured: true } },
        ]),
      ).toBe("Model cost unmeasured");
    }
  });
});
