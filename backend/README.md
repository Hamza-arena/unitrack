# UniTrack Backend

Backend for UniTrack, a personal student assistant. Python 3.10+ standard
library only; SQLite storage. In the fullstack package this server also
serves `../frontend/` same-origin (see the root README / `run.py`).

## What works now

- **Domain models** — Subject, Assignment/Quiz (`pending` / `submitted` /
  `missed`), per-subject Attendance, UserSettings (attendance threshold,
  reminder offsets, timezone).
- **Chutti calculator** — exact formulas with rational arithmetic:
  - can miss: `floor(P / threshold - T)`, never below 0
    (T=20, P=18, 75% → **4**)
  - classes needed when short: `ceil((threshold*T - P) / (1 - threshold))`,
    which at 75% is exactly `3T - 4P`
  - Safe / Warning / Short / Unknown classification. Warning = at/above the
    threshold but within 5 percentage points of it, or only 0–1 safe misses
    left. Unknown = no classes held yet.
- **Dashboard aggregation** — overdue, due today (user's local calendar),
  due this week (through Sunday), all pending nearest-deadline-first, time
  remaining, counts, per-subject attendance, `last_updated`.
- **Notifications logic** — deadline reminders 1 day and 3 hours before
  (configurable offsets), one missed-deadline alert, new-item alerts from
  import diffs, attendance Warning/Short alerts. Pure computation with an
  injectable clock; dedupe keys in SQLite stop repeats, and attendance
  alerts re-fire only when the numbers change.
- **Storage** — SQLite CRUD, external-id uniqueness per source,
  migrations-lite schema versioning, sync-run log, notification log.
- **Sync/import** — adapter interface (`SourceAdapter.fetch_snapshot()`),
  snapshot validation (duplicates, unknown subject references, invalid
  attendance), dedupe on re-import, created/updated/unchanged diff.
  A deterministic `SampleAdapter` is included for development.
- **Service/API layer** — framework-agnostic `UniTrackService`, plus an
  optional stdlib HTTP JSON API for local development.
- **Adapter-boundary proof** — two fake portal layouts carrying the same
  truth (`examples/portal_a.html` card-style, `examples/portal_b.html`
  table-style ERP with different columns/date format/status words) parse
  through `portal_parsers.py` into the same backend and produce identical
  dashboards. A page matching neither layout raises `AdapterLayoutError`
  before import, leaving stored data untouched. Each real university
  still needs its own small parser; the core never changes.

## Run

```bash
cd ~/workspace/unitrack
PYTHONPATH=src python3 -m unitrack demo          # sample data + dashboard JSON
PYTHONPATH=src python3 -m unitrack serve unitrack.db 8765
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

HTTP endpoints (local only, **no auth** — do not expose publicly):
`GET /health /dashboard /assignments /attendance /subjects /settings
/notifications/due`, `POST /subjects /work-items /work-items/{id}/status
/attendance /settings /seed/demo /sync/sample`. `POST /settings` is a
partial update merged over current settings. `serve` seeds demo data on an
empty database and serves the frontend directory same-origin when present
(`serve [db] [port] [frontend-dir]`); other GET paths fall through to
static files inside that directory only.

## How Flutter connects later

Two clean options, same contract:

1. **HTTP**: host this backend (after adding auth) and call the JSON
   endpoints above; schedule local notifications from
   `GET /notifications/due` and report them sent so dedupe holds.
2. **On-device**: port the pure modules (`calculator`, `notifications`,
   dashboard rules) to Dart and keep SQLite on the phone; passwords/tokens
   belong in platform Secure Storage, never in this backend or the repo.

## Limitations — read before connecting a real university

- No real LMS/ERP is connected yet. Whether an official API exists, whether
  Moodle web services are enabled, and whether automated access is allowed
  are **unknown** and must be checked with the university first.
- No credentials are stored or handled here. No CAPTCHA/OTP bypass exists or
  will be added; if login needs CAPTCHA/OTP, the user logs in themselves.
- Scraping, if ever permitted, will break when the LMS/ERP pages change;
  that is why the adapter boundary exists — only the adapter changes.
- The 75% threshold is a default setting, not a verified university rule.
- Deadlines must be timezone-aware; naive datetimes are rejected on purpose
  so a deadline can never silently shift by hours.
- The HTTP server has no authentication and is for local development only.

## Layout

```
src/unitrack/
  models.py         domain models + validation
  calculator.py     chutti maths, Safe/Warning/Short, status transitions
  notifications.py  pure due-notification computation
  storage.py        SQLite layer
  adapters.py       LMS/ERP adapter interface + sample adapter
  portal_parsers.py two fake-layout parsers proving the adapter boundary
  service.py        UniTrackService (dashboard, import diff, sync)
  http_api.py       optional stdlib HTTP JSON API
tests/test_unitrack.py
```

## Complete backend (adapter registry + generation + sync)

- **Adapter registry** — one versioned adapter per university
  (`draft → pending_confirmation → active → stale → regenerate`);
  every student of the same university reuses the active adapter.
  Layout fingerprint (structural only; text/numbers ignored) detects
  portal redesigns, marks the adapter stale and keeps the old dashboard.
- **AI adapter generation pipeline** — sample portal HTML →
  CAPTCHA/OTP check (skip auto, manual route, never bypass) →
  generator proposes a declarative parser **config** (deterministic
  structure inference by default; pluggable AI interface with a mock
  for tests, no API key invented) → validation gate compares extracted
  numbers with expected/visible values → student confirmation before
  activation. Config interpreter is the sandbox: it can only read the
  given HTML. AI-written code, if ever used, must pass an AST allowlist
  and runs with restricted builtins.
- **Manual import** — CSV/JSON plus photo-OCR interface stub for
  CAPTCHA universities; same validation/dedupe/dashboard as auto route.
- **Sync engine** — connects only to the student's own university portal,
  session handle from secure storage (never a password), retry with
  exponential backoff, schedule logic, failures keep old data and old
  `last_updated`.
- **Security** — no credential columns in the DB schema (tested),
  credential keys in configs rejected, cross-university sync refused,
  audit log for enrollment/generation/confirmation/stale/sync.
- **New-university demo** — `examples/portal_c.html` is a fake university
  the backend has never seen; `python -m unitrack onboard-demo` runs
  generate → validate → confirm → sync → second-student reuse → dashboard.

See `ARCHITECTURE.md` for the full loop. Open decisions (real portal
link/login, policy check, optional AI provider key, publishing) are tracked
outside this repo — none block local completion.
