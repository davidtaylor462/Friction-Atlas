import { describe, expect, it } from "vitest";

import { deletionSummary, retentionDays } from "./governance";

const none = { sources: 0, records: 0, patterns: 0, investigations: 0, reports: 0 };

describe("governance", () => {
  it("says everything a deletion will take with it", () => {
    expect(
      deletionSummary({ sources: 1, records: 3, patterns: 2, investigations: 1, reports: 1 }),
    ).toBe(
      "This permanently removes 1 data source, 3 records, 2 friction patterns, 1 investigation and 1 report.",
    );
    expect(deletionSummary({ ...none, sources: 2 })).toBe("This permanently removes 2 data sources.");
    expect(deletionSummary(none)).toBe("Nothing else depends on this.");
  });

  it("reads a retention period, where blank keeps data for ever", () => {
    expect(retentionDays(" ")).toBeNull();
    expect(retentionDays("30")).toBe(30);
  });
});
