# UniTrack

A personal student assistant: LMS assignments/quizzes and ERP attendance in
one place, with a "chutti" (leave) calculator — how many classes you can
still miss, or must attend in a row, to stay above your minimum attendance —
and reminders 1 day and 3 hours before deadlines.

**Status: local-first real accounts + portal scraper flow (no demo by default).** Email
signup/login, token sessions, per-user portals and an admin portal are built
in, and the portal scraper backend is built and tested against a fake
portal: the student enters their portal username/email + password once, the
backend logs in (same-origin only, hidden CSRF fields handled), crawls the
relevant assignments/attendance/course pages once each, generates the parser
config once per university (later students of the same university reuse it),
and shows a review of the extracted subjects/tasks/attendance — nothing is
imported until the student confirms the numbers. No real university portal
has been connected or verified yet; before real use, check the university's
policy / official API first. CAPTCHA or OTP login is never bypassed — if a
portal needs it, auto-sync stops with a clear error and the student logs in
themselves and imports manually. The portal password is used only for that
one login: never stored, never logged. A normal first run creates an
empty database: signup with your own email is the first screen, then
Connect University Portal (university name/link + portal ID/password),
with Skip to an honest empty dashboard. Demo accounts/data exist only
behind the explicit `--demo` flag. The 75% attendance minimum is a default
setting, not a verified university rule.

## Student dashboard

Choose **LMS** in University portal for Superior Moodle assignments and
quizzes. Check the course list, deadlines, status and import notes before
confirming. Choose **ERP** separately for recorded attendance. Confirming
one review leaves the other account unchanged. Each tile shows its last
confirmed import. **Other** accepts a custom university portal link.
The dashboard refresh button reloads saved data. A new portal import
requires a fresh sign-in and review.

The current courses setting keeps manual subjects visible. Matching
LMS and ERP courses appear together when their names agree and their
course codes are compatible. Check **Settings → Current courses only**
if a course is missing. Turning it off reveals older and unmatched rows.
Unknown attendance means no recorded total is available.

Select a dashboard count to view the matching task list. Filter by
subject, assignment or quiz, and submission status. Dates use Pakistan
time. Later this week runs from tomorrow through Sunday. Marking work
submitted only updates UniTrack.

Both built-in adapters have been tested with simulated records. Read
[the portal status](PORTAL-STATUS.md) before using university records.
For real sign-ins, use localhost on the PC or a trusted HTTPS deployment.
The phone connection over plain LAN HTTP is unencrypted.

## Run

Use Python 3.10+ with IANA time zone data available to `zoneinfo`.

```bash
python3 run.py            # http://127.0.0.1:8765
python3 run.py 9000       # custom port
```

On first run this creates an empty `unitrack.db` (SQLite, gitignored).
Open the URL, create your account with your own email, then connect your
university portal — or skip to the empty dashboard. No demo account and
no demo subjects/tasks are created.

Optional first admin (no default admin exists): start once with
`UNITRACK_ADMIN_EMAIL` and `UNITRACK_ADMIN_PASSWORD` set in the
environment; that admin must change password on first login. The admin
portal (profile menu, admin only) lists all accounts with data counts,
can disable/enable accounts (disabling revokes their sessions and blocks
login), and shows the audit log. The accounts list has live search by
email/name, role and status filters, sorting (newest, email, name, most
data) and pagination, backed by
`GET /admin/users?q=&role=&status=&sort=&limit=&offset=`.

For local screenshots and tests only, run `python3 run.py --demo`.
It uses a separate `unitrack-demo.db` by default and refuses `--lan`.
Sign in as `student@unitrack.local` with `Student123!` or as
`admin@unitrack.local` with `ChangeMe123!` (change on first login).
These are public test credentials. Never use a real database or account in demo mode.

The university link becomes permanent when you confirm a portal review.
Before the first import, **Change university** clears a mistaken link.
Afterwards an administrator can reset it and archive the old portal records.
Both actions are audited. Pending reviews expire after 30 minutes.

## Student dashboard

