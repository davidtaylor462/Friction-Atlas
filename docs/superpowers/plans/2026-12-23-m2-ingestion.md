# M2 Data ingestion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkboxes.

**Goal:** Upload experiences (CSV, TXT) and documents (TXT, PDF, DOCX), or type one in; validate, redact and keep provenance, with visible progress.

**Architecture:** The API validates the request, stores the original in a private Supabase Storage bucket and queues a Celery job. The worker parses, redacts locally and writes rows as `atlas_app` under the organization's row-level security. Manual entry is redacted in the request.

**Tech Stack:** adds Celery + Redis, Supabase Storage, Presidio + spaCy `en_core_web_lg`, pypdf, python-docx.

**Spec:** `docs/superpowers/specs/2026-12-23-friction-atlas-design.md`

## Global Constraints

- No commit, push or branch change.
- No AI calls and no text leaves the machine.
- Unredacted text is readable only by `admin`, and each read is audited.
- The storage secret key stays server-side; the bucket is private with no browser policies.
- Every upload records an authorization attestation; every record keeps source and row, line or page.
- Limits: 10 MB per file, 5,000 records, 500 PDF pages, 20,000 characters per record.
- Columns not mapped from a CSV are discarded and listed to the user.

## Interfaces

- `ingestion.parse(filename: str, data: bytes, kind: 'experiences'|'document', text_column: str|None) -> Parsed(items: list[Item], ignored_columns: list[str], skipped: int)`; `Item(text, location, submitter, service, occurred_on, reference)`; raises `IngestError(message)` with text fit for the user.
- `redaction.redact(text: str) -> Redacted(text: str, found: dict[str,int])`
- `submitter_key(org_id, identifier: str|None) -> str|None` (HMAC-SHA256; secret `SUBMITTER_HASH_SECRET`)
- `worker.process_source(source_id, org_id, user_id)`; idempotent.
- `GET|POST /projects/{id}/sources` (multipart `file`, `kind`, `attested`, `text_column?`)
- `GET /sources/{id}`, `GET /sources/{id}/records?offset&limit`, `POST /sources/{id}/retry`
- `GET /records/{id}/original` (admin)
- `POST /projects/{id}/experiences` `{text, service?, submitter_ref?, occurred_on?, attested}`

## Review Focus

1. Hostile or broken files (empty, binary renamed, encrypted or image-only PDF, zip bomb DOCX, huge CSV cell): a clear message, never a 500 or a stuck job.
2. Excel-style CSVs (BOM, semicolons, Windows-1252, quoted newlines, blank rows) parse correctly.
3. Personal data outside the text column (file name, service, reference) is redacted or hashed.
4. Redis, storage or worker down: the source shows failed and can be retried; no duplicates on retry.
5. Cross-organization access to sources, records, originals and files: 404.

---

### Task 1: Parsing
`backend/app/ingestion.py`, `tests/unit/test_ingestion.py`
- [x] Failing tests for each format and Review Focus 1–2; implement; pass

### Task 2: Redaction
`backend/app/redaction.py`, `tests/unit/test_redaction.py`
- [x] Failing tests: email, phone, US SSN, card, IBAN, IP, person name, street address redacted; service wording, city names and dates kept; same input gives same key, different orgs differ
- [x] Implement; pass

### Task 3: Schema
New migration, `tests/isolation/test_rls.py`
- [x] Failing tests: new tables isolated; non-admin cannot select originals; composite keys reject a source pointing at another org's project
- [x] Tables `data_sources`, `experiences`, `experience_originals`, `document_chunks`, `chunk_originals`; private bucket `sources`; `app.role` request setting; pass

### Task 4: API and worker
`backend/app/{storage,worker}.py`, `backend/app/api/sources.py`, `tests/integration/test_sources.py`
- [x] Failing tests: upload-to-ready for each format; validation errors; duplicate file 409; viewer 403; archived 409; cross-org 404; queue down then retry; retry leaves no duplicates; audit entries
- [x] Implement; pass; one test run through a real Celery worker and Redis

### Task 5: Web
`frontend/src/app/(app)/projects/[id]/data/page.tsx`, `…/data/[sourceId]/page.tsx`
- [x] Failing test: `apiFetch` sends `FormData` without a JSON content type
- [x] Upload, manual entry, status with progress, errors, retry, record list, original (admin); browser flow extended

### Task 6: Docs and review
- [x] README, `.env.example`; full run from `supabase db reset`; independent review; fix findings
