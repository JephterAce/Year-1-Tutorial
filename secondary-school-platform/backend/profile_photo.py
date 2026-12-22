"""Built-in avatars and private profile-photo storage.

Photos are stored base64-encoded in the students row (migration 028); no
external/object storage is involved. A photo is only ever served back to its
own signed-in owner. Following student_profiles.py, students under guardian
consent (minors in the pilot) cannot upload or be served a photo -- the
built-in avatars are their profile image. Choosing an avatar replaces (and
deletes) any uploaded photo so the displayed image is never ambiguous;
uploading a photo keeps the avatar choice as the fallback after deletion.
"""
import base64
import binascii

from database import connection

MAX_PHOTO_BYTES = 512 * 1024

AVATAR_IDS = (
    # Original icon set (migration 028).
    "avatar-owl", "avatar-book", "avatar-rocket", "avatar-atom",
    "avatar-leaf", "avatar-globe", "avatar-star", "avatar-flask",
    "avatar-pencil", "avatar-calculator", "avatar-music", "avatar-trophy",
    # Original archetypes (migration 030; artwork in frontend/avatars.js,
    # grouped For Him / For Her / For Everyone there).
    "avatar-ninja-scholar", "avatar-alien-hero", "avatar-shadow-hunter",
    "avatar-caped-guardian", "avatar-armoured-knight", "avatar-football-star",
    "avatar-boy-scientist", "avatar-king-scholar", "avatar-fashion-star",
    "avatar-magical-dreamer", "avatar-girl-scientist", "avatar-princess-scholar",
    "avatar-mermaid-scholar", "avatar-afro-queen", "avatar-coding-queen",
    "avatar-basketball-star", "avatar-sea-buddy", "avatar-robot-pal",
    "avatar-super-sprinter", "avatar-astronaut-explorer", "avatar-artist-creator",
    "avatar-chef-scholar", "avatar-gamer-scholar", "avatar-nature-guardian",
)

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_PNG_IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"
_JPEG_MAGIC = b"\xff\xd8\xff"


class ProfilePhotoError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def detect_image_type(data):
    """Return the MIME type from magic bytes (and end markers), else None.

    End-marker checks reject truncated files and payloads appended after the
    image data. The client-supplied filename/Content-Type are never trusted.
    """
    if not isinstance(data, (bytes, bytearray)) or not data:
        return None
    data = bytes(data)
    if data.startswith(_PNG_MAGIC) and data.endswith(_PNG_IEND) and len(data) > 20:
        return "image/png"
    if data.startswith(_JPEG_MAGIC) and data.endswith(b"\xff\xd9") and len(data) > 4:
        return "image/jpeg"
    if (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            and int.from_bytes(data[4:8], "little") == len(data) - 8):
        return "image/webp"
    return None


