# UniTrack auth / admin / security — attacker-fixer report

Build: user portal + database pipeline + email login/signup/logout +
token system + admin portal + live motion. Design unchanged:
`frontend/style.css`, `frontend/art.js`, `frontend/index.html` are
byte-identical to before (sha256 verified); new pages reuse the existing
classes, and motion is injected from `app.js` inside the existing style
(page/card enter transitions, button hover/press, loading spinner on
auth submit, input focus ring) with `prefers-reduced-motion` and the
app's own Motion toggle both disabling it (verified in a real browser:
animation present normally, `animation: none` under reduced motion).

## Database pipeline

frontend → HTTP API → services (`UniTrackService`, `AuthService`) →
repositories (`repositories.py` — the only account/session SQL) →
`Storage` (SQLite, schema v3). Student tables carry `user_id` with
composite primary keys `(user_id, id)`; every query is scoped to the
session token's user. Changing the frontend or the service layer does
not touch the pipeline. Old v2 databases migrate in place (rows land
under the legacy `local` owner; verified).

## Accounts and tokens

- Signup/login/logout/change-password; generic login errors; unknown
  emails run a dummy password verify (no account-existence timing leak).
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

## Attacker round — proven, then fixed

1. **Parallel-call SQLite race (found by screenshot run):** the frontend
   fires 4 API calls at once; the shared connection threw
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
   64 KB body cap, JSON content-type enforced. Tested (headers).

## Numbers

- Tests: **111/111 pass** (88 before + 15 auth/admin/security + 8 admin search,
  including the parallel-call regression). `node --check frontend/app.js` OK.
- Screenshots: `preview/04-login.png`, `05-dashboard-logged-in.png`
  (Backend label, seeded portal), `06-admin-portal.png` (accounts,
  disable button, audit log).

## Honest limits

- Local/LAN only until HTTPS is in front; demo accounts must be
  changed/removed before any real deployment.
- No password-reset email flow yet (no mail sender configured).
- Token lives in `sessionStorage` (cleared when the tab closes); XSS
  would still be able to read it while the tab is open — mitigated by
  escaping + CSP, not eliminated.
- University portal credentials remain out of scope by design (never
  stored; CAPTCHA/OTP never bypassed).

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
- **Numbers:** 133/133 tests pass (111 before + 22 portal-scraper tests
  against an injected fake portal and the real urllib transport on a
  localhost fake portal). Static scan
  (`scan_scraper.py`) passes clean on the new/changed scraper files;
  scanning the whole repo still flags the two pre-existing documented
  local demo-account passwords in `auth.py` and one sandbox-attack test
  string — both predate this work, demo accounts must still be
  changed/removed before any real deployment, and HTTPS must be in front
  before portal passwords ever travel to a hosted server.
- **Honest limits:** no real university portal connected or verified yet
  (policy/API check still needed first); multi-step login, JS-rendered
  portals and separate SSO domains stop cleanly instead of importing.
