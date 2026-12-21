"""Demo seed data mirroring the UniTrack frontend's built-in sample set.

Seeding only ever runs on an empty database (no subjects yet), so it can
never overwrite or duplicate real data.  Deadlines are relative to the
seed moment in the user's configured timezone, exactly like the frontend
demo computed them in the browser, so the first connected run shows the
same courses, attendance numbers and tasks as the offline demo.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from .models import AttendanceRecord, Subject, WorkItem
from .service import UniTrackService

# (id, name, code, present, total) — same numbers as the frontend demo.
_SUBJECTS = [
    ("seed-database-systems", "Database Systems", "CS 301", 18, 20),
    ("seed-data-structures", "Data Structures", "CS 204", 19, 22),
    ("seed-calculus-ii", "Calculus II", "MA 202", 14, 18),
    ("seed-software-engineering", "Software Engineering", "CS 310", 21, 22),
    ("seed-operating-systems", "Operating Systems", "CS 303", 14, 20),
]

# (subject index, title, kind, day offset, hour, minute, submitted, description)
# Day offset None means the special "soon" deadline (see seed_demo).
_TASKS = [
    (0, "ER Diagram Design", "assignment", None, 0, 0, False,
     "Draw an ER diagram for a library. Include keys and label the relationships."),
    (1, "Trees & Graphs", "quiz", 0, 23, 59, False,
     "Review binary trees, traversals and graph search."),
    (2, "Integration Techniques", "assignment", 1, 16, 0, False,
     "Complete problems 1–10 from the integration worksheet."),
    (3, "Agile Methodologies", "quiz", 2, 11, 30, False,
     "Review sprint planning and team roles."),
    (4, "Process Scheduling", "assignment", 4, 20, 0, False,
     "Compare round robin and shortest job first."),
    (3, "Requirements Analysis", "assignment", -1, 19, 0, True, None),
    (0, "Relational Algebra", "quiz", -2, 16, 0, True, None),
    (2, "Series & Sequences", "quiz", -4, 11, 0, False, None),
    (1, "Linked Lists", "assignment", -5, 10, 0, True, None),
]


def seed_demo(service: UniTrackService, user_id: str = 'local') -> dict:
    """Insert the demo set if (and only if) the database is empty."""
    if service.list_subjects(user_id):
        return {"seeded": False, "reason": "database already has subjects"}
    settings = service.get_settings(user_id)
    now_local = service.now().astimezone(settings.timezone)
    today = now_local.date()

    def deadline(day_offset: int, hour: int, minute: int) -> datetime:
        # Frontend demo used setHours(h, m, 59, 999); mirror that.
        return datetime.combine(
            today + timedelta(days=day_offset),
            time(hour, minute, 59, 999000),
            tzinfo=settings.timezone,
        )

    late = deadline(0, 23, 59)
    soon = min(
        now_local + timedelta(hours=3, minutes=25),
        now_local + (late - now_local) * 0.56,
    )

    for subject_id, name, code, present, total in _SUBJECTS:
        service.add_subject(Subject(
            id=subject_id, name=name, code=code, source="seed-demo",
            external_id=subject_id), user_id)
        service.set_attendance(AttendanceRecord(
            subject_id=subject_id, total_classes=total,
            present_classes=present, source="seed-demo"), user_id)

    for index, (subject_idx, title, kind, offset, hour, minute,
                submitted, description) in enumerate(_TASKS):
        due = soon if offset is None else deadline(offset, hour, minute)
        service.add_work_item(WorkItem(
            id=f"seed-task-{index}",
            subject_id=_SUBJECTS[subject_idx][0],
            title=title, kind=kind, deadline=due,
            status="submitted" if submitted else "pending",
            description=description, source="seed-demo",
            external_id=f"seed-task-{index}"), user_id)

    return {"seeded": True, "subjects": len(_SUBJECTS), "work_items": len(_TASKS)}
