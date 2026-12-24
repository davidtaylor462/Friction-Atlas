import { createApiFetch } from "./api-client";
import type { InvestigationSummary } from "./investigations";
import { supabase } from "./supabase";

export { ApiError } from "./api-client";

export const apiFetch = createApiFetch({
  baseUrl: process.env.NEXT_PUBLIC_API_URL ?? "",
  getToken: async () => {
    const { data } = await supabase().auth.getSession();
    return data.session?.access_token ?? null;
  },
  // The auth gate listens for sign-out and redirects to /login.
  onUnauthorized: () => void supabase().auth.signOut({ scope: "local" }),
});

export type Project = {
  id: string;
  name: string;
  description: string;
  industry: string;
  status: "active" | "archived";
  created_at: string;
};

export type Me = {
  id: string;
  email: string;
  name: string;
  role: "admin" | "analyst" | "viewer" | null;
  organization: { id: string; name: string; industry: string } | null;
  invitations: { id: string; organization_name: string; role: string }[];
};

type TopPattern = {
  id: string;
  title: string;
  status: "recurring" | "independence_unknown" | "emerging";
  evidence_strength: string;
};

export type Dashboard = {
  project_count: number;
  experience_count: number;
  analyzed_count: number;
  pattern_count: number;
  recurring_count: number;
  investigations_active: number;
  investigations_to_review: number;
  approved_findings: number;
  top_patterns: TopPattern[];
  emerging_patterns: TopPattern[];
  recent_investigations: InvestigationSummary[];
  recent_activity: { action: string; resource_id: string; created_at: string }[];
};

export type Source = {
  id: string;
  project_id: string;
  kind: "experiences" | "document";
  source_type: string;
  source_name: string;
  processing_status: "queued" | "processing" | "ready" | "failed";
  error: string | null;
  stale: boolean;
  processed: number;
  total: number;
  record_count: number;
  skipped_count: number;
  ignored_columns: string[];
  warnings: string[];
  redactions: Record<string, number>;
  created_at: string;
};

export type Records = {
  total: number;
  items: {
    id: string;
    text: string;
    location: string;
    service: string | null;
    reference: string | null;
    occurred_on: string | null;
    has_submitter: boolean;
  }[];
};
