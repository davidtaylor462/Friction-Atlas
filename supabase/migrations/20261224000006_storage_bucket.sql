-- The bucket for original uploads. config.toml creates it locally, but `supabase db push` does
-- not carry that to a hosted project. No storage policy is added: only the server's secret key
-- can reach the files.
insert into storage.buckets (id, name, public, file_size_limit)
values ('sources', 'sources', false, 10485760)
on conflict (id) do update set public = false, file_size_limit = 10485760;
