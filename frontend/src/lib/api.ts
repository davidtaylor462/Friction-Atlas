import { createApiFetch } from "./api-client";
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
};

export type Dashboard = {
  project_count: number;
  experience_count: number;
  pattern_count: number;
  investigations_active: number;
  investigations_to_review: number;
  recurring_count: number;
  top_pattern: {
    id: string;
    title: string;
    status: "recurring" | "independence_unknown" | "emerging";
    evidence_strength: string;
  } | null;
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
