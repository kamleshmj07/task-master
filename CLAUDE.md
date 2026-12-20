# Task Master: project context

Goal-driven task manager to beat procrastination, live as a soft launch at
https://anti-procrastinator.vercel.app. Read this first. Shared rules (uv
only, anyio tests, commit style, security and testing) live in
`C:\dev\CLAUDE.md` and `C:\dev\.claude\rules\`; this file adds what is
specific to this repo. Web design rules: `web/CLAUDE.md` (read before any
mockup or UI work). Backend conventions (time injection, ownership lookups,
migrations, the SQL NULL trap): `backend/CLAUDE.md`.

## Working agreements with the user

- Never start servers, commit, push or merge unless asked in that turn.
  "Open PR and merge" = open it, wait for CI, merge only if all checks pass.
- **Never create, delete or rename a branch on your own**: suggest the name
  and its base, and wait for the OK (the user was unhappy when this was
  skipped on 2026-12-03). Branching from unmerged work mixes PRs; say so.
- **Mockup first** for UI work (a Design canvas artifact), then settle open
  design questions one at a time with a recommended option. Redesign page by
  page, reusing `Modal`, `TaskCard`, the step checklist, chips, `GoalTag`.
- Keep replies short; ask only for real decisions. Use the
  `frontend-design` plugin for new UI.
- Commit messages and PR bodies never mention the tool (no Co-Authored-By).
  PRs have no reviewer for now (rule in `C:\dev\.claude\rules\backend.md`
  switched off).
- After every merge, check CI on `master`: a newly published advisory can
  fail the dependency audit there and skip the deploy (happened with #24).

## Stack and layout

| Path | What |
| --- | --- |
| `backend/` | FastAPI, async SQLAlchemy 2.1 + asyncpg, Alembic, fastapi-users, Python 3.14 (uv) |
| `web/` | React 19 + TypeScript (strict) + Vite; Vitest, Testing Library, axe-core |
| `mobile/` | Expo SDK 58, jest-expo. **Placeholder screen only** |
| `packages/api-client/` | openapi-fetch client; `src/schema.ts` generated from the backend |
| `.github/workflows/` | `ci.yml` (backend, frontend, api-contract), `deploy.yml`, `backup.yml`, `cleanup.yml`, `uptime.yml`, `reminders.yml` |

npm workspaces (no pnpm). Dev Postgres 17 in Docker on `127.0.0.1:5434`
(plus `task_master_test`); CI and backups use Postgres 18.7 like Neon
(moving dev to 18 needs a dump and restore, not done).

## Everyday commands

```bash
docker compose up -d db
cd backend && uv run alembic upgrade head
uv run uvicorn task_master.main:create_app --factory --reload --host localhost --port 8000
npm run dev -w @task-master/web -- --host localhost --port 5173   # from repo root
```

- Open **http://localhost:5173**, never `127.0.0.1` (the `SameSite=Strict`
  refresh cookie needs one site).
- Checks, always read their exit codes (`tail` once hid a typecheck error):
  `uv run ruff format . && uv run ruff check . && uv run pyright && uv run
  pytest --cov-fail-under=85` in `backend/`; `npm run typecheck && npm run
  lint && npm test` at the root.
- After any API change: `npm run generate:api`, commit `openapi.json` and
  `schema.ts` (CI fails on drift).
- Dev accounts (password `correct-horse-battery`): `loadmore-test@example.com`
  (60 tasks; re-seed `uv run python -m tests.seed.seed_load_more`) and
  `smoke-test@example.com`. Phone checks: a Python Playwright WebKit
  "iPhone 14" script with seeded data worked well; delete the data after.
- Windows gotchas: stopping `npm run dev` leaves Vite's `node` on 5173 (end
  it by PID); `uvicorn --reload` has hung and served old code (check a new
  route answers; restart after model changes); write files with
  `encoding="utf-8", newline="\n"` (LF, `.gitattributes`), or CRLF-only
  "changes" appear; Git Bash needs `MSYS_NO_PATHCONV=1` for docker paths.

## Domain rules (decided with the user)

- **Goals** are optional on tasks; routines never have one. Each goal carries
  `progress` (done of total, next due, last moved); the web shows days to the
  deadline and "quiet for N days" (30+). Deleting a goal deletes its tasks
  (never routines) after a confirmation that says how many. New users get a
  deletable **"Essentials"** goal (`defaults.py`). Colours: sky, periwinkle,
  lilac, mauve, steel, aqua (never green, red, amber); a new goal gets its
  owner's least-used one (`goal_colors.py`).
- **Tasks** have 1–50 ordered **steps**; the first unfinished is
  `next_step`. Ticking the last step never completes the task (the UI asks
  "All steps done. Mark complete?"). A finished task's steps are read-only.
  **Time limit** (`time_limit_minutes`) is optional total time: no timer, no
  tracking, **no daily capacity**.
- **Views** (server-decided, one each): **Review** (overdue, or every step
  done), **Scheduled**, **Someday** (no date), **Done**. Done tasks stay
  while their goal is active; goal-less ones and those of goals finished or
  archived 90+ days ago are deleted by the clean-up job. Lists page 50;
  `/tasks/counts` gives totals.
- **Postponing** needs a reason (`stuck`, `dreading`, `blocked`, or `other`
  with a note ≤280 chars), moves the date later or to Someday, counts in
  `postpone_count`, and returns a fix (`postponement.py`; the third
  `blocked` asks "is it really time, or dread?"). The fix shows once as a
  tip pop-up linking to its **Tips** guide; never stored. `PATCH` refuses to
  move a date later or clear it. The web shows "Postponed 3 times: 2
  blocked, 1 dreading" (`postponement_reasons`), full history on request.
  Moving a date earlier is a plain, unlogged edit.
- **Repeating tasks** (`repeats.py`): recurring goal work with a `repeat`
  rule (daily, weekly on days, monthly; optional `until`). One open run at a
  time; finishing creates the next (fresh steps, first due day not in the
  past; missed runs not owed). Runs share `series_id`, count in progress,
  can't go to Someday; `POST /tasks/{id}/skip` moves to the next due day
  with a reason (counts as a postponement).
- **Routines**: independent chores, no goal or steps, optional time limit;
  daily, weekly on weekdays, or monthly on a day (29–31 fall back to month
  end), between required start and end dates. Ticked per day with a streak,
  never postponed, never in the Top 3. `recent_days` (7 days: done, missed,
  open, not due) shows as dots; due-today routines list first.
- **Today** (landing page): greeting, the day at a glance, the day's three
  (only the first open task lit, next step in amber, steps tickable),
  routines with streaks, Heads-up. `/plans/{date}` returns `suggestions`
  while a slot is free (yesterday's leftovers, overdue, due that day, next
  task of the quietest goals; ≤6) and, for today, `heads_up` (overdue, all
  steps done, due within 3 days; ≤5; not in the three) (`day_guide.py`).
  Unfinished tasks are suggested next morning, never carried over.
- **"Light the lamp" first-run setup** (`routes/onboarding.py`,
  `LightTheLamp.tsx`): four steps on Today (own goal, task with a tiny first
  step, a pick for the three, a routine), each lighting a lamp ray; progress
  read from data, only `onboarded_at` stored ("Start my day"); "Not now"
  hides it for the day. Empty states: one sentence, one button.
- **Notifications** (`alerts.py`, created by `POST /notifications/check` on
  open, idempotent by `key`): goal deadline within 7 days; every task of an
  active goal done; an active goal quiet 30 days (Essentials included on
  purpose: it means the app fell out of use); one daily summary of tasks due
  within 3 days. Each opens Goals or Tasks.
- **Phone reminders** (Web Push; `push.py`, `reminders.py`,
  `routes/push.py`, `RemindersCard.tsx`, `public/sw.js`): per phone, a
  morning reminder (first open task of the three and its next step, or "pick
  today's three"), an evening one (routines still open) and, with the
  morning one, up to 3 new bell alerts. Whole hours in the user's time zone
  (default 08:00, 19:00); hourly `reminders.yml` calls `POST /push/send-due`
  with `CRON_SECRET`; missed runs made up for 3 hours; nothing sent when
  there is nothing to do. Endpoints must be known push services (SSRF
  allowlist); ≤10 phones per account. iPhones need the app on the home
  screen. Stopped reminders: the app silently renews subscriptions made with
  an old VAPID key; after 5 days of failures the bell gets one
  `reminders_stopped` note; a phone whose reminders stopped shows a note on
  Today and in the card. **Never change the VAPID keys.**
- **Error tracking** (Sentry; `error_tracking.py`, `web/src/errorTracking.ts`):
  errors only, nothing personal (`docs/security.md`). A crash shows
  "Something went wrong" with Reload (`CrashScreen.tsx`). Pinned
  `sentry-sdk` 2.75.0, `@sentry/react` 11.14.0 (`dataCollection`, not
  `sendDefaultPii`).
- **Privacy policy and terms** (`LegalScreen.tsx`, `legal.ts`): `/#privacy`
  and `/#terms`, readable signed in or out, linked from the sign-in footer,
  the sign-up form and Settings. Operator "Anti-Procrastinator", hobby
  project in India, contact kamleshmj07@gmail.com (public by choice), Indian
  law (DPDP Act 2023), 18+. The privacy page names every service that
  handles data (Vercel, Neon, GitHub backups, Sentry, push services):
  **update it and its date whenever that changes**. The font is self-hosted
  (`@fontsource`) so no third party sees visitors; CSP allows only `'self'`
  fonts and styles.
