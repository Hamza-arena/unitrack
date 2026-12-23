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

## Superior two-portal output gate

| Task | Status | Files changed |
| --- | --- | --- |
| Hide student dashboard output until both Superior LMS and ERP are confirmed | Done | `frontend/workspace.js`, `frontend/app.js` |
| Keep non-Superior single-portal accounts working | Done | `frontend/workspace.js` |
| Provide a clear ERP action from the locked state without logging out LMS | Done | `frontend/workspace.js`, `frontend/advanced.css` |
| Verify the lock and final combined output | Done | `backend/check_phase2_browser.cjs`, `backend/tests/test_portal_frontend.py` |

### Verification

- Hosted simulated browser check — **passed** at **1280px and 390px**. After LMS-only confirmation, the dashboard showed the lock screen, no `.dashboard-heading` rendered, and the ERP button opened the second-portal form. After ERP confirmation, the combined dashboard retained LMS tasks and showed ERP attendance.
- `python -m unittest backend.tests.test_portal_frontend` — **10 tests, OK**.
- `node --check frontend/app.js`, `node --check frontend/workspace.js`, and `node --check frontend/portal.js` — **passed**.
- `git diff --check` — **passed**.

### Screenshots

- Before desktop: [docs/screenshots/phase1-before-desktop.png](docs/screenshots/phase1-before-desktop.png)
- Before mobile: [docs/screenshots/phase1-before-mobile.png](docs/screenshots/phase1-before-mobile.png)
- After desktop: [docs/screenshots/phase1-after-desktop.png](docs/screenshots/phase1-after-desktop.png)
- After mobile: [docs/screenshots/phase1-after-mobile.png](docs/screenshots/phase1-after-mobile.png)

### Not verified

- No real university portals, credentials, CAPTCHA or OTP were used. Portal/backend/database code was not changed in Phase 1.
- Phase 2 was later approved; the initial status table is superseded by the follow-up section below.

## Phase 2 — Two-portal connection (`portal-pairing`, initial report — corrected below)

| Task | Status | Files changed |
| --- | --- | --- |
| Offer one portal first, then “Add second portal (optional)” with skip | Partial (initial claim; completed in follow-up) | `frontend/app.js`, `frontend/student.css` |
| Keep portal sessions, reviews, origins and sync timestamps independent | Partial (initial claim; restart coverage added in follow-up) | `portal.py`, `backend/src/unitrack/portal_browser.py`, `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/storage.py` |
| Scope links to the UniTrack account/profile; never infer a second domain | Partial (initial claim; max-two and confirmation gates added in follow-up) | `backend/src/unitrack/storage.py`, `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/portal_sync.py` |
| Stop on different explicit student IDs before importing | Partial (initial claim; missing-ID review warning added in follow-up) | `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/storage.py` |
| Match linked courses by existing external ID, code or normalised name without duplicates | Done | `backend/src/unitrack/portal_scraper.py` |
| Preserve the first portal after a failed second login or review | Done | `backend/src/unitrack/portal_scraper.py`, `backend/tests/test_portal_pairing_phase2.py` |
| Preserve CAPTCHA/OTP and password hygiene; bump frontend cache | Partial (initial claim; cache is now `v12`) | `backend/src/unitrack/portal_scraper.py`, `frontend/sw.js` |

### Verification

- Initial baseline: `python -m unittest discover -s backend/tests` — **212 tests, OK** (the initial report did not include the follow-up regressions below).
- `node backend/tests/workspace.cjs` — **9/9 passed**.
- `node backend/tests/deadlines.cjs` — **3/3 passed**.
- `node backend/tests/attendance.cjs` — **6/6 passed**.
- `python .check/phase2.py` — **passed** with simulated LMS/ERP pages at **1280px and 390px**, no console/page errors and no horizontal overflow. It covered first-only, optional second, both imports and independent UI state.
- `node --check frontend/app.js` and `python -m py_compile` for backend sources — **passed**.
- `git diff --check` — **passed**.

### Screenshots

