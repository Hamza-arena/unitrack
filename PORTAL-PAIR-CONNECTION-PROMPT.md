# UniTrack paired portal connection prompt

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
