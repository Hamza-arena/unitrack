# UniTrack Backend Architecture

Pure backend, no UI. Python 3.10+ stdlib only, SQLite. One backend core;
every university gets a small versioned **adapter**; students of the same
university reuse the same adapter.

## New-university onboarding (the loop Hamza asked for)

```
Student (new university)
  │  logs in themselves, own account, password via secure entry only
  ▼
Sample portal HTML captured (assignments page, attendance page)
  │
  ├─ CAPTCHA/OTP detected? ──yes──► manual_only adapter
  │                                  (CSV/JSON/photo-OCR manual import,
  │                                   no bypass ever)
  ▼ no
Generator proposes parser CONFIG (declarative, JSON)
  deterministic structure inference (default, offline)
  or pluggable AI generator interface (mock in tests; real provider
  needs API key via secure entry + Hamza approval)
  │
  ▼
Validation gate: config runs in sandbox against sample;
extracted subjects/titles/attendance compared with visible/expected values
  │
  ▼
pending_confirmation ── student confirms numbers look right ──► active
  │                                                              │
  │                                          every student of this university
  │                                          reuses this adapter version
  ▼
Sync engine: fetch only own university portal (session handle from
secure storage, never password) → fingerprint check → sandbox parse →
validate → import/dedupe → dashboard + reminders
  │
  ├─ layout changed ─► adapter stale, regeneration needed,
  │                    old dashboard kept with old last_updated
  ├─ CAPTCHA appears ─► manual route flag, old data kept
  └─ fetch fails ─► retry with backoff, then keep old data
```

## Why config, not generated code

A parser config says *where things are* (table header signature, column
roles, date format, status-word map). The interpreter can only read the
HTML it is given and emit a snapshot — it cannot express file, network or
OS access. AI-written code is supported only behind an AST allowlist +
restricted builtins (`security.py`), and config is preferred.

## Modules

```
models.py          domain models + validation (aware datetimes only)
calculator.py      chutti maths (exact rational), Safe/Warning/Short
notifications.py   pure due-notification computation, dedupe
storage.py         SQLite: subjects/items/attendance/settings,
                   adapter_registry, enrollments, audit_log, sync runs
adapters.py        SourceSnapshot + adapter interface + sample adapter
portal_parsers.py  hand-written fake Layout A/B parsers (boundary proof)
fingerprint.py     structural layout fingerprint (text/numbers ignored)
parser_config.py   declarative config + deterministic inference + sandbox
generation.py      CAPTCHA/OTP detection, generator interface, validation gate
registry.py        per-university versioned adapters, confirm/reuse/stale
manual_import.py   CSV/JSON import + OCR interface stub (captcha route)
sync_engine.py     own-portal-only sync, retry/backoff, schedule logic
portal_scraper.py  student enters portal login once -> urllib session
                   (in-memory cookies, CSRF form discovery, same-origin
                   only) -> bounded polite crawl of relevant pages ->
                   canonical bundle -> registry generate-once/reuse ->
                   validation gate -> review -> confirm -> import
security.py        credential boundary, generated-code allowlist/sandbox
service.py         UniTrackService: dashboard, import diff, notifications
http_api.py        stdlib HTTP JSON API (email auth, tokens, admin)
auth.py            accounts, PBKDF2 passwords, sessions, admin rules
repositories.py    database pipeline (only account/session SQL)
onboarding.py      fake new-university end-to-end demo (Layout C)
```

## Security rules (enforced in code + tests)

- Only password/token hashes exist in the DB schema (test introspects).
- Adapter configs containing credential keys are rejected.
- Credentials live behind `CredentialStore` (platform secure storage);
  backend receives only a session handle per sync. The portal scraper is
  the one exception by design: the student types their portal password
  for a single login, it lives only in a local variable + in-memory
  cookie jar for that call, and is never stored, logged, audited or
  echoed (DB/audit/config/review scan-tested). It is only ever sent to
  the portal's own HTTPS origin (plain HTTP refused except localhost,
  cross-origin form actions/redirects refused, private-IP portal URLs
  refused).
- Cross-university sync is refused: a student syncs only their own portal.
- Generated code: AST allowlist (imports re/datetime only, no dunders,
  no open/eval/exec/getattr...), restricted builtins at runtime.
- Audit log records enrollment, generation, confirmation, stale, sync
  outcomes — never secrets.
- Unconfirmed/stale/manual adapters never import; old data is kept and
  labelled with its old `last_updated` instead of showing fresh garbage.

## Limitations (honest)

- No real university connected yet; API/policy/captcha reality unknown
  until a real portal link is shared and checked. The scraper is proven
  against a fake portal (injected transport + real urllib on localhost),
  not against any real LMS/ERP. Multi-step logins, JavaScript-rendered
  portals and separate SSO domains are not supported — they stop with a
  clear error and import nothing.
- Inference can mis-map ambiguous portals; that is why the validation
  gate + student confirmation exist. Unrecognisable layouts are refused,
  not guessed.
- Date formats like 03/04/2026 are ambiguous (dd/mm vs mm/dd); inference
  picks the first format that parses all samples and the confirmation
  step is where a human catches a swap.
- 75% attendance threshold is a default, not a verified university rule.
- HTTP API requires Bearer tokens; local/LAN only until HTTPS + demo
  accounts removed.
- OCR is an interface stub; no photo leaves the device, no engine bundled.


## Accounts pipeline (schema v3)

frontend -> http_api -> UniTrackService / AuthService -> repositories
-> Storage (SQLite).  Student tables (subjects, work_items, attendance,
settings, notification_log) carry `user_id` with composite primary keys;
every query is scoped to the session token's user, so frontend/backend
changes above the repository layer cannot leak another user's data.
Sessions are opaque tokens stored as SHA-256 hashes with expiry/revoke;
disabling an account revokes its sessions.  Admin reads go through
AuthService summaries and are audit-logged.  The HTTP server is
single-threaded on purpose: one SQLite connection, requests queue
instead of racing it (parallel frontend calls are regression-tested).
