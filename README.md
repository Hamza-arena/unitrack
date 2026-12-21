# UniTrack

A personal student assistant: LMS assignments/quizzes and ERP attendance in
one place, with a "chutti" (leave) calculator — how many classes you can
still miss, or must attend in a row, to stay above your minimum attendance —
and reminders 1 day and 3 hours before deadlines.

**Status: local demo.** No real university LMS/ERP is connected yet. The app
runs on seeded demo data (5 subjects, 9 tasks) so the full front-to-back
flow can be tried end to end. Connecting a real portal needs the
university's official API / permission first; CAPTCHA or OTP login is never
bypassed — if a portal needs it, the student logs in themselves and data is
imported manually. The 75% attendance minimum is a default setting, not a
verified university rule.

## Run

Python 3.10+ only, no dependencies to install:

```bash
python3 run.py            # http://127.0.0.1:8765
python3 run.py 9000       # custom port
```

On first run this creates `unitrack.db` (SQLite, gitignored) and seeds the
demo subjects/tasks **only if the database is empty** — later runs keep
your data. Open the URL in a browser: the backend serves the frontend and
the JSON API from the same origin.

The refresh button re-fetches from the backend; marking a task submitted
and saving the attendance limit write back to the database. If the backend
is unreachable (for example opening `frontend/index.html` directly), the
frontend falls back to its built-in demo data and labels it "Demo data".

> **Local only:** the API has no authentication. Do not expose this server
> publicly as-is.

## Layout

```
run.py            one-command local server (frontend + API, same origin)
frontend/         index.html, app.js, style.css, art.js, assets/
backend/          Python stdlib backend (see backend/README.md)
  src/unitrack/   models, chutti calculator, storage, service, HTTP API,
                  adapter registry/generation, sync engine, demo seed
  tests/          unittest suite
  examples/       fake portal pages proving the adapter boundary
```

Note: `frontend/assets/` still needs the original `mark.svg`,
`student.svg`, `books.svg` and `dm-sans.woff2` files — see
`frontend/assets/README.md`. The app works without them (system font,
empty image slots), it just doesn't look finished.

## API (local, no auth)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness |
| GET | `/dashboard` | overdue / today / this week / pending + attendance |
| GET | `/assignments` | all work items with effective status |
| GET | `/attendance` | per-subject % / can-miss / needed / Safe-Warning-Short |
| GET | `/subjects` | subject list |
| GET/POST | `/settings` | read / partially update settings (threshold, reminders) |
| POST | `/work-items/{id}/status` | `{"status": "submitted" \| "pending"}` |
| POST | `/subjects`, `/work-items`, `/attendance` | manual create/update |
| POST | `/seed/demo` | seed demo data if the database is empty |
| GET | `/notifications/due` | due reminder notifications |
| POST | `/sync/sample` | import the built-in sample adapter snapshot |

Any other GET path is served as a static file from `frontend/`.

## Tests

```bash
cd backend
PYTHONPATH=src python3 -m unittest discover -s tests
node --check ../frontend/app.js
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
- **Adapters**: one versioned parser config per university, generated and
  validated before activation, reused by every student of that university;
  a portal redesign marks the adapter stale instead of importing garbage.
  See `backend/ARCHITECTURE.md`.

## License

MIT — see `LICENSE`.
