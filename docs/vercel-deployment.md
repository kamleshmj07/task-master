# Deploying Task Master on Vercel

A step-by-step guide, written on 2026-11-25. Start on a free Vercel address
(for example `https://task-master.vercel.app`) and add your own domain later
without code changes. Read it once end to end before starting. Steps marked
**(code)** are changes to make in the repo first, on a branch; everything
else is clicks and settings.

## The shape of it

```
                 https://task-master.vercel.app        (one Vercel project)
                 |                                  |
          /  (everything else)                   /api/...
          web app: static Vite build             API: FastAPI as a Vercel
          + security headers                     Function (Python)
                                                    |
                                     Neon Postgres (free plan, via the Vercel
                                     Marketplace), pooled connection

   GitHub Actions: migrate the database, then deploy; the daily clean-up job
```

**Why one project and one address.** Sign-in keeps its refresh token in a
`SameSite=Strict` cookie, which the browser only sends when the web app and
the API are the same site. `vercel.app` is on the public suffix list, so two
Vercel projects (`task-master-web.vercel.app` and
`task-master-api.vercel.app`) count as two different sites and sign-in would
break. Serving both from one project on one address, with the API under
`/api`, makes every API call same-origin: the cookie works, no CORS is
involved, and later a custom domain just replaces the address.

**Why this works on Vercel now.** Vercel runs the API as short-lived
serverless copies. Since PR #9 the rate limits and the login throttle live in
Postgres and the one-process lock is gone, so any number of copies share them
correctly.

**Cost: nothing to start.** Vercel Hobby and Neon Free are free, with limits:

- **Vercel Hobby is for personal, non-commercial use only**, and pauses a
  project that reaches its monthly limits (no overage billing). Before
  charging anyone (premium features), move to Pro ($20/month plus usage).
- **Neon Free:** about 0.5–1 GB storage and 100 compute hours per project a
  month (sources differ). The database sleeps when idle and takes a moment
  to wake. Backups are limited, so step 10 adds our own.
- **Cold starts:** the first API request after a quiet spell takes a second
  or two longer while Vercel starts the function.
- **The address:** `task-master.vercel.app` is shared Vercel space. It works
  fine, but it looks less trustworthy than your own domain for a public
  launch (Part F).

## Part A: prepare the code **(code)**

Do these on a branch (for example `deploy/vercel` from `master`), with tests,
then merge before Part B.

### A1. One Vercel project for web and API

**Done:** the root `vercel.json`. Vercel's "Services" (in beta, available on
all plans including Hobby) let one project hold a frontend and a backend,
routed by path:

- `web` service: root `web/`, Vite, installed from the repo root (it needs
  `packages/api-client` from the npm workspace), built with `VITE_API_URL=/api`,
  with the security headers (A8);
- `api` service: root `backend/`, entrypoint `app:app` (A2);
- rewrites: `/api/(.*)` to `api`, everything else to `web`.

Vercel's docs say a service receives the **original** request path:
`/api/goals` arrives as `/api/goals`, not `/goals`. So the API serves its
routes under `/api` (A3).

If Services ever fail, the fallback is two projects where the web project's
`vercel.json` rewrites `/api/:path*` to the API project's address (a proxy).
That keeps one address for the browser, but check the API still sees real
visitor addresses, not Vercel's proxy (step 11, point 6).

### A2. A Vercel entrypoint for the API

**Done:** `backend/app.py`. Vercel finds a FastAPI app named `app` in `app.py`, `index.py`, `main.py` and
similar names. Our app is built by a factory, so add `backend/app.py`:

```python
"""Vercel entrypoint: the API app, built from environment settings."""

from task_master.main import create_app

app = create_app()
```

If Vercel does not pick it up, name it in `backend/pyproject.toml`:

```toml
[tool.vercel]
entrypoint = "app:app"
```

Python: the project uses 3.14, which Vercel lists as supported. Vercel reads
`pyproject.toml` and `uv.lock`; if a build fails on dependencies, export a
`requirements.txt` with `uv export --no-dev --no-hashes > requirements.txt`.

