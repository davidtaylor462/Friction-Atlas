# M1 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** Register, log in, create an organization and projects, with cross-organization isolation and an audit log.

**Architecture:** Next.js signs in with Supabase Auth and calls FastAPI with the access token. FastAPI queries PostgreSQL as a restricted role under row-level security. Tables live in an `atlas` schema that Supabase's public Data API does not expose.

**Tech Stack:** Supabase CLI (Postgres, Auth), Python 3.12, uv, FastAPI, psycopg 3, PyJWT, pytest; Next.js, TypeScript, Tailwind, shadcn/ui, Vitest, pnpm.

**Spec:** `docs/superpowers/specs/2026-12-23-friction-atlas-design.md`

## Global Constraints

- No commit, push or branch change; hand over the commit message.
- Every tenant table carries `organization_id`; UUID keys; timestamps.
- The app's database role cannot bypass row-level security.
- No secrets in the repository or frontend bundle (the Supabase publishable key is public by design).
- No hardcoded metrics; no buttons or links without a working action.
- Colors: `#101827` `#344054` `#F7F8FA` `#FFFFFF` `#3979C6` `#E99B46` `#27845B`.
- Roles: `admin`, `analyst`, `viewer`.

## Review Focus

1. A signed-in user with no organization: told to finish setup, never a 500 (Task 2).
2. Registering twice (double click, retry): 409, one organization (Tasks 1, 2).
3. Blank or whitespace-only names: 422 (Task 2).
4. Another organization's project ID, or a malformed one: 404 or 422, no leak (Task 2).
5. API or auth unreachable, or session expired: visible error or redirect to `/login`, not an endless spinner (Task 3).

---

### Task 1: Database, roles and isolation

**Files:** Create `supabase/config.toml` (via `supabase init`), `supabase/migrations/20261223000000_foundation.sql`, `supabase/seed.sql`, `backend/pyproject.toml`, `backend/tests/conftest.py`, `backend/tests/isolation/test_rls.py`

**Produces:** role `atlas_app`; schema `atlas` with `organizations`, `users`, `projects`, `audit_logs`; per-transaction settings `app.user_id`, `app.org_id`; `atlas.register_organization(email text, name text, org_name text, industry text) returns uuid` (acts for `app.user_id`; raises unique violation if already registered).

- [x] Write failing tests: `test_org_cannot_read_other_orgs_rows`, `test_cannot_insert_project_for_other_org`, `test_cannot_update_or_delete_other_orgs_project`, `test_no_context_sees_nothing`, `test_audit_log_is_append_only`, `test_second_registration_rejected`, `test_app_role_cannot_bypass_rls`
- [x] Run `uv run pytest tests/isolation` and see them fail
- [x] Write the migration (RLS enabled and forced; no grants to `anon`/`authenticated`); local role password in `seed.sql`
- [x] `supabase db reset`; tests pass

### Task 2: API

**Files:** Create `backend/app/{main.py,core/{config,auth}.py,db/session.py,api/{me,organizations,projects,dashboard,audit}.py,schemas.py}`, `backend/tests/integration/test_api.py`, `.env.example`

**Consumes:** Task 1. **Produces:**
- `GET /health`
- `GET /me` → `{id,email,name,role,organization}`; `role`/`organization` null before setup
- `POST /organizations` `{name,organization_name,industry}` → 201; 409 if repeated
- `GET|POST /projects`, `GET|PATCH /projects/{id}` (writes: admin, analyst)
- `GET /dashboard` → `{project_count, recent_activity[]}`
- `GET /audit-logs` (admin)
- Without an organization, tenant routes return 403 `organization_required`

- [x] Write failing tests with real tokens from local Auth: `test_requires_token` (401), `test_rejects_forged_token` (401), `test_me_before_setup`, `test_tenant_route_before_setup` (403), `test_register_then_create_project`, `test_register_twice` (409), `test_blank_names` (422), `test_cross_org_project` (404 on GET and PATCH, absent from list and dashboard), `test_malformed_id` (422), `test_viewer_cannot_write` (403), `test_writes_are_audited`, `test_data_api_does_not_expose_tables`
- [x] See them fail; implement; see them pass

### Task 3: Web app

**Files:** Create `frontend/` with routes `/login`, `/register`, `/dashboard`, `/projects`, `/projects/[id]`; `src/lib/{supabase,api}.ts`; `src/components/{app-shell,auth-gate}.tsx`; `src/lib/api.test.ts`

**Consumes:** Task 2 routes. **Produces:** `apiFetch<T>(path: string, init?: RequestInit): Promise<T>` throwing `ApiError {status, message}`.

- [x] Write failing tests: attaches bearer token; 401 signs out; network failure gives a readable `ApiError`; 422 detail becomes a readable message
- [x] Implement client, then pages with loading, empty and error states and a persistent sidebar (only working destinations)
- [x] `pnpm test`, `pnpm lint`, `pnpm build` pass
- [x] Drive register → create project → log out → log in in a real browser, desktop and mobile widths

### Task 4: Run instructions and review

**Files:** Modify `README.md`; create `.gitignore`

- [x] README: setup, run, test
- [x] Full test run from `supabase db reset`
- [x] Independent review of the milestone; fix findings