The desktop sidebar and mobile tabs open the same student account. Use
**Portal Connection** to add LMS tasks, ERP attendance or both. The mobile
home screen has a portal card below upcoming tasks. Refresh reloads saved
records. To import new records, open the portal card and review an update.

**Chutti Calculator** adds up the allowance for each subject with recorded
classes. Select a subject to preview absences and see how many classes you
would need to attend to recover. Each allowance applies only to its own
subject. Previews leave your actual attendance unchanged.

The weekly chart counts deadlines and calendar events for each day in
Pakistan time. The busiest day is 100%. The dashed guide shows the current
overall attendance because the portals provide cumulative totals. Select a
day to see its calendar entries.

## Manual work and reminders

Choose **Add manually** on the dashboard or portal screen. Add a subject,
then enter an assignment, quiz or attendance totals. These records stay
separate from portal records. For a file, choose **Import CSV or JSON**
and download the CSV template. Use UTF-8 and include each referenced
subject. The limits are 1,000,000 bytes and 5,000 rows. Reuse external
IDs for updates. Identical rows merge and conflicting rows are refused.
Review the full list and confirm only if it matches your file.

JSON accepts `subjects`, `work_items` and `attendance` lists. A small example
for a test account follows.

```json
{
  "subjects": [{"external_id":"CS1","name":"Programming"}],
  "work_items": [{"external_id":"q1","subject_external_id":"CS1","title":"Quiz","kind":"quiz","deadline":"2027-01-14T11:00:00+05:00"}],
  "attendance": [{"subject_external_id":"CS1","present_classes":18,"total_classes":20}]
}
```

The bell shows unread alerts while the app is open. After both reminder
windows pass, the inbox displays the more recent one. Alerts disappear
after display. Personal events sync across logins to the same server.
Select an event to edit or delete it. Calendar times use Asia/Karachi.

> **Local/LAN only for now:** accounts and tokens are real, but do not
> expose this server publicly over plain HTTP — put HTTPS in front first,
> and use a fresh database if an older demo database exists.

## Layout

```
run.py            one-command local server (frontend + API, same origin)
frontend/         index.html, app.js, workspace.js, stylesheets, assets/
backend/          Python stdlib backend (see backend/README.md)
  src/unitrack/   models, chutti calculator, storage, repositories
                  (database pipeline), auth (accounts/tokens/admin),
                  service, HTTP API, portal scraper (login/crawl/review),
                  adapter registry/generation, sync engine, demo seed
  tests/          unittest suite
  examples/       fake portal pages proving the adapter boundary
```

`frontend/assets/` ships the logo/avatar/books artwork and the DM Sans
font (with its licence file).

## API (Bearer token required except /health, signup, login)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness |
| POST | `/auth/signup` `/auth/login` | create account / sign in, returns token |
| GET | `/auth/me` | current user |
| POST | `/auth/logout` `/auth/change-password` | revoke token / change password |
| GET | `/admin/users` `/admin/audit` | admin only: accounts + audit log |
| GET | `/admin/users/{id}/data` | admin only: one user's data (read-only) |
| POST | `/admin/users/{id}/disable` `/enable` | admin only |
| GET | `/dashboard` | overdue / today / this week / pending + attendance |
| GET | `/assignments` | all work items with effective status |
| GET | `/attendance` | per-subject % / can-miss / needed / Safe-Warning-Short |
| GET | `/subjects` | subject list |
| GET/POST | `/settings` | read / partially update settings (threshold, reminders) |
| POST | `/work-items/{id}/status` | `{"status": "submitted" \| "pending"}` |
| POST | `/subjects`, `/work-items`, `/attendance` | manual create/update |
| POST | `/seed/demo`, `/sync/sample` | local demo mode only |
| GET | `/portal/enrollment` | linked university and confirmed import status |
| POST | `/portal/change-university`, `/admin/users/{id}/reset-university` | unlink with `{"confirm":true}` |
| GET | `/manual/template` | CSV template in the `csv` field |
| POST | `/manual/import` | `{"format":"csv","content":"..."}` or JSON text, returns a review |
| GET | `/notifications/due` | unread alerts and count, no side effects |
| POST | `/notifications/mark-sent` | `{"keys":[...]}` for displayed alerts |
| GET/POST | `/events` | list or add personal events with title, starts_at and optional detail |
| PUT/DELETE | `/events/{id}` | replace or remove your event |
| POST | `/portal/scrape` | `{uni_id, portal_url, username, password}` → review of extracted subjects/tasks/attendance; imports nothing. Password used for that one login only, never stored/logged |
| POST | `/portal/scrape/confirm` | `{review_id, acknowledge_extracted: true}` → import the reviewed snapshot |
| POST | `/portal/scrape/reject` | `{review_id}` → discard the review, import nothing |

