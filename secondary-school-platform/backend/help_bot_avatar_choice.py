"""Student-chosen help-bot avatar: 10 male + 10 female, saved per student.

Random default comes from the student's gender when known; the student can
always pick any face from either set. Until migration 040 is applied the
choice still saves on the device (frontend localStorage) and this module
reports storage="device" instead of failing.
"""
import random

from database import connection

SETS = ("male", "female")
COUNT = 10


class AvatarChoiceError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def validate(data):
    data = data or {}
    gender = str(data.get("gender") or "").strip().lower()
    if gender not in SETS:
        raise AvatarChoiceError("invalid_avatar_set")
    try:
        index = int(data.get("index"))
    except (TypeError, ValueError):
        raise AvatarChoiceError("invalid_avatar_index")
    if not 1 <= index <= COUNT:
        raise AvatarChoiceError("invalid_avatar_index")
    return {"gender": gender, "index": index}


def random_choice(gender=None):
    """Random face; from the student's own set when gender is known."""
    gender = str(gender or "").strip().lower()
    if gender not in SETS:
        gender = random.choice(SETS)
    return {"gender": gender, "index": random.randint(1, COUNT)}


def _columns(conn):
    rows = conn.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema='public' AND table_name='students'
             AND column_name IN ('gender','help_bot_avatar_gender',
                                 'help_bot_avatar_index')"""
    ).fetchall()
    return {row["column_name"] for row in rows}


def get_choice(student_id):
    with connection() as conn:
        cols = _columns(conn)
        if "help_bot_avatar_gender" not in cols:
            return {"choice": None, "gender": None, "storage": "device",
                    "sets": list(SETS), "count": COUNT}
        gender_sql = "gender" if "gender" in cols else "NULL AS gender"
        row = conn.execute(
            f"""SELECT {gender_sql}, help_bot_avatar_gender,
                       help_bot_avatar_index
                FROM students WHERE id=%s AND is_synthetic_qa=false""",
            (student_id,),
        ).fetchone()
    if not row:
        raise AvatarChoiceError("not_found", 404)
    choice = None
    if row.get("help_bot_avatar_gender") in SETS and row.get("help_bot_avatar_index"):
        choice = {"gender": row["help_bot_avatar_gender"],
                  "index": int(row["help_bot_avatar_index"])}
    gender = str(row.get("gender") or "").strip().lower() or None
    return {"choice": choice, "gender": gender if gender in SETS else None,
            "storage": "account", "sets": list(SETS), "count": COUNT}


def save_choice(student_id, data):
    choice = validate(data)
    with connection() as conn:
        cols = _columns(conn)
        if "help_bot_avatar_gender" not in cols:
            return {"choice": choice, "saved": False, "storage": "device",
                    "message": "Face saved on this device, champion."}
        row = conn.execute(
            """UPDATE students
               SET help_bot_avatar_gender=%s, help_bot_avatar_index=%s,
                   updated_at=now()
               WHERE id=%s AND is_synthetic_qa=false
               RETURNING id""",
            (choice["gender"], choice["index"], student_id),
        ).fetchone()
    if not row:
        raise AvatarChoiceError("not_found", 404)
    return {"choice": choice, "saved": True, "storage": "account",
            "message": "Your bot face don save, champion. Na this face go dey greet you."}
