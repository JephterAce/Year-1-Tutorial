"""Private student profile read/update operations.

Profile collects full name, email (read-only here), gender
(male/female/prefer_not_say), date of birth and/or age, class, school,
optional phone and optional parent email (migration 041). The help-bot
avatar is auto-assigned from gender (existing 10 male / 10 female faces)
and re-assigned when gender changes to the other set.

Pre-migration tolerant: until an owner applies migration 041 (the app
role may lack CREATE/ALTER), reads return the legacy fields with the new
ones null, and updates save legacy fields while flagging
profile_migration_pending instead of silently dropping new-field edits.
"""
import re
from datetime import date

from database import connection, table_columns
from upscale import UPSCALE_COLUMNS, UpscaleError, validate_upscale_profile
from registration_profile import (
    CLASS_LEVELS, PROFILE_COLUMNS, SYNC_COLUMNS, age_years_on, clean_full_name,
    clean_gender, clean_parent_email, clean_phone_number,
    clean_school_name, help_bot_avatar_for_gender, help_bot_avatar_url,
    resolve_birth_details,
)

_BASE_COLUMNS = (
    "id", "email", "display_name", "username", "class_level", "bio",
    "profile_visibility", "profile_photo_key", "created_at",
    "guardian_consent_status",
)
# Accept friendly aliases from clients.
_ALIASES = {
    "school": "school_name",
    "phone": "phone_number",
    "dob": "date_of_birth",
    "age": "age_years",
}


class ProfileError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _present(row, migration_pending=False):
    result = {key: (str(value) if key == "id" else value)
              for key, value in row.items()}
    # Minors (guardian consent granted) have no public bio/photo in the pilot:
    # never surface them even if legacy data exists.
    if result.pop("guardian_consent_status", None) == "granted":
        result["bio"] = None
        result["profile_photo_key"] = None
    for column in PROFILE_COLUMNS + UPSCALE_COLUMNS:
        result.setdefault(column, None)
    for source, alias in SYNC_COLUMNS.items():
        alias_value = result.pop(alias, None)
        if not result.get(source) and alias_value:
            result[source] = alias_value
    if not result.get("help_bot_avatar") and result.get("help_bot_avatar_gender") \
            and result.get("help_bot_avatar_index"):
        result["help_bot_avatar"] = (
            f"{result['help_bot_avatar_gender']}-{result['help_bot_avatar_index']}")
    if not result.get("full_name"):
        result["full_name"] = result.get("display_name")
    dob = result.get("date_of_birth")
    if isinstance(dob, date):
        result["date_of_birth"] = dob.isoformat()
        result["age_years"] = age_years_on(dob)
    else:
        result["age_years"] = result.get("declared_age_years")
    result["help_bot_avatar_url"] = help_bot_avatar_url(
        result.get("help_bot_avatar"))
    from tech_level import clean_tech_level, guidance, question_payload
    result["tech_level"] = clean_tech_level(result.get("tech_level"))
    result["tech_guidance"] = guidance(result["tech_level"])
    result["tech_question"] = question_payload(result["tech_level"])
    result["profile_migration_pending"] = bool(migration_pending)
    result["profile_complete"] = bool(
        result.get("full_name") and result.get("email")
        and result.get("gender")
        and (result.get("date_of_birth")
             or result.get("declared_age_years") is not None)
        and result.get("class_level") and result.get("school_name"))
    return result


def _select_columns(conn):
    known = table_columns(conn, "students")["students"]
    extra = [c for c in PROFILE_COLUMNS if c in known]
    extra += [a for a in SYNC_COLUMNS.values() if a in known]
    return list(_BASE_COLUMNS) + extra, len(
        [c for c in PROFILE_COLUMNS if c in known]) < len(PROFILE_COLUMNS)


def get_profile(student_id):
    with connection() as conn:
        columns, migration_pending = _select_columns(conn)
        row = conn.execute(
            f"""SELECT {",".join(columns)}
                FROM students WHERE id=%s AND is_synthetic_qa=false""",
            (student_id,),
        ).fetchone()
    if not row:
        raise ProfileError("not_found", "Student profile not found.", 404)
    return _present(row, migration_pending=migration_pending)


def _validate_changes(changes):
    """Return (values, birth) with clean values; raise ProfileError."""
    values = {}
    if "display_name" in changes:
        value = changes["display_name"]
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80:
            raise ProfileError("invalid_display_name", "Display name must be 1–80 characters.")
        values["display_name"] = value.strip()
    if "username" in changes:
        value = changes["username"]
        if value is not None:
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]{3,24}", value):
                raise ProfileError("invalid_username", "Username must be 3–24 letters, numbers or underscores.")
            value = value.lower()
        values["username"] = value
    if "bio" in changes:
        value = changes["bio"]
        if value is not None and (not isinstance(value, str) or len(value) > 240):
            raise ProfileError("invalid_bio", "Bio must be 240 characters or fewer.")
        values["bio"] = value.strip() if isinstance(value, str) else None
    if "class_level" in changes:
        if changes["class_level"] not in CLASS_LEVELS:
            raise ProfileError(
                "invalid_class_level",
                "Choose your class: JSS1-JSS3 or SS1-SS3.")
        values["class_level"] = changes["class_level"]
    # Migration-040 fields. Required ones cannot be blanked once set here;
    # phone/parent email may be cleared with an empty value.
    try:
        if "full_name" in changes:
            values["full_name"] = clean_full_name(changes["full_name"])
        if "gender" in changes:
            values["gender"] = clean_gender(changes["gender"])
        if "school_name" in changes:
            values["school_name"] = clean_school_name(changes["school_name"])
        if "phone_number" in changes:
            values["phone_number"] = clean_phone_number(changes["phone_number"])
        if "parent_email" in changes:
            values["parent_email"] = clean_parent_email(changes["parent_email"])
        if "tech_level" in changes:
            from tech_level import clean_tech_level
            values["tech_level"] = clean_tech_level(
                changes["tech_level"], required=True)
        birth = None
        if "date_of_birth" in changes or "age_years" in changes:
            birth = resolve_birth_details(
                changes.get("date_of_birth"), changes.get("age_years"))
            values["date_of_birth"] = birth["date_of_birth"]
            values["declared_age_years"] = birth["declared_age_years"]
    except ValueError as exc:
        raise ProfileError("invalid_profile", str(exc)) from None
    try:
        values.update(validate_upscale_profile(changes))
    except UpscaleError as exc:
        raise ProfileError(exc.code, str(exc)) from None
    return values