A CAPTCHA or OTP stop returns `route: "manual"` and an explanation
without a review. File reviews use the same confirm and reject paths.

Any other GET path is served as a static file from `frontend/`.

## Tests

```bash
cd backend
PYTHONPATH=src python3 -m unittest discover -s tests
node --check ../frontend/app.js
node --check ../frontend/workspace.js
node tests/attendance.cjs
node tests/deadlines.cjs
node tests/workspace.cjs
```

## How the pieces fit

- **Chutti maths** (`backend/src/unitrack/calculator.py`, mirrored in the
  frontend): can-miss = `floor(present / threshold − total)`;
  classes-needed when short = `ceil((threshold·total − present) /
  (1 − threshold))` (at 75% that is exactly `3·total − 4·present`).
  Safe / Warning (within 5 points of the minimum, or ≤1 safe absence left)
  / Short / Unknown (no classes held yet).
- **Deadlines** are timezone-aware end to end; a pending item becomes
  Missed strictly after its deadline, submitted work never flips.
- **Database pipeline** — frontend → HTTP API → services → repositories
  (`repositories.py`, the only account/session SQL) → SQLite. Student
  tables carry `user_id` with composite keys, so changing the frontend or
  backend service layer does not touch the pipeline. Passwords are PBKDF2
  hashes, session tokens are stored only as SHA-256 hashes, login is
  rate-limited, and every data query is scoped to the token's user.
- **Adapters**: one versioned parser config per university, generated and
  validated before activation, reused by every student of that university;
  a portal redesign marks the adapter stale instead of importing garbage.
  See `backend/ARCHITECTURE.md`.
- **Portal scraper** (`backend/src/unitrack/portal_scraper.py`): stdlib
  `urllib` login session (in-memory cookies only, form discovery incl.
  hidden CSRF fields, same-origin redirects only, plain-HTTP portals
  refused except localhost), bounded polite crawl of relevant pages
  (25 pages / depth 2 by default, delay between requests, HTTP 429 stops
  immediately, logout/delete/download/cross-origin links never followed),
  CAPTCHA/OTP stops with a clear error and imports nothing, layout
  fingerprint change → adapter stale → regenerate → student re-confirms
  before import. Deadlines are read as Asia/Karachi wall time and stored
  as timezone-aware instants with stable external ids.

## License

MIT — see `LICENSE`.

## Mobile par test / install

1. PC par LAN mode mein chalao: `python3 run.py 8766 --lan`
2. Phone aur PC aik hi Wi-Fi par rakho, phone browser mein
   `http://<PC-LAN-IP>:8766` kholo (masalan `http://192.168.1.16:8766`).
3. **APK:** `UniTrack-debug.apk` phone mein install karo (Android
   "unknown apps" allow karna parega). App PC server ka address kholti
   hai; server na mile to address badalne ki screen aa jati hai aur
   naya address save ho jata hai. Source `android/` mein hai,
   dobara build: `android/build-apk.sh` (JDK 17 + Android SDK 34).
4. **PWA:** manifest + icons + service worker tayyar hain, lekin asal
   "Install app" prompt sirf secure context (HTTPS ya localhost) par
   aata hai. Plain-HTTP LAN par browser tab / Add to Home Screen
   shortcut chalega, full PWA install nahi. Service worker sirf app
   shell cache karta hai, API/auth data kabhi cache nahi hota.
