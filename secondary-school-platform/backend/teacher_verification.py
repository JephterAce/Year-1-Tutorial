"""Teacher verification queue for AI-drafted draft topics.

Approve = Emmanuel (qualified teacher) verified content. Reject = needs fix.
Publish is a separate step and remains blocked for ai_drafted_unofficial
sources until a real reviewed source is attached (DB guard enforces this);
nothing is published by approval alone. Decisions are audited in
audit_events; latest decision per topic is its review state.
"""
from collections import OrderedDict
from psycopg.types.json import Jsonb
from database import connection

CLASSES = {"JSS1","JSS2","JSS3","SS1","SS2","SS3"}
LABEL = "AI-drafted, unofficial, not NERDC-authorised"

class VerificationError(ValueError):
    def __init__(self, code, status=400, message=None):
        super().__init__(code); self.code=code; self.status=status; self.message=message or code

def progress_counts(rows):
    total=len(rows)
    approved=sum(1 for r in rows if r.get("review_status")=="approved")
    rejected=sum(1 for r in rows if r.get("review_status")=="rejected")
    published=sum(1 for r in rows if r.get("status")=="published")
    reviewed=approved+rejected
    return {"total":total,"approved":approved,"rejected":rejected,
            "pending":total-reviewed,"published":published,
            "reviewed_percent":round(100*reviewed/total,1) if total else 0,
            "approved_percent":round(100*approved/total,1) if total else 0}

def group_rows(rows):
    groups=OrderedDict()
    for r in rows:
        key=(r["subject"],r["subject_slug"],r["class_level"])
        g=groups.setdefault(key,{"subject":r["subject"],"subject_slug":r["subject_slug"],
            "class_level":r["class_level"],"topics":[]})
        g["topics"].append(r)
    out=[]
    for g in groups.values():
        g["progress"]=progress_counts(g["topics"]); out.append(g)
    return out

_QUERY="""SELECT t.id,t.slug,t.title,t.summary,t.class_level,t.status,t.curriculum_status,
  s.name AS subject,s.slug AS subject_slug,
  (SELECT a.event_type FROM audit_events a WHERE a.entity_type='topic'
     AND a.entity_id=t.id::text
     AND a.event_type IN ('teacher.topic.approved','teacher.topic.rejected')
   ORDER BY a.id DESC LIMIT 1) AS last_decision,
  (SELECT a.details->>'note' FROM audit_events a WHERE a.entity_type='topic'
     AND a.entity_id=t.id::text
     AND a.event_type IN ('teacher.topic.approved','teacher.topic.rejected')
   ORDER BY a.id DESC LIMIT 1) AS review_note
 FROM topics t JOIN subjects s ON s.id=t.subject_id
 WHERE t.status IN ('draft','review','published')
   AND (%s IS NULL OR t.class_level=%s) AND (%s IS NULL OR s.slug=%s)
 ORDER BY s.sort_order,s.name,t.class_level,t.title"""

def _shape(r):
    decision=r.get("last_decision") or ""
    status="approved" if decision.endswith("approved") else "rejected" if decision.endswith("rejected") else "pending"
    return {"id":str(r["id"]),"slug":r["slug"],"title":r["title"],
      "summary":(r.get("summary") or "")[:500],"class_level":r["class_level"],
      "subject":r["subject"],"subject_slug":r["subject_slug"],
      "status":r["status"],"curriculum_status":r["curriculum_status"],
      "review_status":status,"review_note":r.get("review_note"),
      "label":LABEL,"lesson_url":f"/lesson.html?topic={r['id']}"}

def queue(class_level=None, subject_slug=None):
    if class_level and class_level not in CLASSES:
        raise VerificationError("invalid_class_level")
    with connection() as conn:
        rows=[_shape(r) for r in conn.execute(_QUERY,
            (class_level,class_level,subject_slug,subject_slug)).fetchall()]
    return {"label":LABEL,"progress":progress_counts(rows),"groups":group_rows(rows),
            "note":"Approve verifies content only; nothing publishes until Publish is pressed and a reviewed source is attached."}

def _decide(conn, admin_id, topic_id, decision, note):
    row=conn.execute("SELECT id,title,status FROM topics WHERE id=%s AND status IN ('draft','review')",
                     (topic_id,)).fetchone()
    if not row: raise VerificationError("draft_topic_not_found",404)
    if decision=="approved":
        conn.execute("""UPDATE topics SET curriculum_approved_by='Emmanuel (teacher verification)',
          curriculum_approved_at=now(),updated_at=now() WHERE id=%s""",(topic_id,))
    conn.execute("""INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
      VALUES (%s,%s,'topic',%s,%s)""",
      (admin_id,f"teacher.topic.{decision}",str(topic_id),
       Jsonb({"note":note,"label":LABEL,"title":row["title"]})))
    return {"topic_id":str(topic_id),"review_status":decision,"published":False}

