import { describe, expect, it } from "vitest";

import { approvalBlocker, latestFor, reviewLabel, type Review } from "./review";

const review = (item_key: string | null, decision: Review["decision"]): Review => ({
  item_key,
  decision,
  statement: null,
  note: "",
  reviewer: "Ada",
  created_at: "2026-12-23T10:00:00Z",
});

const keys = ["p", "f0", "h0"];
const all = keys.map((key) => review(key, "approve"));

describe("review", () => {
  it("says what still stands in the way of approval", () => {
    expect(approvalBlocker(keys, [review("p", "approve")], "needs_review", "")).toBe(
      "Decide on every item first (2 left).",
    );
    const noProblem = [review("p", "reject"), ...all.slice(1)];
    expect(approvalBlocker(keys, noProblem, "needs_review", "")).toContain("problem statement");
    expect(approvalBlocker(keys, all, "rejected", "  ")).toContain("Add a note");
    expect(approvalBlocker(keys, all, "rejected", "Checked")).toBeNull();
    expect(approvalBlocker(keys, all, "needs_review", "")).toBeNull();
  });

  it("never offers approval once something the AI read is deleted", () => {
    expect(approvalBlocker(keys, all, "needs_review", "", true)).toContain("Investigate again");
  });

  it("finds the decision on an item, and on the whole", () => {
    const reviews = [review("p", "edit"), review(null, "approve")];
    expect(latestFor(reviews, "p")?.decision).toBe("edit");
    expect(latestFor(reviews, null)?.decision).toBe("approve");
    expect(latestFor(reviews, "h0")).toBeUndefined();
  });

  it("names a decision and who made it", () => {
    expect(reviewLabel(review("p", "edit"))).toBe("Reworded by Ada");
    expect(reviewLabel({ ...review("p", "reject"), reviewer: null })).toBe(
      "Rejected by a former member",
    );
  });
});
