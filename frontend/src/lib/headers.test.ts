import { describe, expect, it } from "vitest";

import config from "../../next.config";

describe("web responses", () => {
  it("cannot be framed, sniffed or leak an address to another site", async () => {
    const [rule] = await config.headers!();
    const headers = Object.fromEntries(rule.headers.map((h) => [h.key, h.value]));
    expect(rule.source).toBe("/:path*");
    expect(headers["X-Frame-Options"]).toBe("DENY");
    expect(headers["Content-Security-Policy"]).toContain("frame-ancestors 'none'");
    expect(headers["X-Content-Type-Options"]).toBe("nosniff");
    expect(headers["Referrer-Policy"]).toBe("no-referrer");
    expect(headers["Strict-Transport-Security"]).toContain("max-age=");
  });
});
