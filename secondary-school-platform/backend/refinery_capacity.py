"""Refinery 100%-capacity process (Emmanuel approved 2027-01-02).

Plain rules:
- No skill is one app alone. Every level is a multi-app bundle and
  ALL bundle links for the paid level are available to the student.
- Basic NGN 9,999 / Advanced NGN 24,999 / Pro NGN 49,999 one-time.
  Basic+Advanced external links are free (NGN 0 total, even 2-4 links).
  Pro adds ONE paid Udemy course inside a fixed cap; the rest stay free.
- Alison and Coursera are removed completely (certificate too costly).
- Every link is labelled Certificate / Badge / Learning only.
- After payment: checklist, welcome + Day1/3/7 + weekly reminders
  (stop when active), module/weekly summaries, certificate countdown,
  proof upload auto-check, Pro locked reserve + receipt auto-check +
  reimbursement queue. REFINERY shows only problems/exceptions.
- Student uses own name/email/account. Never ask password, never log
  in as student, never do coursework/exam. Udemy certificate is a
  certificate of completion, not accredited. No job guarantee.
"""
import hashlib
import re
from datetime import datetime, timedelta, timezone

PLANNING_NGN_PER_USD = 1500
PLAN_AMOUNTS_KOBO = {"basic": 999900, "advanced": 2499900, "pro": 4999900}


def _link(provider, label, url, award):
    return {"provider": provider, "label": label, "url": url,
            "award": award,  # certificate | badge | learning
            "award_label": {"certificate": "Certificate",
                            "badge": "Badge",
                            "learning": "Learning only"}[award],
            "cost_kobo": 0}


