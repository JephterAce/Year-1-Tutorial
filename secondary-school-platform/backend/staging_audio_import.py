"""TEMPORARY staging-only audio import (remove after 2026-12-24 import).

Pulls compressed MP3s per-file from Muse remote-storage links into the
existing private bucket via put_private_audio_object, marks the matching
topic_audio_slots ready with an approved lesson asset. Idempotent: a slot
already ready with the same file size is skipped. Guards: APP_ENV must be
staging, one-time token (SHA256 hash only in code), hard expiry, source
host allowlist (muse.ai over HTTPS, no redirects to other hosts).
"""
import hashlib
import hmac
import io
import os
import re
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse
from uuid import uuid4

from flask import Blueprint, jsonify, request

staging_audio_import = Blueprint("staging_audio_import", __name__)

TOKEN_SHA256 = "9b898581eb08d5d5f8b86c87a8fcbca5d34b8855aa3b543a57d56d171f0f7f4a"
EXPIRES_AT = datetime(2026, 12, 26, 5, 3, 52, tzinfo=timezone.utc)
ALLOWED_HOSTS = {"muse.ai"}
MAX_ITEMS = 25
MAX_BYTES = 100 * 1024 * 1024
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def _guard():
    if os.environ.get("APP_ENV", "").strip().lower() != "staging":
        return jsonify({"error": "not_found"}), 404
    if datetime.now(timezone.utc) >= EXPIRES_AT:
        return jsonify({"error": "import_expired"}), 410
    token = request.headers.get("X-Import-Token", "")
    digest = hashlib.sha256(token.encode()).hexdigest()
    if not token or not hmac.compare_digest(digest, TOKEN_SHA256):
        return jsonify({"error": "unauthenticated"}), 401
    return None


