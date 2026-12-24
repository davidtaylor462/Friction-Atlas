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
  file_too_large: "The file is larger than 10 MB.",
  duplicate_file: "This file has already been added to the project.",
  attestation_required: "Confirm that you are authorized to use this data.",
  project_archived: "This project is archived. Restore it to add data.",
  storage_unavailable: "File storage is unavailable. Try again shortly.",
  source_not_found: "That data source does not exist or you do not have access to it.",
  record_not_found: "That record does not exist or you do not have access to it.",
  nothing_to_retry: "This source is already being processed or is complete.",
  insufficient_role: "Your role does not allow this action.",
  organization_required: "Finish setting up your organization first.",
  already_registered: "This account already belongs to an organization.",
  project_not_found: "That project does not exist or you do not have access to it.",
  database_unavailable: "The service is temporarily unavailable. Try again shortly.",
  auth_unavailable: "The sign-in service is unavailable. Try again shortly.",
  invalid_token: "Your session has expired. Sign in again.",
  ai_not_configured: "AI analysis is not configured on this installation.",
  no_records: "Add experiences before running an analysis.",
  analysis_running: "An analysis of this project is already running.",
  investigation_running: "An investigation of this pattern is already running.",
  investigation_not_found: "That investigation does not exist or you do not have access to it.",
  investigation_not_reviewable: "Only a finished investigation can be reviewed.",
  item_not_found: "That item is not part of this investigation.",
  no_evidence: "No quote supports this item, so it can only be rejected.",
  undecided_items: "Decide on every item first.",
  problem_required: "A report needs the problem statement: approve or reword it.",
  note_required: "Add a note: the AI verification rejected this investigation.",
  review_changed: "Someone else changed the review. Reload the page and check it again.",
  not_approved: "A person has to approve this before it can be exported.",
  evidence_deleted: "Something the AI read has been deleted. Investigate again to report on this.",
  same_wording: "That is the AI's own wording. Use Approve AI wording instead.",
  deletion_busy: "Processing or an analysis is still running here. Wait for it to finish.",
  last_admin: "An organization needs at least one admin.",
  already_invited: "That email address has already been invited.",
  already_member: "That email address is already a member.",
  invitations_unavailable:
    "Invitations are switched off until this installation requires email confirmation.",
  invitation_waiting: "You have an invitation waiting. Reload the page to see it.",
  invitation_not_found: "That code does not match, or the invitation is no longer open.",
  ai_limit_reached: "Your organization has used today's AI allowance. Try again tomorrow.",
  too_many_jobs: "Your organization already has several jobs waiting or running. Wait for one to finish.",
  server_busy: "The server is busy with other uploads. Try again in a moment.",
  signup_closed: "This installation does not accept new organizations. Ask for an invitation.",
  member_not_found: "That member is no longer part of the organization.",
  retention_would_delete: "The number of sources that would be deleted has changed. Check it again.",
  opportunity_stale: "The report behind this proposal changed. Write new proposals.",
  opportunity_not_found: "That proposal no longer exists.",
  opportunities_running: "Proposals are already being written.",
  pattern_not_found: "That pattern does not exist or was replaced by a newer analysis.",
};

type Options = {
  baseUrl: string;
  getToken: () => Promise<string | null>;
  onUnauthorized: () => void;
  fetch?: typeof globalThis.fetch;
  timeoutMs?: number;
};

export function createApiFetch({ baseUrl, getToken, onUnauthorized, fetch, timeoutMs = 15_000 }: Options) {
  return async function apiFetch<T>(
    path: string,
    init: RequestInit = {},
    as: "json" | "blob" = "json",
  ): Promise<T> {
    const headers = new Headers(init.headers);
    const token = await getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    // For FormData the browser must set the type itself, to include the boundary.
    const upload = init.body instanceof FormData;
    if (init.body && !upload) headers.set("Content-Type", "application/json");

    let response: Response;
    try {
      response = await (fetch ?? globalThis.fetch)(`${baseUrl}${path}`, {
        ...init,
        headers,
        signal: AbortSignal.timeout(upload ? 8 * timeoutMs : timeoutMs),
      });
    } catch {
      throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
    }
    if (response.ok) return (await (as === "blob" ? response.blob() : response.json())) as T;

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