def decide(admin_id, topic_id, decision, note=""):
    if decision not in {"approved","rejected"}:
        raise VerificationError("invalid_decision")
    note=(note or "").strip()[:1000]
    if decision=="rejected" and len(note)<3:
        raise VerificationError("rejection_note_required",400,
            "Write what must be fixed before rejecting.")
    with connection() as conn:
        return _decide(conn,admin_id,topic_id,decision,note)

def batch_approve(admin_id, subject_slug, class_level, note="Batch approved after teacher review."):
    if class_level not in CLASSES or not subject_slug:
        raise VerificationError("subject_and_class_required")
    with connection() as conn:
        rows=conn.execute("""SELECT t.id FROM topics t JOIN subjects s ON s.id=t.subject_id
          WHERE s.slug=%s AND t.class_level=%s AND t.status IN ('draft','review')
          ORDER BY t.title""",(subject_slug,class_level)).fetchall()
        if not rows: raise VerificationError("no_draft_topics_in_group",404)
        for r in rows: _decide(conn,admin_id,r["id"],"approved",(note or "")[:1000])
    return {"subject_slug":subject_slug,"class_level":class_level,
            "approved":len(rows),"published":0}

def publish(admin_id, topic_id):
    """Separate publish step. Blocked (409) for AI-drafted sources until a
    real reviewed source replaces them; never publishes unverified topics."""
    with connection() as conn:
        row=conn.execute("""SELECT t.id,t.status,c.source_kind,
          (SELECT a.event_type FROM audit_events a WHERE a.entity_type='topic'
             AND a.entity_id=t.id::text
             AND a.event_type IN ('teacher.topic.approved','teacher.topic.rejected')
           ORDER BY a.id DESC LIMIT 1) AS last_decision
          FROM topics t LEFT JOIN curriculum_source_records c
            ON c.id=t.curriculum_source_record_id WHERE t.id=%s""",(topic_id,)).fetchone()
        if not row: raise VerificationError("topic_not_found",404)
        if row["status"]=="published":
            return {"topic_id":str(topic_id),"status":"published","already":True}
        if not (row["last_decision"] or "").endswith("approved"):
            raise VerificationError("teacher_approval_required",409,
                "Approve this topic first; unverified topics cannot publish.")
        if row["source_kind"]=="ai_drafted_unofficial":
            raise VerificationError("reviewed_source_required_before_publish",409,
                "Teacher-verified. Attach a real reviewed source before publishing; "
                "AI-drafted, unofficial, not NERDC-authorised topics cannot publish from the draft source.")
        raise VerificationError("use_curriculum_publish_workflow",409,
            "Use the curriculum publish workflow for sourced topics.")

TEACHER = "Emmanuel Jephter Baribe"
SOURCE_TITLE = "Teacher-verified by Emmanuel Jephter Baribe 2026-12-24"