- **Account**: `display_name` asked on first sign-in (can't skip).
  `DELETE /users/me` with the password deletes everything (Settings).
- **Auth**: opaque bearer access tokens (15 min); web keeps the rotating
  refresh token in an `HttpOnly` cookie at `/auth/web` (`/api/auth/web` on
  Vercel), mobile in the body; reuse revokes the family. Login throttled per
  account (1–15 min backoff) and per IP (20 per 15 min). **Password reset**
  (`auth/password_reset.py`, `auth/reset_routes.py`): emailed link
  (`/#reset=<token>`) and 6-digit code, single use, 30 min, 5 wrong codes
  per reset, per account ≤5 emails and 10 wrong codes a day, HMAC hashes
  only, same answer for unknown emails, signs out everywhere. Only a console
  email sender exists, refused in production (`email_backend=none`), so
  reset is off there and the web hides the link. No email verification.
  Email or password change and account deletion need the password; 5 wrong
  in a row pause re-checks for 24 hours (`auth/reauth.py`).
- **Security** (`security.py`, `docs/security.md`): security headers (HSTS
  in production), API rate limits per session or IP (reads and writes
  apart), JSON security logs without personal data, trusted proxies via
  `TASK_MASTER_TRUSTED_PROXIES`, no OpenAPI in production; production
  refuses non-HTTPS CORS origins and secrets under 32 characters. In
  production, rate limits and the login throttle count in Postgres
  (`auth/rate_limit.py`, `auth/lockout.py`), so processes share them; dev
  and tests count in memory. Windows follow the clock (tests pin
  `rate_limit.wall_clock`).
- **Hosting** (Vercel + Neon Free, Singapore; guide
  `docs/vercel-deployment.md` steps 1–14, roadmap `docs/hosting-roadmap.md`):
  one Vercel project serves web and API on one address (`vercel.json`,
  Vercel Services, `backend/app.py`); the API lives under
  `TASK_MASTER_API_PREFIX` (`/api`). `TASK_MASTER_DATABASE_POOLED=true` for
  Neon's PgBouncer. `/health` never touches the database; call
  `/health/ready` rarely or Neon never sleeps. `deploy.yml` runs after CI
  passes on `master` (migrate with the direct URL, then `vercel deploy
  --prod`); `cleanup.yml` daily; `backup.yml` nightly `pg_dump`,
  gpg-encrypted (`BACKUP_PASSPHRASE`), kept 30 days as an artifact (public
  repo), restore tested 2026-12-02 (step 10; decrypt in the user's own Git
  Bash with `--pinentry-mode loopback`). All gated by repo variables
  `PRODUCTION`, `UPTIME_CHECK` (+ `APP_URL`), `REMINDERS`. **60-day rule**
  (step 12): GitHub silently stops scheduled workflows in a public repo
  after 60 days without commits; remind the user after long gaps.

## Status (2026-12-20)

- `master` at `22f0ad4`, deployed and healthy. Merged so far: #1–#18 (app,
  auth, hosting, go-live), #19 home-screen app (PWA), #20 phone reminders,
  #21 phone polish, #22 error tracking, #23 privacy and terms, #24 tidy-up
  (lint warnings, flaky rate-limit test, parked ideas), #25 filelock
  security update (unblocked deploys). Branches: `master`,
  `task-master-vercel` (kept), `chore/tidy-up` and `fix/filelock-cve`
  (merged, awaiting the user's word on deletion).
- **Waiting on the user in production:** reminders (step 13: VAPID keys,
  `TASK_MASTER_CRON_SECRET`, GitHub secret `CRON_SECRET`, `REMINDERS=on`)
  and Sentry (step 14: `TASK_MASTER_SENTRY_DSN`, `VITE_SENTRY_DSN`).
- Known and left alone: npm deprecation warnings and 4 moderate/low audit
  findings come only from the mobile app's Expo/Jest tooling (fix with the
  native app).
