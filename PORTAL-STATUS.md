# Superior University portal check

Checked 21 December 2026 using public pages only. No student signed in
during this check. No dashboard, assignment, quiz or attendance figure
from a real account has been verified.

| Public page | Platform evidence | Initial HTML form | Intended data |
| --- | --- | --- | --- |
| [LMS](https://lms.superior.edu.pk/local/mycustomlogin/index.php) | [University Moodle guide](https://online.superior.edu.pk/regulations/video-guidelines/) | Same-origin POST to `/login/index.php` with username, password and a hidden form token | Assignments and quizzes |
| [ERP](https://erp.superior.edu.pk/web/login) | [University ERP platform information](https://erp.superior.edu.pk/website/info) identifies Odoo | Same-origin POST to `/web/login` with login, password, hidden CSRF and redirect fields | Attendance |

Both initial forms were present in the returned HTML. Neither required
a named submit button, dropdown or text area. Neither showed a visible
CAPTCHA, OTP or mandatory external sign-in on that page. The pages after
login might require additional verification or JavaScript. An HTML login
form alone cannot establish how the academic records are delivered.

## Access and storage

The [university guides](https://www.superior.edu.pk/regulations/manual-guidelines/)
describe student access. I did not find public documentation granting
UniTrack automated access or confirming student API access on these sites.
The [data governance policy](https://online.superior.edu.pk/wp-content/uploads/2026/03/data-governance-policy-d1ecf5f8_c.pdf)
covers LMS and CMS data, limits extraction to authorized purposes and
requires approved storage for restricted and sensitive data. Its scope
does not establish separate ERP permissions. Check with university IT
before processing real records. Only use manual entry for information
you are allowed to keep here.

Use an approved read-only interface first if one is available. The
existing static HTML reader can recognize the public form controls.
There is no verified reader for these private dashboards. No extra login
transport, unofficial API, browser automation of real sites or repeated
login attempts were used. If a challenge, external SSO, missing records
or unexpected layout stops a review, do not keep retrying.

## Verification procedure

1. Use the PC on loopback and sign up with your own UniTrack email. Keep
   the university passwords out of chat. Use separate sign-ins for each
   portal after confirming permission for the access and storage involved.
2. Choose **ERP attendance**. Compare each course and the present, absent
   and total values against the university page. Reject any mismatch.
3. Choose **LMS assignments & quizzes**. Check each course, title, type,
   deadline in Asia/Karachi and submission status. Reject any mismatch.
4. Confirm each review independently. The first successful import does
   not grant a login session for the other site. Record only verification
   outcomes in this document, never private screenshots or student records.

The two exact HTTPS origins share enrollment. They keep independent adapter
versions, sessions and reviews. Matching external course IDs link tasks
to attendance within that institution. Conflicting course names stop the
import and the review flags matching courses. A shared domain suffix
or university name cannot establish that relationship. A confirmed legacy
origin keeps its adapter and IDs. Links without a recorded origin use the
recovery workflow. Ambiguous historical mappings require review.

## Attendance and release

The configurable 75% default remains unverified for any specific program.
[Older undergraduate rules](https://my.superior.edu.pk/uploads/help/superior%20academic%20regulations%20%28undergraduate%20program%29.pdf#page=11)
mention 75%, while an [international handbook](https://www.superior.edu.pk/downloads/Booklets/International-Students-Final-Handbook.pdf#page=15)
also mentions 80%. Confirm the applicable course and lab rules before
using the calculator to decide whether to miss a class.

The current build runs locally. Hosting and release packaging remain
undecided. No deployment or push is included. A hosted build needs HTTPS,
an approved storage and backup plan, a fresh database, demo mode off and
operator credentials outside version control. The Android project is a
debug WebView wrapper. Release signing, a hosted origin, app updates and
push delivery have not been verified.

## Combined review with simulated records, 22 December 2026

The test fixtures produce seven Moodle subjects, 18 assignments and 18
quizzes. Odoo contributes three attendance records for existing courses.
The combined view contains seven courses with 40 of 46 classes attended.
These numbers belong to test accounts only. Tests exercise either order
of confirmation, repeat imports, a separate student, old courses with
the same name, manual entries and an administrator reset.

Per-portal import times change on confirmation. The refresh control
reads local records. A new sign-in and review are required for each
update from a portal. Check the warnings for skipped courses, incomplete
attendance or missing deadlines before accepting a preview.

## ERP adapter (simulated, 22 December 2026)

A hand-written Odoo attendance adapter now reads `/student/attendance`
after the normal login session. Future-term enrollment cards (for
example Spring 2027 seen in December 2026) are excluded/hidden and
their detail pages are not fetched; only current/past-term courses
with recorded conducted/attended classes enter the review. Blank
conducted/attended is "no classes recorded yet", never the ERP's
default 100%. This is verified on simulated pages matching the
inspected structure only; the first real ERP sign-in in the app is
still Hamza's, with review numbers compared before confirming.
