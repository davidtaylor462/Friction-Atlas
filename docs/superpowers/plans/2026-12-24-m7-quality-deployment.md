# Milestone 7: tests, security review, deployment — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** A clean setup from the README works, the app has had a security review, and there is a
documented way to run it in production.

**Spec:** [design](../specs/2026-12-23-friction-atlas-design.md) §7 (M7); brief roadmap phase 6.

## Global Constraints

- Work on `main`. No commit, push or branch change.
- Nothing is deployed to any hosted service. No call to the real Claude API.
- Migrations already committed are not edited.

## Rulings

| Ruling | Cost if wrong |
|---|---|
| Deployment target: Docker Compose on one Linux host, hosted Supabase, TLS by a reverse proxy | Another platform needs its own service file; the images still apply |
| An unsafe production setting stops the app at startup rather than warning | A deployment fails until the setting is fixed |
| AI evaluation tests stay manual: they call the paid API | Quality stays unmeasured until someone runs them |
| No CI service is configured | Tests run only when someone runs them |

## Review Focus

- A production start with a local default still in place.
- A route added later with no authorization.
- An image that carries a secret, or runs as root.
- README or deployment steps that only work because this machine is already set up.

### Task 1: Access tests

**Files:** Create `backend/tests/isolation/test_access.py`, `backend/tests/isolation/test_catalog.py`.

- [x] Every API route is listed with the roles allowed; a route missing from the list fails.
      Anonymous gets 401, an outsider never gets data, each role gets 403 where not allowed.
- [x] Every `atlas` table has row-level security enabled and forced; `atlas_app` cannot bypass it;
      security definer functions pin `search_path` and are not executable by `public`.
- [x] Show each test can fail (temporary mutation), then restore.

### Task 2: Production safety

**Files:** Modify `backend/app/core/config.py`, `app/main.py`, `app/api/settings.py`,
`frontend/next.config.ts`. Test `backend/tests/unit/test_hardening.py`, `tests/integration/test_settings.py`.

- [x] `Settings.local` (Supabase on this machine). When not local, refuse to start with the local
      database password, the local secret key, or a CORS origin that is not https.
- [x] When not local: no `/docs`, `/redoc`, `/openapi.json`.
- [x] API responses: `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.
- [x] When not local, accepting an invitation is refused while Supabase does not require email
      confirmation.
- [x] Web responses: frame, content-type, referrer and transport headers.
- [x] `GET /health/ready` reports database and queue.

### Task 3: Deployment

**Files:** Create `backend/Dockerfile`, `backend/.dockerignore`, `frontend/Dockerfile`,
`frontend/.dockerignore`, `deploy/compose.yaml`, `deploy/env.example`, `docs/deployment.md`.

- [x] Images run as a non-root user and hold no secrets; models are in the backend image.
- [x] Compose: api, uploads worker with beat, analysis worker, web, redis with persistence.
- [x] Guide: Supabase project, migrations without the seed, the `atlas_app` password, auth
      settings, environment, proxy, first admin, backups, updates, what is not covered.
- [x] Build both images and start the services against the local Supabase; register and upload.

### Task 4: End-to-end and clean setup

**Files:** Create `e2e/run.sh`; modify `README.md`.

- [x] One command starts Redis, API, test worker and web app, runs `flow.py`, stops what it started.
- [x] From a fresh clone in the scratchpad, follow the README word for word; fix what breaks.

### Task 5: Security review

**Files:** Create `docs/security-review.md`.

- [x] Independent review of the whole application; dependency audits.
- [x] Fix Critical, High and reasonable Medium findings, each with a failing test first.
- [x] Record every finding, its status, and the accepted risks, including earlier deferred ones.

### Task 6: Verify and report

- [x] Backend and frontend tests, lint, build, browser flow. Stop what was started. Report.