### A3. Serving the API under `/api`

**Done:** the setting `TASK_MASTER_API_PREFIX` (default empty, so local
development is unchanged). Set to `/api`, every route, the development docs,
the rate-limit exemption for the health checks, and the **refresh cookie
path** move under it. The cookie path matters most: behind `/api` it must be
`/api/auth/web`, or the browser never sends the cookie back and users are
signed out on every reload.

### A4. Web app calls the API on the same address

**Done:** the web app is built with `VITE_API_URL=/api` (a relative
address), so every call goes to `https://<your address>/api/...`. Its check
for sign-in calls (which must never trigger a token refresh) now works
under a prefix too.

### A5. Database connections fit for serverless

**Done:** the setting `TASK_MASTER_DATABASE_POOLED`. Each function copy would otherwise keep its own pool of connections. Use
Neon's **pooled** connection (PgBouncer in transaction mode) and stop asyncpg
from caching prepared statements, which PgBouncer cannot share. When
`TASK_MASTER_DATABASE_POOLED=true`, the engine is created with:

```python
create_async_engine(
    url,
    poolclass=NullPool,
    connect_args={"statement_cache_size": 0, "prepared_statement_cache_size": 0},
)
```

Neon's connection strings end in `?sslmode=require&channel_binding=require`,
which asyncpg does not accept. Our URL must use the asyncpg driver and
`ssl=require` instead:

```
postgresql+asyncpg://USER:PASSWORD@HOST-pooler.REGION.aws.neon.tech/DB?ssl=require
```

The same host without `-pooler` is the **direct** connection, used for
migrations and the clean-up job.

### A6. A health check that includes the database

**Done:** `/health` stays a quick "the API is up" answer, and the new
`/health/ready` also runs `SELECT 1`, answering 503 if the database is
unreachable. Frequent uptime checks call `/health`; `/health/ready` is for a
daily check and after deploys, because each call wakes the database (see
step 9).

### A7. The real client address

No code change: a setting for the Vercel project (step 5). Vercel puts the visitor's address in `x-forwarded-for` and overwrites any
value the visitor sent, so on Vercel the header can be trusted. Set
`TASK_MASTER_TRUSTED_PROXIES=["*"]` in production so rate limits and the
login throttle see real addresses. Only do this on Vercel: anywhere the API
can be reached directly, `*` would let clients fake their address.

### A8. Security headers for the web app

**Done**, in the `web` service of the root `vercel.json`:  the headers from `docs/security.md` for the
web app's pages. Because the API is on the same address, `connect-src` is
simply `'self'`:

```json
{
  "headers": [
    {
      "source": "/(.*)",
      "headers": [
        { "key": "Content-Security-Policy", "value": "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' https://*.ingest.sentry.io https://*.ingest.us.sentry.io https://*.ingest.de.sentry.io; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'" },
        { "key": "Strict-Transport-Security", "value": "max-age=31536000; includeSubDomains" },
        { "key": "X-Content-Type-Options", "value": "nosniff" },
        { "key": "Referrer-Policy", "value": "strict-origin-when-cross-origin" },
        { "key": "Permissions-Policy", "value": "camera=(), microphone=(), geolocation=()" }
      ]
    }
  ]
}
```

The API sets its own, stricter headers on `/api` responses.

### A9. Deploy workflow: migrate, then deploy

Vercel deploys on every push by itself, which could put new API code live
before the database is migrated. Instead:

1. In the root `vercel.json`, turn off Git deploys:
   `"git": { "deploymentEnabled": false }`.
2. `.github/workflows/deploy.yml` (done) runs after CI passes on a push to
   `master`, or by hand from `master`: it runs `uv run alembic upgrade head`
   against the **direct** database URL, then deploys with the Vercel CLI
   (pinned, `vercel deploy --prod`). One deploy runs at a time and is never
   cancelled halfway. Migrations run before the new code is live, so they
   must keep working with the code still running (add columns and tables
   first, drop them in a later release).

### A10. The daily clean-up job

