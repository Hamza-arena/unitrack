# UniTrack security and verification

UniTrack is a local student project. Browser and backend tests use
synthetic accounts and fake university data. No real university import
has been verified.

## Database pipeline

frontend → HTTP API → services (`UniTrackService`, `AuthService`) →
repositories (`repositories.py` — the only account/session SQL) →
`Storage` (SQLite, schema v4). Student tables carry `user_id` with
composite primary keys `(user_id, id)`; every query is scoped to the
session token's user. Changing the frontend or the service layer does
not touch the pipeline. Old v2 databases migrate in place (rows land
under the legacy `local` owner). The v3 migration adds calendar events
and pending new-item alerts. A test reopens a v3 fixture twice and checks
the retained subject, sent notification and foreign keys.

## Accounts and tokens

- Signup/login/logout/change-password; generic login errors; unknown
  emails run a dummy password verification.
- Passwords: PBKDF2-HMAC-SHA256, 600k iterations, per-user salt; only
  hashes stored. Session tokens: random opaque, only SHA-256 hash
  stored, 30-day expiry, fresh token per login, logout/disable/password
  change revoke sessions.
- Brute force: 5 failed logins per email+IP → 15-minute lockout (429).
- Demo accounts (local only): `student@unitrack.local` / `Student123!`,
  `admin@unitrack.local` / `ChangeMe123!` with forced change on first
  login (all other endpoints return 403 until changed).

## Admin portal

Admin-only (403 for users): all accounts with per-user data counts,
read-only view of one user's subjects/tasks/attendance, disable/enable
(disabling revokes sessions + blocks login), audit log. Admin cannot
disable themselves or the last active admin. Admin actions and logins
are audit-logged with secrets redacted.

**View data** loads the selected student's academic records on demand.
It has no edit controls. Resetting a university after a confirmed portal
import requires an admin and explicit confirmation. The previous portal
records remain in `portal_archives` in the same database. There is no
restore screen. Keep the database and backups private.

## Attacker round — proven, then fixed

1. **Parallel-call SQLite race (found by screenshot run):** the frontend
   fires several API calls at once. The shared connection threw
   `InterfaceError` under threads and the dashboard silently fell back
   to demo data. Fix: single-threaded HTTP server (requests queue) +
   locked repository reads + parallel-call regression test.
2. **IDOR:** user B reading/flipping user A's task by id → scoped
   queries return not-found; same ids for B are B's own rows. Tested.
3. **Privilege escalation:** signup with `role:"admin"` → ignored,
   account is a plain user; admin endpoints 403. Tested.
4. **SQL injection / XSS payloads** in names/titles/emails → stored as
   data via parameterised SQL, rendered as text via `esc()`, login
   injection does not authenticate. Tested.
5. **Token theft/fixation/expiry:** DB holds only token hashes, query
   string tokens rejected, attacker-chosen tokens rejected, expired and
   revoked tokens rejected. Tested.
6. **Disabled account:** login 403, live sessions revoked immediately.
   Tested.
7. **Headers/body:** CSP, nosniff, frame-deny, no-store on API JSON,
   64 KiB JSON request limit. The authenticated file-review endpoint
   allows JSON escaping overhead and checks the decoded file separately
   against 1,000,000 bytes and 5,000 rows.

## Review and isolation checks

The Round 2 run on Windows passed 178 tests, including 10 additional
local browser-sync tests outside the repository. The six JavaScript
calculator cases passed. At 390 × 844 in Chrome the fake portal returned
three subjects, four tasks and three attendance rows. A second test
account reused v1, and a changed layout required a new review for v2.

- Temporary enrollment records are bound to one student, university,
  review and adapter version. Confirmation, adapter activation, enrollment
  and import share a transaction. A failure injected after the import
  rolls all of them back. Failed logins, discarded reviews and expired
  reviews leave no new permanent enrollment.
- File previews stay in memory and use the same confirmation and rejection
  endpoints. Requests cannot set the owning user or impersonate a portal
  source. Manual entries use server-generated IDs.
- Notification reads have no side effects. The server only acknowledges
  keys due for the signed-in user. The calendar enforces ownership on
  reads, updates and deletion.

## Honest limits

- Local/LAN only until HTTPS is in front; demo accounts must be
  changed/removed before any real deployment.
- No password-reset email flow yet (no mail sender configured).
- Token lives in `sessionStorage` (cleared when the tab closes); XSS
  would still be able to read it while the tab is open — mitigated by
  escaping + CSP, not eliminated.
- Plain HTTP on a home network exposes credentials to network observers.
  Use loopback for sensitive testing. Push notifications are unavailable.

## Student dashboard and portal reviews

The LMS and ERP adapters use separate sign-ins and explicit confirmations.
The enrollment endpoint returns import timestamps for the signed-in user.
Signing out or receiving an invalid-session response clears the dashboard,
review, calendar and dialog contents. Only the display preferences for
theme and motion persist in local storage. The service worker caches the
static shell and excludes authenticated API paths.

The combined flow was exercised with simulated pages. See
[portal status](PORTAL-STATUS.md) for the access and verification limits.
Plain HTTP exposes credentials and session data to network interception.
Use loopback on the host PC or trusted HTTPS for sensitive sign-ins.

## Portal scraper flow (added after the auth/admin build)

`backend/src/unitrack/portal_scraper.py` + `POST /portal/scrape`,
`/portal/scrape/confirm`, `/portal/scrape/reject` (app login required).
Student enters portal username/email + password once; backend logs in,
crawls, generates/reuses the per-university parser config, and returns a
review — nothing imports until the student confirms the extracted numbers.

- **Secret handling:** portal password exists only as a local variable
  during the login call; cookies only in an in-memory jar discarded after
  the scrape. No logging/printing in the module. Test scans the SQLite
  file bytes, audit log, adapter config JSON and review JSON: neither the
  portal password nor the portal username appears anywhere.
- **Origin safety:** same-origin only for form submission, redirects and
  crawl links; cross-origin redirect (e.g. separate SSO) stops with a
  clear error. Plain-HTTP portals refused except localhost; portal URLs
  with embedded credentials or private/internal IP literals refused
  (SSRF guard; hostname-to-private-IP still needs egress filtering if
  ever hosted). TLS verification is the platform default.
- **CAPTCHA/OTP:** detected on the login page before the password is
  submitted, after login, and during crawl — always a clear stop,
  nothing imported, never bypassed. Login-time challenges record the
  university `manual_only` in the registry so later students get the
  manual route immediately.
- **Polite bounded crawl:** relevant same-origin pages once each
  (default max 25 pages, depth 2, 0.5s delay between requests,
  injectable), logout/delete/download links never followed, HTTP 429
  stops immediately, 10s per-student scrape cooldown on the HTTP API.
- **Generate once, reuse, stale on redesign:** first student generates
  the parser config through the existing validation gate; same-university
  students reuse it (generator-call-count tested). Layout fingerprint
  change marks the adapter stale, regenerates, and requires a fresh
  review/confirmation; if assignments/attendance become unrecognisable
  it is a layout-mismatch error importing nothing, old dashboard kept.
  Ambiguous dd/mm vs mm/dd deadlines fail the validation gate.
- Tests exercise an injected fake portal and a loopback fixture through
  the real urllib transport. The first successful confirmation pins
  the origin for that university. An origin check cannot prove that the
  first person supplying an address chose the correct university.
- **Honest limits:** no real university portal connected or verified yet
  (policy/API check still needed first); multi-step login, JS-rendered
  portals and separate SSO domains stop cleanly instead of importing.