def update_profile(student_id, changes):
    if not isinstance(changes, dict) or not changes:
        raise ProfileError("invalid_profile", "Provide at least one profile field.")
    changes = {_ALIASES.get(key, key): value for key, value in changes.items()}
    allowed = {"display_name", "username", "bio", "class_level",
               "full_name", "gender", "date_of_birth", "age_years",
               "school_name", "phone_number", "parent_email",
               "state", "weak_subjects", "target_exam", "tech_level",
               "target_exam_year", "referral_source"}
    if set(changes) - allowed:
        raise ProfileError("unsupported_field", "One or more profile fields cannot be changed here.")
    values = _validate_changes(changes)
    with connection() as conn:
        known = table_columns(conn, "students")["students"]
        migration_pending = any(c not in known for c in PROFILE_COLUMNS)
        if values.get("bio"):
            # Bio (and photo, which has no update route) are disabled for
            # minors in the pilot; clearing a bio remains allowed.
            owner = conn.execute(
                "SELECT guardian_consent_status FROM students WHERE id=%s AND is_synthetic_qa=false",
                (student_id,),
            ).fetchone()
            if owner and owner["guardian_consent_status"] == "granted":
                raise ProfileError(
                    "minor_profile_restricted",
                    "Bio is not available for students under 18.", 403)
        if "username" in values and values["username"]:
            duplicate = conn.execute(
                "SELECT 1 FROM students WHERE lower(username)=lower(%s) AND id<>%s",
                (values["username"], student_id)
            ).fetchone()
            if duplicate:
                raise ProfileError("username_taken", "That username is already in use.", 409)
        if "parent_email" in values and values["parent_email"]:
            owner = conn.execute(
                "SELECT email FROM students WHERE id=%s AND is_synthetic_qa=false",
                (student_id,),
            ).fetchone()
            if owner and str(owner["email"] or "").lower() == values["parent_email"]:
                raise ProfileError(
                    "invalid_profile",
                    "Parent email must be different from your own email address.")
        # Auto-assign the help-bot set from gender: a new gender in the
        # other set (or no avatar yet) gets a fresh face from that set;
        # prefer_not_say keeps the current face.
        if "gender" in values and "help_bot_avatar" in known:
            avatar_columns = [c for c in ("gender", "help_bot_avatar",
                              "help_bot_avatar_gender", "help_bot_avatar_index")
                              if c in known]
            current = conn.execute(
                f"SELECT {','.join(avatar_columns)} FROM students "
                "WHERE id=%s AND is_synthetic_qa=false", (student_id,),
            ).fetchone() or {}
            avatar = current.get("help_bot_avatar") or (
                f"{current['help_bot_avatar_gender']}-{current['help_bot_avatar_index']}"
                if current.get("help_bot_avatar_gender")
                and current.get("help_bot_avatar_index") else None)
            gender = values["gender"]
            if gender in ("male", "female") and not (
                    avatar and str(avatar).startswith(gender + "-")):
                values["help_bot_avatar"] = help_bot_avatar_for_gender(gender)
            elif not avatar:
                values["help_bot_avatar"] = help_bot_avatar_for_gender(gender)
            if "help_bot_avatar" in values:
                avatar_gender, avatar_index = values["help_bot_avatar"].rsplit("-", 1)
                values["help_bot_avatar_gender"] = avatar_gender
                values["help_bot_avatar_index"] = int(avatar_index)
        # Only write columns that exist; new-field edits before migration
        # 040 are flagged, never silently claimed as saved.
        writable = {c: v for c, v in values.items()
                    if c not in PROFILE_COLUMNS + UPSCALE_COLUMNS
                    or c in known}
        for source, alias in SYNC_COLUMNS.items():
            if source in writable and alias in known:
                writable[alias] = writable[source]
        dropped = set(values) - set(writable)
        if not writable:
            # Nothing can be saved yet (e.g. only new fields, pre-041):
            # return current profile with the pending flag.
            columns, _ = _select_columns(conn)
            row = conn.execute(
                f"""SELECT {",".join(columns)} FROM students
                    WHERE id=%s AND is_synthetic_qa=false""", (student_id,),
            ).fetchone()
            if not row:
                raise ProfileError("not_found", "Student profile not found.", 404)
            return _present(row, migration_pending=True)
        assignments = ", ".join(f"{column}=%s" for column in writable)
        params = list(writable.values()) + [student_id]
        columns = list(_BASE_COLUMNS) + [c for c in
                    PROFILE_COLUMNS + UPSCALE_COLUMNS if c in known] \
            + [a for a in SYNC_COLUMNS.values() if a in known]
        row = conn.execute(
            f"""UPDATE students SET {assignments},updated_at=now()
                WHERE id=%s AND is_synthetic_qa=false
                RETURNING {",".join(columns)}""", params
        ).fetchone()
        if not row:
            raise ProfileError("not_found", "Student profile not found.", 404)
    return _present(row, migration_pending=migration_pending)