- Dev DB at `7d2e9b4a1c60`. Tests: 707 backend (99%), 318 web, 3 api-client.
- Mockups (Design canvases): "First light"
  https://claude.ai/artifact/DcuuCsDsedKjBc9RX2fhUD, "Password reset"
  https://claude.ai/artifact/U9qU4TC1YHfwGXuMf3au9p, "Reminders"
  https://claude.ai/artifact/VvgRYVpKn77wpNstf2LwQS, "App icon"
  https://claude.ai/artifact/TC6GjgUiZ938Tp1UTmixyR, "Privacy and Terms
  pages" https://claude.ai/artifact/9j3R1TBL6L42h5MVjLmW1T.

## Feature research (2026-12-20, to discuss with the user)

Studied Amazing Marvin, Sunsama, Todoist, TickTick, Things 3, Finch,
Habitica, Goblin Tools, Tiimo, Focusmate. Ideas not yet built here, best fit
first; the recommended first three are 1–3:

1. **Pick one for me**: random pick from today's suggestions (Marvin's Task Jar).
2. **Focus mode**: only the next step, full screen (Marvin's Anti-Overwhelm).
3. **Days off for routines**: pause without breaking streaks (Todoist vacation mode, Finch).
4. **"Waiting N days"** on repeatedly postponed tasks (Marvin's Procrastination Count).
5. **Daily shutdown**: done today, what moves to tomorrow; home for the parked daily review (Sunsama).
6. **Weekly goal check-in** on how each goal moved (Sunsama, Todoist weekly goal).
7. **Too-full-day warning** from the three's time limits, no capacity setting (Sunsama).
8. **Quick add with plain-word dates** ("Call dentist tomorrow") (Todoist).
9. **AI step breakdown** (Goblin Tools): needs an LLM provider, cost, privacy update; with premium ideas.
10. **"Just 5 minutes" timer** (TickTick, Marvin): conflicts with "no timer"; noted only.

Skipped: body doubling, calendar timelines, game-style points and health.
Write these into `docs/feature-ideas.md` with sources once the user agrees
(suggested branch `docs/feature-research`).

## Next steps (ask the user which first)

1. Discuss the research above, then record it and pick what to design.
2. Native iPhone/Android app (Expo, shares `packages/api-client`).
3. Email sender: SMTP (`email_backend=smtp`), Gmail app password now,
   Brevo or Resend once a domain exists; credentials in `backend/.env`, never
   in chat. Then email verification (also stops sign-up revealing taken
   emails).
4. Parked security findings (`docs/security.md`): the 24-hour re-check
   pause can trap an intruder in; pick a real email provider before a public
   launch.
5. Playwright end-to-end tests; dev DB to Postgres 18.
6. Later: own domain and public launch (hosting phases 6–7), Goals and
   Routines layout pass, premium features (postponement insights, weekly
   review, LLM review). Parked ideas with open questions in
   `docs/feature-ideas.md` ("suggest again after 3/6/9/12 months"; daily
   review, research first; Goals/Routines layout).