`.github/workflows/cleanup.yml` (done) runs daily at 03:00 UTC (and by
hand), running `uv run python -m task_master.cleanup` with the **direct**
database URL. It deletes old finished tasks, read notifications
and ended rate-limit windows.

### A11. Tests and docs

Tests for the root path and cookie path, the pooled engine settings,
`/health`, and a relative API address in the web app; update `CLAUDE.md`,
`docs/security.md` and `backend/README.md`. Then merge.

## Part B: accounts and services

### 1. Create the Vercel account

Sign up at vercel.com with GitHub, on the Hobby plan, and allow access to the
`task-master` repository.

### 2. Create the database

Vercel → Storage (Marketplace) → Neon → Free plan. Pick the region closest to
your users and remember it: the API function should run in the same region.
Vercel adds `DATABASE_URL` (pooled) and `DATABASE_URL_UNPOOLED` (direct) to
the connected project. We do not use them as they are (see A5); copy them to
build our two URLs:

- **Pooled, for the API:** `postgresql+asyncpg://…-pooler…/DB?ssl=require`
- **Direct, for migrations and clean-up:** `postgresql+asyncpg://…(no -pooler)…/DB?ssl=require`

### 3. Generate the auth secret

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep it in a password manager. Never commit it.

## Part C: the project

### 4. Create the project

Vercel → Add New → Project → import `task-master`:

- **Project name:** `task-master` (this becomes `task-master.vercel.app`; if
  taken, Vercel adds a suffix, and that is your address)
- **Root Directory:** the repository root (the root `vercel.json` from A1
  points at `web` and `backend`)
- **Function region** (Settings → Functions): the same region as Neon.

**Watch out: import the existing repository, don't create a new one.**
On the first go-live (2026-12-01), Vercel's new-project flow created a
private one-commit copy, `kamleshmj07/anti-procrastinator`, instead of
using `task-master`. The GitHub secrets and `PRODUCTION` of step 6 then went
into the copy, so `task-master` had none and the first deploy skipped
itself. The fix was to add the secrets to `task-master` (secrets cannot be
moved, only entered again) and delete the copy, which the owner did on
2026-12-01. Nothing depended on the copy. Deploys come from `task-master`'s
workflow through the Vercel CLI and the project ID, and Vercel's own Git
deploys are off (`git.deploymentEnabled` is false). If you like, connect
`task-master` under Vercel → project → Settings → Git. That link only shows
commit details.

Vercel Hobby protects **preview** deployments behind a Vercel sign-in by
default; the production address stays public. That is fine.

### 5. Environment variables (Production)

Replace `task-master.vercel.app` with your actual address.

| Name | Value |
| --- | --- |
| `TASK_MASTER_ENVIRONMENT` | `production` |
| `TASK_MASTER_DATABASE_URL` | the pooled URL from step 2 |
| `TASK_MASTER_DATABASE_POOLED` | `true` |
| `TASK_MASTER_AUTH_SECRET` | the secret from step 3 |
| `TASK_MASTER_CORS_ORIGINS` | `["https://task-master.vercel.app"]` |
| `TASK_MASTER_TRUSTED_PROXIES` | `["*"]` |
| `TASK_MASTER_API_PREFIX` | `/api` |

Production refuses to start without an HTTPS origin and a 32+ character
secret, so a typo shows up as a failed deploy, not a weak setup. (All calls
are same-origin, so CORS is not used, but production still requires the
origin to be set.)

## Part D: GitHub automation

### 6. Secrets for the workflows

GitHub → repository → Settings → Secrets and variables → Actions:

| Secret | Value |
| --- | --- |
| `DATABASE_URL_DIRECT` | the direct URL from step 2 |
| `VERCEL_TOKEN` | Vercel → Account Settings → Tokens → create |
| `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | from the project → Settings → General |
| `BACKUP_PASSPHRASE` | a long random passphrase for the backups (step 10); keep a copy in your password manager |

Deploy, clean-up and backup stay off until the repository **variable**
`PRODUCTION` is `on` (same page, Variables tab), so they never fail while
the accounts are still being set up.

### 7. First deploy

Set the variable `PRODUCTION` to `on`, then run the `Deploy` workflow from
`master` (Actions → Deploy → Run workflow), or push to `master`: it migrates
the empty Neon database to the latest schema, then deploys web and API
together.

### 8. Check the API is reachable

Open `https://task-master.vercel.app/api/health/ready`. It should answer
`{"status": "ok"}`, which means the API runs and reaches the database. A 404
means `TASK_MASTER_API_PREFIX` is not `/api`; a 503 means the database URL is
wrong or Neon is unreachable.

