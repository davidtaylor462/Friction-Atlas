import { describe, expect, it } from "vitest";

import { proposalProgress } from "./opportunities";

describe("opportunities", () => {
  it("says where the writing of proposals stands", () => {
    expect(proposalProgress({ status: null, error: null, items: [] })).toEqual({
      busy: false,
      text: "No proposals yet.",
    });
    expect(proposalProgress({ status: "queued", error: null, items: [] }).busy).toBe(true);
    expect(proposalProgress({ status: "running", error: null, items: [] }).busy).toBe(true);
    expect(proposalProgress({ status: "stalled", error: null, items: [] })).toEqual({
      busy: false,
      text: "Writing proposals stopped part-way. Start it again.",
    });
    expect(proposalProgress({ status: "failed", error: "Declined.", items: [] }).text).toBe(
      "Declined.",
    );
    expect(proposalProgress({ status: "completed", error: null, items: [] }).busy).toBe(false);
  });
});
