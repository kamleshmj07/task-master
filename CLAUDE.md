# Task Master: project context

Goal-driven task manager to beat procrastination. Read this first when
picking up development. Shared rules (uv only, anyio tests, commit message
style, security and testing rules) live in
`C:\dev\CLAUDE.md` and `C:\dev\.claude\rules\`; this file adds what is
specific to this repo.

## Working agreements with the user

- Never start servers, commit, or push unless asked in that turn.
- Never create a branch on your own: suggest one, say what it would be based
  on, and wait for the OK. Branching from unmerged work mixes features into
  one PR, so say so when that would happen.
- Redesign the UI **page by page, flow by flow**. Tasks, Today, onboarding
  and the "First light" restyle (all pages) are done; a fuller Goals and
  Routines layout pass and Settings follow, then mobile. Reuse the existing
  pieces (`Modal`, `TaskCard`, the step checklist, chips, `GoalTag`).
- Show a **mockup first** for UI redesigns (a Design canvas artifact worked
  well), and agree on open design questions before building.
- Keep replies short. Ask only for real decisions; recommend an option.
- The `frontend-design` plugin is installed; use it for new UI work.

## Stack and layout

| Path | What |
| --- | --- |
| `backend/` | FastAPI, async SQLAlchemy 2.1 + asyncpg, Alembic, fastapi-users, Python 3.14 (uv) |
| `web/` | React 19 + TypeScript (strict) + Vite, tests with Vitest, Testing Library, axe-core |
| `mobile/` | Expo SDK 58, jest-expo. **Placeholder screen only** |
| `packages/api-client/` | openapi-fetch client; `src/schema.ts` is generated from the backend |
| `.github/workflows/ci.yml` | backend, frontend and api-contract jobs; runs on PRs and pushes to `master` |

npm workspaces (pnpm is not installed). Postgres 17 in Docker on
`127.0.0.1:5434`, with a `task_master_test` database for tests. CI and
the backup use Postgres 18.7, like Neon; moving dev to 18 needs a dump and
restore of the dev data (not done yet).

## Everyday commands

```bash
docker compose up -d db
cd backend && uv run alembic upgrade head
uv run uvicorn task_master.main:create_app --factory --reload --host localhost --port 8000
npm run dev -w @task-master/web -- --host localhost --port 5173   # from repo root
```

- Open **http://localhost:5173**, never `127.0.0.1`: the refresh cookie is
  `SameSite=Strict` and needs web and API on the same site.
- Checks: `uv run ruff format . && uv run ruff check . && uv run pyright &&
  uv run pytest --cov-fail-under=85` in `backend/`; `npm run typecheck && npm run
  lint && npm test` at the root.
- After any API change: `npm run generate:api` and commit `openapi.json` and
  `schema.ts` (CI fails on drift).
- Test accounts on the dev DB (password `correct-horse-battery`):
  `loadmore-test@example.com` (60 tasks, for Load more) and
  `smoke-test@example.com`. Re-seed with
  `cd backend && uv run python -m tests.seed.seed_load_more`.
- Clean-up job (not yet scheduled anywhere): `uv run python -m task_master.cleanup`.
- Stopping the web dev server's `npm run dev` leaves Vite's `node` child
  listening on 5173. After stopping it, check the port and end that
  `vite.js` process by PID.

## Domain rules (decided with the user)

- **Goals** are optional on tasks; routines never have one. Every goal
  response carries `progress` (tasks done of total, next task due, last moved);
  the web shows days to the deadline and "quiet for N days" (30+) from it.
  Deleting a goal deletes its tasks (never routines), always behind an in-app
  confirmation that says how many. Every new user gets an
  ordinary, deletable **"Essentials"** goal (`defaults.py`).
  Each goal has a soft `color` (sky, periwinkle, lilac, mauve, steel, aqua;
  never green, red or amber). A new goal gets the colour its owner's active
  goals use least (`goal_colors.py`); it can be changed when editing.
- **Tasks** have an ordered list of **steps** (at least 1, at most 50). The
  first unfinished step is `next_step`. Ticking the last step never completes
  the task; the UI asks "All steps done. Mark complete?".
- **Time limit** (`time_limit_minutes`, optional) is the total time allowed
  for a task. No timer, no tracking. There is **no daily capacity**.
- **Views**, decided on the server, each task in exactly one:
  **Review** (open and overdue, or every step done), **Scheduled** (dated,
  today or later), **Someday** (no date), **Done**. Finished tasks are kept
  while their goal is active; goal-less ones, and those of goals completed or
  archived more than 90 days ago, are deleted by the clean-up job. Lists page 50 at a time; `/tasks/counts` gives
  real totals.
- **Postponing** asks for a reason: `stuck`, `dreading`, `blocked`, or
  `other` (which needs a note of up to 280 characters). It moves the date
  later or to Someday (`to_date: null`), counts towards `postpone_count`, and
  returns a suggested fix (`postponement.py`); the third `blocked` adds "is it
  really time, or dread?". The fix appears once as a **tip pop-up** that
  links to its guide on the **Tips** page; it is not stored anywhere and is
  gone once acknowledged.
  `PATCH /tasks/{id}` refuses to move a date later or clear it, so nothing
  skips postponement. Each task carries `postponement_reasons` (counts per
  reason); the web shows "Postponed 3 times: 2 blocked, 1 dreading", and the
  full history only when asked ("Show postponement history").
- A finished task's steps are read-only: no adding, removing, reordering or
  ticking. Top 3 tasks on Today expand to the same step checklist. Moving a date earlier is a plain edit and is not logged.
- **Repeating tasks** (`repeats.py`) are recurring goal work ("Run 20 min
  every day"): a task with a `repeat` rule (daily, weekly on chosen days, or
  monthly; optional `until`). Only one run is open at a time. Finishing a run
  creates the next, with fresh steps, on the first due day after it that is
  not in the past (missed runs are not owed). Runs share `series_id`; done
  runs count in goal progress. A run cannot go to Someday; instead
  `POST /tasks/{id}/skip` moves it to the next due day, with a reason, and
  counts as a postponement.
- **Routines** are independent chores: no goal, no steps (decided). They
  have an optional time limit (each time due), and repeat
  daily, weekly on chosen weekdays, or monthly on a day
  (29th to 31st fall back to the month's last day), between a required start
  and end date. Ticked per day with a streak; never postponed; never in the
  Top 3. Due routines also carry `recent_days`, the 7 days up to that day
  (done, missed, open, not due), shown as dots on the Routines page, which
  lists what is due today above all routines.
- **Today** (landing page, redesigned 2026-11-24; mockup on the "Task
  Master – Today" canvas): a greeting by name, the day at a glance, the day's
  three with only the first open task lit (next step in amber, its steps open
  to tick), routines with streaks, and Heads-up. `/plans/{date}` also returns
  `suggestions` while a slot is free (left from yesterday, overdue, due that
  day, next task of the quietest goals; at most 6) and, for today only,
  `heads_up` (overdue, every step done, due within 3 days; at most 5;
  nothing already in the three) (`day_guide.py`). Unfinished tasks are
  suggested the next morning, never carried over automatically.
- **First-run setup, "Light the lamp"** (`routes/onboarding.py`,
  `LightTheLamp.tsx`): a card on Today with four steps done in place (a goal
  of their own, a task with a tiny first step, a pick for the three, a
  routine). Each lights one ray of a desk lamp. Progress is read from the
  user's data; only `onboarded_at` is stored, set by "Start my day". "Not
  now" hides it for the day (browser storage). Accounts that had tasks
  before were marked set up by the migration. Tasks, Goals and Routines
  have empty states with one sentence and one button.
- **Notifications** (`alerts.py`), created when the app opens
  (`POST /notifications/check`, safe to repeat; each event has a unique
  `key`):
  - an active goal's deadline is within 7 days (once per deadline)
  - every task under an active goal is done (once per latest completion)
  - an active goal has not moved for 30 days: no edit, new task, task
    change or step tick (once per quiet spell). Essentials is included on
    purpose (decided 2026-11-24): a quiet Essentials means the app fell out
    of use
  - one summary a day when open tasks are due in the next 3 days
  Each opens Goals or Tasks from the bell. Tips are never stored.
- **Phone reminders** (Web Push; `push.py`, `reminders.py`, `routes/push.py`,
  `RemindersCard.tsx`, `public/sw.js`; decided 2026-12-02, mockup on the
  "Task Master – Reminders" canvas): per phone (subscription), a morning
  reminder (first open task of today's three and its next step, or "pick
  today's three" when suggestions wait), an evening reminder (routines still
  open) and, with the morning one, the bell's new alerts (at most 3). Hours
  are whole hours in the user's time zone (default 08:00 and 19:00); the
  hourly `reminders.yml` workflow calls `POST /push/send-due` with
  `CRON_SECRET`, and a missed run is made up for 3 hours. Nothing is sent
  when there is nothing to do. Endpoints must belong to a known push service
  (SSRF allowlist); at most 10 phones per account; gone phones are dropped.
  iPhones need the app on the home screen first (the card explains how).
  Off until VAPID keys are set (`docs/vercel-deployment.md`, step 13).
  Stopped reminders (decided 2026-12-02), three layers: the web app renews a
  subscription made with an old VAPID key by itself when it opens
  (`web/src/reminders.ts`, no new prompt); the server tracks `last_sent_at`
  and `failing_since` per phone and, after 5 days of failures, puts one
  `reminders_stopped` note under the bell (opens Settings); and a phone
  where reminders were turned on (browser storage flag) but no longer reach
  it shows "Reminders stopped on this phone" on Today ("Not now" hides it for
  the day) and in the Reminders card. Keep the VAPID keys unchanged.
- **Error tracking** (Sentry, decided 2026-12-02; `error_tracking.py`,
  `web/src/errorTracking.ts`): unhandled API errors and browser crashes,
  errors only (no tracing), nothing personal (see `docs/security.md`). Off
  until `TASK_MASTER_SENTRY_DSN` and `VITE_SENTRY_DSN` are set
  (`docs/vercel-deployment.md`, step 14). A crash shows a "Something went
  wrong" screen with Reload instead of a blank page (`CrashScreen.tsx`).
  SDKs pinned: `sentry-sdk` 2.75.0, `@sentry/react` 11.14.0 (11 replaced
  `sendDefaultPii` with `dataCollection`).
- **Privacy policy and terms** (decided 2026-12-03; `LegalScreen.tsx`,
  `legal.ts`, mockup on the "Privacy and Terms pages" canvas
  https://claude.ai/artifact/9j3R1TBL6L42h5MVjLmW1T): at `/#privacy` and
  `/#terms`, readable signed in or not, linked from the sign-in page
  footer, the sign-up form ("By creating an account you agree…") and
  Settings (About). Operator "Anti-Procrastinator", a hobby project in
  India; contact kamleshmj07@gmail.com (public, by the user's choice);
  Indian law (DPDP Act 2023); 18 and over. The privacy page names every
  service that handles data (Vercel, Neon, GitHub backups, Sentry, push
  services): update it, and its date, whenever that changes. The font is
  self-hosted for this reason.
- **Account**: `display_name` is asked on first sign-in (welcome dialog,
  cannot be skipped). `DELETE /users/me` with the current password deletes
  everything the user owns.
- **Auth**: opaque bearer access tokens (15 minutes). Web keeps the rotating
  refresh token in an `HttpOnly` cookie scoped to `/auth/web`; mobile gets it
  in the body. Reusing a refresh token revokes its family. Failed logins are
  throttled per account (backoff from 1 to 15 minutes) and per IP (20 per 15
  minutes). **Password reset** (`auth/password_reset.py`,
  `auth/reset_routes.py`, decided 2026-11-29): "Forgot password?" emails a
  link (`<app_url>/#reset=<token>`) and a 6-digit code; both work once, for
  30 minutes; 5 wrong codes end a reset; per account at most 5 reset emails
  and 10 wrong codes a day. Only HMAC hashes are stored; the answer is the
  same whether or not the email has an account; a reset signs out every
  session and lifts the re-check pause. Emails go through `mail.py`: only a
  console sender exists (writes emails to the log), which production
  refuses; production defaults to `email_backend=none`, so reset is off
  and the web hides the link until a real provider is added. Email
  verification is not built. Changing the email or password needs `current_password`;
  Settings has a Change password form (signs out everywhere afterwards).
  Password re-checks (email or password change, account deletion) pause for
  24 hours after 5 wrong passwords in a row (`auth/reauth.py`).
- **Security hardening** (`security.py`, details in `docs/security.md`):
  security headers on every response (HSTS in production), API-wide rate
  limits per session or IP (reads and writes separately), JSON security logs
  without personal data (`logging_setup.py`), trusted proxies via
  `TASK_MASTER_TRUSTED_PROXIES`, no OpenAPI schema in production, and
  production refuses to start without HTTPS CORS origins and a 32+ character
  secret.
- **Shared counters (2026-11-25).** In production, API rate limits, the
  auth rate limit and the login throttle count in Postgres
  (`auth/rate_limit.py`, `auth/lockout.py`), so any number of API processes
  share them and zero-downtime deploys work. Development and tests count in
  memory; tests that build a production app need the test database. The
  single-process lock is gone. Limits use fixed windows aligned to the clock.
- **Vercel hosting (2026-11-25, branch `task-master-vercel`).** One Vercel
  project serves the web app and the API on one address (root `vercel.json`,
  Vercel Services; `backend/app.py` is the API entrypoint). The API serves
  its routes under `TASK_MASTER_API_PREFIX` (`/api` on Vercel, empty
  locally), and the refresh cookie path follows it (`/api/auth/web`), or
  sign-in breaks on reload. `TASK_MASTER_DATABASE_POOLED=true` drops our own
  pool and asyncpg's statement cache for Neon's PgBouncer. `/health` is
  liveness and never touches the database; `/health/ready` also checks the
  database, so call it rarely (daily), or Neon's free database never sleeps
  and runs out of hours. Uptime check: `.github/workflows/uptime.yml`, off
  until the repository variable `UPTIME_CHECK` is `on` (and `APP_URL` set).
  Phase 2 workflows (2026-11-29): `deploy.yml` (after CI on `master`:
  migrate with the direct URL, then `vercel deploy --prod`), `cleanup.yml`
  (daily) and `backup.yml` (nightly `pg_dump`, gpg-encrypted with
  `BACKUP_PASSPHRASE`, kept 30 days as an artifact, since the repo is
  public); all off until the repository variable `PRODUCTION` is `on`.
  Guide: `docs/vercel-deployment.md`; roadmap: `docs/hosting-roadmap.md`.

## Visual design and code conventions

- The "Desk lamp" visual design rules live in `web/CLAUDE.md`. Read it
  before any mockup or UI work, even when no web file is open yet.
- Backend conventions (time injection, ownership lookups, migrations, the
  SQL NULL trap) live in `backend/CLAUDE.md`.
- Line endings are LF (`.gitattributes`). On Windows, write files from
  Python with `encoding="utf-8", newline="\n"`, or cp1252 and CRLF creep in.

## Status (2026-12-02)

- `master` at `b8b5b93` has everything: PRs #1–#10 as before, then #11
  (UI review fixes: sign-out after idle, stuck loading screen, list and
  plan loading races; amber rule reworded), #12 (login throttle and
  password re-checks count attempts before the password check), #13
  (password reset by link or 6-digit code; emails printed to the log in
  development only, reset off in production until a provider exists) and
  #14 (Vercel phase 2: deploy, clean-up and backup workflows). Then #15
  (feature ideas, lockfile fix), #17 (phone layout: card text gets the full
  width; buttons and week dots go under it) and #18 (backups and CI on
  Postgres 18 to match Neon). Then #19 (home-screen app: manifest, icons,
  splash screens), #20 (phone reminders), #21 (phone polish: Today rows,
  pop-ups above the keyboard) and #22 (error tracking, crash screen), all
  merged 2026-12-03. All merged after CI passed; production runs
  `master`.