### 9. Monitoring (and letting the database sleep)

**Why it matters.** Neon's free plan gives about 100 compute hours a month
and saves them by putting the database to sleep after about 5 minutes
without queries. Anything that queries the database every few minutes keeps
it awake all month (roughly 180 compute hours at the smallest size), and
Neon would then pause it until the next month, taking the app down. The app
itself already hibernates when unused: the API only runs while answering a
request, and only these wake the database:

| What | How often | Wakes the database? |
| --- | --- | --- |
| People using the app | When used | Yes |
| `/api/health` | Any | **No**: no query, and exempt from rate limiting |
| `/api/health/ready` | Once a day (uptime check), after deploys | Yes, for a few minutes |
| Clean-up job | Daily | Yes, briefly |
| Backup | Nightly | Yes, briefly |

**The uptime check** is the `Uptime check` workflow
(`.github/workflows/uptime.yml`), free because the repository is public. It
calls `/api/health` every 15 minutes and `/api/health/ready` once a day at
07:00 UTC, retrying for about a minute so a sleeping database can wake.
GitHub emails you when a run fails.

**Turn it on:** GitHub → repository → Settings → Secrets and variables →
Actions → Variables:

| Variable | Value |
| --- | --- |
| `APP_URL` | `https://task-master.vercel.app` (no trailing slash needed) |
| `UPTIME_CHECK` | `on` |

**Turn it off:** set `UPTIME_CHECK` to `off` (or delete it). Every run is
then skipped. To stop the schedule entirely, Actions → Uptime check → "…" →
Disable workflow; "Enable workflow" brings it back.

**Check right now:** Actions → Uptime check → Run workflow. A manual run
checks `/api/health/ready`, including the database.

Notes:

- GitHub may start scheduled runs a few minutes late; fine for this.
- In public repositories GitHub disables scheduled workflows after 60 days
  without repository activity; it emails first, and one click re-enables it.
- Prefer an outside monitor (UptimeRobot, Better Stack)? Point it at
  `/api/health` only, never every few minutes at `/api/health/ready`. Its
  pause and resume buttons do the same job as `UPTIME_CHECK`.

Logs: Vercel → the project → Logs shows API errors and our JSON security
logs.

### 10. Backups

Neon Free keeps only a short restore window, so `.github/workflows/backup.yml`
(done) runs `pg_dump` every night at 02:30 UTC (and by hand). The repository is
public and anyone signed in to GitHub can download its artifacts, so the dump
is encrypted with `BACKUP_PASSPHRASE` (AES-256) before it is stored, as a
workflow artifact kept 30 days. Without the passphrase a backup cannot be
restored.

To restore (test this once into a scratch database, so you know it works):

1. Actions → Backup → a run → download the `task-master-backup-…` artifact
   and unzip it.
2. Decrypt: `gpg --pinentry-mode loopback --decrypt --output backup.dump task-master-….dump.gpg`
   (asks for the passphrase in the terminal). On Windows run it in your own
   Git Bash window: started from a tool without a terminal, gpg can hang
   waiting for its passphrase window.
3. Restore into an empty database with a libpq URL (`postgresql://…?sslmode=require`):
   `pg_restore --no-owner --no-privileges --dbname "$URL" backup.dump`.
   Use `pg_restore` from Postgres 18 or newer (Neon runs Postgres 18).
   A throwaway database works too:
   `docker run -d --rm --name restore-test -e POSTGRES_PASSWORD=x postgres:18.7-alpine`,
   then `docker cp backup.dump restore-test:/tmp/` and
   `docker exec restore-test pg_restore -U postgres --no-owner --no-privileges --exit-on-error -d postgres /tmp/backup.dump`
   (in Git Bash, set `MSYS_NO_PATHCONV=1` first so `/tmp/…` is not turned
   into a Windows path). Delete the decrypted file afterwards.

