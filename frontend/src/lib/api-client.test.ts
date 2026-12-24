import { describe, expect, it, vi } from "vitest";

import { ApiError, createApiFetch } from "./api-client";

function setup(respond: () => Promise<Response>) {
  const fetch = vi.fn<typeof globalThis.fetch>(respond);
  const onUnauthorized = vi.fn();
  const apiFetch = createApiFetch({
    baseUrl: "http://api.test",
    getToken: async () => "token-123",
    onUnauthorized,
    fetch,
  });
  return { apiFetch, fetch, onUnauthorized };
}

const json = (status: number, body: unknown) => async () =>
  new Response(JSON.stringify(body), { status });

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => null,
    (e: unknown) => e,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

describe("apiFetch", () => {
  it("returns a download as a blob", async () => {
    const { apiFetch } = setup(async () => new Response("%PDF-1.7", { status: 200 }));
    const blob = await apiFetch<Blob>("/report.pdf", {}, "blob");
    await expect(blob.text()).resolves.toBe("%PDF-1.7");
  });

  it("explains why a report cannot be exported", async () => {
    const { apiFetch } = setup(json(409, { detail: "evidence_deleted" }));
    const error = await failure(apiFetch("/report.pdf", {}, "blob"));
    expect(error.message).toContain("deleted");
  });

  it("sends the session token and returns the body", async () => {
    const { apiFetch, fetch } = setup(json(200, { ok: true }));
    await expect(apiFetch("/me")).resolves.toEqual({ ok: true });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("http://api.test/me");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer token-123");
  });

  it("ends the session on 401", async () => {
    const { apiFetch, onUnauthorized } = setup(json(401, { detail: "invalid_token" }));
    expect((await failure(apiFetch("/me"))).status).toBe(401);
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it("explains a network failure", async () => {
    const { apiFetch } = setup(async () => {
      throw new TypeError("fetch failed");
    });
    const error = await failure(apiFetch("/me"));
    expect(error.status).toBe(0);
    expect(error.message).toBe("Cannot reach the server. Check your connection and try again.");
  });

  it("turns validation details into a sentence", async () => {
    const detail = [{ loc: ["body", "name"], msg: "String should have at least 1 character" }];
    const { apiFetch } = setup(json(422, { detail }));
    const error = await failure(apiFetch("/projects"));
    expect(error.message).toBe("name: String should have at least 1 character");
  });

  it("translates known error codes", async () => {
    const { apiFetch } = setup(json(403, { detail: "insufficient_role" }));
    const error = await failure(apiFetch("/projects"));
    expect(error.message).toBe("Your role does not allow this action.");
  });

  it("copes with a non-JSON error page", async () => {
    const { apiFetch } = setup(async () => new Response("<html>", { status: 502 }));
    const error = await failure(apiFetch("/me"));
    expect([error.status, error.message]).toEqual([502, "Request failed (502)."]);
  });

  it("gives up on a server that never answers", async () => {
    const apiFetch = createApiFetch({
      baseUrl: "http://api.test",
      getToken: async () => null,
      onUnauthorized: () => {},
      timeoutMs: 20,
      fetch: (_url, init) =>
        new Promise((_resolve, reject) =>
          init?.signal?.addEventListener("abort", () => reject(init.signal?.reason)),
        ),
    });
    const error = await failure(apiFetch("/me"));
    expect(error.message).toBe("Cannot reach the server. Check your connection and try again.");
  }, 1000);

  it("lets the browser set the content type for a file upload", async () => {
    const { apiFetch, fetch } = setup(json(201, {}));
    const body = new FormData();
    body.set("kind", "document");
    await apiFetch("/projects/p/sources", { method: "POST", body });
    expect(new Headers(fetch.mock.calls[0][1]?.headers).has("Content-Type")).toBe(false);
  });
});
