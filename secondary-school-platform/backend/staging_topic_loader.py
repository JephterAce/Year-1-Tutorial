"""Staging-only bulk loader for AI-drafted draft topics.

Creates one ai_drafted_unofficial source per subject/class (18) and draft
topics from ai_drafted_topics.json. Labelled 'AI-drafted, unofficial, not
NERDC-authorised'; publish/sell guards (migration 024 + app checks) apply.
Idempotent: existing title+class+subject topics are skipped.
"""
import json
import re
from pathlib import Path

LABEL = "AI-drafted, unofficial, not NERDC-authorised"
DATA_FILE = Path(__file__).resolve().parent / "ai_drafted_topics.json"
_LOCK_KEY = "think-tank-staging-topic-loader"


def load_groups():
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return data["groups"]


def expected_counts():
    groups = load_groups()
    return {"groups": len(groups),
            "topics": sum(len(g["topics"]) for g in groups)}


def _slug(title):
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return (slug or "topic")[:120].strip("-")


def load_ai_drafted_topics(conn, admin_id):
    """Caller owns transaction. Returns created/skipped counts."""
    from psycopg.types.json import Jsonb

    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (_LOCK_KEY,))
    version = conn.execute(
        "SELECT id FROM curriculum_versions "
        "WHERE version_code='ai_drafted_unofficial_draft'").fetchone()
    if not version:
        raise RuntimeError("ai_drafted_unofficial_draft version missing; "
                           "apply migration 024 first")
    subjects = {r["slug"]: r["id"] for r in conn.execute(
        "SELECT id,slug FROM subjects WHERE is_active=true").fetchall()}

    totals = {"sources_created": 0, "sources_existing": 0,
              "topics_created": 0, "topics_skipped": 0}
    per_group = []
    for group in load_groups():
        subject_id = subjects.get(group["subject_slug"])
        if not subject_id:
            raise RuntimeError(f"subject unavailable: {group['subject_slug']}")
        class_level = group["class_level"]
        source_title = (f"{group['subject']} {class_level} — {LABEL}")
        source = conn.execute(
            """SELECT id,source_url,source_section FROM curriculum_source_records
               WHERE subject_id=%s AND class_level=%s
                 AND source_kind='ai_drafted_unofficial' AND source_title=%s""",
            (subject_id, class_level, source_title)).fetchone()
        if source:
            totals["sources_existing"] += 1
        else:
            urls = group.get("source_urls") or []
            source = conn.execute(
                """INSERT INTO curriculum_source_records
                     (subject_id,class_level,source_title,source_url,
                      source_section,notes,verification_status,
                      curriculum_version_id,source_kind,licence_status)
                   VALUES (%s,%s,%s,%s,%s,%s,'source_captured',%s,
                           'ai_drafted_unofficial','metadata_only')
                   RETURNING id,source_url,source_section""",
                (subject_id, class_level, source_title,
                 urls[0] if urls else
                 "https://think-tank.invalid/ai-drafted-unofficial",
                 f"{LABEL} — draft topic list for teacher verification",
                 f"{LABEL}. AI-compiled topic headings from free-to-read "
                 f"schemes; checklist only, original lessons required. "
                 f"Sources: {'; '.join(urls)}"[:2000],
                 version["id"])).fetchone()
            totals["sources_created"] += 1

        existing = conn.execute(
            "SELECT lower(title) AS t,slug FROM topics "
            "WHERE subject_id=%s AND class_level=%s",
            (subject_id, class_level)).fetchall()
        existing_titles = {r["t"] for r in existing}
        existing_slugs = {r["slug"] for r in existing}
        created = skipped = 0
        for title in group["topics"]:
            if title.lower() in existing_titles:
                skipped += 1
                continue
            slug = _slug(title)
            base, n = slug, 2
            while slug in existing_slugs:
                slug = f"{base}-{n}"[:120]
                n += 1
            conn.execute(
                """INSERT INTO topics
                     (subject_id,class_level,term_id,slug,title,summary,
                      learning_objectives,price_kobo,currency,status,
                      curriculum_version_id,curriculum_source_record_id,
                      curriculum_status,curriculum_theme,curriculum_subtopic,
                      curriculum_source_url,curriculum_source_section,
                      curriculum_evidence_note,term_mapping_status)
                   VALUES (%s,%s,NULL,%s,%s,%s,%s,100000,'NGN','draft',%s,%s,
                           'source_captured','','',%s,%s,%s,'not_assigned')""",
                (subject_id, class_level, slug, title,
                 f"{LABEL}. Draft topic heading for teacher verification.",
                 Jsonb([]), version["id"], source["id"],
                 source["source_url"], source["source_section"],
                 f"{LABEL}. Draft only; never publish or sell."))
            existing_titles.add(title.lower())
            existing_slugs.add(slug)
            created += 1
        totals["topics_created"] += created
        totals["topics_skipped"] += skipped
        per_group.append({"subject_slug": group["subject_slug"],
                          "class_level": class_level,
                          "created": created, "skipped": skipped})

    conn.execute(
        """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,
                                     entity_id,details)
           VALUES (%s,'admin.staging_ai_drafted_topics.loaded','topics',
                   'staging',%s)""",
        (admin_id, Jsonb({**totals, "label": LABEL})))
    return {**totals, "label": LABEL, "per_group": per_group}
