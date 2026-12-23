# UniTrack paired portal connection prompt

## Codex execution prompt

You are maintaining UniTrack, a local-first student dashboard. Implement and
verify one signed-in UniTrack account/session that can connect Superior LMS and
Superior ERP independently, then merge their permitted records into one
dashboard. Use simulated Moodle/Odoo transports for tests only. Never request,
reuse, log, store, or commit a real university password, token, cookie, or
personal login detail. The student must perform any real sign-in in the
frontend. Do not change the existing web-scraping parsers merely to solve the
paired UI flow. Do not push to GitHub without a separate explicit approval.

### Required output contract

- Dashboard: today and this-week pending assignments/quizzes, each subject's
  Safe/Warning/Short state, overall attendance, and the last successful update.
- Assignments & Quizzes: LMS subject, title, deadline in Pakistan time, current
  Pending/Submitted/Missed state, and time remaining, nearest deadline first.
- Attendance: ERP subject, total, present, absent, and percentage calculated
  from recorded totals.
- Chutti Calculator: safe absences at the 75% setting, or consecutive classes
  required to recover when a subject is short.
- Notifications: one-day and three-hour deadline reminders, new confirmed
  assignment/quiz alerts, and attendance-limit warnings, deduplicated in the
  backend and retained across reloads.

### Required logical checks

- Pair LMS and ERP subjects by normalized name/code; remove ERP `-lecture` and
  `-lab` suffixes before matching. Never create a duplicate canonical course.
- Keep only the seven current Fall 2026 BSAI-4B courses everywhere by default.
  Older records may remain stored for recovery, but are hidden until the user
  turns off **Current courses only**.
- Treat Spring 2027 ERP cards as next-year enrollment. Hide them and never
  request their detail pages. Blank conducted/attended values mean exactly
  `No classes recorded`, never a fabricated 100% or 0%.
- A real ERP Fall 2026 attendance gap must stay honest as unavailable/no
  recorded classes; do not infer a number from an LMS task or a printed ERP
  default percentage.
- LMS review must make the check line visible: `7 current-term courses, 18
  assignments, 18 quizzes`. Blank due dates are warned about and excluded.
- Review-before-import is mandatory. Reject or a failed second portal leaves
  all previously confirmed data and timestamps unchanged. Confirm is the only
  path that imports or enrolls.
- ERP login IDs stay exactly as typed and the UI says that uppercase letters
  matter. CAPTCHA/OTP stops automatic sync and offers manual import; it is never
  bypassed.

### Execution and evidence

1. Pull the latest branch without deleting `unitrack.db`; preserve unrelated
   untracked files.
2. Run the app with `python run.py 8766 --lan` and confirm normal mode starts
   on **Create your account**, not demo data.
3. Run simulated E2E in both orders: signup → LMS review/confirm → ERP
   review/confirm and signup → ERP review/confirm → LMS review/confirm. Check
   one-portal use, repeat import, failed-second-login preservation, same-course
   merge, session continuity, logout clearing, reload persistence, IDOR
   isolation, credential clearing, and zero browser console/page errors.
4. Run the complete Python suite, all frontend JavaScript syntax checks,
   attendance/deadline/workspace Node tests, and mobile/desktop browser smoke
   checks at 390×844 and desktop widths. Report exact counts and screenshot
   paths. Mark real Superior portal behavior as unverified until the student
   signs in from the frontend.

### Definition of done

All output fields and logical checks above are covered by code and regression
tests, the simulated paired dashboard is correct in either import order, and
the only remaining real-world step is the student's own frontend sign-in.

## Goal

Make one student dashboard accept one or both university portals in a
single UniTrack account session. Superior LMS provides assignments and
quizzes. Superior ERP provides attendance. A student may connect only one
portal and still use the dashboard. Connecting the second portal must not
sign out UniTrack or remove the first portal's imported records.

## Required behavior

1. Show LMS and ERP as separate connection cards at the same time.
2. Keep the two portal URLs and credential fields independent.
3. Submit only the selected card. Clear that card's username and password
   after the request. Never store or log either portal password.
4. After a review is confirmed, return to the paired connection view when
   the other portal is still available. Keep the first portal marked as
   imported and show its last import time.
5. Allow a student to skip the second portal and open the dashboard.
6. Keep the UniTrack bearer session, dashboard state and manual records
   active while connecting the other portal.
7. Keep the existing manual/custom portal option.
8. Keep the existing scraper, adapter parsing, challenge handling,
   review validation and confirmation endpoints unchanged.
9. Keep data scoped to the signed-in student. A second student must not
   see the first student's portal state.
10. Add tests for one-portal use, both-portal use in either order, repeat
    import, no logout, credential clearing and mobile layout.

## Acceptance checks

- LMS-only import shows coursework and opens the dashboard.
- ERP-only import shows attendance and opens the dashboard.
- LMS followed by ERP shows both outputs in one dashboard.
- ERP followed by LMS shows both outputs in one dashboard.
- A failed second login leaves the first portal's data intact.
- Reload keeps the UniTrack session and both import statuses.
- No scraping adapter file changes are required for this UI connection fix.
