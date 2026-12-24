import { describe, expect, it } from "vitest";

import { citationsFor, investigationStatus, verdictLabel } from "./investigations";

describe("investigation wording", () => {
  it("never words a result as proven or published", () => {
    expect(investigationStatus({ status: "completed", outcome: "needs_review", stale: false })).toBe(
      "Awaiting human review",
    );
    expect(investigationStatus({ status: "completed", outcome: "rejected", stale: false })).toBe(
      "Rejected by verification",
    );
    expect(verdictLabel("supported")).toBe("AI check: supported by the quotes");
    expect(verdictLabel("not_checked")).toBe("Not checked");
  });

  it("does not show a silent job as still working", () => {
    expect(investigationStatus({ status: "running", outcome: null, stale: true })).toBe(
      "Stopped responding",
    );
  });

  it("separates the citations of one item by stance", () => {
    const citations = [
      { item_key: "h0", stance: "supports" },
      { item_key: "h0", stance: "contradicts" },
      { item_key: "h1", stance: "supports" },
    ];
    expect(citationsFor(citations, "h0", "supports")).toEqual([citations[0]]);
  });
});

describe("review state", () => {
  const completed = { status: "completed", outcome: "needs_review", stale: false } as const;

  it("shows what a person decided instead of still asking for review", () => {
    expect(investigationStatus({ ...completed, review_status: "approved" })).toBe("Approved");
    expect(investigationStatus({ ...completed, review_status: "rejected" })).toBe(
      "Rejected by a reviewer",
    );
    expect(investigationStatus({ ...completed, review_status: "in_review" })).toBe("Review started");
    expect(investigationStatus({ ...completed, review_status: null })).toBe("Awaiting human review");
  });
});
