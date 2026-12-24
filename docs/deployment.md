# Deploying Friction Atlas

The setup: one Linux host running Docker Compose (API, two workers, web app, Redis), a hosted
Supabase project (database, sign-in, file storage), and your own reverse proxy for TLS.

**This has not been run against a real hosted Supabase project or behind a real proxy.** The images
and `deploy/compose.yaml` were checked against the local Supabase stack. Try it with test data first.

## You need

- A Linux host with Docker and Compose. The three Python services are each capped at 3 GB of memory
  and the web app at 1 GB.
- A Supabase project, and the [Supabase CLI](https://supabase.com/docs/guides/local-development).
- Two host names with TLS, one for the web app and one for the API.
- A Claude API key, and an SMTP account for sign-up emails.

## 1. Database

From a checkout of the repository:

```sh
supabase login
supabase link --project-ref YOUR-PROJECT
supabase db push
```

Never add `--include-seed`: the seed gives the application's database role a public password.
Never run `supabase config push`: `supabase/config.toml` describes the local stack and would turn
off email confirmation.

The migrations create the `atlas_app` role without a login. In the Supabase SQL editor, give it one,
with a long random password (`openssl rand -hex 32`):

```sql
alter role atlas_app login password 'PASTE-THE-PASSWORD';
```

The application must connect as `atlas_app`, never as `postgres`: row-level security is what keeps
organizations apart, and `postgres` bypasses it.

In the project's database settings:

- Enforce SSL.
- Download the certificate and save it as `deploy/certs/supabase.crt`.
- Set the connection pooler's pool size to at least 30, or set `DB_POOL_SIZE=10` in `deploy/.env`.
  The API alone may open `DB_POOL_SIZE` connections (20 by default) and the workers need more.
- Restrict network access to the host's address, if its address is fixed.

Use the **session pooler** connection string. The direct connection needs IPv6, and the transaction
pooler does not suit this application.

## 2. Sign-in

In the Supabase dashboard, under Authentication:

| Setting | Value | Why |
|---|---|---|
| JWT signing keys | Asymmetric (ES256 or RS256) | The API rejects the legacy shared-secret tokens |
| Confirm email | On | Invitations are refused while it is off |
| Site URL | The web app's address | Confirmation links point there |
| SMTP | Your own provider | The built-in sender is for testing only |
| Minimum password length | 12 or more | The app has no second factor |
| Leaked password protection | On, if your plan has it | |

The app has no password reset screen. An administrator resets passwords in the dashboard.

## 3. Environment

```sh
cp deploy/env.example deploy/.env
chmod 600 deploy/.env
```

Fill in every line; the file explains each one. Keep a copy of `SUBMITTER_HASH_SECRET` somewhere
safe. If it changes, repeat submitters stop being matched.

The API and workers refuse to start if a setting is unsafe: a non-`https` Supabase or web address,
the local database password or secret key, a database URL without `sslmode=verify-full`, or a
missing submitter secret. `docker compose logs api` names the problem.

## 4. Start

```sh
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --build
curl http://127.0.0.1:8000/health/ready   # {"database":"ok","queue":"ok"}
```

The first build downloads the language and embedding models and takes several minutes. The backend
image is about 2.2 GB.

Run exactly one `worker-uploads`: it also schedules the hourly retention deletion. Do not publish
Redis; it has no password and relies on being reachable only by these services.

## 5. Reverse proxy

The API listens on `127.0.0.1:8000` and the web app on `127.0.0.1:3000`. Point a TLS proxy at them,
using the two host names in `CORS_ORIGINS` and `NEXT_PUBLIC_API_URL`. Set in the proxy:

- A request body limit of about 11 MB (uploads are at most 10 MB).
- Rate and connection limits, especially on the API. The application has none per address, and an
  upload's body is read before the caller is checked.
- A read timeout of at least 5 minutes: creating a large PDF or starting an upload can be slow.

The web app's address is built into its image. After changing `NEXT_PUBLIC_API_URL`,
`SUPABASE_URL` or the publishable key, start again with `--build`.

## 6. First organization

Creating organizations is closed on a hosted installation.

1. Set `ALLOW_NEW_ORGANIZATIONS=true` and run the `up -d` command again.
2. Register, confirm your email, and create your organization.
3. Set it back to `false` and run `up -d` again.

Invite others from Settings. The app does not email invitations: send the person the code shown
there. It works for 7 days.

## Cost

Each organization is limited to `AI_DAILY_TOKEN_LIMIT` tokens in 24 hours (5 million by default) and
`MAX_ACTIVE_JOBS` jobs at once. A job already running can pass the limit. Also set a spend limit on
the Claude Console workspace that owns the API key.

## Backups

The data is in Supabase: turn on its backups. Deleting something in the app, or retention deleting
it, does not remove it from existing backups, so choose a backup period that matches what you promise.
Database backups do not include the uploaded files in storage.

## Updating

```sh
git pull
supabase db push
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --build
```

Back up first. Migrations have no automatic undo.

## Monitoring

`GET /health/ready` answers 503 when the database or queue is down. It does not check the workers,
so also watch `docker compose ps` and their logs: uploads or analyses that stay queued mean a worker
has stopped.

## Not covered

No CI, no high availability, no log collection or alerting, and no Kubernetes or platform service
files. See the [security review](security-review.md) for the risks still open.