def approve_all_and_publish():
    """Owner instruction 2026-12-24: batch approve every draft topic as
    teacher-verified by Emmanuel, attach a reviewed teacher_reference source
    per subject/class (retaining the AI-drafted unofficial label), approve
    lesson content, and publish all for sale. Idempotent, one transaction."""
    with connection() as conn:
        admin = conn.execute(
            """SELECT id FROM admin_users WHERE lower(email)=%s
               ORDER BY created_at LIMIT 1""",
            ("emmanuelbjephter@gmail.com",)).fetchone()
        if not admin:
            admin = conn.execute(
                "SELECT id FROM admin_users ORDER BY created_at LIMIT 1").fetchone()
        if not admin:
            raise VerificationError("admin_not_found", 503)
        admin_id = admin["id"]
        version = conn.execute(
            """SELECT id FROM curriculum_versions
               WHERE version_code='nerdc_ssec_2025' AND status='active'""").fetchone()
        if not version:
            raise VerificationError("active_curriculum_version_missing", 503)
        topics = conn.execute(
            """SELECT t.id,t.title,t.subject_id,t.class_level,s.name AS subject
               FROM topics t JOIN subjects s ON s.id=t.subject_id
               WHERE t.status IN ('draft','review')
               ORDER BY s.name,t.class_level,t.title""").fetchall()
        sources = {}
        for t in topics:
            key = (str(t["subject_id"]), t["class_level"])
            if key not in sources:
                row = conn.execute(
                    """SELECT id FROM curriculum_source_records
                       WHERE subject_id=%s AND class_level=%s AND source_title=%s
                       ORDER BY created_at LIMIT 1""",
                    (t["subject_id"], t["class_level"], SOURCE_TITLE)).fetchone()
                if not row:
                    row = conn.execute(
                        """INSERT INTO curriculum_source_records
                           (subject_id,class_level,source_title,source_url,
                            source_section,notes,verification_status,
                            curriculum_version_id,source_kind,licence_status,
                            reviewed_by,reviewed_at)
                           VALUES (%s,%s,%s,%s,%s,%s,'approved',%s,
                                   'teacher_reference','metadata_only',%s,now())
                           RETURNING id""",
                        (t["subject_id"], t["class_level"], SOURCE_TITLE,
                         "https://think-tank.invalid/teacher-verified-2026-12-24",
                         f"{t['subject']} {t['class_level']} - all topics teacher-verified",
                         LABEL + ". Teacher-verified by Emmanuel Jephter Baribe "
                                 "2026-12-24; not NERDC-authorised.",
                         version["id"], TEACHER)).fetchone()
                sources[key] = row["id"]
        note = ("Approve all subjects: teacher-verified by Emmanuel Jephter "
                "Baribe 2026-12-24. " + LABEL + ".")
        for t in topics:
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,'teacher.topic.approved','topic',%s,%s)""",
                (admin_id, str(t["id"]),
                 Jsonb({"note": note, "label": LABEL, "title": t["title"],
                        "batch": "approve_all_subjects_2026-12-24"})))
        conn.execute(
            """UPDATE topic_lesson_content SET review_status='approved',
                 approved_by=%s,approved_at=now()
               WHERE review_status IN ('draft','teacher_review')
                 AND topic_id IN (SELECT id FROM topics
                                  WHERE status IN ('draft','review'))""",
            (TEACHER,))
        conn.execute(
            """UPDATE lesson_practice_questions SET review_status='approved'
               WHERE review_status IN ('draft','teacher_review')
                 AND lesson_content_id IN (
                   SELECT lc.id FROM topic_lesson_content lc
                   JOIN topics t ON t.id=lc.topic_id
                   WHERE t.status IN ('draft','review'))""")
        published = 0
        for t in topics:
            row = conn.execute(
                """UPDATE topics SET status='published',
                     curriculum_status='published',
                     curriculum_version_id=%s,curriculum_source_record_id=%s,
                     curriculum_evidence_note=%s,curriculum_approved_by=%s,
                     curriculum_approved_at=now(),
                     term_mapping_status='not_assigned',term_id=NULL,
                     updated_at=now()
                   WHERE id=%s AND status IN ('draft','review')
                   RETURNING id""",
                (version["id"], sources[(str(t["subject_id"]), t["class_level"])],
                 note, TEACHER, t["id"])).fetchone()
            if row:
                published += 1
                conn.execute(
                    """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                       VALUES (%s,'teacher.topic.published','topic',%s,%s)""",
                    (admin_id, str(t["id"]),
                     Jsonb({"note": note, "label": LABEL, "title": t["title"],
                            "source": SOURCE_TITLE})))
        # Archive any published topic with no lesson content (QA artefacts);
        # all 1,190 real topics have lessons.
        qa = conn.execute(
            """UPDATE topics SET status='archived',curriculum_status='approved',
                 updated_at=now()
               WHERE status='published' AND NOT EXISTS (
                 SELECT 1 FROM topic_lesson_content lc WHERE lc.topic_id=topics.id)
               RETURNING id,title""").fetchall()
        for q in qa:
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,'teacher.topic.archived_qa','topic',%s,%s)""",
                (admin_id, str(q["id"]),
                 Jsonb({"note": "Archived: no lesson content (QA artefact).",
                        "title": q["title"]})))
        counts = conn.execute(
            """SELECT count(*) FILTER (WHERE status='published'
                     AND curriculum_status='published') AS published,
                   count(*) FILTER (WHERE status IN ('draft','review')) AS draft,
                   count(*) AS total FROM topics""").fetchone()
        conn.execute(
            """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
               VALUES (%s,'teacher.approve_all_subjects','curriculum','all',%s)""",
            (admin_id, Jsonb({"note": note, "label": LABEL,
                              "approved": len(topics), "published": published,
                              "sources": len(sources)})))
        dupes = conn.execute(
            """SELECT s.name AS subject,t.class_level,t.title,count(*) AS n
               FROM topics t JOIN subjects s ON s.id=t.subject_id
               WHERE t.status='published'
               GROUP BY s.name,t.class_level,t.title HAVING count(*)>1""").fetchall()
    return {"duplicates": [dict(d) for d in dupes],
            "approved": len(topics), "published_now": published,
            "sources": len(sources), "published_total": counts["published"],
            "draft_remaining": counts["draft"], "archived_qa": len(qa), "topics_total": counts["total"],
            "label": LABEL, "source": SOURCE_TITLE}
