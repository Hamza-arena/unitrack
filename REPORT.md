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
