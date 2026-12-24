import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

export const isConfigured = Boolean(url && key && process.env.NEXT_PUBLIC_API_URL);

let client: SupabaseClient | undefined;

export function supabase(): SupabaseClient {
  if (!url || !key) throw new Error("Supabase is not configured. See frontend/.env.example.");
  return (client ??= createClient(url, key));
}
