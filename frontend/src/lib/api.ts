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
  recent_activity: { action: string; resource_id: string; created_at: string }[];
};
