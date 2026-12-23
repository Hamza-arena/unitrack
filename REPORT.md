# UniTrack Phase Reports

## Phase 1 — Design and UI fixes (`design-fixes`)

| Task | Status | Files changed |
| --- | --- | --- |
| Shared deep-blue/blue/lavender theme tokens across screens | Done | `frontend/style.css`, `frontend/advanced.css`, `frontend/student.css`, `frontend/workspace.css` |
| Match cards, buttons, spacing and extra-feature styling to the reference | Done | `frontend/style.css`, `frontend/advanced.css`, `frontend/student.css`, `frontend/workspace.css` |
| Keep status badges straight and still | Done | `frontend/style.css` |
| Show all subjects in the desktop Chutti card without hidden compact scrolling | Done | `frontend/workspace.js`, `frontend/workspace.css` |
| Use `At risk` everywhere when any subject is short | Done | `frontend/workspace.js` |
| Put mobile Attendance Portal Sync after every subject | Done | `frontend/workspace.js`, `.check/design.cjs` |
| Refresh the frontend service-worker cache | Done | `frontend/sw.js` (`v10`) |

### Verification

- `python -m unittest discover -s backend/tests -p 'test_*.py'` — **208 tests, OK**.
- `node backend/tests/workspace.cjs` — **9/9 passed**.
- `node backend/tests/attendance.cjs` — **6/6 passed**.
- `node backend/tests/deadlines.cjs` — **3/3 passed**.
- `python .check/design.py` — **All browser checks passed** at desktop/mobile sizes, including console/page-error and horizontal-overflow checks, the 7-subject Chutti contract, and mobile sync ordering.
- `node --check frontend/app.js` and `node --check frontend/workspace.js` — **passed**.
- `git diff --check` — **passed**.

### Screenshots

- Before desktop: [docs/screenshots/phase1-before-desktop.png](docs/screenshots/phase1-before-desktop.png)
- Before mobile: [docs/screenshots/phase1-before-mobile.png](docs/screenshots/phase1-before-mobile.png)
- After desktop: [docs/screenshots/phase1-after-desktop.png](docs/screenshots/phase1-after-desktop.png)
- After mobile: [docs/screenshots/phase1-after-mobile.png](docs/screenshots/phase1-after-mobile.png)

### Not verified

- No real university portals, credentials, CAPTCHA or OTP were used. Portal/backend/database code was not changed in Phase 1.
- Phase 2 two-portal work has not started; it requires separate approval.

## Phase 2 — Two-portal connection (`portal-pairing`)

| Task | Status | Files changed |
| --- | --- | --- |
| Offer one portal first, then “Add second portal (optional)” with skip | Done | `frontend/app.js`, `frontend/student.css` |
| Keep portal sessions, reviews, origins and sync timestamps independent | Done | `portal.py`, `backend/src/unitrack/portal_browser.py`, `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/storage.py` |
| Scope links to the UniTrack account/profile; never infer a second domain | Done | `backend/src/unitrack/storage.py`, `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/portal_sync.py` |
| Stop on different explicit student IDs before importing | Done | `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/storage.py` |
| Match linked courses by existing external ID, code or normalised name without duplicates | Done | `backend/src/unitrack/portal_scraper.py` |
| Preserve the first portal after a failed second login or review | Done | `backend/src/unitrack/portal_scraper.py`, `backend/tests/test_portal_pairing_phase2.py` |
| Preserve CAPTCHA/OTP and password hygiene; bump frontend cache | Done | `backend/src/unitrack/portal_scraper.py`, `frontend/sw.js` (`v11`) |

### Verification

- `python -m unittest discover -s backend/tests` — **212 tests, OK** (elevated run was needed for Windows temporary SQLite fixtures).
- `node backend/tests/workspace.cjs` — **9/9 passed**.
- `node backend/tests/deadlines.cjs` — **3/3 passed**.
- `node backend/tests/attendance.cjs` — **6/6 passed**.
- `python .check/phase2.py` — **passed** with simulated LMS/ERP pages at **1280px and 390px**, no console/page errors and no horizontal overflow. It covered first-only, optional second, both imports and independent UI state.
- `node --check frontend/app.js` and `python -m py_compile` for backend sources — **passed**.
- `git diff --check` — **passed**.

### Screenshots

- Before first connection: [docs/screenshots/phase2-before-desktop.png](docs/screenshots/phase2-before-desktop.png)
- After first portal / optional prompt: [docs/screenshots/phase2-after-first.png](docs/screenshots/phase2-after-first.png)
- After both portals (desktop): [docs/screenshots/phase2-after-desktop.png](docs/screenshots/phase2-after-desktop.png)
- After both portals (mobile): [docs/screenshots/phase2-after-mobile.png](docs/screenshots/phase2-after-mobile.png)

### Not verified

- No real university portal, password, CAPTCHA or OTP was used; all browser checks used injected simulated pages.
- No production deployment or merge to `main` was performed. The branch must be reviewed before any next phase.
