import { describe, expect, it } from "vitest";

import { requestEstimate, scoreRows, statusLabel, submitters } from "./patterns";

describe("pattern wording", () => {
  it("says roughly what a run will cost in requests", () => {
    expect(requestEstimate(0)).toBe("No new experiences to read.");
    expect(requestEstimate(1)).toBe("About 1 request to read new experiences, plus grouping.");
    expect(requestEstimate(95)).toBe("About 10 requests to read new experiences, plus grouping.");
  });

  it("never calls an unconfirmed pattern recurring", () => {
    expect(statusLabel("recurring")).toBe("Recurring");
    expect(statusLabel("emerging")).toBe("Isolated or emerging");
    expect(statusLabel("independence_unknown")).toBe("Independence unknown");
  });

  it("says when a score could not be assessed instead of showing zero", () => {
    const rows = scoreRows({ severity: 0.5, persistence: null, equity: null });
    expect(rows).toContainEqual({ label: "Severity (AI-rated)", value: "50 / 100" });
    expect(rows).toContainEqual({ label: "Persistence", value: "Not assessed" });
    expect(rows).toContainEqual({ label: "Equity impact", value: "Not assessed" });
  });

  it("separates counted people from reports without an ID", () => {
    expect(submitters({ independent_submitters: 2, unknown_independence: 0 })).toBe("2 people");
    expect(submitters({ independent_submitters: 1, unknown_independence: 3 })).toBe(
      "1 person + 3 reports without an ID",
    );
  });
});