def validate_photo(data):
    """Validate raw upload bytes; return (bytes, mime_type)."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ProfilePhotoError("photo_required", "Choose a photo to upload.")
    if len(data) > MAX_PHOTO_BYTES:
        raise ProfilePhotoError(
            "photo_too_large", "Photo must be 512 KB or smaller.", 413)
    mime = detect_image_type(data)
    if mime is None:
        raise ProfilePhotoError(
            "unsupported_photo_type",
            "Photo must be a valid PNG, JPEG or WebP image.", 415)
    return bytes(data), mime


def _owner(conn, student_id):
    row = conn.execute(
        """SELECT guardian_consent_status, avatar_id,
                  profile_photo_data IS NOT NULL AS has_photo
           FROM students WHERE id=%s AND is_synthetic_qa=false""",
        (student_id,),
    ).fetchone()
    if not row:
        raise ProfilePhotoError("not_found", "Student profile not found.", 404)
    return row


def _is_minor(row):
    return row.get("guardian_consent_status") == "granted"


def _state(row):
    has_photo = bool(row.get("has_photo")) and not _is_minor(row)
    return {
        "avatar_id": row.get("avatar_id"),
        "available_avatars": list(AVATAR_IDS),
        "has_photo": has_photo,
        "photo_url": "/api/v1/student/profile/photo" if has_photo else None,
        "photo_allowed": not _is_minor(row),
        "max_photo_bytes": MAX_PHOTO_BYTES,
    }


def get_image_state(student_id):
    with connection() as conn:
        return _state(_owner(conn, student_id))


def set_avatar(student_id, avatar_id):
    """Choose a built-in avatar (or None to clear). Replaces any photo."""
    if avatar_id is not None and avatar_id not in AVATAR_IDS:
        raise ProfilePhotoError("invalid_avatar", "Choose one of the built-in avatars.")
    with connection() as conn:
        _owner(conn, student_id)
        row = conn.execute(
            """UPDATE students
               SET avatar_id=%s, profile_photo_data=NULL,
                   profile_photo_mime=NULL, profile_photo_updated_at=NULL,
                   updated_at=now()
               WHERE id=%s AND is_synthetic_qa=false
               RETURNING guardian_consent_status, avatar_id,
                         profile_photo_data IS NOT NULL AS has_photo""",
            (avatar_id, student_id),
        ).fetchone()
        if not row:
            raise ProfilePhotoError("not_found", "Student profile not found.", 404)
    return _state(row)


def save_photo(student_id, data):
    raw, mime = validate_photo(data)
    with connection() as conn:
        if _is_minor(_owner(conn, student_id)):
            raise ProfilePhotoError(
                "minor_profile_restricted",
                "Profile photos are not available for students under 18; "
                "choose a built-in avatar instead.", 403)
        row = conn.execute(
            """UPDATE students
               SET profile_photo_data=%s, profile_photo_mime=%s,
                   profile_photo_updated_at=now(), updated_at=now()
               WHERE id=%s AND is_synthetic_qa=false
               RETURNING guardian_consent_status, avatar_id,
                         profile_photo_data IS NOT NULL AS has_photo""",
            (base64.b64encode(raw).decode("ascii"), mime, student_id),
        ).fetchone()
        if not row:
            raise ProfilePhotoError("not_found", "Student profile not found.", 404)
    return _state(row)


def get_photo(student_id):
    """Return (raw_bytes, mime_type) for the owner's own photo only."""
    with connection() as conn:
        row = conn.execute(
            """SELECT guardian_consent_status, profile_photo_data,
                      profile_photo_mime
               FROM students WHERE id=%s AND is_synthetic_qa=false""",
            (student_id,),
        ).fetchone()
    if not row or _is_minor(row) or not row.get("profile_photo_data"):
        raise ProfilePhotoError("photo_not_found", "No profile photo saved.", 404)
    try:
        raw = base64.b64decode(row["profile_photo_data"], validate=True)
    except (binascii.Error, ValueError):
        raise ProfilePhotoError("photo_not_found", "No profile photo saved.", 404)
    # Re-validate what is stored; never serve bytes that no longer check out.
    mime = detect_image_type(raw)
    if mime is None or mime != row.get("profile_photo_mime") or len(raw) > MAX_PHOTO_BYTES:
        raise ProfilePhotoError("photo_not_found", "No profile photo saved.", 404)
    return raw, mime


def delete_photo(student_id):
    """Remove the photo (idempotent; also clears any legacy minor photo)."""
    with connection() as conn:
        _owner(conn, student_id)
        row = conn.execute(
            """UPDATE students
               SET profile_photo_data=NULL, profile_photo_mime=NULL,
                   profile_photo_updated_at=NULL, updated_at=now()
               WHERE id=%s AND is_synthetic_qa=false
               RETURNING guardian_consent_status, avatar_id,
                         profile_photo_data IS NOT NULL AS has_photo""",
            (student_id,),
        ).fetchone()
        if not row:
            raise ProfilePhotoError("not_found", "Student profile not found.", 404)
    return _state(row)
