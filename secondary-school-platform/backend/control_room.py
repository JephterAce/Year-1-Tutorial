"""REFINERY Control Room summary: one averaged overview for Emmanuel.

Every section is best-effort: a missing table (migration not yet applied
before the 1 Jan restore) reports available=False with zeros, never an
error page and never invented numbers.
"""
from datetime import datetime, timezone

SKILLS = ("graphic-design", "data-analysis", "video-editing",
          "virtual-assistance", "ai-automation")
LEVELS = ("basic", "advanced", "pro")
PILOT_CAP = 199


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _one(conn, sql, params=()):
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else {}


def _section(fn, default, conn=None):
    try:
        out = fn()
        out["available"] = True
        return out
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        default = dict(default)
        default["available"] = False
        return default


def _int(v):
    try:
        return int(v or 0)
    except Exception:
        return 0


def _money(v):
    return float(v or 0)


def build_actions(s):
    """Prioritised plain-English list of what needs Emmanuel today."""
    acts = []
    n = s["needs_you"]
    if n["urgent"]:
        acts.append({"priority": 1, "label": "Urgent safeguarding questions",
                     "count": n["urgent"],
                     "detail": "Answer these first, today.",
                     "target": "modQueue"})
    if n["unanswered"]:
        acts.append({"priority": 2, "label": "Unanswered Ask Emmanuel questions",
                     "count": n["unanswered"],
                     "detail": "Approve drafts or write answers; Wednesday "
                               "7-8pm is your live hour.",
                     "target": "modQueue"})
    if n["flagged"]:
        acts.append({"priority": 3, "label": "Flagged posts to check",
                     "count": n["flagged"],
                     "detail": "Restore, pin or ban with one tap.",
                     "target": "modFlagged"})
    if n.get("payouts_pending"):
        acts.append({"priority": 4, "label": "Side Hustle payouts pending",
                     "count": n["payouts_pending"],
                     "detail": "Check fraud flags and bank details, approve, pay, mark paid.",
                     "target": "sideHustleAdmin"})
    if n.get("parent_messages_new"):
        acts.append({"priority": 3, "label": "Parents wrote you (Write Admin)",
                     "count": n["parent_messages_new"],
                     "detail": "Reply in REFINERY parent inbox. Their "
                               "reply goes to their email; tell them "
                               "to check their email.",
                     "target": "summaryParents"})
    if n.get("avatars_flagged"):
        acts.append({"priority": 3, "label": "My AI Twin avatars flagged",
                     "count": n["avatars_flagged"],
                     "detail": "Check safety, clear or remove with one tap.",
                     "target": "summaryAliveMe"})
    if n["showcase_waiting"]:
        acts.append({"priority": 4, "label": "Showcase work waiting",
                     "count": n["showcase_waiting"],
                     "detail": "Feature the best work; it motivates others.",
                     "target": "modShowcase"})
    if n["certificates_pending_email"]:
        acts.append({"priority": 5, "label": "Certificates waiting to email",
                     "count": n["certificates_pending_email"],
                     "detail": "Queued for the email sender; check it is running.",
                     "target": "summaryCertificates"})
    if n["suggestions_new"]:
        acts.append({"priority": 6, "label": "New student suggestions",
                     "count": n["suggestions_new"],
                     "detail": "Read and mark reviewed, planned or done.",
                     "target": "summarySuggestions"})
    if n["muted_or_banned"]:
        acts.append({"priority": 7, "label": "Muted or banned students",
                     "count": n["muted_or_banned"],
                     "detail": "No action unless a student appeals.",
                     "target": "modMuted"})
    if n["expiring_7d"]:
        acts.append({"priority": 8, "label": "Access expiring within 7 days",
                     "count": n["expiring_7d"],
                     "detail": "These students may need a renewal reminder.",
                     "target": "summaryStudents"})
    if not acts:
        acts.append({"priority": 9, "label": "Nothing needs you right now",
                     "count": 0,
                     "detail": "The moderator is carrying daily work. "
                               "Your next live hour is Wednesday 7-8pm.",
                     "target": "summaryTop"})
    return acts


