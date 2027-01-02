"""Registration/profile fields collected for every Think Tank student.

Required at registration: full name, email (identity_service), gender,
date of birth OR age, class (identity_service) and school. Phone and
parent email are optional. The help-bot avatar set is assigned
automatically from gender using the existing 10 male / 10 female faces:
male -> male-1..10, female -> female-1..10, prefer_not_say -> either set.
"""
import re
import secrets
from datetime import date, datetime
from zoneinfo import ZoneInfo

from identity_policy import normalise_email

GENDERS = ("male", "female", "prefer_not_say")
CLASS_LEVELS = ("JSS1", "JSS2", "JSS3", "SS1", "SS2", "SS3")
# Columns added by migration 041_student_registration_profile.sql
# (040 was taken by the parallel help-bot picker task).
PROFILE_COLUMNS = (
    "full_name", "gender", "date_of_birth", "declared_age_years",
    "school_name", "phone_number", "parent_email", "help_bot_avatar",
    "help_bot_avatar_gender", "help_bot_avatar_index", "tech_level",
)
# Alias columns from migration 040, kept in sync when present.
SYNC_COLUMNS = {"school_name": "school", "phone_number": "phone"}
HELP_BOT_AVATAR_PATTERN = re.compile(r"^(male|female)-([1-9]|10)$")
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")
MIN_AGE_YEARS = 5
MAX_AGE_YEARS = 99


def _today(today=None):
    if today is not None:
        return today
    return datetime.now(ZoneInfo("Africa/Lagos")).date()


def _clean_text(value, label, minimum, maximum):
    text = " ".join(str(value or "").split())
    if not minimum <= len(text) <= maximum:
        raise ValueError(
            f"{label} must be between {minimum} and {maximum} characters.")
    return text


def clean_full_name(value):
    return _clean_text(value, "Full name", 2, 120)


def clean_school_name(value):
    return _clean_text(value, "School name", 2, 160)


def clean_gender(value):
    gender = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if gender in ("prefer_not_to_say", "prefer_not_say", "not_say"):
        gender = "prefer_not_say"
    if gender not in GENDERS:
        raise ValueError(
            "Choose your gender: male, female, or prefer not to say.")
    return gender


def clean_phone_number(value):
    """Optional phone: digits with optional leading +, spaces ignored."""
    if value is None or str(value).strip() == "":
        return None
    phone = re.sub(r"[\s\-()]", "", str(value).strip())
    if not _PHONE_PATTERN.fullmatch(phone):
        raise ValueError(
            "Phone number must be 7-15 digits, with an optional + at the start.")
    return phone


def clean_parent_email(value, student_email=None):
    """Optional parent email; must differ from the student's own email."""
    if value is None or str(value).strip() == "":
        return None
    parent_email = normalise_email(value)
    if student_email and parent_email == str(student_email).strip().lower():
        raise ValueError(
            "Parent email must be different from your own email address.")
    return parent_email


def age_years_on(date_of_birth, today=None):
    today = _today(today)
    years = today.year - date_of_birth.year - (
        (today.month, today.day) < (date_of_birth.month, date_of_birth.day))
    return years


def parse_date_of_birth(value, today=None):
    if isinstance(value, date) and not isinstance(value, datetime):
        dob = value
    elif isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        try:
            dob = date.fromisoformat(value.strip())
        except ValueError:
            raise ValueError(
                "Date of birth must be a real date in YYYY-MM-DD format.") from None
    else:
        raise ValueError("Date of birth must use YYYY-MM-DD format.")
    years = age_years_on(dob, today=today)
    if dob > _today(today) or not MIN_AGE_YEARS <= years <= MAX_AGE_YEARS:
        raise ValueError(
            f"Date of birth must give an age between {MIN_AGE_YEARS} "
            f"and {MAX_AGE_YEARS} years.")
    return dob


def parse_age_years(value):
    if isinstance(value, bool):
        raise ValueError("Age must be a whole number of years.")
    if isinstance(value, str):
        value = value.strip()
        if not re.fullmatch(r"\d{1,3}", value):
            raise ValueError("Age must be a whole number of years.")
        value = int(value)
    if not isinstance(value, int) or not MIN_AGE_YEARS <= value <= MAX_AGE_YEARS:
        raise ValueError(
            f"Age must be between {MIN_AGE_YEARS} and {MAX_AGE_YEARS} years.")
    return value


def resolve_birth_details(date_of_birth=None, age_years=None, today=None):
    """Return {date_of_birth, declared_age_years, age_years, birth_year_month}.

    At least one of date_of_birth / age_years is required. When both are
    given they must agree (within the birthday-boundary year).
    """
    dob = None
    declared = None
    if date_of_birth is not None and str(date_of_birth).strip() != "":
        dob = parse_date_of_birth(date_of_birth, today=today)
    if age_years is not None and str(age_years).strip() != "":
        declared = parse_age_years(age_years)
    if dob is None and declared is None:
        raise ValueError("Tell us your date of birth or your age.")
    computed = age_years_on(dob, today=today) if dob else None
    if computed is not None and declared is not None and abs(computed - declared) > 1:
        raise ValueError("Your date of birth and age do not match - check both.")
    return {
        "date_of_birth": dob,
        "declared_age_years": declared,
        "age_years": computed if computed is not None else declared,
        "birth_year_month": f"{dob.year:04d}-{dob.month:02d}" if dob else None,
    }


def help_bot_avatar_for_gender(gender, index=None):
    """Auto-assign a help-bot face from the existing 10M/10F sets."""
    if gender == "male":
        avatar_gender = "male"
    elif gender == "female":
        avatar_gender = "female"
    else:  # prefer_not_say / unknown legacy profile: either set
        avatar_gender = "male" if secrets.randbelow(2) == 0 else "female"
    if index is None:
        index = 1 + secrets.randbelow(10)
    if not isinstance(index, int) or not 1 <= index <= 10:
        raise ValueError("Help-bot avatar index must be between 1 and 10.")
    return f"{avatar_gender}-{index}"


def help_bot_avatar_url(avatar):
    if avatar and HELP_BOT_AVATAR_PATTERN.fullmatch(str(avatar)):
        return f"/assets/help-bot/{avatar}.jpg"
    return None


def validate_registration_profile(*, full_name=None, gender=None,
                                  tech_level=None,
                                  date_of_birth=None, age_years=None,
                                  school_name=None, phone_number=None,
                                  parent_email=None, student_email=None,
                                  today=None):
    """Validate the required registration profile; return clean values."""
    birth = resolve_birth_details(date_of_birth, age_years, today=today)
    clean_gender_value = clean_gender(gender)
    avatar = help_bot_avatar_for_gender(clean_gender_value)
    avatar_gender, avatar_index = avatar.rsplit("-", 1)
    return {
        "full_name": clean_full_name(full_name),
        "gender": clean_gender_value,
        "date_of_birth": birth["date_of_birth"],
        "declared_age_years": birth["declared_age_years"],
        "age_years": birth["age_years"],
        "birth_year_month": birth["birth_year_month"],
        "school_name": clean_school_name(school_name),
        "phone_number": clean_phone_number(phone_number),
        "parent_email": clean_parent_email(parent_email, student_email),
        "help_bot_avatar": avatar,
        "help_bot_avatar_gender": avatar_gender,
        "help_bot_avatar_index": int(avatar_index),
        "tech_level": __import__("tech_level").clean_tech_level(tech_level),
    }