**Restore tested on 2026-12-02:** the backup from run 46875633548 decrypted
with the saved passphrase and restored with no errors into Postgres 18.7, at
the latest migration, with every table's rows present.

## Part E: check it

### 11. Smoke test

1. `/api/health/ready` answers `{"status": "ok"}`; `/api/docs` answers 404
   (hidden in production).
2. Open the address, create an account, sign in, then **reload the page**:
   you stay signed in. This proves the refresh cookie and its path work.
3. Add a goal, a task and a routine; tick a step.
4. Enter a wrong password 5 times: the 5th is locked for a minute.
5. Browser dev tools → Network → the page's response headers include the
   Content-Security-Policy, and the console shows no CSP errors.
6. From another network (phone data), sign in normally while step 4's lock
   is still on: you are not locked out, which shows visitor addresses are
   seen correctly.
7. Run the `cleanup` workflow by hand once; it succeeds.

### 12. Checklist after 60 days

The nightly backup, the daily clean-up, the uptime check and the hourly
reminders are scheduled GitHub workflows. In a public repository, GitHub switches scheduled
workflows off after 60 days without activity (such as commits). It sends a
warning email first, which is easy to miss, and once they are off they do
not fail, they just stop, so no failure email arrives either. A break from
coding could leave production without backups.

- Make a commit at least every couple of months, even a small one.
- Now and then, open Actions → Backup (and Clean-up, Uptime check, Reminders) and check
  the latest run is recent. If GitHub has switched a workflow off, it shows
  a banner there with a button to turn it back on.
- After turning one back on, run Backup by hand once and check it succeeds.

### 13. Phone reminders