- Branches: `master` (what production deploys) and `task-master-vercel`
  (the Vercel working branch). The merged branches were deleted on
  2026-12-01. Before new work on another topic, suggest a branch and wait
  for the OK. Each branch reaches `master` through a PR, merged once CI
  passes. A merge to `master` deploys to production on its own.
- PRs are opened without a reviewer for now: the reviewer rule in
  `C:\dev\.claude\rules\backend.md` is temporarily switched off. Commit
  messages and PR bodies never mention the tool used.
- Dev database migrated to `3f8a2c71d4e9` (head).
- Tests: 628 backend (98.7% coverage), 245 web, 3 api-client, all passing.
  Run checks with their exit codes: `tail` once hid a web typecheck error.
- After backend edits, check that the running API serves the new code: on
  Windows `uvicorn --reload` once hung mid-reload and kept serving old code.
- Mockups: "Task Master – First light" canvas
  https://claude.ai/artifact/DcuuCsDsedKjBc9RX2fhUD (Soft graphite chosen);
  "Task Master – Password reset" canvas
  https://claude.ai/artifact/U9qU4TC1YHfwGXuMf3au9p.

## Next steps (ask the user which first)

1. Go live on Vercel, on `task-master-vercel` (roadmap at the top of
   `docs/hosting-roadmap.md`, guide in `docs/vercel-deployment.md`): phase
   3 accounts (Vercel Hobby, Neon Free, auth secret), phase 4 first deploy
   (environment variables, GitHub secrets, then `PRODUCTION=on`), phase 5
   smoke test, uptime check on, and one tested backup restore. Save the
   backup passphrase and auth secret in a password manager before pasting
   them anywhere: GitHub never shows a secret again. No domain is needed
   for this soft launch.
   **Progress (2026-12-01):** phase 3 done (Vercel Hobby, Neon Free in
   Singapore, secrets in the user's password manager). Phase 4: project
   created at https://anti-procrastinator.vercel.app (function region
   Singapore, Neon connected) and its environment variables set. The
   import also created a one-commit copy repository,
   `kamleshmj07/anti-procrastinator`, and the GitHub secrets went there
   first, so the first deploy skipped itself; the user deleted the copy on
   2026-12-01 (resolved, see `docs/vercel-deployment.md`, step 4). The
   secrets and `PRODUCTION=on` were then added to `task-master` too, and
   the first deploy succeeded
   (run 46655353530): `/api/health` and `/api/health/ready` answer ok.
   **Phase 4 done.** **Phase 5 done (2026-12-02):** web and iPhone tested
   (phone layout fixed in #17); the nightly backup had failed on a
   Postgres version mismatch (pg_dump 17, Neon 18), fixed in #18; a backup
   was run by hand and restored cleanly (`docs/vercel-deployment.md`, step
   10); the uptime check is on (`UPTIME_CHECK=on`, `APP_URL`). **The soft
   launch is live.** Phases 6–7 (own domain, public launch) come later.
   **Checklist after 60 days** (`docs/vercel-deployment.md`, step 12):
   GitHub switches scheduled workflows (backup, clean-up, uptime) off in a
   public repository after 60 days without activity, silently. Commit at
   least every couple of months, and check Actions → Backup now and then.
   Remind the user when a session starts after a long gap.
2. Email sender: SMTP (`email_backend=smtp`), Gmail with an app password
   for now (no domain needed), Brevo or Resend over SMTP once a domain
   exists. Credentials go in `backend/.env`, never in chat. Suggested
   branch `feature/email-smtp` from `master`. Then email verification
   (also fixes sign-up revealing taken emails).
3. Pending security findings, to decide together before launch (listed in
   `docs/security.md`, also in memory): the 24-hour password re-check
   pause can trap an intruder in; choose a real email provider before a
   public launch.
4. End-to-end browser tests (Playwright).
5. Later: a fuller Goals and Routines layout pass; the mobile app (shares
   `packages/api-client`); premium features (postponement insights, weekly
   review, LLM review).
6. Feature ideas from the user, not designed yet: "suggest again after a
   quarter / 6 / 9 / 12 months" for a task, and an optional daily review
   linked to the tasks done (later read by an LLM for insights). Details
   and open questions in `docs/feature-ideas.md`.