BUNDLES = {
 "graphic-design": {
  "apps": ["Design principles", "Photoshop", "Illustrator", "InDesign",
           "Canva", "Figma", "Photopea", "GIMP", "Inkscape", "Affinity"],
  "outline": ["Design thinking and client brief", "Principles, colour, typography",
              "Photo design", "Vector and logo design", "Layout and editorial",
              "Social media design", "Brand identity", "UI graphics",
              "Print production", "Portfolio and client work"],
  "specialisations": ["Brand identity", "Social media", "Print and editorial",
                      "Packaging", "UI design"],
  "basic": [
    _link("Canva", "Canva Graphic Design Essentials",
          "https://www.canva.com/design-school/courses/graphic-design-essentials", "certificate"),
    _link("Adobe", "Adobe Illustrator Graphic Design Foundational Skills",
          "https://www.adobe.com/learn/illustrator/paths/graphic-design-foundational-skills", "learning"),
    _link("Figma", "Figma learning resources",
          "https://help.figma.com/hc/en-us/categories/360002051613", "learning")],
  "advanced": [
    _link("Adobe Express", "Adobe Express learning",
          "https://express.adobe.com/page/AvSoF/", "learning"),
    _link("Figma", "Figma design learning",
          "https://help.figma.com/hc/en-us/sections/23691657321239", "learning")],
  "pro_paid": {"provider": "Udemy", "title": "Graphic Design Masterclass",
    "url": "https://udemy.com/graphic-design-masterclass-everything-you-need-to-know",
    "rating": 91, "cap_usd_cents": 2499},
  "ratings": {"basic": 88, "advanced": 92, "pro": 91}},
 "data-analysis": {
  "apps": ["Excel", "Google Sheets", "Statistics", "SQL", "Python", "Pandas",
           "Power BI", "Tableau", "Data cleaning", "Storytelling"],
  "outline": ["Analyst mindset", "Excel and Sheets", "Statistics", "SQL",
              "Python for analysis", "Visualisation and storytelling",
              "Power BI", "Tableau", "Data collection", "Predictive basics",
              "Industry specialisation", "Portfolio capstone"],
  "specialisations": ["Business/BI", "Marketing", "Finance/operations",
                      "Health/education/research", "Python-focused"],
  "basic": [
    _link("Cisco", "Cisco Data Analytics Essentials",
          "https://www.netacad.com/courses/data-analytics-essentials", "badge"),
    _link("HP LIFE", "HP LIFE Data Science and Analytics",
          "https://www.life-global.org/course/344-course", "certificate")],
  "advanced": [
    _link("Kaggle", "Kaggle Learn: Python, Pandas, SQL, Cleaning, Visualisation",
          "https://www.kaggle.com/learn", "certificate"),
    _link("Microsoft", "Microsoft Learn Power BI path (badge/trophy)",
          "https://learn.microsoft.com/en-us/training/paths/prepare-data-power-bi", "badge")],
  "pro_paid": {"provider": "Udemy", "title": "Data Analytics Masters 2026",
    "url": "https://www.udemy.com/course/data-analytics-masters-basics-to-advanced/",
    "rating": 89, "cap_usd_cents": 1699},
  "ratings": {"basic": 90, "advanced": 94, "pro": 89}},
 "video-editing": {
  "apps": ["Premiere Pro", "DaVinci Resolve", "CapCut", "After Effects",
           "Filmora", "Sound", "Colour", "Captions", "Motion graphics"],
  "outline": ["Storytelling", "Pre-production", "Lighting and sound",
              "Technical foundations", "Editing grammar", "Premiere Pro",
              "DaVinci Resolve", "CapCut", "After Effects", "Sound design",
              "Captions and delivery", "Showreel and client work"],
  "specialisations": ["Short-form", "YouTube/education", "Wedding/events",
                      "Corporate/ads", "Colour grading", "Motion graphics"],
  "basic": [
    _link("Blackmagic", "Blackmagic DaVinci Resolve training (exam certificate)",
          "https://www.blackmagicdesign.com/products/davinciresolve/training", "certificate"),
    _link("CapCut", "CapCut video editing classes",
          "https://www.capcut.com/resource/best-video-editing-classes", "learning")],
  "advanced": [
    _link("CapCut", "Premiere Pro tutorial resources",
          "https://www.capcut.com/resource/adobe-premiere-pro-tutorial", "learning")],
  "pro_paid": {"provider": "Udemy", "title": "Complete Video Editing Bootcamp",
    "url": "https://www.udemy.com/course/the-complete-video-editing-bootcamp-from-beginning-to-expert/",
    "rating": 84, "cap_usd_cents": 1299},
  "ratings": {"basic": 87, "advanced": 90, "pro": 84}},
 "virtual-assistance": {
  "apps": ["Gmail", "Calendar", "Docs/Sheets/Drive", "Word/Excel", "Trello",
           "Asana", "Notion", "HubSpot", "Salesforce", "Zoho", "Zendesk",
           "Canva", "Mailchimp", "Brevo", "ChatGPT/Claude/Gemini"],
  "outline": ["Remote professionalism", "Email and calendar", "Documents",
              "Research and data entry", "Project management", "CRM",
              "Customer support", "Social media support", "Email marketing",
              "Bookkeeping basics", "AI productivity", "Client capstone"],
  "specialisations": ["Executive VA", "Customer support", "Marketing/social",
                      "Operations/projects", "Real estate/e-commerce"],
  "basic": [
    _link("Google", "Google Workspace user training",
          "https://support.google.com/a/users/answer/9282973", "learning"),
    _link("HubSpot", "HubSpot Digital Marketing (certificate, expires)",
          "https://academy.hubspot.com/courses/digital-marketing?obref=obinsite", "certificate")],
  "advanced": [
    _link("HubSpot", "HubSpot Social Media Marketing (certificate, expires)",
          "https://academy.hubspot.com/courses/social-media", "certificate"),
    _link("HubSpot", "HubSpot Content Marketing (certificate, expires)",
          "https://academy.hubspot.com/courses/content-marketing", "certificate")],
  "pro_paid": {"provider": "Udemy", "title": "AI Skills for Virtual Assistants",
    "url": "https://www.udemy.com/course/virtual-assistants/",
    "rating": 82, "cap_usd_cents": 1299},
  "ratings": {"basic": 89, "advanced": 92, "pro": 82}},
 "ai-automation": {
  "apps": ["ChatGPT", "Claude", "Gemini", "Zapier", "Make", "n8n", "APIs",
           "Webhooks", "Airtable", "Sheets", "CRM", "WhatsApp", "Telegram"],
  "outline": ["AI foundations", "Prompting", "Workflow mapping", "Business tools",
              "Zapier", "Make", "n8n", "APIs and webhooks", "AI agents",
              "RAG knowledge", "Chat/voice automation", "Security and client work"],
  "specialisations": ["Leads/CRM", "Support chatbot", "Content/social",
                      "Operations/admin", "Education/business", "Voice agent"],
  "basic": [
    _link("Zapier", "Zapier Academy (certificate)",
          "https://learn.zapier.com", "certificate"),
    _link("Make", "Make Academy (badge)",
          "https://academy.make.com", "badge")],
  "advanced": [
    _link("n8n", "n8n Academy (certificate and badge)",
          "https://learn.n8n.io", "certificate")],
  "pro_paid": {"provider": "Udemy",
    "title": "AI Automation: Build LLM Apps and AI Agents with n8n and APIs",
    "url": "https://www.udemy.com/course/ai-automation-build-llm-apps-ai-agents-with-n8n-apis/",
    "rating": 91, "cap_usd_cents": 1499},
  "ratings": {"basic": 90, "advanced": 93, "pro": 91}},
}