- Before first connection: [docs/screenshots/phase2-before-desktop.png](docs/screenshots/phase2-before-desktop.png)
- After first portal / optional prompt: [docs/screenshots/phase2-after-first.png](docs/screenshots/phase2-after-first.png)
- LMS-only output gate: [docs/screenshots/phase2-gated-single-portal.png](docs/screenshots/phase2-gated-single-portal.png)
- After both portals (desktop): [docs/screenshots/phase2-after-desktop.png](docs/screenshots/phase2-after-desktop.png)
- After both portals (mobile): [docs/screenshots/phase2-after-mobile.png](docs/screenshots/phase2-after-mobile.png)

### Not verified

- No real university portal, password, CAPTCHA or OTP was used; all browser checks used injected simulated pages.
- No production deployment or merge to `main` was performed. The branch must be reviewed before any next phase.

## Phase 2 follow-up — portal pairing fixes

| Task | Status | Files changed |
| --- | --- | --- |
| Add second action in the local `portal.py` UI; send `add_second=true` and require same-university confirmation | Done | `portal.py`, `frontend/portal.js`, `frontend/index.html`, `frontend/app.js` |
| Persist each confirmed link and allow a linked second source to update without pairing again | Done | `backend/src/unitrack/portal_sync.py`, `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/portal_browser.py` |
| Keep non-Superior second-portal action available after reload/Skip for now | Done | `frontend/app.js`, `frontend/portal.js` |
| Enforce at most two account-scoped portals and show both addresses before confirmation | Done | `backend/src/unitrack/storage.py`, `frontend/app.js`, `frontend/portal.js` |
| Warn when either portal has no visible student ID | Done | `backend/src/unitrack/portal_scraper.py`, `backend/src/unitrack/portal_browser.py` |
| Add failing-first regression, restart, and real-button `portal.py` browser checks | Done | `backend/tests/test_portal_pairing_followups.py`, `backend/tests/test_portal_pairing_ui_followups.py`, `backend/check_portal_pairing_ui.py` |

### Follow-up verification

- `python -m unittest discover -s backend/tests -v` — **219 tests, OK** (elevated run for Windows temporary SQLite fixtures).
- `python -m unittest backend.tests.test_portal_pairing_followups backend.tests.test_portal_pairing_ui_followups -v` — **7 tests, OK**.
- `.venv/Scripts/python.exe backend/check_portal_pairing_ui.py` — **passed** through the real local `portal.js` buttons, with simulated LMS/ERP pages and a second `private_app` restart; no real credentials or portals.
- `.venv/Scripts/python.exe backend/check_phase2_browser.py` — **passed** the tracked hosted UI check at **1280px and 390px**, including visible same-university address confirmation and a non-Superior skip/reopen/second-link flow.
- `node --check frontend/app.js`, `node --check frontend/portal.js`, and `python -m py_compile` — **passed**.
- Existing browser checks remain simulated; no CAPTCHA/OTP was bypassed and no portal password was stored or logged.

### Follow-up screenshots

- Before local pairing: [docs/screenshots/phase2-followup-before.png](docs/screenshots/phase2-followup-before.png)
- After both local portals: [docs/screenshots/phase2-followup-after.png](docs/screenshots/phase2-followup-after.png)

## Desktop `portal.py` follow-up — dashboard import and restart (`portal-pairing`)

| Task | Status | Files changed |
| --- | --- | --- |
| Define the missing desktop `applyBackendData()` mapper and reuse `app.js` render helpers | Done | `frontend/portal.js`, `portal.py` |
| Replace the missing desktop `time()` call with the shared `calendarTime()` helper | Done | `frontend/portal.js` |
| Keep safe `portal_options` metadata per portal origin while retaining legacy keys; different LMS/ERP labels survive restart without secrets | Done | `backend/src/unitrack/portal_browser.py`, `backend/src/unitrack/portal_sync.py` |
| Let the local UI switch to and sync another already-linked portal without ending the other connector session | Done | `frontend/portal.js` |
| Extend the simulated desktop browser check for page errors, console errors, visible portal errors, dashboard subjects/tasks, restart and both sync orders | Done | `backend/check_portal_pairing_ui.py` |
| Refresh the frontend shell cache after desktop frontend changes | Done | `frontend/sw.js` (`v13`) |

### Verification

