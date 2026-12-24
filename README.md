# Friction Atlas

Social friction intelligence: find recurring problems people have with institutions, and
investigate them with traceable evidence.

**Status: all 7 milestones built; 3 and 4 not yet accepted.** Everything is tested with a stand-in
for Claude. **Nothing has been run against the real Claude API**, so the quality of its patterns,
hypotheses, verification and proposals is unmeasured, and no hosted deployment has been made.

- [Design and milestones](docs/superpowers/specs/2026-12-23-friction-atlas-design.md)
- [Deploying](docs/deployment.md)
- [Security review](docs/security-review.md)

## Requirements

Docker, [Supabase CLI](https://supabase.com/docs/guides/local-development), Python 3.12,
[uv](https://docs.astral.sh/uv/), Node 24, pnpm, Redis.

The first `uv sync` downloads a language model of about 380 MB, used for redaction. The first
analysis downloads an embedding model of about 130 MB.

## Run locally

```sh
# 1. Database and auth (applies migrations and the local seed on first start)
supabase start -x studio,imgproxy,realtime,edge-runtime,logflare,vector,mailpit,postgres-meta,supavisor

# 2. API on http://localhost:8000 (no .env needed for the local stack)
cd backend
uv sync
uv run uvicorn app.main:app --port 8000

# 3. Queue and background worker, each in another terminal
redis-server --bind 127.0.0.1
cd backend && uv run celery -A app.worker worker -Q celery --concurrency 2 -B  # uploads, retention
cd backend && uv run celery -A app.worker worker -Q analysis --concurrency 1   # analyses

# 4. Web app on http://localhost:3000, in another terminal
cd frontend
pnpm install
cp .env.example .env.local   # paste the publishable key from `supabase status`
pnpm dev
```

The local Supabase stack listens on all network interfaces with shared default keys. Do not run
it on an untrusted network, and stop it with `supabase stop` when done.

## AI analysis

Uploading and redaction need no AI account. Analysis needs a Claude API credential: sign in with
`ant auth login` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)),
or copy `backend/.env.example` to `backend/.env` and set `ANTHROPIC_API_KEY`. Restart the API and
the worker afterwards.

- Only redacted text is sent. The default model, `claude-opus-5-6`, requires 30-day data
  retention; organizations with zero data retention need a different `ANALYSIS_MODEL`.
- If the model declines a request, Anthropic's server-side fallback may answer with another
  model. The model that answered is recorded for every call.
- Each record is read once. A later run sends only new records, then regroups. An identical
  request is answered from the saved result, so retries and unchanged reruns are not paid twice.
- A run longer than 45 minutes hands over to a new job and carries on.
- Projects up to 10,000 records are accepted, but nothing that large has been timed.
- Above 120 records, grouping happens in batches. Lone reports are matched to groups afterwards,
  but a problem spread very thinly across batches can still be missed.
- A problem is "recurring" when 5 different submitters report it (project setting
  `min_independent`).

### Investigating a pattern

"Investigate causes" on a pattern sends its reports, and whatever the investigator's search finds
in reports and documents, to the model. It must offer at least two explanations. Then:

- code rejects any quote that is not in the cited record, and any record the model was not shown;
- a second call, which sees the claims and the cited text but not the reasoning, judges them;
- confidence is computed from the counts of people and documents behind each explanation.

Nothing is a proven cause, and nothing is published. An investigation makes several requests, up
to about 13, and is not resumed or cached: running it again pays again.

### Review and reports

An admin or analyst approves, rewords or rejects each item of an investigation, then approves or
rejects the whole. A claim with no quote behind it can only be rejected. A rewording is shown
beside the AI's own words and marked as not checked. Changing a decision reopens the review.

Approved investigations appear under **Reports** and export as HTML or PDF, with quotes and their
source file and row. The AI's notes can repeat words from anything it read, so deleting any
record an investigation read ends its approval and export: investigate again. A
downloaded file is a copy outside the application: deleting data does not reach it.

The PDF font covers Latin, Greek and Cyrillic (DejaVu, licence in
`backend/app/report/fonts/LICENSE`); other characters print as a visible mark, and the HTML
export shows any script.

### Opportunities and the map

On an approved investigation, an admin or analyst can ask for proposed improvements. The model is
given only the approved items, in the reviewer's wording. Code drops any proposal that is not tied
to one, and ranks the rest from the model's estimates of impact, complexity, cost and time, the
number of people affected and the strength of the evidence. A proposal resting only on findings,
which carry no confidence rating, shows "not rated" and is ranked on the other terms. Accepting or dismissing a proposal
records a decision; nothing is carried out. Proposals are marked out of date when the approval
they came from no longer stands.

A project's **friction map** shows the reports in its patterns by service and journey stage.
Pattern pages list other patterns that share people, a service and stage, or similar wording.
Neither says that one problem causes another.

### Members, retention and deletion

Admins invite people by email address under **Settings**. No email is sent: the admin passes on
the invitation's code, and the person registers with that address and enters it. The code works
for a week. A hosted installation must also require email confirmation, and the API refuses
invitations until it does. Removing or demoting an admin withdraws the invitations they sent.

Admins can delete a data source or a project, after a preview of what goes with it. Deleting a
source also deletes the patterns built on its records, every investigation that read one of them
(approved ones too, with their reports and proposals), and saved AI replies that could repeat its
text. It cannot be undone, and does not reach downloaded files or database backups.

A retention period, set under **Settings**, deletes data sources that many days after upload. It
runs hourly, on the worker started with `-B`.

### Demo data and evaluation

[demo/](demo/) holds 100 **synthetic** records and a policy document, all invented. Upload
`synthetic-demo-experiences.csv` to a project to try the analysis. `answer_key.json` records
what was planted and is never loaded by the application.

```sh
cd backend
uv run python -m evals.run      # are the planted problems found, and only those?
uv run python -m evals.verify   # does verification reject claims their quotes do not support?
```

## Test

With the local Supabase stack running:

```sh
supabase db reset                       # erases local data
(cd backend && uv run pytest && uv run ruff check .)
(cd frontend && pnpm test && pnpm lint && pnpm build)
e2e/run.sh                              # browser check of the whole flow; needs Google Chrome
```

`e2e/run.sh` starts its own Redis, API, web app and a test-only worker that stands in for Claude,
so it makes no paid call. Stop your own API and web app first: it uses ports 8000 and 3000.

The evaluation scripts above are the only thing that measures the AI. They call the real API.

## How data stays separated

- Tables are in the `atlas` schema, which Supabase's public Data API does not expose.
- The API connects as `atlas_app`, a role that cannot bypass row-level security, and sets the
  caller's user and organization for each transaction.
- The audit log can be added to and read, not changed.

## Uploaded data

- Originals are stored in a private bucket and, per record, in admin-only tables. Viewing an
  original is logged.
- Redaction runs locally and **will miss some personal data**, especially unusual names and
  non-US formats. Remove what you can before uploading.
- English only.
- Documents are searched during investigations; they do not create friction patterns.

## Limits

Each organization may use 5 million tokens in 24 hours and have 3 jobs waiting or running
(`AI_DAILY_TOKEN_LIMIT`, `MAX_ACTIVE_JOBS`). New organizations can be created by anyone on a local
installation and by nobody on a hosted one unless `ALLOW_NEW_ORGANIZATIONS=true`.

## Hosted deployment

Do not expose the local setup. Its passwords and keys are public, and `supabase/config.toml` does
not require email confirmation. Follow [docs/deployment.md](docs/deployment.md), and never run
`supabase config push` or `db push --include-seed` against a hosted project.
