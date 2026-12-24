# Friction Atlas

Social friction intelligence: find recurring problems people have with institutions, and
investigate them with traceable evidence.

**Status: milestone 1 of 7.** Registration, organizations, projects, tenant isolation and an
audit log work. Data upload and AI analysis are not built yet.

- [Design and milestones](docs/superpowers/specs/2026-12-23-friction-atlas-design.md)

## Requirements

Docker, [Supabase CLI](https://supabase.com/docs/guides/local-development), Python 3.12,
[uv](https://docs.astral.sh/uv/), Node 24, pnpm.

## Run locally

```sh
# 1. Database and auth (applies migrations and the local seed on first start)
supabase start -x studio,imgproxy,realtime,storage-api,edge-runtime,logflare,vector,mailpit,postgres-meta,supavisor

# 2. API on http://localhost:8000 (no .env needed for the local stack)
cd backend
uv sync
uv run uvicorn app.main:app --port 8000

# 3. Web app on http://localhost:3000, in another terminal
cd frontend
pnpm install
cp .env.example .env.local   # paste the publishable key from `supabase status`
pnpm dev
```

The local Supabase stack listens on all network interfaces with shared default keys. Do not run
it on an untrusted network, and stop it with `supabase stop` when done.

## Test

```sh
supabase db reset                       # erases local data
(cd backend && uv run pytest && uv run ruff check .)
(cd frontend && pnpm test && pnpm lint && pnpm build)
uv run --no-project --with playwright python e2e/flow.py   # with the API and web app running
```

## How data stays separated

- Tables are in the `atlas` schema, which Supabase's public Data API does not expose.
- The API connects as `atlas_app`, a role that cannot bypass row-level security, and sets the
  caller's user and organization for each transaction.
- The audit log can be added to and read, not changed.

## Before any hosted deployment

Deployment is milestone 7. Until then, note that `supabase/seed.sql` sets a **local-only**
database password, and that email confirmation is off in the local configuration.
