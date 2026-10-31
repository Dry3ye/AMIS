import { describe, expect, it } from "vitest";
import { number, percent, signed } from "./format";

describe("metric formatting", () => {
  it("preserves small non-zero research values rather than rounding them to zero", () => {
    expect(signed(0.001691)).toBe("+0.001691");
    expect(signed(-0.00000001)).toBe("−<0.000001");
    expect(number(0)).toBe("0.00");
    expect(percent(0.00001)).toBe("0.001%");
    expect(percent(0.00000001)).toBe("<0.0001%");
  });

  it("uses a dash for unavailable or non-finite values", () => {
    expect(signed(null)).toBe("—");
    expect(number(Infinity)).toBe("—");
    expect(percent(undefined)).toBe("—");
  });
});
