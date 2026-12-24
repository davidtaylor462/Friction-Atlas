-- LOCAL DEVELOPMENT ONLY. This password is public. NEVER apply this file to a hosted project:
-- `supabase db push --include-seed` and `supabase db reset --linked` would both run it.
-- In production set a strong password for atlas_app by hand.
alter role atlas_app login password 'atlas_app_local';
