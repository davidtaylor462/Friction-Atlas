export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message);
  }
}

const MESSAGES: Record<string, string> = {
  insufficient_role: "Your role does not allow this action.",
  organization_required: "Finish setting up your organization first.",
  already_registered: "This account already belongs to an organization.",
  project_not_found: "That project does not exist or you do not have access to it.",
  database_unavailable: "The service is temporarily unavailable. Try again shortly.",
  auth_unavailable: "The sign-in service is unavailable. Try again shortly.",
  invalid_token: "Your session has expired. Sign in again.",
};

type Options = {
  baseUrl: string;
  getToken: () => Promise<string | null>;
  onUnauthorized: () => void;
  fetch?: typeof globalThis.fetch;
  timeoutMs?: number;
};

export function createApiFetch({ baseUrl, getToken, onUnauthorized, fetch, timeoutMs = 15_000 }: Options) {
  return async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    const token = await getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init.body) headers.set("Content-Type", "application/json");

    let response: Response;
    try {
      response = await (fetch ?? globalThis.fetch)(`${baseUrl}${path}`, {
        ...init,
        headers,
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
    }
    if (response.ok) return (await response.json()) as T;

    if (response.status === 401) onUnauthorized();
    const body = await response.json().catch(() => null);
    throw toError(response.status, body?.detail);
  };
}

function toError(status: number, detail: unknown): ApiError {
  if (typeof detail === "string") {
    return new ApiError(status, MESSAGES[detail] ?? detail, detail);
  }
  if (Array.isArray(detail)) {
    const message = detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${d.loc?.at(-1)}: ${d.msg}`)
      .join("; ");
    return new ApiError(status, message);
  }
  return new ApiError(status, `Request failed (${status}).`);
}