AUTOMATED_HELPS = [
 "Welcome email with first lesson, links, study plan, certificate target",
 "Return reminders Day 1, Day 3, Day 7, then weekly; stop when active",
 "Summary after each module: learned, score, weak area, next lesson",
 "Weekly progress summary to student (and paying parent)",
 "Certificate countdown: lessons, projects and proof still needed",
 "Streaks, badges, community and Ask Emmanuel Wednesdays 7-8pm",
 "Portfolio task, CV/LinkedIn wording, client outreach, interview practice",
 "Fun Zone taste and Side Hustle 10% information",
]


def cap_kobo(skill):
    return BUNDLES[skill]["pro_paid"]["cap_usd_cents"] * PLANNING_NGN_PER_USD


def paystack_fee_kobo(amount_kobo):
    return min(200000, round(amount_kobo * 0.015) + 10000)


def money_split(plan, skill):
    amount = PLAN_AMOUNTS_KOBO[plan]
    fee = paystack_fee_kobo(amount)
    reserve = cap_kobo(skill) if plan == "pro" else 0
    return {"amount_kobo": amount, "fee_kobo": fee, "reserve_kobo": reserve,
            "gain_kobo": amount - fee - reserve,
            "external_cost_kobo": reserve}


def bundle_for(skill, plan):
    """All links for the paid level. Free links total NGN 0."""
    b = BUNDLES[skill]
    links = list(b["basic"])
    if plan in ("advanced", "pro"):
        links += b["advanced"]
    seen, unique = set(), []
    for link in links:
        if link["url"] not in seen:
            seen.add(link["url"]); unique.append(dict(link))
    paid = None
    if plan == "pro":
        paid = dict(b["pro_paid"], award="certificate",
                    award_label="Certificate of completion (not accredited)",
                    cap_kobo=cap_kobo(skill),
                    label=b["pro_paid"]["title"])
    return {"skill": skill, "plan": plan, "apps": b["apps"],
            "outline": b["outline"], "specialisations": b["specialisations"],
            "rating": b["ratings"][plan], "links": unique, "paid_course": paid,
            "free_links_total_kobo": 0, "money": money_split(plan, skill),
            "automated_helps": AUTOMATED_HELPS,
            "honest_note": ("A free provider may give its own "
                            "certificate/badge where marked."
                            if plan == "basic" else
                            "External awards marked Certificate/Badge, "
                            "plus portfolio proof, completion record "
                            "and CV help.")}


def checklist_items(skill, plan):
    items = [{"key": "account:%s" % l["provider"].lower().replace(" ", "-"),
              "label": "Create your own %s account (your name and email)" % l["provider"]}
             for l in bundle_for(skill, plan)["links"]]
    items += [
        {"key": "first-lesson", "label": "Finish your first Think Tank lesson"},
        {"key": "specialisation", "label": "Choose your specialisation"},
        {"key": "portfolio", "label": "Start your portfolio project"},
        {"key": "proof", "label": "Upload certificate/badge proof when done"}]
    if plan == "pro":
        items.insert(0, {"key": "udemy-account",
                         "label": "Create your own Udemy account; buy only when "
                                  "Think Tank says the price is inside the cap, "
                                  "then upload the receipt"})
    # de-dupe providers (e.g. HubSpot twice)
    seen, out = set(), []
    for i in items:
        if i["key"] not in seen:
            seen.add(i["key"]); out.append(i)
    return out


def reminder_plan(start, last_active=None, weeks=8):
    """Day1/3/7 then weekly. A reminder is skipped if student was
    active on/after its due time (reminders stop when active)."""
    plan = [("day1", start + timedelta(days=1)),
            ("day3", start + timedelta(days=3)),
            ("day7", start + timedelta(days=7))]
    plan += [("week%d" % w, start + timedelta(days=7 * w))
             for w in range(2, weeks + 1)]
    return [{"kind": k, "due_at": d,
             "status": "skipped_active" if last_active and start < last_active <= d
             else "queued"} for k, d in plan]


