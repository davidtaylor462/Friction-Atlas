import { describe, expect, it } from "vitest";

import { cellAt, shade, type FrictionMap } from "./insight";

const cell = { service: "Permits", stage: "waiting", reports: 4, people: 3, severity: 3, patterns: [] };
const map: FrictionMap = { services: ["Permits"], stages: ["waiting"], categories: [], cells: [cell] };

describe("insight", () => {
  it("finds the cell for a service and stage", () => {
    expect(cellAt(map, "Permits", "waiting")).toBe(cell);
    expect(cellAt(map, "Permits", "payment")).toBeUndefined();
  });

  it("shades a cell by its share of the busiest one", () => {
    expect(shade(0, 8)).toBe(0);
    expect(shade(8, 8)).toBeCloseTo(0.35);
    expect(shade(4, 8)).toBeLessThan(shade(8, 8));
    expect(shade(1, 0)).toBe(0);
  });
});