def headline(s):
    n = s["needs_you"]
    bits = []
    if n["urgent"]:
        bits.append(f"{n['urgent']} urgent")
    bits.append(f"{n['unanswered']} question(s) waiting")
    bits.append(f"{s['students']['registered']} of {PILOT_CAP} pilot places filled")
    bits.append(f"₦{s['money']['revenue_30d_naira']:,.0f} in the last 30 days")
    bits.append(f"{s['refinery']['students']} Refinery student(s)")
    return "Emmanuel, here is everything at a glance: " + "; ".join(bits) + "."


def control_room_summary(conn=None):
    if conn is None:
        from database import connection
        with connection() as c:
            return control_room_summary(c)

    def needs():
        r = _one(conn, """
          SELECT
           (SELECT count(*) FROM refinery_ask_queue
             WHERE status='waiting' AND priority_label='urgent') urgent,
           (SELECT count(*) FROM refinery_ask_queue
             WHERE status='waiting') unanswered,
           (SELECT count(*) FROM refinery_community_posts
             WHERE status='hidden') flagged,
           (SELECT count(*) FROM refinery_student_moderation
             WHERE banned_at IS NOT NULL OR muted_until>now()) muted_or_banned,
           (SELECT count(*) FROM refinery_showcase
             WHERE status='submitted') showcase_waiting""")
        return {k: _int(v) for k, v in r.items()}

    def students():
        r = _one(conn, """
          SELECT count(*) FILTER (WHERE is_synthetic_qa=false) registered,
                 count(*) FILTER (WHERE is_synthetic_qa=false
                   AND created_at>now()-interval '7 days') new_7d,
                 count(*) FILTER (WHERE is_synthetic_qa=false
                   AND created_at>now()-interval '30 days') new_30d,
                 count(*) FILTER (WHERE guardian_email IS NOT NULL
                   AND guardian_email<>'') with_parent_email
          FROM students""")
        by_class = _rows(conn, """
          SELECT COALESCE(class_level,'unknown') class_level, count(*) count
          FROM students WHERE is_synthetic_qa=false
          GROUP BY 1 ORDER BY 1""")
        svc = _one(conn, """
          SELECT count(DISTINCT student_id) active_services,
                 count(*) FILTER (WHERE expires_at<=now()+interval '7 days')
                   expiring_7d
          FROM bundle_entitlements WHERE expires_at>now()""")
        reg = _int(r.get("registered"))
        return {"registered": reg, "pilot_cap": PILOT_CAP,
                "pilot_places_left": max(0, PILOT_CAP - reg),
                "pilot_percent": round(100 * reg / PILOT_CAP) if PILOT_CAP else 0,
                "new_7d": _int(r.get("new_7d")),
                "new_30d": _int(r.get("new_30d")),
                "with_parent_email": _int(r.get("with_parent_email")),
                "by_class": [{"class_level": x["class_level"],
                              "count": _int(x["count"])} for x in by_class],
                "active_services": _int(svc.get("active_services")),
                "expiring_7d": _int(svc.get("expiring_7d"))}

    def money():
        from finance import finance_summary
        f30 = finance_summary(30)
        f7 = finance_summary(7)
        return {"revenue_30d_naira": _money(f30.get("total_naira")),
                "paid_30d": _int(f30.get("paid_count")),
                "revenue_7d_naira": _money(f7.get("total_naira")),
                "paid_7d": _int(f7.get("paid_count")),
                "by_product": f30.get("by_product", []),
                "by_day": f30.get("by_day", [])}

    def refinery():
        grid = {(s, l): 0 for s in SKILLS for l in LEVELS}
        for x in _rows(conn, """
            SELECT skill, plan, count(DISTINCT student_id) count
            FROM refinery_entitlements WHERE revoked_at IS NULL
            GROUP BY 1,2"""):
            if (x["skill"], x["plan"]) in grid:
                grid[(x["skill"], x["plan"])] = _int(x["count"])
        r = _one(conn, """
          SELECT (SELECT count(DISTINCT student_id) FROM refinery_entitlements
                   WHERE revoked_at IS NULL) students,
                 (SELECT count(*) FROM refinery_progress) lessons_done,
                 (SELECT count(DISTINCT student_id) FROM refinery_progress)
                   learning_students,
                 (SELECT count(*) FROM refinery_progress
                   WHERE completed_at>now()-interval '7 days') lessons_7d,
                 (SELECT count(*) FROM refinery_curated_links
                   WHERE is_active) curated_links""")
        return {"students": _int(r.get("students")),
                "by_skill_level": [
                    {"skill": s, "level": l, "students": grid[(s, l)]}
                    for s in SKILLS for l in LEVELS],
                "lessons_done": _int(r.get("lessons_done")),
                "lessons_7d": _int(r.get("lessons_7d")),
                "learning_students": _int(r.get("learning_students")),
                "curated_links": _int(r.get("curated_links"))}

    def certificates():
        r = _one(conn, """
          SELECT (SELECT count(*) FROM refinery_certificates) issued,
                 (SELECT count(*) FROM refinery_certificates
                   WHERE level='advanced') advanced,
                 (SELECT count(*) FROM refinery_certificates
                   WHERE level='pro') pro,
                 (SELECT count(*) FROM refinery_certificate_emails
                   WHERE status='queued') pending_email,
                 (SELECT count(*) FROM refinery_certificate_emails
                   WHERE status='sent') emailed,
                 (SELECT count(*) FROM refinery_certificate_emails
                   WHERE status='failed') email_failed""")
        return {k: _int(v) for k, v in r.items()}

    def community():
        r = _one(conn, """
          SELECT count(*) posts,
                 count(*) FILTER (WHERE kind='ask_emmanuel') questions,
                 count(*) FILTER (WHERE is_bot_reply) bot_replies,
                 count(*) FILTER (WHERE is_emmanuel_reply) your_replies,
                 count(*) FILTER (WHERE created_at>now()-interval '7 days')
                   posts_7d
          FROM refinery_community_posts WHERE status='visible'""")
        show = _rows(conn, """
          SELECT status, count(*) count FROM refinery_showcase GROUP BY 1""")
        return {**{k: _int(v) for k, v in r.items()},
                "showcase": {x["status"]: _int(x["count"]) for x in show}}

    def tasting():
        r = _one(conn, """
          SELECT count(DISTINCT student_id) tasters,
                 COALESCE(sum(quiz_questions),0) quiz_questions,
                 COALESCE(sum(battles),0) battles,
                 count(DISTINCT student_id) FILTER
                   (WHERE usage_date>=CURRENT_DATE-6) tasters_7d
          FROM fun_tasting_usage""")
        conv = _one(conn, """
          SELECT count(DISTINCT t.student_id) converted
          FROM fun_tasting_usage t JOIN bundle_entitlements b
            ON b.student_id=t.student_id AND b.expires_at>now()""")
        tasters = _int(r.get("tasters"))
        converted = _int(conv.get("converted"))
        return {"tasters": tasters, "tasters_7d": _int(r.get("tasters_7d")),
                "quiz_questions": _int(r.get("quiz_questions")),
                "battles": _int(r.get("battles")),
                "converted_to_paid": converted,
                "conversion_percent": round(100 * converted / tasters)
                if tasters else 0}

    def suggestions():
        r = _one(conn, """
          SELECT count(*) total,
                 count(*) FILTER (WHERE status='new') new,
                 count(*) FILTER (WHERE created_at>now()-interval '7 days')
                   new_7d
          FROM student_suggestions""")
        return {k: _int(v) for k, v in r.items()}

    def parents():
        r = _one(conn, """
          SELECT count(*) FILTER (WHERE guardian_email IS NOT NULL
                   AND guardian_email<>'') parent_emails,
                 count(*) FILTER (WHERE guardian_consent_status='granted')
                   consent_granted
          FROM students WHERE is_synthetic_qa=false""")
        out = {k: _int(v) for k, v in r.items()}
        extra = _one(conn, """
          SELECT (SELECT count(*) FROM parent_links WHERE status='active') parents_linked,
           (SELECT count(*) FROM parent_links WHERE status='invited') parents_invited,
           (SELECT count(*) FROM parent_payments WHERE status='successful') parent_payments,
           (SELECT COALESCE(sum(amount_kobo),0) FROM parent_payments
             WHERE status='successful') parent_pay_kobo,
           (SELECT count(*) FROM parent_payments
             WHERE status='successful' AND kind='gift_month') gifts,
           (SELECT count(*) FROM parent_admin_messages WHERE status='new') messages_new,
           (SELECT count(*) FROM parent_encouragements) encouragements,
           (SELECT count(*) FROM parent_weekly_reports) weekly_reports,
           (SELECT count(*) FROM parent_refinery_interest) refinery_interest,
           (SELECT count(*) FROM parent_refinery_entitlements) refinery_parents,
           (SELECT count(*) FROM parent_email_queue WHERE status='queued') emails_queued""")
        out.update({k: _int(v) for k, v in extra.items()})
        try:
            with conn.transaction():
                lv = _one(conn, """
                  SELECT count(*) FILTER (WHERE tech_level='beginner') tech_beginner,
                   count(*) FILTER (WHERE tech_level='intermediate') tech_intermediate,
                   count(*) FILTER (WHERE tech_level='expert') tech_expert
                  FROM parent_links WHERE status IN('invited','active')""")
                out.update({k: _int(v) for k, v in lv.items()})
                st = _one(conn, """
                  SELECT count(*) FILTER (WHERE tech_level='beginner') student_tech_beginner,
                   count(*) FILTER (WHERE tech_level='intermediate') student_tech_intermediate,
                   count(*) FILTER (WHERE tech_level='expert') student_tech_expert
                  FROM students WHERE is_synthetic_qa=false""")
                out.update({k: _int(v) for k, v in st.items()})
        except Exception:
            pass
        out["reminder"] = ("Reminder for Emmanuel: parents can pay for "
                           "Refinery tech skills for themselves. Mention "
                           "it in posts, videos and parent emails from "
                           "time to time.")
        out["weekly_report_free"] = True
        return out

    def referrals():
        r=_one(conn,"""
          SELECT (SELECT count(*) FROM referral_attributions) friends_joined,
           (SELECT count(*) FROM referral_earnings) earnings,
           (SELECT COALESCE(sum(amount_kobo),0) FROM referral_earnings WHERE status='held') held_kobo,
           (SELECT COALESCE(sum(amount_kobo),0) FROM referral_earnings WHERE status='available') available_kobo,
           (SELECT count(*) FROM referral_payouts WHERE status='requested') payouts_pending,
           (SELECT COALESCE(sum(amount_kobo),0) FROM referral_payouts WHERE status='requested') payouts_pending_kobo,
           (SELECT count(*) FROM referral_payouts WHERE status='approved') payouts_approved,
           (SELECT COALESCE(sum(amount_kobo),0) FROM referral_payouts WHERE status='paid') paid_kobo,
           (SELECT count(*) FROM referral_earnings WHERE cardinality(fraud_flags)>0) flagged,
           (SELECT count(*) FROM referral_wallets WHERE frozen_at IS NOT NULL) frozen_wallets""")
        return {k:_int(v) for k,v in r.items()}


    def alive_me():
        r = _one(conn, """
          SELECT count(*) avatars,
                 count(*) FILTER (WHERE moderation_status='flagged_review') flagged,
                 count(*) FILTER (WHERE share_public) shared_public,
                 count(*) FILTER (WHERE parent_code_hash IS NOT NULL) parent_codes,
                 count(*) FILTER (WHERE style LIKE 'exact%') exact_style,
                 count(*) FILTER (WHERE style LIKE 'playful%') playful_style,
                 (SELECT count(*) FROM live_avatar_audit
                   WHERE action='parent_view'
                     AND created_at>now()-interval '7 days') parent_views_7d,
                 (SELECT count(*) FROM live_avatar_audit
                   WHERE created_at>now()-interval '7 days') actions_7d
          FROM student_live_avatars""")
        live = _one(conn, """
          SELECT count(DISTINCT a.student_id) live_students
          FROM student_live_avatars a JOIN bundle_entitlements b
            ON b.student_id=a.student_id AND b.expires_at>now()
           AND b.service_code IN ('study_partners','exam_plan','all_access')
          WHERE a.moderation_status='approved'""")
        out = {k: _int(v) for k, v in r.items()}
        out["live_students"] = _int(live.get("live_students"))
        out["static_students"] = max(0, out["avatars"] - out["flagged"]
                                     - out["live_students"])
        return out


    def perk_teaching():
        r = _one(conn, """
          SELECT
           (SELECT count(*) FROM perk_tour_progress
             WHERE completed_at IS NOT NULL) tours_completed,
           (SELECT count(*) FROM perk_tour_progress
             WHERE actor_type='parent'
               AND completed_at IS NOT NULL) parent_tours_completed,
           (SELECT count(*) FROM perk_tour_progress
             WHERE actor_type='student'
               AND completed_at IS NOT NULL) student_tours_completed,
           (SELECT COALESCE(sum(replay_count),0)
              FROM perk_tour_progress) tour_replays,
           (SELECT COALESCE(sum(taps),0) FROM perk_taps) perk_taps,
           (SELECT count(*) FROM perk_reminder_queue
             WHERE status='queued') reminders_queued,
           (SELECT count(*) FROM perk_reminder_queue
             WHERE status='sent') reminders_sent""")
        top = _rows(conn, """
          SELECT perk_id, sum(taps) taps FROM perk_taps
          GROUP BY perk_id ORDER BY taps DESC LIMIT 5""")
        out = {k: _int(v) for k, v in r.items()}
        out["top_perks"] = [{"perk_id": t.get("perk_id"),
                             "taps": _int(t.get("taps"))} for t in top]
        out["note"] = ("Perk board teaching: tours completed, Teach "
                       "me replays, perk taps, daily reminders queued "
                       "for notification and email.")
        return out

    def freebies():
        r = _one(conn, """
          SELECT count(*) granted,
           count(*) FILTER(WHERE status='unused') unused,
           count(*) FILTER(WHERE status='used') used,
           count(DISTINCT student_id) students,
           (SELECT count(*) FROM freebie_definitions) definitions,
           (SELECT count(*) FROM freebie_grant_rules WHERE active)
             active_rules,
           (SELECT count(*) FROM freebie_announcements
             WHERE status='queued') announcements_queued
          FROM student_freebies""")
        out = {k: _int(v) for k, v in r.items()}
        out["never_expires"] = True
        out["note"] = ("My Freebies: auto-granted after verified "
                       "payment, announced repeatedly, reminded "
                       "while unused, never expire. 5 combo offers approved "
                       "2026-12-31 branch-only; live at restore + "
                       "migration 052. REFINERY: check combo sales, "
                       "parent grants to activate, unused freebies.")
        return out

    def system():
        r = _one(conn, "SELECT count(*) tables FROM information_schema.tables "
                       "WHERE table_schema='public'")
        return {"database": "connected", "tables": _int(r.get("tables")),
                "note": "Free-plan usage (Render/Neon/R2) is checked daily "
                        "at 9am; this page shows live site data only."}

    def sec(fn, default):
        return _section(fn, default, conn)
    s = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "needs_you": sec(needs, {"urgent": 0, "unanswered": 0,
                                      "flagged": 0, "muted_or_banned": 0,
                                      "showcase_waiting": 0}),
        "students": sec(students, {"registered": 0, "pilot_cap": PILOT_CAP,
                                        "pilot_places_left": PILOT_CAP,
                                        "pilot_percent": 0, "new_7d": 0,
                                        "new_30d": 0, "with_parent_email": 0,
                                        "by_class": [], "active_services": 0,
                                        "expiring_7d": 0}),
        "money": sec(money, {"revenue_30d_naira": 0, "paid_30d": 0,
                                  "revenue_7d_naira": 0, "paid_7d": 0,
                                  "by_product": [], "by_day": []}),
        "refinery": sec(refinery, {"students": 0, "by_skill_level": [],
                                        "lessons_done": 0, "lessons_7d": 0,
                                        "learning_students": 0,
                                        "curated_links": 0}),
        "certificates": sec(certificates, {"issued": 0, "advanced": 0,
                                                "pro": 0, "pending_email": 0,
                                                "emailed": 0,
                                                "email_failed": 0}),
        "community": sec(community, {"posts": 0, "questions": 0,
                                          "bot_replies": 0, "your_replies": 0,
                                          "posts_7d": 0, "showcase": {}}),
        "fun_tasting": sec(tasting, {"tasters": 0, "tasters_7d": 0,
                                          "quiz_questions": 0, "battles": 0,
                                          "converted_to_paid": 0,
                                          "conversion_percent": 0}),
        "suggestions": sec(suggestions, {"total": 0, "new": 0,
                                              "new_7d": 0}),
        "parents": sec(parents, {"parent_emails": 0,
                                      "consent_granted": 0,
                                      "parents_linked": 0,
                                      "messages_new": 0,
                                      "reminder": "Parents can pay for "
                                      "Refinery tech skills; remind "
                                      "them from time to time."}),
        "referrals": sec(referrals, {"friends_joined":0,"earnings":0,
            "held_kobo":0,"available_kobo":0,"payouts_pending":0,
            "payouts_pending_kobo":0,"payouts_approved":0,"paid_kobo":0,
            "flagged":0,"frozen_wallets":0}),
        "alive_me": sec(alive_me, {"avatars": 0, "flagged": 0,
            "shared_public": 0, "parent_codes": 0, "exact_style": 0,
            "playful_style": 0, "parent_views_7d": 0, "actions_7d": 0,
            "live_students": 0, "static_students": 0}),
        "perk_teaching": sec(perk_teaching, {"tours_completed": 0,
            "parent_tours_completed": 0, "student_tours_completed": 0,
            "tour_replays": 0, "perk_taps": 0, "reminders_queued": 0,
            "reminders_sent": 0, "top_perks": []}),
        "freebies": sec(freebies, {"granted": 0, "unused": 0,
            "used": 0, "students": 0, "definitions": 0,
            "active_rules": 0, "announcements_queued": 0,
            "never_expires": True, "note": ""}),
        "system": sec(system, {"database": "unknown", "tables": 0,
                                    "note": ""}),
    }
    # Fold cross-section counts into needs_you for the action list.
    s["needs_you"]["certificates_pending_email"] = \
        s["certificates"]["pending_email"]
    s["needs_you"]["suggestions_new"] = s["suggestions"]["new"]
    s["needs_you"]["expiring_7d"] = s["students"]["expiring_7d"]
    s["needs_you"]["payouts_pending"] = s["referrals"].get("payouts_pending",0)
    s["needs_you"]["avatars_flagged"] = s["alive_me"].get("flagged", 0)
    s["needs_you"]["parent_messages_new"] = s["parents"].get("messages_new", 0)
    s["needs_you"]["referral_flagged"] = s["referrals"].get("flagged",0)
    s["expected_of_you_today"] = build_actions(s)
    s["headline"] = headline(s)
    s["trends"] = {
        "new_students_7d": s["students"]["new_7d"],
        "revenue_7d_naira": s["money"]["revenue_7d_naira"],
        "lessons_done_7d": s["refinery"]["lessons_7d"],
        "community_posts_7d": s["community"]["posts_7d"],
        "tasters_7d": s["fun_tasting"]["tasters_7d"],
        "suggestions_7d": s["suggestions"]["new_7d"],
        "revenue_by_day": s["money"]["by_day"],
    }
    return s
