"""Think Tank combo offers (Emmanuel approved 2026-12-31, exact file
combo-offers-fresh-2026-12-31.md). Branch-only until restore; no live
charge from this module. Server-priced only: client never sends amount.

Flow, class first: pick class -> pick subject(s) -> pick topics your
way (hand pick / smart pick from weak areas / surprise pick inside the
chosen class+subject only) -> 1-2 swaps before first use -> pay ->
verified fulfilment grants topics/services and freebies land in
My Freebies automatically, announced repeatedly, reminded while
unused, never expire (freebies.py engine, migration 051+052).
Informal, relatable, plain English copy throughout.
"""
import random

PRODUCT_CODE = "combo_offer"
CLASSES = ("JSS1", "JSS2", "JSS3", "SS1", "SS2", "SS3")
PICK_MODES = ("hand", "smart", "surprise")
MAX_SWAPS = 2

# Exact approved packs/prices/freebies. Do not change without Emmanuel.
PACKS = {
    "weekend_catch_up": {
        "name": "Weekend Catch-Up", "price_kobo": 299900,
        "plain": "3 topics + Fun Zone for the weekend. Small-small, "
                 "catch up before Monday, no long story.",
        "topics": 3, "subjects": 1, "audio": "normal",
        "services": [("study_partners", 3)],  # Fun Zone weekend
        "freebies": [("extra_topic", 1), ("daily_quiz_pass", 1),
                     ("streak_freeze", 1), ("twin_sticker", 1)]},
    "two_subjects_one_plan": {
        "name": "Two Subjects, One Plan", "price_kobo": 999900,
        "plain": "4 topics in each of 2 subjects, mix normal and "
                 "podcast, + Fun Zone for 1 week. Two wahala subjects, "
                 "one plan, sorted.",
        "topics": 8, "subjects": 2, "per_subject": 4, "audio": "mix",
        "services": [("study_partners", 7)],
        "freebies": [("weak_area_report", 1), ("mock_session", 2),
                     ("flashcard_pack", 1), ("parent_progress_note", 1)]},
    "waec_jamb_ready": {
        "name": "WAEC/JAMB Ready", "price_kobo": 1999900,
        "plain": "Exam practice 3 weeks + Fun Zone 3 weeks + 6 podcast "
                 "revision topics. Exam no go surprise you.",
        "topics": 6, "subjects": 2, "audio": "podcast",
        "services": [("waec_test", 21), ("jamb_test", 21),
                     ("study_partners", 21)],
        "freebies": [("exam_timetable", 1), ("mock_session", 4),
                     ("score_card", 1), ("streak_freeze", 3),
                     ("priority_ask_emmanuel", 1)]},
    "holiday_brain_gym": {
        "name": "Holiday Brain Gym", "price_kobo": 799900,
        "plain": "6 topics + Fun Zone 2 weeks. Learn small-small every "
                 "day, brain still dey sharp when school resumes.",
        "topics": 6, "subjects": 2, "audio": "normal",
        "services": [("study_partners", 14)],
        "freebies": [("holiday_study_plan", 1), ("battle_pass", 1),
                     ("twin_outfit", 1), ("completion_badge", 1)]},
    "parent_child_duo": {
        "name": "Parent + Child Duo", "price_kobo": 2499900,
        "plain": "All-Access 4 weeks for your child + Refinery Basic "
                 "for you the parent + weekly parent report. Una dey "
                 "learn together, as family.",
        "topics": 0, "subjects": 0, "audio": "podcast",
        "services": [("all_access", 28)],
        "refinery_basic_parent": True, "weekly_parent_report": True,
        "freebies": [("sibling_fun_taste", 1), ("twin_background", 1),
                     ("side_hustle_share_kit", 1),
                     ("family_progress_card", 1)]},
}


class ComboError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def pack_terms(pack_key):
    pack = PACKS.get(str(pack_key or "").strip().lower())
    if not pack:
        raise ComboError("unknown_pack", "Pick one of the combo offers.")
    return {"pack_key": str(pack_key).strip().lower(), **pack,
            "amount_kobo": pack["price_kobo"], "currency": "NGN",
            "freebie_keys": [{"key": k, "quantity": q}
                             for k, q in pack["freebies"]]}