- `python -m unittest discover -s backend/tests` — **219 tests, OK**.
- `node --check frontend/portal.js` and `node --check frontend/app.js` — **passed**.
- `python -m py_compile portal.py backend/src/unitrack/*.py` (PowerShell-expanded source list) — **passed**.
- `.venv/Scripts/python.exe backend/check_portal_pairing_ui.py` — **passed** with simulated LMS/ERP pages, different account labels (`NG-LMS-100` / `NG-ERP-200`), dashboard subject/task assertions, pageerror/console/visible-error checks, restart on the same SQLite database, and ERP-first then LMS sync.
- The same check now attaches diagnostics to every local browser context, verifies the masked LMS/ERP account labels after restart, and confirms both named connector contexts remain open while the other portal syncs.
- `python backend/check_phase2_browser.py` — **passed** at **1280px and 390px**; hosted web flow remained unchanged.
- `git diff --check` — **passed**.

### Screenshots

- Before local desktop pairing: [docs/screenshots/phase2-followup-before.png](docs/screenshots/phase2-followup-before.png)
- After local desktop pairing/restart: [docs/screenshots/phase2-followup-after.png](docs/screenshots/phase2-followup-after.png)

### Not verified

- No real university portals, credentials, passwords, tokens, cookies, CAPTCHA or OTP were used. The browser check fulfills all university responses in memory.
- No merge or deployment to `main` was performed.

## Hosted Superior LMS to ERP continuation

| Task | Status | Files changed |
| --- | --- | --- |
| Explain the LMS/ERP problem, alternatives, selected solution and safety boundaries | Done | `PORTAL-LMS-ERP-PAIRING-SOLUTION.md` |
| Expose an explicit second-portal action on the LMS review page | Done | `frontend/app.js`, `frontend/advanced.css`, `backend/tests/test_portal_frontend.py` |
| Confirm the LMS review through the existing guarded endpoint before opening ERP | Done | `frontend/app.js` |
| Keep the confirmed LMS connection while ERP is entered and reviewed separately | Done | Existing pairing flow reused; no backend or scraper changes |
| Refresh cached frontend assets | Done | `frontend/sw.js` (`v14`) |
| Verify the combined dashboard retains LMS tasks and shows ERP attendance | Done | `backend/check_phase2_browser.cjs` |

### Verification

- `.venv/Scripts/python.exe -m unittest discover -s backend/tests` — **219 tests, OK**.
- `node --check frontend/app.js` and `node --check frontend/portal.js` — **passed**.
- `node backend/tests/workspace.cjs` — **9/9 passed**.
- `node backend/tests/attendance.cjs` — **6/6 passed**.
- `node backend/tests/deadlines.cjs` — **3/3 passed**.
- `.venv/Scripts/python.exe backend/check_phase2_browser.py` — **passed** at **1280px and 390px**. It verified the review-page ERP action, the LMS-to-ERP continuation, same-account origins, no horizontal overflow, no page/console errors, and both LMS tasks plus ERP attendance on the dashboard.
- `.venv/Scripts/python.exe backend/check_portal_pairing_ui.py` — **passed** on rerun for local `portal.py` pairing and restart behavior. A first run reported one transient simulated 401 console response; it did not reproduce on the deterministic rerun.
- `git diff --check` — **passed**.

### Not verified

- No real Superior portal, credentials, password, CAPTCHA or OTP was used. All browser coverage uses simulated pages.
- No deployment or merge into `main` was performed.

## Reference theme cleanup

| Task | Status | Files changed |
| --- | --- | --- |
| Remove the legacy saved dark-theme preference that kept the previous design visible | Done | `frontend/theme.js` |
| Invalidate the previous service-worker shell cache | Done | `frontend/sw.js` (`v15`) |
| Keep the reference light UI and all existing features | Done | Existing workspace components preserved |

### Verification

- Browser migration check with a preloaded `unitrack-theme=dark` — **theme became `light`; legacy saved value became `null`**.
- `python -m unittest backend.tests.test_portal_frontend` — **9 tests, OK**.
- `node --check frontend/app.js` and `node --check frontend/portal.js` — **passed**.
- `git diff --check` — **passed**.
