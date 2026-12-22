"""Identity security primitives for the Learnwise backend.

These helpers do not create accounts or sessions by themselves. Database-backed
registration, rate limiting, email delivery and cookie/session routes must call
them only after the corresponding service and migrations are implemented.
"""
import hashlib
import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

from werkzeug.security import check_password_hash, generate_password_hash

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]{3,24}$")


def normalise_email(value):
    if not isinstance(value, str):
        raise ValueError("A valid email address is required.")
    email = value.strip().lower()
    if len(email) > 254 or email.count("@") != 1:
        raise ValueError("A valid email address is required.")
    local, domain = email.rsplit("@", 1)
    if not local or not domain or "." not in domain or any(ch.isspace() for ch in email):
        raise ValueError("A valid email address is required.")
    return email


def validate_username(value):
    if not isinstance(value, str) or not USERNAME_PATTERN.fullmatch(value):
        raise ValueError("Username must be 3–24 characters using letters, numbers or underscores.")
    return value.lower()


def hash_password(password):
    if not isinstance(password, str) or not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH} characters.")
    # Werkzeug's scrypt hash embeds its parameters and a random salt.
    return generate_password_hash(password, method="scrypt")


def verify_password(password_hash, password):
    if not isinstance(password_hash, str) or not isinstance(password, str):
        return False
    try:
        return check_password_hash(password_hash, password)
    except (ValueError, TypeError):
        return False


def create_one_time_token():
    """Return a high-entropy raw token and its SHA-256 storage digest."""
    raw_token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return raw_token, digest


GUARDIAN_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L


def create_guardian_code():
    """8-char approval code for guardians whose email link will not open."""
    return "".join(secrets.choice(GUARDIAN_CODE_ALPHABET) for _ in range(8))


def normalise_guardian_code(value):
    if not isinstance(value, str):
        return None
    code = "".join(value.split()).replace("-", "").upper()
    if len(code) != 8 or any(ch not in GUARDIAN_CODE_ALPHABET for ch in code):
        return None
    return code


def hash_guardian_code(guardian_email, code):
    """Digest bound to the guardian mailbox; raw code is never stored."""
    return hashlib.sha256(
        f"{guardian_email.strip().lower()}:{code}".encode("utf-8")).hexdigest()


def hash_session_id(session_id):
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("Session identifier is required.")
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


# --- Age screen (Gate 2 guardian consent) -----------------------------------
# Only birth month/year is collected (data minimisation); no full date of
# birth. Bands are computed server-side against the Africa/Lagos date. The
# birthday day within the birth month is unknown, so the boundary is
# conservative: a student is treated as reaching 13/18 only from the month
# after their birthday month. That can require guardian consent for a few
# extra weeks, which is the safe direction for a child-safety control.
BIRTH_YEAR_MONTH_PATTERN = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
AGE_BAND_UNDER_13 = "under_13"
AGE_BAND_13_17 = "13_17"
AGE_BAND_18_PLUS = "18_plus"
# Older than this in an SS1-SS3 class is implausible enough to flag for manual
# review, but it is not a hard block (plan section 3).
MANUAL_AGE_REVIEW_YEARS = 25


def parse_birth_year_month(value):
    """Validate a 'YYYY-MM' birth month/year; return (year, month)."""
    if not isinstance(value, str):
        raise ValueError("Birth month and year are required (YYYY-MM).")
    match = BIRTH_YEAR_MONTH_PATTERN.fullmatch(value.strip())
    if not match:
        raise ValueError("Birth month and year must use YYYY-MM format.")
    year, month = int(match.group(1)), int(match.group(2))
    if year < 1900:
        raise ValueError("Birth month and year are not plausible.")
    return year, month


def _lagos_today(today=None):
    if today is not None:
        return today
    return datetime.now(ZoneInfo("Africa/Lagos")).date()


def age_years_for(birth_year_month, today=None):
    """Conservative completed years from birth month/year (see note above)."""
    year, month = parse_birth_year_month(birth_year_month)
    today = _lagos_today(today)
    months = (today.year - year) * 12 + (today.month - month)
    if months < 0:
        raise ValueError("Birth month and year cannot be in the future.")
    # Birthday day is unknown: do not credit the birthday month itself.
    return max(months - 1, 0) // 12


def age_band_for(birth_year_month, today=None):
    """Return 'under_13', '13_17' or '18_plus' for a birth month/year."""
    years = age_years_for(birth_year_month, today=today)
    if years < 13:
        return AGE_BAND_UNDER_13
    if years < 18:
        return AGE_BAND_13_17
    return AGE_BAND_18_PLUS


def needs_manual_age_review(birth_year_month, today=None):
    """True when the stated age is implausible for SS classes (>25)."""
    return age_years_for(birth_year_month, today=today) > MANUAL_AGE_REVIEW_YEARS