def _fetch(url, size, sha256):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("source_not_allowlisted")
    req = urllib.request.Request(url, headers={"User-Agent": "learnwise-staging-import"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        final = urlparse(resp.geturl())
        if final.scheme != "https" or final.hostname not in ALLOWED_HOSTS:
            raise ValueError("source_redirect_not_allowlisted")
        data = resp.read(MAX_BYTES + 1)
    if len(data) != size or not 1 <= len(data) <= MAX_BYTES:
        raise ValueError("size_mismatch")
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("sha256_mismatch")
    if not (data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)):
        raise ValueError("not_mp3")
    return data


def _import_one(item):
    from audio_lessons import AUDIO_PRODUCTS
    from audio_storage import (AudioStorageError, delete_private_audio_object,
                               put_private_audio_object)
    from database import connection

    subject = str(item.get("subject_slug", ""))
    class_level = str(item.get("class_level", ""))
    title = str(item.get("topic_title", ""))
    style = str(item.get("audio_style", ""))
    url = str(item.get("url", ""))
    size = item.get("size")
    sha256 = str(item.get("sha256", "")).lower()
    filename = str(item.get("filename", "audio.mp3"))[:255]
    if style not in AUDIO_PRODUCTS or not isinstance(size, int) \
            or not _SHA_RE.match(sha256) or not filename.endswith(".mp3"):
        return {"file": filename, "status": "invalid_item"}
    asset_type = AUDIO_PRODUCTS[style]["asset_type"]
    with connection() as conn:
        slot = conn.execute(
            """SELECT s.*, t.id AS linked_topic_id FROM topic_audio_slots s
               LEFT JOIN topics t ON t.id=s.topic_id
               WHERE s.subject_slug=%s AND s.class_level=%s
                 AND s.topic_title=%s AND s.audio_style=%s""",
            (subject, class_level, title, style)).fetchone()
        if not slot:
            return {"file": filename, "status": "slot_not_found"}
        if slot["status"] == "ready" and slot["file_size_bytes"] == size and slot["asset_id"]:
            return {"file": filename, "status": "already_ready"}
        topic_id = slot["topic_id"]
        if not topic_id:
            match = conn.execute(
                """SELECT t.id FROM topics t
                   JOIN subjects sub ON sub.id=t.subject_id
                   WHERE sub.slug=%s AND t.class_level=%s AND t.title=%s LIMIT 1""",
                (subject, class_level, title)).fetchone()
            if not match:
                return {"file": filename, "status": "topic_not_loaded"}
            topic_id = match["id"]
        version = conn.execute(
            """SELECT COALESCE(MAX(version),0)+1 AS v FROM lesson_assets
               WHERE topic_id=%s AND asset_type=%s""",
            (topic_id, asset_type)).fetchone()["v"]
    try:
        data = _fetch(url, size, sha256)
    except Exception as exc:
        return {"file": filename, "status": "fetch_failed",
                "error": str(exc)[:120]}
    object_key = f"topics/{topic_id}/{asset_type}/import-{uuid4().hex}.mp3"
    try:
        put_private_audio_object(object_key, io.BytesIO(data), "audio/mpeg", size)
    except AudioStorageError as exc:
        cause = exc.__cause__
        detail = type(cause).__name__ if cause else type(exc).__name__
        resp = getattr(cause, "response", None) or {}
        code = (resp.get("Error") or {}).get("Code", "")
        return {"file": filename, "status": "storage_unavailable",
                "error": f"{detail}:{code}"[:120]}
    try:
        with connection() as conn:
            asset = conn.execute(
                """INSERT INTO lesson_assets
                     (topic_id,asset_type,storage_key,mime_type,version,review_status)
                   VALUES (%s,%s,%s,'audio/mpeg',%s,'approved') RETURNING id""",
                (topic_id, asset_type, object_key, version)).fetchone()
            conn.execute(
                """UPDATE topic_audio_slots
                   SET topic_id=%s, asset_id=%s, status='ready',
                       original_filename=%s, mime_type='audio/mpeg',
                       file_size_bytes=%s, uploaded_at=now(), updated_at=now()
                   WHERE id=%s""",
                (topic_id, asset["id"], filename, size, slot["id"]))
    except Exception:
        try:
            delete_private_audio_object(object_key)
        except Exception:
            pass
        return {"file": filename, "status": "db_failed"}
    return {"file": filename, "status": "ready"}


@staging_audio_import.post("/api/v1/staging/audio-import")
def audio_import():
    guard = _guard()
    if guard:
        return guard
    items = (request.get_json(silent=True) or {}).get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        return jsonify({"error": "invalid_items"}), 400
    results = [_import_one(item) for item in items]
    return jsonify({"results": results}), 200


@staging_audio_import.get("/api/v1/staging/audio-import/status")
def audio_import_status():
    guard = _guard()
    if guard:
        return guard
    from database import connection
    with connection() as conn:
        rows = conn.execute(
            "SELECT status, count(*) AS n FROM topic_audio_slots GROUP BY status"
        ).fetchall()
        approved = conn.execute(
            """SELECT count(*) AS n FROM lesson_assets
               WHERE review_status='approved'
                 AND asset_type IN ('teacher_audio','podcast_audio')"""
        ).fetchone()["n"]
    from audio_storage import storage_config_diagnostics
    try:
        diag = storage_config_diagnostics()
    except Exception:
        diag = {}
    return jsonify({"slots": {r["status"]: int(r["n"]) for r in rows},
                    "approved_assets": int(approved),
                    "storage": {k: diag.get(k) for k in
                                ("bucket", "region", "endpoint_account_id",
                                 "access_key_id_suffix")}}), 200


@staging_audio_import.post("/api/v1/staging/audio-import/verify-stream")
def audio_import_verify_stream():
    """Range-read one ready slot's private object (stream-only proof)."""
    guard = _guard()
    if guard:
        return guard
    from audio_storage import AudioStorageError, get_private_audio_object
    from database import connection
    data = request.get_json(silent=True) or {}
    with connection() as conn:
        row = conn.execute(
            """SELECT a.storage_key, a.mime_type, s.file_size_bytes
               FROM topic_audio_slots s
               JOIN lesson_assets a ON a.id=s.asset_id
               WHERE s.subject_slug=%s AND s.class_level=%s
                 AND s.topic_title=%s AND s.audio_style=%s
                 AND s.status='ready' AND a.review_status='approved'""",
            (str(data.get("subject_slug", "")), str(data.get("class_level", "")),
             str(data.get("topic_title", "")), str(data.get("audio_style", "")))
        ).fetchone()
    if not row:
        return jsonify({"error": "ready_slot_not_found"}), 404
    try:
        stored = get_private_audio_object(row["storage_key"], "bytes=0-1023")
        chunk = stored["Body"].read()
    except AudioStorageError:
        return jsonify({"error": "private_object_unavailable"}), 503
    return jsonify({
        "ok": len(chunk) == 1024,
        "bytes_read": len(chunk),
        "content_range": stored.get("ContentRange"),
        "content_type": stored.get("ContentType") or row["mime_type"],
        "file_size_bytes": row["file_size_bytes"],
        "mp3_signature": chunk.startswith(b"ID3") or
        (len(chunk) > 1 and chunk[0] == 0xFF and chunk[1] & 0xE0 == 0xE0),
    }), 200


@staging_audio_import.post("/api/v1/staging/audio-import/migrate-to-r2")
def audio_import_migrate_to_r2():
    """Copy legacy (Neon) audio objects to R2 server-side, batch by offset.

    Body: {"offset": int, "limit": <=25, "delete_legacy": bool}
    delete_legacy only deletes a legacy object after its R2 copy is
    head-verified with matching size. Idempotent.
    """
    guard = _guard()
    if guard:
        return guard
    from audio_storage import _r2_config, _s3_client, storage_config
    from database import connection
    data = request.get_json(silent=True) or {}
    offset = max(0, int(data.get("offset", 0)))
    limit = min(25, max(1, int(data.get("limit", 25))))
    delete_legacy = bool(data.get("delete_legacy", False))
    r2 = _r2_config()
    if not r2:
        return jsonify({"error": "r2_not_configured"}), 503
    try:
        legacy = storage_config()
    except Exception:
        return jsonify({"error": "legacy_not_configured"}), 503
    if legacy["bucket"] == r2["bucket"] and legacy["endpoint_url"] == r2["endpoint_url"]:
        return jsonify({"error": "same_bucket"}), 400
    with connection() as conn:
        rows = conn.execute(
            """SELECT a.storage_key, s.file_size_bytes
               FROM topic_audio_slots s JOIN lesson_assets a ON a.id=s.asset_id
               WHERE s.status='ready' AND a.review_status='approved'
               ORDER BY s.id LIMIT %s OFFSET %s""",
            (limit, offset)).fetchall()
        total = conn.execute(
            """SELECT count(*) AS n, COALESCE(sum(s.file_size_bytes),0) AS bytes
               FROM topic_audio_slots s JOIN lesson_assets a ON a.id=s.asset_id
               WHERE s.status='ready' AND a.review_status='approved'"""
        ).fetchone()
    r2c, legc = _s3_client(r2), _s3_client(legacy)
    results = []
    for row in rows:
        key, size = row["storage_key"], row["file_size_bytes"]
        entry = {"key": key, "size": size}
        try:
            head = r2c.head_object(Bucket=r2["bucket"], Key=key)
            entry["status"] = "already_in_r2" if head["ContentLength"] == size else "r2_size_mismatch"
        except Exception:
            entry["status"] = "missing_in_r2"
        if entry["status"] == "missing_in_r2":
            try:
                obj = legc.get_object(Bucket=legacy["bucket"], Key=key)
                body = obj["Body"].read()
                if len(body) != size:
                    entry["status"] = "legacy_size_mismatch"
                else:
                    r2c.put_object(Bucket=r2["bucket"], Key=key, Body=body,
                                   ContentType="audio/mpeg", ContentLength=size)
                    head = r2c.head_object(Bucket=r2["bucket"], Key=key)
                    entry["status"] = "copied" if head["ContentLength"] == size else "copy_unverified"
            except Exception as exc:
                entry["status"] = "copy_failed"
                entry["error"] = type(exc).__name__
        if delete_legacy and entry["status"] in ("already_in_r2", "copied"):
            try:
                legc.delete_object(Bucket=legacy["bucket"], Key=key)
                entry["legacy_deleted"] = True
            except Exception as exc:
                entry["legacy_deleted"] = False
                entry["error"] = type(exc).__name__
        results.append(entry)
    return jsonify({"offset": offset, "total_ready": int(total["n"]),
                    "total_bytes": int(total["bytes"]),
                    "r2_bucket": r2["bucket"], "legacy_bucket": legacy["bucket"],
                    "results": results}), 200


@staging_audio_import.get("/api/v1/staging/audio-import/storage-usage")
def audio_import_storage_usage():
    guard = _guard()
    if guard:
        return guard
    from audio_storage import _r2_config, _s3_client, storage_config
    out = {}
    for name, cfg in (("r2", _r2_config()), ("legacy", None)):
        if name == "legacy":
            try:
                cfg = storage_config()
            except Exception:
                cfg = None
        if not cfg:
            out[name] = {"configured": False}
            continue
        try:
            client = _s3_client(cfg)
            n = total = 0
            prefixes = {}
            token = None
            while True:
                kw = {"Bucket": cfg["bucket"]}
                if token:
                    kw["ContinuationToken"] = token
                page = client.list_objects_v2(**kw)
                for obj in page.get("Contents", []):
                    n += 1
                    total += obj["Size"]
                    p = obj["Key"].split("/", 1)[0]
                    a = prefixes.setdefault(p, [0, 0])
                    a[0] += 1
                    a[1] += obj["Size"]
                if not page.get("IsTruncated"):
                    break
                token = page.get("NextContinuationToken")
            out[name] = {"configured": True, "bucket": cfg["bucket"],
                         "objects": n, "bytes": total,
                         "prefixes": {k: {"objects": v[0], "bytes": v[1]}
                                      for k, v in prefixes.items()}}
        except Exception as exc:
            out[name] = {"configured": True, "bucket": cfg["bucket"],
                         "error": type(exc).__name__}
    return jsonify(out), 200


@staging_audio_import.post("/api/v1/staging/audio-import/direct")
def audio_import_direct():
    """Direct multipart upload (avoids temporary public links)."""
    request.max_content_length = 64 * 1024 * 1024
    guard = _guard()
    if guard:
        return guard
    import json as _json
    meta = _json.loads(request.form.get("meta", "[]"))
    if not isinstance(meta, list) or not 1 <= len(meta) <= MAX_ITEMS:
        return jsonify({"error": "invalid_items"}), 400
    results = []
    for idx, item in enumerate(meta):
        f = request.files.get(f"file{idx}")
        if f is None:
            results.append({"file": item.get("filename"), "status": "missing_file"})
            continue
        data = f.read(MAX_BYTES + 1)
        if len(data) != item.get("size") or hashlib.sha256(data).hexdigest() != str(item.get("sha256", "")).lower():
            results.append({"file": item.get("filename"), "status": "size_or_sha_mismatch"})
            continue
        # Reuse _import_one storage/db path via inline copy of its tail:
        results.append(_store_imported(item, data))
    return jsonify({"results": results}), 200


def _store_imported(item, data):
    from audio_lessons import AUDIO_PRODUCTS
    from audio_storage import (AudioStorageError, delete_private_audio_object,
                               put_private_audio_object)
    from database import connection
    subject = str(item.get("subject_slug", "")); class_level = str(item.get("class_level", ""))
    title = str(item.get("topic_title", "")); style = str(item.get("audio_style", ""))
    size = item.get("size"); filename = str(item.get("filename", "audio.mp3"))[:255]
    if style not in AUDIO_PRODUCTS or not isinstance(size, int):
        return {"file": filename, "status": "invalid_item"}
    asset_type = AUDIO_PRODUCTS[style]["asset_type"]
    with connection() as conn:
        slot = conn.execute(
            """SELECT s.* FROM topic_audio_slots s WHERE s.subject_slug=%s
               AND s.class_level=%s AND s.topic_title=%s AND s.audio_style=%s""",
            (subject, class_level, title, style)).fetchone()
        if not slot:
            return {"file": filename, "status": "slot_not_found"}
        if slot["status"] == "ready" and slot["file_size_bytes"] == size and slot["asset_id"]:
            return {"file": filename, "status": "already_ready"}
        topic_id = slot["topic_id"]
        if not topic_id:
            m = conn.execute(
                """SELECT t.id FROM topics t JOIN subjects sub ON sub.id=t.subject_id
                   WHERE sub.slug=%s AND t.class_level=%s AND t.title=%s LIMIT 1""",
                (subject, class_level, title)).fetchone()
            if not m:
                return {"file": filename, "status": "topic_not_loaded"}
            topic_id = m["id"]
        version = conn.execute(
            """SELECT COALESCE(MAX(version),0)+1 AS v FROM lesson_assets
               WHERE topic_id=%s AND asset_type=%s""", (topic_id, asset_type)).fetchone()["v"]
    object_key = f"topics/{topic_id}/{asset_type}/import-{uuid4().hex}.mp3"
    try:
        put_private_audio_object(object_key, io.BytesIO(data), "audio/mpeg", size)
    except AudioStorageError as exc:
        return {"file": filename, "status": "storage_unavailable", "error": type(exc).__name__}
    try:
        with connection() as conn:
            asset = conn.execute(
                """INSERT INTO lesson_assets (topic_id,asset_type,storage_key,mime_type,version,review_status)
                   VALUES (%s,%s,%s,'audio/mpeg',%s,'approved') RETURNING id""",
                (topic_id, asset_type, object_key, version)).fetchone()
            conn.execute(
                """UPDATE topic_audio_slots SET topic_id=%s, asset_id=%s, status='ready',
                   original_filename=%s, mime_type='audio/mpeg', file_size_bytes=%s,
                   uploaded_at=now(), updated_at=now() WHERE id=%s""",
                (topic_id, asset["id"], filename, size, slot["id"]))
    except Exception:
        try: delete_private_audio_object(object_key)
        except Exception: pass
        return {"file": filename, "status": "db_failed"}
    return {"file": filename, "status": "ready"}