def certificate_countdown(completed, total, proofs_done, proofs_needed):
    return {"lessons_left": max(0, total - completed),
            "proofs_left": max(0, proofs_needed - proofs_done),
            "percent": round(100 * completed / total) if total else 0}


def _norm(s):
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower()).strip()


def validate_receipt(skill, *, student_name, student_email, receipt_name,
                     receipt_email, course_url, amount_kobo, purchased_at,
                     paid_at, receipt_text, seen_hashes=()):
    """Auto-check a Pro Udemy receipt. Returns status + failed checks.
    All pass -> auto_approved (reimburse from locked reserve).
    Any fail -> needs_review (Emmanuel sees only the exception)."""
    checks = {}
    checks["name_matches"] = _norm(student_name) == _norm(receipt_name) and bool(_norm(receipt_name))
    checks["email_matches"] = str(student_email or "").lower() == str(receipt_email or "").lower() and "@" in str(receipt_email or "")
    checks["approved_course"] = str(course_url or "").rstrip("/") == BUNDLES[skill]["pro_paid"]["url"].rstrip("/")
    checks["inside_cap"] = 0 < int(amount_kobo or 0) <= cap_kobo(skill)
    checks["after_payment"] = bool(purchased_at and paid_at and purchased_at >= paid_at)
    digest = hashlib.sha256(str(receipt_text or "").encode()).hexdigest()
    checks["not_duplicate"] = bool(receipt_text) and digest not in set(seen_hashes)
    failed = [k for k, v in checks.items() if not v]
    return {"status": "auto_approved" if not failed else "needs_review",
            "checks": checks, "failed": failed, "receipt_hash": digest,
            "reimburse_kobo": int(amount_kobo or 0) if not failed else 0}


def validate_proof(skill, *, student_name, proof_name, url, seen_urls=()):
    checks = {"name_matches": _norm(student_name) == _norm(proof_name) and bool(_norm(proof_name)),
              "https_url": str(url or "").startswith("https://"),
              "not_duplicate": str(url or "") not in set(seen_urls)}
    failed = [k for k, v in checks.items() if not v]
    return {"status": "auto_verified" if not failed else "needs_review",
            "checks": checks, "failed": failed}


def price_inside_cap(skill, price_usd_cents):
    return 0 < int(price_usd_cents or 0) <= BUNDLES[skill]["pro_paid"]["cap_usd_cents"]


# --- DB layer (migration 053). All idempotent; honest queued status. ---

def _db():
    from database import connection
    return connection