Reminders are off until the API has a VAPID key pair (it signs each push so
the browsers' push services accept it) and the hourly workflow has a secret
to call the API with.

1. Make the key pair on your computer, from `backend/`:
   `uv run python -m task_master.push keys`. It prints two lines. Save both
   in your password manager first, and keep them unchanged. If the pair
   ever changes, each phone renews its subscription the next time the app
   is opened there; a phone not opened for 5 days puts a "Reminders stopped"
   note under the bell instead.
2. Make a secret for the workflow: `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   Save it in your password manager too.
3. Vercel → the project → Settings → Environment Variables (Production):

   | Name | Value |
   | --- | --- |
   | `TASK_MASTER_VAPID_PUBLIC_KEY` | the first printed value |
   | `TASK_MASTER_VAPID_PRIVATE_KEY` | the second printed value |
   | `TASK_MASTER_CRON_SECRET` | the secret from step 2 |

   Redeploy (or merge anything to `master`) so the API picks them up.
4. GitHub → Settings → Secrets and variables → Actions: secret
   `CRON_SECRET` (the same value as `TASK_MASTER_CRON_SECRET`), and
   variable `REMINDERS` = `on`.
5. Run the `Reminders` workflow by hand once; it succeeds and prints
   `{"sent":0,…}` or more.
6. On the phone: open the app from the home screen → Settings →
   Reminders → Turn on reminders → Send a test reminder.

The workflow runs at five past every hour (`.github/workflows/reminders.yml`)
and wakes the database each time, about 2 hours a day in all, within Neon's
free plan. Production refuses a `TASK_MASTER_CRON_SECRET` under 32
characters.

### 14. Error tracking (Sentry)

Unexpected errors in the API and crashes in the browser are sent to
Sentry, so you hear about problems before someone tells you. It stays off
until a DSN (the project's address for reports) is set.

1. Create a free account at sentry.io (the Developer plan: one person,
   5,000 errors a month). Pick the US or EU region; the site's CSP allows
   both.
2. Create two projects: **Python → FastAPI** (the API) and **React** (the
   web app). Each shows a DSN under Settings → Client Keys.
3. Vercel → the project → Settings → Environment Variables (Production):

   | Name | Value |
   | --- | --- |
   | `TASK_MASTER_SENTRY_DSN` | the FastAPI project's DSN |
   | `VITE_SENTRY_DSN` | the React project's DSN (read when the web app is built) |

   Redeploy so the API and the web build pick them up.
4. Check it: in the browser console on the live site, run
   `setTimeout(() => { throw new Error('Sentry test') })`; the error shows
   in the React project within a minute.

Nothing personal is sent: no user, IP address, headers, cookies, request
bodies, query strings or local variables; email addresses are blanked from
messages; the browser sends no breadcrumbs (they would record clicks on
buttons named after tasks) and addresses lose their `#…` part, where reset
tokens live. Only errors are sent, no performance data. A DSN is not a
secret (it can only send reports), but keep it in your password manager
with the rest.

## Part F: later, your own domain

No code changes needed:

1. Buy the domain on Cloudflare Registrar (about $10–11 a year for a `.com`).
2. Vercel → project → Settings → Domains → add `tasks.yourdomain.com` (or the
   bare domain). Add the DNS record Vercel shows in Cloudflare → DNS, with
   the proxy **off** (grey cloud, "DNS only").
3. Change `TASK_MASTER_CORS_ORIGINS` to the new address and redeploy.
4. Point the uptime check at the new address.

The `vercel.app` address keeps working too, but each address has its own
cookie, so people signed in on one must sign in again on the other.

## Later

- An email provider (password reset, verification).
- Privacy policy and terms; data export.
- Serve the font ourselves instead of from Google Fonts.
- Move to Vercel Pro before any paid features.

## Sources

- [Vercel: Vite + FastAPI starter (Services)](https://vercel.com/templates/react/vite-fastapi-starter)
- [Vercel: Can I set a cookie from my project subdomain to vercel.app?](https://vercel.com/kb/guide/can-i-set-a-cookie-from-my-vercel-project-subdomain-to-vercel-app)
- [Vercel: Understanding the SameSite cookie attribute](https://vercel.com/blog/understanding-the-samesite-cookie-attribute)
- [web.dev: SameSite cookies explained](https://web.dev/articles/samesite-cookies-explained)
- [Vercel: Rewrites](https://vercel.com/docs/routing/rewrites)
- [Vercel: Deploy a FastAPI app](https://vercel.com/docs/frameworks/backend/fastapi)
- [Vercel: Python runtime](https://vercel.com/docs/functions/runtimes/python)
- [Vercel: Backends on Vercel](https://vercel.com/docs/frameworks/backend)
- [Vercel: What is FastAPI (supported Python versions)](https://vercel.com/i/what-is-fastapi)
- [How to deploy a uv project to Vercel (pydevtools)](https://pydevtools.com/handbook/how-to/how-to-deploy-a-uv-project-to-vercel/)
- [Vercel Community: monorepo API route serves HTML instead of JSON](https://community.vercel.com/t/monorepo-api-route-fails-on-vercel-serves-html-instead-of-json/22519)
- [Vercel: Request headers](https://vercel.com/docs/headers/request-headers)
- [Neon: Vercel native integration](https://neon.tech/docs/guides/vercel-native-integration)
- [Vercel Marketplace: Neon](https://vercel.com/marketplace/neon)
- [SQLAlchemy discussion: asyncpg statement cache with PgBouncer](https://github.com/sqlalchemy/sqlalchemy/discussions/10246)
- [The asyncpg + PgBouncer prepared statement trap (goldlapel)](https://goldlapel.com/grounds/connection-pooling/asyncpg-pgbouncer-prepared-statement-trap)
- [Neon: Free plan limits](https://neon.com/faqs/free-plan-limits-and-quotas)
- [Vercel pricing breakdown 2026 (flexprice.io)](https://flexprice.io/blog/vercel-pricing-breakdown)
- [Cloudflare Registrar pricing (frontdeskreview.com)](https://frontdeskreview.com/software/domain-registrars/cloudflare-registrar/)
