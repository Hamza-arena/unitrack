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
security.py        credential boundary, generated-code allowlist/sandbox
service.py         UniTrackService: dashboard, import diff, notifications
http_api.py        optional stdlib HTTP JSON API (local only, no auth yet)
onboarding.py      fake new-university end-to-end demo (Layout C)
```

## Security rules (enforced in code + tests)

- No credential columns exist in the DB schema (test introspects schema).
- Adapter configs containing credential keys are rejected.
- Credentials live behind `CredentialStore` (platform secure storage);
  backend receives only a session handle per sync.
- Cross-university sync is refused: a student syncs only their own portal.
- Generated code: AST allowlist (imports re/datetime only, no dunders,
  no open/eval/exec/getattr...), restricted builtins at runtime.
- Audit log records enrollment, generation, confirmation, stale, sync
  outcomes — never secrets.
- Unconfirmed/stale/manual adapters never import; old data is kept and
  labelled with its old `last_updated` instead of showing fresh garbage.

## Limitations (honest)

- No real university connected yet; API/policy/captcha reality unknown
  until a real portal link is shared and checked.
- Inference can mis-map ambiguous portals; that is why the validation
  gate + student confirmation exist. Unrecognisable layouts are refused,
  not guessed.
- Date formats like 03/04/2026 are ambiguous (dd/mm vs mm/dd); inference
  picks the first format that parses all samples and the confirmation
  step is where a human catches a swap.
- 75% attendance threshold is a default, not a verified university rule.
- HTTP API has no auth; local development only.
- OCR is an interface stub; no photo leaves the device, no engine bundled.