def ensure_enrollment_conn(conn, student_id, skill, plan, payment_ref,
                           to_email=None, now=None):
    """Called inside payment fulfilment (savepoint-guarded by caller)
    and lazily from the dashboard for older entitlements."""
    now = now or datetime.now(timezone.utc)
    split = money_split(plan, skill)
    row = conn.execute(
        "INSERT INTO refinery_enrollments(student_id,skill,plan,payment_ref,"
        "amount_kobo,fee_kobo,reserve_kobo,gain_kobo,last_active_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (payment_ref) DO UPDATE SET payment_ref=EXCLUDED.payment_ref "
        "RETURNING id, created_at",
        (student_id, skill, plan, str(payment_ref), split["amount_kobo"],
         split["fee_kobo"], split["reserve_kobo"], split["gain_kobo"], now)
    ).fetchone()
    eid = row["id"]
    for item in checklist_items(skill, plan):
        conn.execute(
            "INSERT INTO refinery_checklist(enrollment_id,item_key,label) "
            "VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (eid, item["key"], item["label"]))
    start = row["created_at"] or now
    for r in reminder_plan(start):
        conn.execute(
            "INSERT INTO refinery_reminders(enrollment_id,kind,due_at,status) "
            "VALUES (%s,%s,%s,'queued') ON CONFLICT DO NOTHING",
            (eid, r["kind"], r["due_at"]))
    if to_email:
        conn.execute(
            "INSERT INTO refinery_helps(student_id,to_email,kind,subject,body,"
            "dedupe_key) VALUES (%s,%s,'welcome',%s,%s,%s) "
            "ON CONFLICT (dedupe_key) DO NOTHING",
            (student_id, to_email,
             "Welcome to Think Tank Refinery - %s %s" % (skill, plan.title()),
             "Your bundle links, checklist, study plan and certificate "
             "countdown are in your Refinery dashboard. Never share your "
             "password with anybody.", "welcome:%s" % payment_ref))
    return eid


def dashboard(student_id, entitlements, completed):
    """Student view: bundle, checklist, countdown, reserve, helps."""
    from refinery_skills import level_lesson_ids
    out = []
    try:
        with _db()() as conn:
            rows = conn.execute(
                "SELECT * FROM refinery_enrollments WHERE student_id=%s "
                "ORDER BY created_at", (student_id,)).fetchall()
            for row in rows:
                row = dict(row)
                checks = conn.execute(
                    "SELECT item_key,label,done_at FROM refinery_checklist "
                    "WHERE enrollment_id=%s ORDER BY item_key",
                    (row["id"],)).fetchall()
                proofs = conn.execute(
                    "SELECT count(*) c FROM refinery_proofs WHERE "
                    "student_id=%s AND skill=%s AND status='auto_verified'",
                    (student_id, row["skill"])).fetchone()["c"]
                receipt = conn.execute(
                    "SELECT status,amount_kobo FROM refinery_receipts WHERE "
                    "enrollment_id=%s", (row["id"],)).fetchone()
                total = len(level_lesson_ids(row["skill"], row["plan"])) \
                    if row["plan"] != "basic" else \
                    len(level_lesson_ids(row["skill"], "basic"))
                done = len([c for c in completed
                            if c.startswith(row["skill"] + ":")])
                bundle = bundle_for(row["skill"], row["plan"])
                needed = len([l for l in bundle["links"]
                              if l["award"] in ("certificate", "badge")])
                out.append({
                    "enrollment_id": str(row["id"]), "skill": row["skill"],
                    "plan": row["plan"], "bundle": bundle,
                    "checklist": [{"key": c["item_key"], "label": c["label"],
                                   "done": c["done_at"] is not None}
                                  for c in checks],
                    "countdown": certificate_countdown(done, total, proofs, needed),
                    "reserve_kobo": row["reserve_kobo"],
                    "receipt_status": dict(receipt)["status"] if receipt else None,
                    "specialisation": row.get("specialisation")})
    except Exception:
        return {"enrollments": [], "status": "setup_pending",
                "note": "Refinery process tables are being prepared."}
    return {"enrollments": out, "status": "ready"}


def tick_checklist(student_id, enrollment_id, item_key, done=True):
    with _db()() as conn:
        row = conn.execute(
            "UPDATE refinery_checklist c SET done_at=%s FROM "
            "refinery_enrollments e WHERE c.enrollment_id=e.id AND "
            "e.id=%s AND e.student_id=%s AND c.item_key=%s RETURNING c.item_key",
            (datetime.now(timezone.utc) if done else None,
             enrollment_id, student_id, item_key)).fetchone()
        conn.execute(
            "UPDATE refinery_enrollments SET last_active_at=now() "
            "WHERE id=%s AND student_id=%s", (enrollment_id, student_id))
    return {"ok": bool(row), "item": item_key, "done": done}


def submit_proof(student_id, skill, student_name, proof_name, url, provider):
    with _db()() as conn:
        seen = [r["url"] for r in conn.execute(
            "SELECT url FROM refinery_proofs WHERE student_id=%s",
            (student_id,)).fetchall()]
        result = validate_proof(skill, student_name=student_name,
                                proof_name=proof_name, url=url, seen_urls=seen)
        conn.execute(
            "INSERT INTO refinery_proofs(student_id,skill,provider,url,status) "
            "VALUES (%s,%s,%s,%s,%s)",
            (student_id, skill, provider, url, result["status"]))
    return result


def submit_receipt(student_id, enrollment_id, student_name, student_email, data):
    with _db()() as conn:
        enr = conn.execute(
            "SELECT * FROM refinery_enrollments WHERE id=%s AND student_id=%s "
            "AND plan='pro'", (enrollment_id, student_id)).fetchone()
        if not enr:
            return {"status": "not_found", "failed": ["pro_enrollment"]}
        seen = [r["receipt_hash"] for r in conn.execute(
            "SELECT receipt_hash FROM refinery_receipts").fetchall()]
        purchased = data.get("purchased_at")
        if isinstance(purchased, str):
            purchased = datetime.fromisoformat(purchased.replace("Z", "+00:00"))
        result = validate_receipt(
            enr["skill"], student_name=student_name,
            student_email=student_email, receipt_name=data.get("receipt_name"),
            receipt_email=data.get("receipt_email"),
            course_url=data.get("course_url"),
            amount_kobo=data.get("amount_kobo"), purchased_at=purchased,
            paid_at=enr["created_at"], receipt_text=data.get("receipt_text"),
            seen_hashes=seen)
        conn.execute(
            "INSERT INTO refinery_receipts(enrollment_id,student_id,course_url,"
            "amount_kobo,receipt_hash,status) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (enrollment_id) DO UPDATE SET status=EXCLUDED.status,"
            "amount_kobo=EXCLUDED.amount_kobo,receipt_hash=EXCLUDED.receipt_hash",
            (enrollment_id, student_id, data.get("course_url"),
             int(data.get("amount_kobo") or 0), result["receipt_hash"],
             result["status"]))
    return result


def queue_due_helps(now=None):
    """Queue due reminders/summaries; skip when student active since due.
    Returns counts. Sending stays with the Brevo/outbox worker; rows are
    honestly 'queued', never faked sent."""
    now = now or datetime.now(timezone.utc)
    queued = skipped = 0
    with _db()() as conn:
        rows = conn.execute(
            "SELECT r.id,r.kind,e.student_id,e.skill,e.plan,e.last_active_at,"
            "s.email FROM refinery_reminders r JOIN refinery_enrollments e "
            "ON e.id=r.enrollment_id JOIN students s ON s.id=e.student_id "
            "WHERE r.status='queued' AND r.due_at<=%s", (now,)).fetchall()
        for r in rows:
            if r["last_active_at"] and r["last_active_at"] >= now - timedelta(days=2):
                conn.execute("UPDATE refinery_reminders SET status='skipped_active' "
                             "WHERE id=%s", (r["id"],)); skipped += 1; continue
            conn.execute(
                "INSERT INTO refinery_helps(student_id,to_email,kind,subject,"
                "body,dedupe_key) VALUES (%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (dedupe_key) DO NOTHING",
                (r["student_id"], r["email"], "reminder_" + r["kind"],
                 "Your Refinery %s lesson is waiting" % r["skill"],
                 "Come back to your %s %s course. Your next lesson, summary "
                 "and certificate countdown are in Refinery."
                 % (r["skill"], r["plan"]), "reminder:%s" % r["id"]))
            conn.execute("UPDATE refinery_reminders SET status='queued_email' "
                         "WHERE id=%s", (r["id"],)); queued += 1
    return {"queued": queued, "skipped_active": skipped}


def admin_problems():
    """REFINERY shows only problems: receipts/proofs needing review,
    price above cap, overdue helps."""
    with _db()() as conn:
        receipts = [dict(r) for r in conn.execute(
            "SELECT id,enrollment_id,student_id,amount_kobo,status,created_at "
            "FROM refinery_receipts WHERE status IN "
            "('needs_review','auto_approved') ORDER BY created_at").fetchall()]
        proofs = [dict(r) for r in conn.execute(
            "SELECT id,student_id,skill,provider,url,status,created_at "
            "FROM refinery_proofs WHERE status='needs_review' "
            "ORDER BY created_at").fetchall()]
        enrollments = conn.execute(
            "SELECT plan,count(*) c,sum(reserve_kobo) reserve,"
            "sum(gain_kobo) gain FROM refinery_enrollments GROUP BY plan"
        ).fetchall()
    for r in receipts + proofs:
        for k, v in list(r.items()):
            if hasattr(v, "isoformat"):
                r[k] = v.isoformat()
            elif k in ("id", "enrollment_id", "student_id"):
                r[k] = str(v)
    return {"receipts_to_act": receipts, "proofs_to_review": proofs,
            "enrollments_by_plan": [dict(r) for r in enrollments],
            "caps": {s: {"cap_usd_cents": BUNDLES[s]["pro_paid"]["cap_usd_cents"],
                         "cap_kobo": cap_kobo(s)} for s in BUNDLES}}


def admin_decide_receipt(receipt_id, action):
    status = {"approve": "auto_approved", "paid": "paid",
              "reject": "rejected"}.get(action)
    if not status:
        return {"ok": False}
    with _db()() as conn:
        row = conn.execute(
            "UPDATE refinery_receipts SET status=%s WHERE id=%s RETURNING id",
            (status, receipt_id)).fetchone()
    return {"ok": bool(row), "status": status}
