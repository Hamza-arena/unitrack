# UniTrack LMS + ERP pairing solution

## Problem statement

Superior University presents one student account through two related portal
origins:

- **LMS** (`lms.superior.edu.pk`): subjects, assignments and quizzes.
- **ERP** (`erp.superior.edu.pk`): attendance and recorded classes.

UniTrack already knows how to import each source, but the hosted connection
screen made the second step easy to miss. After an LMS scrape, the user was
shown a review page. The optional second-portal card was rendered only after
the first review had been confirmed and the user returned to Portal Connection.
That made it look as if ERP could not be added while the LMS was connected and
did not clearly explain that both imports belong to the same UniTrack student.

The desired result is one dashboard containing the LMS work items and ERP
attendance, with no logout, data loss, credential reuse, or account mixing.

## Root cause

The backend already stores portal links by UniTrack account and origin. The
frontend also already had an independent paired flow (`portalPairing`) and a
same-university confirmation. The missing piece was a review-state transition:
`portalReview` replaced the paired portal page, so the “Add second portal”
action was not visible until after confirmation. This was a product-flow gap,
not a scraper or Superior adapter problem.

## Options considered

### 1. Open ERP in a second browser tab

Rejected. It leaves the user responsible for copying data between sessions,
does not guarantee that both imports belong to the same UniTrack account, and
does not produce one consistent dashboard.

### 2. Infer ERP from the LMS domain and log in automatically

Rejected. Domain guessing can connect the wrong institution or account. It
also violates the explicit-link and same-university safeguards and makes it
harder to explain which data was imported.

### 3. Replace the LMS session with ERP

Rejected. It logs the user out of the first portal and risks losing the LMS
review or imported assignments.

### 4. Confirm the first review, then offer an explicit second portal

Selected. It preserves the existing review/acknowledgement safety boundary,
keeps each portal's session and last-sync metadata independent, and makes the
two-source dashboard predictable for both Superior and future institutions.

## Implemented flow

1. The user connects LMS or ERP and reviews the extracted records.
2. The review page now explains the two-source Superior setup and shows
   **Confirm LMS and add ERP** (or the reverse when ERP is connected first).
3. The acknowledgement checkbox remains required. The shortcut calls the same
   `/portal/scrape/confirm` endpoint as the normal **Confirm import** action.
4. Only after a successful confirmation does UniTrack open the existing paired
   second-portal form. The first portal is displayed as **Connected** and is
   never logged out or erased.
5. The user explicitly confirms that both addresses belong to the same
   university, enters the second portal credentials, and reviews its data.
6. A successful second confirmation reloads the dashboard. LMS tasks and ERP
   attendance are available together under the same UniTrack account.

The shortcut is only a navigation convenience. It does not bypass CAPTCHA or
OTP, skip review, store a password, or infer an address. A failed second login
therefore leaves the confirmed first import unchanged.

## Code changes

| Area | Change |
| --- | --- |
| `frontend/app.js` | Added a review-page “add the other portal” call-to-action and a guarded continuation flag. It reuses the existing confirmation and pairing commands. |
| `frontend/advanced.css` | Styled the new review callout responsively using the existing design tokens. |
| `frontend/sw.js` | Bumped the shell cache from `v13` to `v14` so clients receive the new frontend. |
| `backend/check_phase2_browser.cjs` | Verifies the ERP option is visible during the LMS review, confirms the shortcut, keeps LMS connected, and asserts the final dashboard has both tasks and attendance. |
| `REPORT.md` | Records the problem, implementation status and verification results. |

No scraper selectors, Superior adapters, database schema, portal passwords,
tokens, or real university accounts were changed. The existing origin-scoped
pairing and matching rules remain the source of truth.

## Safety and data rules

- A portal belongs to the signed-in UniTrack account, never to a portal
  username alone.
- LMS and ERP have separate sessions, cookies, review IDs and last-sync times.
- The second origin is supplied and confirmed by the user; it is not guessed.
- If the university or visible student identity does not match, the backend
  must stop before import.
- Portal passwords are used only for the one login request and are not saved or
  logged.
- CAPTCHA and OTP are never bypassed.
- Existing imported data is preserved when a later login or validation fails.

## Verification plan and result

The hosted browser check uses simulated LMS/ERP pages only. It covers:

- the review-page ERP action is visible before the LMS import is confirmed;
- LMS confirmation opens the ERP form without logging out LMS;
- explicit same-university confirmation;
- both origins are linked to one account;
- the final dashboard retains LMS tasks and contains ERP attendance;
- the existing non-Superior two-origin flow remains available;
- 1280px and 390px layouts have no horizontal overflow and no page/console
  errors.

No real Superior credentials, CAPTCHA, OTP, or production portal were used.