def catalog():
    """Informal copy for first interface. Prices server-side truth."""
    out = []
    for key in PACKS:
        t = pack_terms(key)
        out.append({
            "pack_key": key, "name": t["name"], "plain": t["plain"],
            "price_naira": t["price_kobo"] // 100,
            "price_label": "₦{:,}".format(t["price_kobo"] // 100),
            "topics": t["topics"], "subjects": t["subjects"],
            "pick_modes": list(PICK_MODES), "max_swaps": MAX_SWAPS,
            "freebies": [k for k, _ in t["freebies"]],
            "freebies_plain": ("Freebies land automatically in your "
                               "My Freebies wallet. We go remind you "
                               "again and again. Dem never expire."),
            "steps": ["Pick your class first.",
                      "Pick your subject(s).",
                      "Pick topics: yourself, smart pick from your "
                      "weak areas, or surprise pick.",
                      "Change 1-2 topics before you start if you like.",
                      "Pay once. Everything opens, freebies land."]})
    return {"title": "Combo offers, pick your own topics",
            "plain": "No need to buy everything. Pick wetin you need, "
                     "freebies follow join, and dem never expire.",
            "packs": out}


def validate_selection(pack_key, class_level, subjects, topic_ids,
                       pick_mode="hand"):
    """Pure validation of shape; DB checks class/subject ownership."""
    t = pack_terms(pack_key)
    if class_level not in CLASSES:
        raise ComboError("bad_class", "Pick your class first: "
                         "JSS1 to SS3.")
    if pick_mode not in PICK_MODES:
        raise ComboError("bad_pick", "Pick hand, smart or surprise.")
    subjects = [str(s).strip().lower() for s in (subjects or []) if s]
    topic_ids = [str(x) for x in (topic_ids or [])]
    if t["topics"]:
        if not 1 <= len(subjects) <= max(1, t["subjects"]):
            raise ComboError("bad_subjects",
                             "Pick up to %d subject(s) for this combo."
                             % t["subjects"])
        if len(topic_ids) != t["topics"] or \
                len(set(topic_ids)) != len(topic_ids):
            raise ComboError("bad_topics",
                             "Pick exactly %d different topics."
                             % t["topics"])
    return {"pack_key": t["pack_key"], "class_level": class_level,
            "subjects": subjects, "topic_ids": topic_ids,
            "pick_mode": pick_mode, "amount_kobo": t["amount_kobo"],
            "freebie_keys": t["freebie_keys"]}


def surprise_pick(pool, count, rng=None):
    """Random inside chosen class+subject pool only (caller filters)."""
    pool = list(dict.fromkeys(pool))
    if len(pool) < count:
        raise ComboError("pool_small", "Not enough topics here yet. "
                         "Try another subject.")
    return (rng or random).sample(pool, count)


def smart_pick(weak_topic_ids, pool, count):
    """Weak areas first, then fill from the same pool. Pure."""
    pool = list(dict.fromkeys(pool))
    chosen = [x for x in dict.fromkeys(weak_topic_ids or [])
              if x in pool][:count]
    for x in pool:
        if len(chosen) >= count:
            break
        if x not in chosen:
            chosen.append(x)
    if len(chosen) < count:
        raise ComboError("pool_small", "Not enough topics here yet.")
    return chosen


def swap_topics(current, swaps, used_topic_ids=()):
    """1-2 swaps before first use only. Pure; returns new list."""
    current = list(current)
    swaps = list(swaps or [])
    if not 1 <= len(swaps) <= MAX_SWAPS:
        raise ComboError("bad_swaps", "You fit change 1 or 2 topics.")
    if set(used_topic_ids or []) & {s.get("out") for s in swaps}:
        raise ComboError("already_used",
                         "That topic don start already, e no fit swap.")
    for s in swaps:
        if s.get("out") not in current or not s.get("in") or \
                s["in"] in current:
            raise ComboError("bad_swaps", "Check the topics to swap.")
        current[current.index(s["out"])] = s["in"]
    return current


def _grant_service(conn, student_id, service, days, source_ref):
    conn.execute(
        """INSERT INTO bundle_entitlements
           (id,student_id,source,source_ref,service_code,starts_at,
            expires_at)
           SELECT gen_random_uuid(),%s,'paystack',%s,%s,
             GREATEST(now(),COALESCE((SELECT MAX(expires_at) FROM
               bundle_entitlements WHERE student_id=%s
               AND expires_at>now()
               AND COALESCE(service_code,'all_access')
                   IN (%s,'all_access')),now())),
             GREATEST(now(),COALESCE((SELECT MAX(expires_at) FROM
               bundle_entitlements WHERE student_id=%s
               AND expires_at>now()
               AND COALESCE(service_code,'all_access')
                   IN (%s,'all_access')),now()))
               + (%s || ' days')::interval
           ON CONFLICT DO NOTHING""",
        (student_id, source_ref, service, student_id, service,
         student_id, service, str(days)))


def fulfil_combo(conn, payment):
    """Inside fulfil_verified_payment transaction. Idempotent via
    combo_purchases.payment_id unique + entitlement conflicts.
    Freebies grant separately via freebies engine (payload keys)."""
    payload = payment.get("provider_payload") or {}
    sel = validate_selection(payload.get("combo_pack_key"),
                             payload.get("class_level"),
                             payload.get("subjects"),
                             payload.get("topic_ids"),
                             payload.get("pick_mode") or "hand")
    t = pack_terms(sel["pack_key"])
    if payment["amount_kobo"] != t["amount_kobo"] or \
            payment.get("currency") != "NGN":
        raise ValueError("Combo order has invalid payment terms")
    # Topics must really belong to chosen class + subjects.
    if sel["topic_ids"]:
        rows = conn.execute(
            """SELECT t.id::text FROM topics t
               JOIN subjects s ON s.id=t.subject_id
               WHERE t.id = ANY(%s::uuid[]) AND t.class_level=%s
                 AND s.slug = ANY(%s) AND t.status='published'""",
            (sel["topic_ids"], sel["class_level"],
             sel["subjects"])).fetchall()
        if len(rows or []) != len(sel["topic_ids"]):
            raise ValueError("Combo topics do not match class/subject")
    import json
    from psycopg.types.json import Jsonb
    row = conn.execute(
        """INSERT INTO combo_purchases
           (student_id,payment_id,pack_key,class_level,subjects,
            topic_ids,pick_mode,swaps_left)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (payment_id) DO NOTHING RETURNING id""",
        (payment["student_id"], payment["id"], sel["pack_key"],
         sel["class_level"], Jsonb(sel["subjects"]),
         Jsonb(sel["topic_ids"]), sel["pick_mode"], MAX_SWAPS)).fetchone()
    if not row:
        return {"pack_key": sel["pack_key"], "replay": True}
    styles = (["normal", "podcast"] * 4) if t["audio"] == "mix" \
        else [t["audio"]] * max(1, len(sel["topic_ids"]))
    for topic_id, style in zip(sel["topic_ids"], styles):
        conn.execute(
            """INSERT INTO entitlements
               (student_id,topic_id,payment_id,grant_reason,audio_style)
               VALUES(%s,%s,%s,'combo',%s)
               ON CONFLICT (student_id,topic_id,payment_id) DO NOTHING""",
            (payment["student_id"], topic_id, payment["id"], style))
    for service, days in t["services"]:
        _grant_service(conn, payment["student_id"], service, days,
                       "%s:combo:%s" % (payment["id"], service))
    if t.get("refinery_basic_parent"):
        # Parent Refinery Basic entitlement path (parents.py owns the
        # parent record; grant recorded for REFINERY to activate).
        conn.execute(
            """INSERT INTO combo_parent_grants
               (student_id,payment_id,plan,weekly_report)
               VALUES(%s,%s,'basic',true)
               ON CONFLICT (payment_id) DO NOTHING""",
            (payment["student_id"], payment["id"]))
    return {"pack_key": sel["pack_key"], "replay": False,
            "topics": len(sel["topic_ids"]),
            "freebies": sel["freebie_keys"]}
