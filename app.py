"""Telegram subscription bot with verified Paystack payments.

Students: choose PSB Year 1-4 package, pay, status, join links, receipts, help, self-service payment check.
Admin: stats, members, expiring, find, grant, revoke, broadcast, export, backup.
Safety: signature-checked webhooks, double verification, duplicate protection,
self-healing reconcile, abandoned-checkout nudges, optional gatekeeper.
"""
import os, io, csv, html, hmac, hashlib, json, re, sqlite3, threading, time, uuid, traceback, random
from collections import deque
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, request, abort, jsonify, Response

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Africa/Lagos")
except Exception:
    TZ = timezone(timedelta(hours=1))

# ======================= Settings (Railway Variables) =======================
BOT_TOKEN = os.environ["BOT_TOKEN"]
PAYSTACK_SECRET = os.environ["PAYSTACK_SECRET_KEY"]
GROUP_ID = os.environ.get("GROUP_ID", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
TG_SECRET = os.environ.get("TG_WEBHOOK_SECRET", "change-me")
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x}
GRACE_DAYS = int(os.environ.get("GRACE_DAYS", "5"))
REMIND_DAYS = int(os.environ.get("REMIND_DAYS", "5"))
def _legacy_price(value, legacy, new):
    # 2026-12-28 psychological pricing: a Railway variable still holding
    # the old round price is treated as the new price, so display and
    # the Paystack charge always match.
    return new if value == legacy else value


PRICE_NAIRA = _legacy_price(int(os.environ.get("PRICE_NAIRA", "4999")), 5000, 4999)
PLAN_DAYS = int(os.environ.get("PLAN_DAYS", "30"))
BUSINESS = os.environ.get("BUSINESS_NAME", "PSB Tutorials Years 1-4")
if BUSINESS.strip().lower() in ("year 1 tutorials","year one tutorials","online telegram tutorials"):
    BUSINESS = "PSB Tutorials Years 1-4"  # legacy name, owner correction 2026-12-30
SUPPORT = os.environ.get("SUPPORT_CONTACT", "@JephterEmmanuel").strip()
if SUPPORT.startswith("t.me/"):
    SUPPORT = "https://" + SUPPORT
SUPPORT_URL = ("https://t.me/" + SUPPORT[1:]) if SUPPORT.startswith("@") else (SUPPORT if SUPPORT.startswith("http") else "")
GATEKEEPER = os.environ.get("GATEKEEPER", "off").strip().lower() == "on"
# Spam protection for the 4 level groups (links / vulgar words / flooding).
SPAM_PROTECTION = os.environ.get("SPAM_PROTECTION", "on").strip().lower() in ("on", "true", "1", "yes")
FLOOD_LIMIT = int(os.environ.get("FLOOD_LIMIT", "3"))          # >3 messages ...
FLOOD_WINDOW = int(os.environ.get("FLOOD_WINDOW", "10"))       # ... within 10 seconds
REPEAT_LIMIT = int(os.environ.get("REPEAT_LIMIT", "3"))        # same text 3x ...
REPEAT_WINDOW = int(os.environ.get("REPEAT_WINDOW", "60"))     # ... within 60 seconds
STRIKES_PER_MUTE = int(os.environ.get("STRIKES_PER_MUTE", "3"))
MUTE_HOURS_FIRST = int(os.environ.get("MUTE_HOURS_FIRST", "1"))
MUTE_HOURS_REPEAT = int(os.environ.get("MUTE_HOURS_REPEAT", "24"))
WARN_THROTTLE = int(os.environ.get("WARN_THROTTLE", "20"))     # seconds between warnings per user
SUMMARY_HOUR = int(os.environ.get("SUMMARY_HOUR", "8"))
DB_PATH = os.environ.get("DB_PATH", "/data/subs.db")
AMOUNT_KOBO = PRICE_NAIRA * 100


def _env_int(name, default):
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return int(default)


def _pkg(level):
    """Package config for a PSB level. Year 1 falls back to the legacy
    GROUP_ID / CHANNEL_ID / PRICE_NAIRA / PLAN_DAYS variables."""
    group = os.environ.get(f"GROUP_ID_Y{level}", "").strip()
    channel = os.environ.get(f"CHANNEL_ID_Y{level}", "").strip()
    if level == 1:
        group = group or GROUP_ID
        channel = channel or CHANNEL_ID
    price = _legacy_price(_env_int(f"PRICE_NAIRA_Y{level}", PRICE_NAIRA), 5000, 4999)
    days = _env_int(f"PLAN_DAYS_Y{level}", PLAN_DAYS)
    return {"level": level, "name": f"Year {level}", "group_id": group,
            "channel_id": channel, "price": price, "days": days,
            "amount_kobo": price * 100}


PACKAGES = {level: _pkg(level) for level in (1, 2, 3, 4)}
# Fun Zone is package level 5 internally, BOT-ONLY (owner 2026-12-29:
# no Fun Zone group/topic - it lives inside the private bot chat).
FUNZONE_LEVEL = 5
PRICE_FUNZONE = _legacy_price(_env_int("PRICE_FUNZONE", 2999), 3000, 2999)
DAYS_FUNZONE = _env_int("DAYS_FUNZONE", 30)
# Semester: NGN 12,999 for 3 months (owner choice 2026-12-28), vs
# NGN 14,997 paying monthly - a saving of NGN 1,998. Legacy env values
# (15000/14999) are treated as the new price so display = charge.
PRICE_SEMESTER = _legacy_price(_legacy_price(
    _env_int("PRICE_SEMESTER", 12999), 15000, 12999), 14999, 12999)
# Semester is THREE MONTHS (owner correction 2026-12-28): display in
# months only, never days. Internal grant length is 3 months.
DAYS_SEMESTER = _legacy_price(_env_int("DAYS_SEMESTER", 90), 120, 90)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip()
AI_DAILY_LIMIT = _env_int("AI_DAILY_LIMIT", 20)
EXPORT_TOKEN = os.environ.get("EXPORT_TOKEN", "").strip()  # Juno Drive/Gmail export; unset = endpoint 404
# First-interface explainer (owner-approved 2026-12-30): video FIRST on a
# student's first /start, before explanation text and any payment ask.
# file_id env wins; else DB meta cache; else bot downloads the hosted
# video once, uploads to Telegram, and caches the returned file_id.
EXPLAINER_VIDEO_FILE_ID = os.environ.get("EXPLAINER_VIDEO_FILE_ID", "").strip()
EXPLAINER_VIDEO_URL = os.environ.get("EXPLAINER_VIDEO_URL",
    "https://drive.google.com/uc?export=download&id=1FgXHNza11BR2FAEbSZGV4GLQLZL8jXa-").strip()
EXPLAINER_CAPTION = ("Welcome, family. Before payment, see everything: Years 1-4, both semesters, "
    "theory and practicals, audio, notes, video aids, community topics, materials channel, "
    "Fun Zone, Free Demo Access, Offers 1-8, Side Hustle, streaks, safety, profile and support. "
    "Payment comes last.")
CRASH_LEVEL=6; PRACTICAL_LEVEL=7; SIWES_LEVEL=8
PRICE_CRASH=_env_int("PRICE_CRASH",2999); PRICE_PRACTICAL=_env_int("PRICE_PRACTICAL",1999)
PRICE_SIWES=_env_int("PRICE_SIWES",4999); PRICE_BUNDLE=_env_int("PRICE_BUNDLE",6999)
BOT_ONLY_LEVELS=(5,6,7,8)
PACKAGES[FUNZONE_LEVEL] = {"level": 5, "name": "Fun Zone",
    "group_id": "", "channel_id": "",  # bot-only: never invite/post/remove in a group
    "price": PRICE_FUNZONE, "days": DAYS_FUNZONE, "amount_kobo": PRICE_FUNZONE * 100}
for _lvl,_name,_price,_days in ((6,"Exam Crash Pass",PRICE_CRASH,7),(7,"Practical Mastery",PRICE_PRACTICAL,30),(8,"SIWES/Project Support",PRICE_SIWES,30)):
    PACKAGES[_lvl]={"level":_lvl,"name":_name,"group_id":"","channel_id":"","price":_price,"days":_days,"amount_kobo":_price*100}
# Combo-pack freebie engine (owner 2026-12-31): generic, ready for packs
# Emmanuel approves later. NO live combo packs/prices yet and Offers is
# unchanged. A future pack is added here keyed by its plan name (or
# "level:plan"), e.g. {"name": "...", "freebies": [{"type": "...",
# "title": "..."}]}; after a VERIFIED payment for that plan the listed
# freebies are granted automatically into the student's My Freebies
# wallet. Freebies never expire.
# Approved combo offers (Emmanuel, 2026-12-31): exact packs/prices/freebies
# from combo-offers-fresh-2026-12-31.md (PSB section). Server-priced here;
# the student never sets the amount. Written SIWES; spoken pronunciation Sewes (see-wess).
COMBO_PACKS = {
 "combo_carryover": {"name": "Carryover Clearance", "price": 5999, "days": 30,
   "brief": "For students wey carryover dey worry: 1 month of your full level (audio, notes, video aids, community, materials channel) focused on your carryover courses, plus Fun Zone drilling for 1 month. Pick your carryover courses by hand, smart pick or surprise.",
   "freebies": [{"type":"carryover_study_plan","title":"Carryover study plan"},
                {"type":"mock_exam_x2","title":"2 free mock exams"},
                {"type":"viva_drills","title":"Free viva drills"},
                {"type":"revision_checklist","title":"Revision checklist"}]},
 "combo_lab": {"name": "Lab Report Saver", "price": 3499, "days": 30,
   "brief": "For practical marks: Practical Mastery for 1 month - report templates, sample data, calculations and viva answers step by step, so your lab report no go leak marks again.",
   "freebies": [{"type":"viva_drills_x2","title":"2 free viva drills"},
                {"type":"revision_checklist","title":"Revision checklist"},
                {"type":"offline_taste","title":"Offline pack taste"},
                {"type":"lab_badge","title":"Lab Report Saver badge"}]},
 "combo_padi": {"name": "Read With Your Padi", "price": 11999, "days": 30,
   "brief": "For two students together: each person gets 1 month of their own level plus Fun Zone for both. Una read, drill and battle together - reading alone fit tire person, carry your padi join.",
   "freebies": [{"type":"study_partner_plan","title":"Study-partner plan"},
                {"type":"battle_pass","title":"Battle pass"},
                {"type":"flashcards","title":"Free flashcards"},
                {"type":"score_card","title":"Score card"}]},
 "combo_sewes": {"name": "SIWES/Project Buddy", "price": 9999, "days": 60,
   "brief": "For Years 3-4: SIWES/Project support for 2 months (logbook, report, seminar, defence and project guidance) plus Fun Zone for 2 months to keep drilling while you work.",
   "freebies": [{"type":"project_checklist","title":"Project checklist"},
                {"type":"cv_clinic_taste","title":"CV clinic taste"},
                {"type":"viva_drills","title":"Free viva drills"},
                {"type":"certificate_showcase","title":"Certificate showcase"}]},
 "combo_firstclass": {"name": "First Class Journey", "price": 24999, "days": 90,
   "brief": "For serious semester: your full level for 3 months plus Fun Zone for 3 months plus a personal study plan. Lessons plus drilling plus plan - first class no be luck, na system.",
   "freebies": [{"type":"mock_exam_x4","title":"4 free mock exams"},
                {"type":"practical_templates","title":"Practical templates"},
                {"type":"ai_tutor_extra","title":"AI Tutor extra questions"},
                {"type":"certificate_taste","title":"Certificate taste"},
                {"type":"side_hustle_kit","title":"Side Hustle kit"}]},
}
COMBO_ORDER = ["combo_carryover","combo_lab","combo_padi","combo_sewes","combo_firstclass"]
# Course codes per year for hand/smart/surprise picks (real course maps).
COMBO_COURSES = {
 1: "BIO101 BIO102 BIO103 BIO107 BIO108 BOT105 CHM101 CHM102 CHM107 CHM108 CHM132 CSC101 CSC107 GLY101 MTH101 MTH102 PHY101 PHY102 PHY107 PHY108".split(),
 2: "ANAT213 BCH201 BCH211 BIO201 CHM203 DEV204 FSB201 GEN211 MCB201 MOL206 MOR202 PHYS208 PRAC214 PSB201 PSB202 PSB203 PSB204 PSB205 PSB207 RES210 SEED212 SOIL201 STAT264 SUP201 SUP211 TAX212 TECH212 ZLY201".split(),
 3: "ANAT323 BIOT307 BRYO327 ECOL301 GEN301 HORT303 ITREP396 ITSEM398 MYC300 PHYCO308 PHYS304 PRAC314 SIWES311 STAT305 STOR306 SYST303 WEED307".split(),
 4: "ANAT403 AQUA418 BIOREM421 BIOS413 BIOT404 BREED401 CONS406 CONS410 CYTO411 ECON402 ECON408 EMB414 ENT415 ENTP400 ENVB413 ENVP417 ENVPHYS410 ETHNO416 EVOL409 FIELD403 GENO420 GROW415 LIMN407 MOL411 MOL417 MYC405 PALEO412 PATH401 POPECO402 POPECO404 PRAC414 PRAC424 PROJ412 REPRO413 SEM403 SEM409 SOIL402 TCUL400 VEG408 VIRO414".split(),
}


def package(level):
    try:
        level = int(level)
    except (TypeError, ValueError):
        level = 1
    return PACKAGES.get(level, PACKAGES[1])


def level_of(row, default=1):
    try:
        return int(row["level"])
    except Exception:
        return default

TG = f"https://api.telegram.org/bot{BOT_TOKEN}"
PS = "https://api.paystack.co"
BOT_USERNAME = ""
app = Flask(__name__)
lock = threading.Lock()

try:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
except Exception:
    DB_PATH = "subs.db"


# ============================== Database ==============================
def db(sql, args=(), fetch=None):
    with lock:
        con = sqlite3.connect(DB_PATH)
        con.row_factory = sqlite3.Row
        try:
            cur = con.execute(sql, args)
            out = cur.fetchall() if fetch == "all" else cur.fetchone() if fetch == "one" else cur.rowcount
            con.commit()
            return out
        finally:
            con.close()


def audit(actor, action, target=None, detail=""):
    try:
        db("INSERT INTO audit_log (actor,action,target,detail,created) VALUES (?,?,?,?,?)",
           (actor, action, target, str(detail)[:500], now().isoformat()))
    except Exception:
        pass

for _ddl in (
    "CREATE TABLE IF NOT EXISTS subs (tg_id INTEGER, level INTEGER DEFAULT 1, email TEXT, expiry TEXT, last_reminded TEXT, removed INTEGER DEFAULT 0, PRIMARY KEY (tg_id, level))",
    "CREATE TABLE IF NOT EXISTS refs (ref TEXT PRIMARY KEY, tg_id INTEGER, email TEXT, processed INTEGER DEFAULT 0, created TEXT, nudged INTEGER DEFAULT 0, level INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)",
    "CREATE TABLE IF NOT EXISTS emails (tg_id INTEGER PRIMARY KEY, email TEXT)",
    "CREATE TABLE IF NOT EXISTS users (tg_id INTEGER PRIMARY KEY, first_name TEXT, username TEXT, joined TEXT, blocked INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS payments (ref TEXT PRIMARY KEY, tg_id INTEGER, email TEXT, amount INTEGER, channel TEXT, paid_at TEXT, level INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS strikes (tg_id INTEGER, chat_id INTEGER, strikes INTEGER DEFAULT 0, mutes INTEGER DEFAULT 0, last_violation TEXT, muted_until INTEGER DEFAULT 0, PRIMARY KEY (tg_id, chat_id))",
    "CREATE TABLE IF NOT EXISTS scores (tg_id INTEGER PRIMARY KEY, points INTEGER DEFAULT 0, quizzes INTEGER DEFAULT 0, battles_won INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS birthdays (tg_id INTEGER PRIMARY KEY, month INTEGER, day INTEGER, photo_file_id TEXT)",
    "CREATE TABLE IF NOT EXISTS referrals (referee INTEGER PRIMARY KEY, referrer INTEGER, rewarded INTEGER DEFAULT 0, created TEXT)",
    "CREATE TABLE IF NOT EXISTS partners (tg_id INTEGER PRIMARY KEY, level INTEGER, partner INTEGER, waiting INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS ai_usage (tg_id INTEGER, day TEXT, count INTEGER DEFAULT 0, PRIMARY KEY (tg_id, day))",
    "CREATE TABLE IF NOT EXISTS suggestions (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, level INTEGER, category TEXT, text TEXT, norm TEXT, created TEXT, status TEXT DEFAULT 'new')",
    "CREATE TABLE IF NOT EXISTS avatars (tg_id INTEGER PRIMARY KEY, avatar TEXT, updated TEXT)",
    "CREATE TABLE IF NOT EXISTS streaks (tg_id INTEGER PRIMARY KEY, current INTEGER DEFAULT 0, best INTEGER DEFAULT 0, last_day TEXT, reminded_day TEXT)",
    "CREATE TABLE IF NOT EXISTS commissions (id INTEGER PRIMARY KEY AUTOINCREMENT, referee INTEGER UNIQUE, referrer INTEGER, amount INTEGER, payment_ref TEXT, reversed INTEGER DEFAULT 0, created TEXT, available_at TEXT)",
    "CREATE TABLE IF NOT EXISTS payouts (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, amount INTEGER, bank TEXT, acct_no TEXT, acct_name TEXT, status TEXT DEFAULT 'pending', reason TEXT, created TEXT, decided TEXT)",
    "CREATE TABLE IF NOT EXISTS funzone_reminders (tg_id INTEGER PRIMARY KEY, joined TEXT, last_sent TEXT, stage INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, actor INTEGER, action TEXT, target INTEGER, detail TEXT, created TEXT)",
    "CREATE TABLE IF NOT EXISTS wallet_freezes (tg_id INTEGER PRIMARY KEY, reason TEXT, created TEXT)",
    "CREATE TABLE IF NOT EXISTS script_usage (audience TEXT, pool TEXT, idx INTEGER, cycle INTEGER DEFAULT 0, used_at TEXT, PRIMARY KEY (audience, pool, idx, cycle))",
    "CREATE TABLE IF NOT EXISTS taste_usage (tg_id INTEGER, feature TEXT, period TEXT, count INTEGER DEFAULT 0, PRIMARY KEY (tg_id, feature, period))",
    "CREATE TABLE IF NOT EXISTS mod_sanctions (tg_id INTEGER, chat_id INTEGER, kind TEXT, reason TEXT, until INTEGER DEFAULT 0, active INTEGER DEFAULT 1, created TEXT, PRIMARY KEY(tg_id,chat_id,kind))",
    "CREATE TABLE IF NOT EXISTS mod_offences (tg_id INTEGER, chat_id INTEGER, category TEXT, count INTEGER DEFAULT 0, last_at TEXT, PRIMARY KEY(tg_id,chat_id,category))",
    "CREATE TABLE IF NOT EXISTS helpers (tg_id INTEGER PRIMARY KEY, points INTEGER DEFAULT 0, answers INTEGER DEFAULT 0, thanks INTEGER DEFAULT 0, updated TEXT)",
    "CREATE TABLE IF NOT EXISTS mod_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, chat_id INTEGER, category TEXT, text TEXT, draft TEXT, status TEXT DEFAULT 'open', created TEXT)",
    "CREATE TABLE IF NOT EXISTS students (tg_id INTEGER PRIMARY KEY, full_name TEXT, gender TEXT, dob TEXT, age INTEGER, school TEXT, department TEXT, study_level INTEGER, state TEXT, phone TEXT, weak_courses TEXT, target TEXT, referral_source TEXT, profile_complete INTEGER DEFAULT 0, created TEXT, updated TEXT)",
    # Freebies: no expiry column by design - they never expire.
    "CREATE TABLE IF NOT EXISTS freebies (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, type TEXT, title TEXT, source_pack TEXT, payment_ref TEXT, granted_at TEXT, used_at TEXT, announced_at TEXT, announcement_count INTEGER DEFAULT 0, last_reminded_at TEXT, reminder_count INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS tool_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, kind TEXT, title TEXT, body TEXT, created TEXT)",
    "CREATE TABLE IF NOT EXISTS complaints (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, category TEXT, text TEXT, status TEXT DEFAULT 'open', created TEXT, reply TEXT, replied_at TEXT)",
    "CREATE TABLE IF NOT EXISTS human_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, kind TEXT, text TEXT, status TEXT DEFAULT 'open', created TEXT, answered TEXT)",
    "CREATE TABLE IF NOT EXISTS combo_orders (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, combo TEXT, year INTEGER, friend_id INTEGER, friend_year INTEGER, pick_style TEXT, picks TEXT DEFAULT '[]', swaps_used INTEGER DEFAULT 0, started INTEGER DEFAULT 0, payment_ref TEXT, status TEXT DEFAULT 'draft', created TEXT, updated TEXT)",
):
    db(_ddl)


def _columns(table):
    return {r["name"] for r in db(f"PRAGMA table_info({table})", (), "all")}


def _migrate_db():
    """Idempotent, no-data-loss migration to multi-level schema.

    Legacy subs had PRIMARY KEY(tg_id); rebuild with PRIMARY KEY(tg_id, level)
    copying every row as level 1. refs/payments gain a level column default 1.
    Safe to run on every startup."""
    if "level" not in _columns("subs"):
        with lock:
            con = sqlite3.connect(DB_PATH)
            try:
                con.executescript(
                    "BEGIN;"
                    "CREATE TABLE subs_new (tg_id INTEGER, level INTEGER DEFAULT 1, email TEXT, expiry TEXT,"
                    " last_reminded TEXT, removed INTEGER DEFAULT 0, PRIMARY KEY (tg_id, level));"
                    "INSERT OR IGNORE INTO subs_new (tg_id, level, email, expiry, last_reminded, removed)"
                    " SELECT tg_id, 1, email, expiry, last_reminded, removed FROM subs;"
                    "DROP TABLE subs;"
                    "ALTER TABLE subs_new RENAME TO subs;"
                    "COMMIT;")
            finally:
                con.close()
    for table, col, ddl in (
            ("refs", "nudged", "ALTER TABLE refs ADD COLUMN nudged INTEGER DEFAULT 0"),
            ("refs", "level", "ALTER TABLE refs ADD COLUMN level INTEGER DEFAULT 1"),
            ("payments", "level", "ALTER TABLE payments ADD COLUMN level INTEGER DEFAULT 1"),
            ("refs", "amount_kobo", "ALTER TABLE refs ADD COLUMN amount_kobo INTEGER"),
            ("refs", "days", "ALTER TABLE refs ADD COLUMN days INTEGER"),
            ("refs", "plan", "ALTER TABLE refs ADD COLUMN plan TEXT DEFAULT 'monthly'"),
            ("users", "last_active", "ALTER TABLE users ADD COLUMN last_active TEXT"),
            ("commissions", "flagged", "ALTER TABLE commissions ADD COLUMN flagged TEXT"),
            ("refs", "combo_order_id", "ALTER TABLE refs ADD COLUMN combo_order_id INTEGER"),
            ("human_queue", "priority", "ALTER TABLE human_queue ADD COLUMN priority TEXT DEFAULT 'normal'"),
            ("human_queue", "draft", "ALTER TABLE human_queue ADD COLUMN draft TEXT"),
            ("human_queue", "sla_due", "ALTER TABLE human_queue ADD COLUMN sla_due TEXT"),
            ("human_queue", "reply", "ALTER TABLE human_queue ADD COLUMN reply TEXT"),
            ("complaints", "priority", "ALTER TABLE complaints ADD COLUMN priority TEXT DEFAULT 'normal'"),
            ("complaints", "draft", "ALTER TABLE complaints ADD COLUMN draft TEXT"),
            ("complaints", "sla_due", "ALTER TABLE complaints ADD COLUMN sla_due TEXT")):
        if col not in _columns(table):
            try:
                db(ddl)
            except sqlite3.OperationalError:
                pass
    db("UPDATE subs SET level=1 WHERE level IS NULL")
    db("UPDATE refs SET level=1 WHERE level IS NULL")
    db("UPDATE payments SET level=1 WHERE level IS NULL")
    # Freebies unique per student+payment+type (Padi grants both students
    # from one payment). Recreate the old payment+type index if present.
    db("DROP INDEX IF EXISTS freebies_payment_type")
    db("CREATE UNIQUE INDEX IF NOT EXISTS freebies_user_payment_type ON freebies(tg_id, payment_ref, type) WHERE payment_ref IS NOT NULL AND payment_ref<>''")


_migrate_db()


# ============================== Helpers ==============================
def now():
    return datetime.now(TZ)


def today():
    return now().date()


def esc(x):
    return html.escape(str(x or ""))


def naira(n):
    return f"\u20a6{int(n):,}"


def fdate(d):
    return d.strftime("%d %b %Y")


def parse_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def bar(d, level=1):
    n = max(0, min(10, round(10 * d / package(level)["days"])))
    return "\u25b0" * n + "\u25b1" * (10 - n)


def valid_email(e):
    return bool(e) and " " not in e and e.count("@") == 1 and "." in e.split("@")[-1] and len(e) < 120


def tg(method, **params):
    try:
        r = requests.post(f"{TG}/{method}", json=params, timeout=20).json()
        if not r.get("ok"):
            print("TG not ok:", method, r.get("error_code"), r.get("description"))
        return r
    except Exception as e:
        print("TG error", method, e)
        return {"ok": False}


def send(chat_id, text, markup=None, html_mode=True):
    p = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if html_mode:
        p["parse_mode"] = "HTML"
    if markup:
        p["reply_markup"] = markup
    r = tg("sendMessage", **p)
    if not r.get("ok") and r.get("error_code") == 403:
        db("UPDATE users SET blocked=1 WHERE tg_id=?", (chat_id,))
    return bool(r.get("ok"))


def send_document(chat_id, filename, data, caption=""):
    try:
        requests.post(f"{TG}/sendDocument", data={"chat_id": chat_id, "caption": caption},
                      files={"document": (filename, data)}, timeout=60)
    except Exception as e:
        print("sendDocument error", e)


def alert_admins(text):
    for a in ADMIN_IDS:
        send(a, text)


_last_err = {}


def err_alert(where):
    tb = traceback.format_exc()
    print(tb)
    key = tb.strip().splitlines()[-1][:120]
    if time.time() - _last_err.get(key, 0) > 1800:
        _last_err[key] = time.time()
        alert_admins(f"\u26a0\ufe0f <b>Bot error</b> in {esc(where)}:\n<code>{esc(key)}</code>")


def record_user(frm):
    db("INSERT INTO users (tg_id, first_name, username, joined, blocked, last_active) VALUES (?,?,?,?,0,?) "
       "ON CONFLICT(tg_id) DO UPDATE SET first_name=excluded.first_name, username=excluded.username, blocked=0, last_active=excluded.last_active",
       (frm["id"], frm.get("first_name", ""), (frm.get("username") or "").lower(), now().isoformat(), now().isoformat()))


def first_name(uid):
    r = db("SELECT first_name FROM users WHERE tg_id=?", (uid,), "one")
    return (r["first_name"] if r and r["first_name"] else "there")


def label(uid):
    r = db("SELECT first_name, username FROM users WHERE tg_id=?", (uid,), "one")
    if not r:
        return str(uid)
    name = esc(r["first_name"] or "Student")
    return f"{name} (@{esc(r['username'])})" if r["username"] else name


def get_email(uid):
    r = db("SELECT email FROM emails WHERE tg_id=?", (uid,), "one")
    return r["email"] if r else None


def save_email(uid, email):
    db("INSERT INTO emails (tg_id,email) VALUES (?,?) ON CONFLICT(tg_id) DO UPDATE SET email=?", (uid, email, email))


def get_sub(uid, level=1):
    return db("SELECT * FROM subs WHERE tg_id=? AND level=?", (uid, package(level)["level"]), "one")


def get_subs(uid):
    return db("SELECT * FROM subs WHERE tg_id=? ORDER BY level", (uid,), "all")


# ============================ Access control ============================
def invite_links(level=1):
    pkg = package(level)
    out, errs = [], []
    if pkg["level"] in BOT_ONLY_LEVELS:
        return [], []  # bot-only access, no join links
    pairs = ((f"Join the Year {pkg['level']} group", pkg["group_id"]),
             (f"Join the Year {pkg['level']} materials channel", pkg["channel_id"]))
    for text, chat in pairs:
        if not chat:
            continue
        r = tg("createChatInviteLink", chat_id=int(chat), member_limit=1, expire_date=int(time.time()) + 86400)
        if r.get("ok"):
            out.append((text, r["result"]["invite_link"]))
        else:
            errs.append(f"{text}: {r.get('description')}")
    return out, errs


def grant(tg_id, days, email=None, level=1):
    level = package(level)["level"]
    row = get_sub(tg_id, level)
    base = today()
    if row and row["removed"] == 0:
        old = parse_date(row["expiry"])
        if old > base:
            base = old
    new_exp = base + timedelta(days=days)
    iso = new_exp.isoformat()
    db("INSERT INTO subs (tg_id,level,email,expiry,last_reminded,removed) VALUES (?,?,?,?,NULL,0) "
       "ON CONFLICT(tg_id,level) DO UPDATE SET expiry=?, last_reminded=NULL, removed=0, email=COALESCE(?, email)",
       (tg_id, level, email, iso, iso, email))
    return new_exp


def send_access(uid, headline, level=1):
    if package(level)["level"] in BOT_ONLY_LEVELS:
        ok = send(uid, headline + "\n\nThis package lives <b>right here inside the bot</b> - there is no Fun Zone group to join. "
                                  "Tap below, choose your avatar, and begin your journey.\n\n" + COMPLAINT_LINE,
                  {"inline_keyboard": [[{"text": "OPEN FUN ZONE", "callback_data": "fz:hub"},
                                        {"text": "Complaint", "callback_data": "comp:open"}]]})
        try: prompt_profile(uid)
        except Exception: pass
        return ok
    links, errs = invite_links(level)
    if links:
        markup = {"inline_keyboard": [[{"text": t, "url": u}] for t, u in links]}
        markup["inline_keyboard"].append([{"text": "Complaint - talk to Emmanuel", "callback_data": "comp:open"}])
        ok = send(uid, headline + "\n\nTap below and come inside. Each link works <b>once</b> and expires in 24 hours. "
                                    "Lost it? No wahala, tap <b>My links</b>.\n\n" + COMPLAINT_LINE, markup)
        try: prompt_profile(uid)
        except Exception: pass
        return ok
    alert_admins(f"\u26a0\ufe0f Could not create {package(level)['name']} join links for {label(uid)} (<code>{uid}</code>): "
                 f"{esc('; '.join(errs) or 'no chat configured')}. Check the bot is an admin in the group and "
                 "channel with the 'Invite users' permission.")
    return send(uid, headline + "\n\nYour join links did not open just now, but do not worry. The admin has been alerted "
                                "and will add you shortly.")


def remove_from(chat, uid):
    if chat:
        tg("banChatMember", chat_id=int(chat), user_id=uid)
        tg("unbanChatMember", chat_id=int(chat), user_id=uid, only_if_banned=True)


def remove_member(uid, level=1):
    if package(level)["level"] in BOT_ONLY_LEVELS:
        return  # bot-only: expiry/revoke in DB is the whole removal
    pkg = package(level)
    remove_from(pkg["group_id"], uid)
    remove_from(pkg["channel_id"], uid)


# =============================== Payments ===============================
def ps_headers():
    return {"Authorization": f"Bearer {PAYSTACK_SECRET}"}


def plan_terms(level, plan="monthly"):
    if plan in COMBO_PACKS:
        c = COMBO_PACKS[plan]; return c["price"], c["days"]
    pkg = package(level)
    if plan == "semester" and pkg["level"] in (1, 2, 3, 4):
        return PRICE_SEMESTER, DAYS_SEMESTER
    if plan == "bundle" and pkg["level"] in (1, 2, 3, 4):
        return PRICE_BUNDLE, 30
    return pkg["price"], pkg["days"]


def start_payment(tg_id, email, level=1, plan="monthly", combo_order_id=None):
    recent = db("SELECT COUNT(*) c FROM refs WHERE tg_id=? AND created>?",
                (tg_id, (now()-timedelta(hours=1)).isoformat()), "one")["c"]
    if recent >= 5:
        return None
    pkg = package(level)
    price, days = plan_terms(level, plan)
    ref = f"sub_y{pkg['level']}_" + uuid.uuid4().hex[:16]
    body = {"email": email, "amount": price * 100, "currency": "NGN", "reference": ref,
            "metadata": {"telegram_id": tg_id, "level": pkg["level"], "plan": plan,
                         "combo_order_id": combo_order_id or "",
                         "package": f"psb_year_{pkg['level']}"}}
    if BOT_USERNAME:
        body["callback_url"] = f"https://t.me/{BOT_USERNAME}"
    try:
        r = requests.post(f"{PS}/transaction/initialize", headers=ps_headers(), json=body, timeout=20).json()
    except Exception as e:
        print("initialize error", e)
        return None
    if not r.get("status"):
        print("initialize failed", r)
        return None
    db("INSERT INTO refs (ref,tg_id,email,created,level,amount_kobo,days,plan,combo_order_id) VALUES (?,?,?,?,?,?,?,?,?)",
       (ref, tg_id, email, now().isoformat(), pkg["level"], price * 100, days, plan, combo_order_id))
    if combo_order_id:
        db("UPDATE combo_orders SET payment_ref=?, status='awaiting_payment', updated=? WHERE id=? AND tg_id=?",
           (ref, now().isoformat(), combo_order_id, tg_id))
    return r["data"]["authorization_url"]


def process_payment(ref):
    """Verify with Paystack and grant access. Returns ok / unknown / duplicate / unpaid / mismatch / error."""
    row = db("SELECT * FROM refs WHERE ref=?", (ref,), "one")
    if not row:
        return "unknown"
    if row["processed"]:
        return "duplicate"
    try:
        v = requests.get(f"{PS}/transaction/verify/{ref}", headers=ps_headers(), timeout=20).json()
    except Exception as e:
        print("verify error", e)
        return "error"
    d = (v.get("data") or {}) if v.get("status") else {}
    if d.get("status") != "success" or d.get("reference") != ref:
        return "unpaid"
    # Level comes from our own refs row (created at initialize), never from
    # client-supplied data alone. Cross-check Paystack metadata if present.
    pkg = package(level_of(row))
    meta = d.get("metadata") or {}
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:
            meta = {}
    meta_level = meta.get("level") if isinstance(meta, dict) else None
    meta_tg = meta.get("telegram_id") if isinstance(meta, dict) else None
    if (meta_level is not None and int(meta_level) != pkg["level"]) or \
            (meta_tg is not None and int(meta_tg) != int(row["tg_id"])):
        alert_admins(f"\U0001F6A8 <b>Payment metadata mismatch - access NOT granted</b>\nRef: <code>{esc(ref)}</code>")
        return "mismatch"
    expected_kobo = row["amount_kobo"] or pkg["amount_kobo"]
    paid_days = row["days"] or pkg["days"]
    paid_price = expected_kobo // 100
    if d.get("amount") != expected_kobo or d.get("currency") != "NGN":
        audit(row["tg_id"],"payment_mismatch",row["tg_id"],ref); alert_admins(f"\U0001F6A8 <b>Payment mismatch - access NOT granted</b>\nRef: <code>{esc(ref)}</code>\n"
                     f"Paid: {esc(d.get('amount'))} {esc(d.get('currency'))} "
                     f"(expected {expected_kobo} NGN for {pkg['name']})\n"
                     f"Student: {label(row['tg_id'])} (<code>{row['tg_id']}</code>)")
        return "mismatch"
    if db("UPDATE refs SET processed=1 WHERE ref=? AND processed=0", (ref,)) != 1:
        return "duplicate"
    uid, email = row["tg_id"], row["email"]
    plan = row["plan"] or "monthly"
    if plan in COMBO_PACKS:
        exp = combo_grants(uid, email, plan, row)
    else:
        exp = grant(uid, paid_days, email, level=pkg["level"])
        if plan == "bundle" and pkg["level"] in (1,2,3,4):
            grant(uid, paid_days, email, level=FUNZONE_LEVEL)
    channel = d.get("channel") or "n/a"
    db("INSERT OR IGNORE INTO payments (ref,tg_id,email,amount,channel,paid_at,level) VALUES (?,?,?,?,?,?,?)",
       (ref, uid, email, paid_price, channel, now().isoformat(), pkg["level"]))
    send_access(uid, f"You are in, my friend. Payment confirmed, and your seat is secured.\n\nPackage: <b>{esc(COMBO_PACKS[plan]['name']) if plan in COMBO_PACKS else pkg['name']}</b>\n"
                     f"Amount: {naira(paid_price)}\n"
                     f"Reference: <code>{esc(ref)}</code>\nAccess until: <b>{fdate(exp)}</b>", level=pkg["level"])
    try:
        grant_freebies_for_payment(uid, pkg["level"], plan, ref)
        if plan == "combo_padi":
            _ord = combo_order(row["combo_order_id"]) if "combo_order_id" in row.keys() else None
            if _ord and _ord["friend_id"]:
                grant_freebies_for_payment(_ord["friend_id"], pkg["level"], plan, ref)
        if plan in COMBO_PACKS:
            combo_paid_announce(uid, plan, row)
    except Exception:
        err_alert("freebie grant")  # payment/access already granted; never fail it
    reward_referral(uid, pkg["level"], paid_price, ref)
    if pkg["level"] in (1,2,3,4):
        send(uid, UNMUTE_NOTICE)
        send(uid, BIRTHDAY_ASK)
        if plan not in COMBO_PACKS:
            funzone_upsell(uid)
    alert_admins(f"\U0001F4B0 <b>Payment received</b>: {naira(paid_price)} ({esc(COMBO_PACKS[plan]['name']) if plan in COMBO_PACKS else pkg['name']})\n"
                 f"Student: {label(uid)} (<code>{uid}</code>)\n"
                 f"Email: {esc(email)}\nVia: {esc(channel)}\nActive until: {fdate(exp)}")
    return "ok"


@app.route("/paystack", methods=["POST"])
def paystack_webhook():
    raw = request.get_data()
    sig = request.headers.get("x-paystack-signature", "")
    if not PAYSTACK_SECRET:
        abort(401)
    expected = hmac.new(PAYSTACK_SECRET.encode(), raw, hashlib.sha512).hexdigest()
    if not sig or not hmac.compare_digest(sig, expected):
        abort(401)
    try:
        event = json.loads(raw)
        if event.get("event") in ("refund.processed", "charge.refunded", "refund.pending"):
            d = event.get("data") or {}
            reverse_commission(d.get("transaction_reference") or d.get("reference") or "")
        elif event.get("event") == "charge.success":
            d = event.get("data") or {}
            ref = d.get("reference", "")
            res = process_payment(ref)
            if res == "unknown":
                alert_admins(f"\u2139\ufe0f A payment arrived that did not start in the bot.\nRef: <code>{esc(ref)}</code>\n"
                             f"Email: {esc((d.get('customer') or {}).get('email'))}\nAmount: {naira((d.get('amount') or 0) / 100)}\n"
                             "If it is a student, open REFINERY (/refinery) then tap Give free access and I will guide you.")
            elif res == "unpaid":
                alert_admins(f"\u26a0\ufe0f Paystack sent success but verification disagrees. Access NOT granted.\n"
                             f"Ref: <code>{esc(ref)}</code>")
    except Exception:
        err_alert("paystack webhook")
    return "ok", 200


def check_payments(uid):
    """Student tapped 'I've paid': re-verify their recent unprocessed payments."""
    since = (now() - timedelta(days=3)).isoformat()
    refs = db("SELECT ref FROM refs WHERE tg_id=? AND processed=0 AND created>? ORDER BY created DESC",
              (uid, since), "all")
    return any(process_payment(r["ref"]) == "ok" for r in refs)


# ============================ Student screens ============================
PAY_BTN = "Pay / Renew"
STATUS_BTN = "My status"
LINKS_BTN = "My links"
HELP_BTN = "Help"
CONTACT_BTN = "Contact me"
FUN_BTN = "Fun Zone"
SUGGEST_BTN = "Suggest a topic"
PROFILE_BTN = "My profile"
OFFERS_BTN = "Offers"
EXPLAINER_BTN = "Watch explainer"
FREEBIES_BTN = "My Freebies"
COMPLAINT_BTN = "Complaint"
COMPLAINT_LINE = "Any wahala at all? No suffer in silence - tap <b>Complaint</b> below or type /complaint, write am as e be, and Emmanuel go see am direct and reply you here."
MAIN_KEYBOARD = {"keyboard": [[{"text": OFFERS_BTN}, {"text": PAY_BTN}], [{"text": LINKS_BTN}, {"text": FUN_BTN}], [{"text": STATUS_BTN}, {"text": HELP_BTN}], [{"text": SUGGEST_BTN}, {"text": PROFILE_BTN}]],
                 "resize_keyboard": True, "is_persistent": True}

def fun_btn_label(uid=None):
    """Constantly-visible Fun Zone button carries the student's avatar icon."""
    try:
        av = avatar_of(uid) if uid else ""
    except Exception:
        av = ""
    return f"{av.split()[0]} {FUN_BTN}" if av else FUN_BTN

def main_keyboard(uid=None):
    """Persistent keyboard; Fun Zone button shows avatar icon. Admins also
    get a constantly visible REFINERY entry - no hunting for /refinery."""
    rows=[[{"text": OFFERS_BTN}, {"text": PAY_BTN}],
          [{"text": LINKS_BTN}, {"text": fun_btn_label(uid)}],
          [{"text": STATUS_BTN}, {"text": HELP_BTN}],
          [{"text": SUGGEST_BTN}, {"text": PROFILE_BTN}],
          [{"text": EXPLAINER_BTN}, {"text": FREEBIES_BTN}],
          [{"text": COMPLAINT_BTN}, {"text": "Contact me"}]]
    if uid in ADMIN_IDS:
        rows.insert(0,[{"text":"REFINERY"}])
    return {"keyboard": rows,"resize_keyboard": True, "is_persistent": True}

def is_fun_btn(text):
    text = (text or "").strip()
    if text == FUN_BTN:
        return True
    return any(text == f"{icon} {FUN_BTN}" for icon, _ in globals().get("AVATARS", []))

# ============================ My Freebies wallet ============================
def _freebie_title(ftype, title=""):
    return (title or str(ftype or "Freebie").replace("_", " ").replace("-", " ").title()).strip()

def freebies_of(uid, unused_only=False):
    q = "SELECT * FROM freebies WHERE tg_id=?" + (" AND used_at IS NULL" if unused_only else "") + " ORDER BY used_at IS NOT NULL, granted_at, id"
    return db(q, (uid,), "all")

def freebie_counts():
    r = db("SELECT COUNT(*) total, SUM(used_at IS NULL) unused, SUM(used_at IS NOT NULL) used, "
           "COUNT(DISTINCT tg_id) students FROM freebies", (), "one")
    return {"total": r["total"] or 0, "unused": r["unused"] or 0,
            "used": r["used"] or 0, "students": r["students"] or 0}

def _freebie_lines(rows):
    return "\n".join(f"    {i}. <b>{esc(_freebie_title(r['type'], r['title']))}</b>"
                     + (f" (from {esc(r['source_pack'])})" if r["source_pack"] else "")
                     for i, r in enumerate(rows, 1))

def announce_freebies(uid, rows, repeat=False):
    """Immediate announcement on grant; repeated by the daily job while
    any freebie is still unused."""
    if not rows:
        return False
    head = ("<b>Your freebies are still waiting, my friend.</b>" if repeat else
            "<b>Good news - freebies don land for your wallet.</b>")
    ok = send(uid, head + "\n\n" + _freebie_lines(rows) +
              "\n\nThey live in your <b>My Freebies</b> wallet in this bot and they "
              "<b>never expire</b> - use them when you are ready, no rush and no loss. "
              "Tap <b>My Freebies</b> below anytime to see them or mark one used.\n\n" + COMPLAINT_LINE,
              {"inline_keyboard": [[{"text": "Open My Freebies", "callback_data": "stu:freebies"},
                                    {"text": "Complaint", "callback_data": "comp:open"}]]})
    if ok:
        for r in rows:
            db("UPDATE freebies SET announced_at=?, announcement_count=announcement_count+1 WHERE id=?",
               (now().isoformat(), r["id"]))
    return bool(ok)

def grant_freebie(uid, ftype, source_pack="", payment_ref="", title="", announce=True):
    """Grant one freebie. Idempotent per payment reference + type, so a
    repeated verified-payment hook can never double-grant. Returns the
    new row, or None if it already existed."""
    ftype = str(ftype or "").strip()
    if not uid or not ftype:
        return None
    if payment_ref:
        old = db("SELECT * FROM freebies WHERE tg_id=? AND payment_ref=? AND type=?", (uid, payment_ref, ftype), "one")
        if old:
            return None
    try:
        db("INSERT INTO freebies (tg_id,type,title,source_pack,payment_ref,granted_at) VALUES (?,?,?,?,?,?)",
           (uid, ftype, _freebie_title(ftype, title), source_pack or "", payment_ref or None,
            now().isoformat()))
    except Exception:
        return None
    row = db("SELECT * FROM freebies WHERE tg_id=? AND type=? ORDER BY id DESC LIMIT 1",
             (uid, ftype), "one")
    audit(uid, "freebie_granted", uid, f"{ftype} from {source_pack or '-'} ref {payment_ref or '-'}")
    if announce and row:
        announce_freebies(uid, [row])
    return row

def combo_pack_definition(level, plan):
    for key in (plan, f"{level}:{plan}", (level, plan)):
        try:
            if key in COMBO_PACKS:
                return COMBO_PACKS[key] or {}
        except TypeError:
            pass
    return {}

def grant_freebies_for_payment(uid, level, plan, ref):
    """Post-verified-payment hook: auto-grant a combo pack's freebies.
    No live packs are defined yet, so today this grants nothing."""
    pack = combo_pack_definition(level, plan)
    items = pack.get("freebies") or []  # auto-grant into My Freebies, never expire
    granted = []
    for item in items:
        if isinstance(item, dict):
            ftype, title = item.get("type", ""), item.get("title", "")
        else:
            ftype, title = item, ""
        row = grant_freebie(uid, ftype, pack.get("name") or str(plan), ref, title, announce=False)
        if row:
            granted.append(row)
    if granted:
        announce_freebies(uid, granted)  # immediate announcement, more than once via daily job
    return granted


# ============================ Combo offers ============================
_combo_state = {}   # uid -> order_id while typing friend username

def combo_order(oid):
    try: oid = int(oid)
    except (TypeError, ValueError): return None
    return db("SELECT * FROM combo_orders WHERE id=?", (oid,), "one")

def _combo_picks(order):
    try: return list(json.loads(order["picks"] or "[]"))
    except Exception: return []

def _combo_save(order_id, **kw):
    kw["updated"] = now().isoformat()
    sets = ", ".join(f"{k}=?" for k in kw)
    db(f"UPDATE combo_orders SET {sets} WHERE id=?", tuple(kw.values()) + (order_id,))

def combo_level(order):
    return {"combo_lab": PRACTICAL_LEVEL, "combo_sewes": SIWES_LEVEL}.get(
        order["combo"], order["year"] or 1)

def do_combos(uid):
    lines = ["<b>COMBOS - fresh packs, no long story</b>", "",
             "Pick one, choose your year and courses your own way, pay once. "
             "Freebies land in <b>My Freebies</b> automatically, I go remind you again and again, and they <b>never expire</b>.", ""]
    rows = []
    for i, key in enumerate(COMBO_ORDER, 1):
        c = COMBO_PACKS[key]
        lines.append(f"    {i}. <b>{c['name']} - {naira(c['price'])}</b>")
        lines.append(f"        {c['brief']}")
        lines.append("        Free: " + ", ".join(f["title"].lower() for f in c["freebies"]) + ".")
        rows.append([{"text": f"{i} {c['name']} {naira(c['price'])}", "callback_data": f"combo:start:{key}"}])
    lines += ["", "You fit pick courses by hand, make we pick your weak ones (smart pick), or surprise pick. "
              "Before you start using am, you fit swap 1-2 courses - no wahala."]
    rows.append([{"text": "Back to Offers 1-8", "callback_data": "stu:offers"}])
    send(uid, "\n".join(lines), {"inline_keyboard": rows})

def combo_start(uid, key):
    if key not in COMBO_PACKS:
        do_combos(uid); return
    db("INSERT INTO combo_orders (tg_id,combo,created,updated) VALUES (?,?,?,?)",
       (uid, key, now().isoformat(), now().isoformat()))
    oid = db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=?", (uid,), "one")["m"]
    c = COMBO_PACKS[key]
    years = (3, 4) if key == "combo_sewes" else (1, 2, 3, 4)
    send(uid, f"<b>{c['name']} - {naira(c['price'])}</b>\n{c['brief']}\n\nFirst, which year you dey?",
         {"inline_keyboard": [[{"text": f"Year {y}", "callback_data": f"combo:year:{oid}:{y}"} for y in years],
                              [{"text": "Back to Combos", "callback_data": "combo:list"}]]})

def combo_year(uid, oid, year, friend=False):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid or o["status"] == "paid": return
    if friend:
        _combo_save(oid, friend_year=year)
        _combo_state[uid] = oid
        send(uid, "Now type your padi Telegram <b>@username</b> (or their Telegram ID number). "
                  "Make sure dem don open this bot and tap Start first, so I fit find dem. /cancel to stop.")
        return
    _combo_save(oid, year=year)
    if o["combo"] == "combo_padi" and not o["friend_year"]:
        send(uid, "Your year don set. Which year your padi dey?",
             {"inline_keyboard": [[{"text": f"Year {y}", "callback_data": f"combo:fyear:{oid}:{y}"} for y in (1,2,3,4)]]})
        return
    combo_pick_style(uid, oid)

def combo_friend_text(uid, text):
    oid = _combo_state.get(uid); o = combo_order(oid) if oid else None
    if not o or o["tg_id"] != uid:
        _combo_state.pop(uid, None); return False
    q = text.strip()
    row = None
    if q.lstrip("@").isdigit():
        row = db("SELECT tg_id FROM users WHERE tg_id=?", (int(q.lstrip("@")),), "one")
    elif q.startswith("@") or re.fullmatch(r"[A-Za-z0-9_]{3,}", q):
        row = db("SELECT tg_id FROM users WHERE lower(username)=?", (q.lstrip("@").lower(),), "one")
    if not row:
        send(uid, "I no fit find your padi yet. Tell dem make dem open @Ustpaymentbot, tap Start, then type their @username here again.")
        return True
    if row["tg_id"] == uid:
        send(uid, "Na yourself be that o. Type your padi own @username - two students, two seats.")
        return True
    _combo_state.pop(uid, None)
    _combo_save(oid, friend_id=row["tg_id"])
    send(uid, f"Padi locked in: {label(row['tg_id'])}. Una two go enter together.")
    combo_pick_style(uid, oid)
    return True

def combo_pick_style(uid, oid):
    o = combo_order(oid); c = COMBO_PACKS[o["combo"]]
    send(uid, f"<b>{c['name']}</b> - now choose your focus courses, your way:\n\n"
              "    1. <b>Hand pick:</b> tap the courses yourself.\n"
              "    2. <b>Smart pick:</b> we pick your weak ones for you.\n"
              "    3. <b>Surprise pick:</b> we surprise you with a strong mix.\n\n"
              "Any style, you fit swap 1-2 courses before you start using am.",
         {"inline_keyboard": [[{"text": "Hand pick - I go tap am", "callback_data": f"combo:style:{oid}:hand"}],
                              [{"text": "Smart pick - my weak ones", "callback_data": f"combo:style:{oid}:smart"}],
                              [{"text": "Surprise pick", "callback_data": f"combo:style:{oid}:surprise"}]]})

def _smart_picks(uid, year):
    courses = COMBO_COURSES.get(year, [])
    weak = []
    r = db("SELECT weak_courses FROM students WHERE tg_id=?", (uid,), "one")
    if r and r["weak_courses"]:
        weak = [w.upper() for w in re.findall(r"[A-Za-z]{2,6}\d{3}", r["weak_courses"])]
    picks = [w for w in weak if w in courses]
    for c in courses:
        if len(picks) >= 4: break
        if c not in picks: picks.append(c)
    return picks[:4]

def combo_style(uid, oid, style):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid or o["status"] == "paid": return
    year = o["year"] or 1
    if style == "hand":
        _combo_save(oid, pick_style="hand", picks="[]")
        combo_hand(uid, oid); return
    if style == "smart":
        picks = _smart_picks(uid, year)
    else:
        style = "surprise"
        picks = random.Random(oid * 7919 + uid).sample(COMBO_COURSES.get(year, []),
                                                        min(4, len(COMBO_COURSES.get(year, []))))
    _combo_save(oid, pick_style=style, picks=json.dumps(picks))
    combo_summary(uid, oid)

def combo_hand(uid, oid):
    o = combo_order(oid); picks = _combo_picks(o)
    courses = COMBO_COURSES.get(o["year"] or 1, [])
    rows = []
    for i in range(0, len(courses), 3):
        rows.append([{"text": ("[x] " if c in picks else "") + c,
                      "callback_data": f"combo:course:{oid}:{c}"} for c in courses[i:i+3]])
    rows.append([{"text": f"Done - {len(picks)} picked (max 4)", "callback_data": f"combo:done:{oid}"}])
    send(uid, f"Tap your focus courses, max 4. Picked: <b>{esc(', '.join(picks) or 'none yet')}</b>",
         {"inline_keyboard": rows})

def combo_course(uid, oid, course):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid or o["status"] == "paid": return
    picks = _combo_picks(o)
    if course in picks: picks.remove(course)
    elif len(picks) < 4: picks.append(course)
    else:
        send(uid, "4 don full, my friend. Tap one picked course to remove am first."); return
    _combo_save(oid, picks=json.dumps(picks))
    combo_hand(uid, oid)

def combo_summary(uid, oid):
    o = combo_order(oid); c = COMBO_PACKS[o["combo"]]; picks = _combo_picks(o)
    if not picks:
        send(uid, "Pick at least 1 course first, make the pack focus well."); combo_hand(uid, oid); return
    friend = f"\nPadi: {label(o['friend_id'])} (Year {o['friend_year']})" if o["friend_id"] else ""
    send(uid, f"<b>{c['name']} - {naira(c['price'])}</b>\n{c['brief']}\n\n"
              f"Year: <b>{o['year']}</b>{friend}\nPick style: <b>{esc(o['pick_style'] or '')}</b>\n"
              f"Focus courses: <b>{esc(', '.join(picks))}</b>\n"
              "Freebies (auto, never expire): " + ", ".join(f["title"] for f in c["freebies"]) + "\n\n"
              "Before you start using am after payment, you fit swap 1-2 courses from My Combos.",
         {"inline_keyboard": [[{"text": f"Pay {naira(c['price'])}", "callback_data": f"combo:pay:{oid}"}],
                              [{"text": "Change picks", "callback_data": f"combo:style2:{oid}"}],
                              [{"text": "Back to Combos", "callback_data": "combo:list"}]]})

def combo_grants(uid, email, plan, row):
    """Verified-payment grants per combo. Returns buyer expiry date."""
    o = combo_order(row["combo_order_id"]) if "combo_order_id" in row.keys() else None
    year = (o["year"] if o and o["year"] else level_of(row))
    days = COMBO_PACKS[plan]["days"]
    if plan == "combo_lab":
        exp = grant(uid, days, email, level=PRACTICAL_LEVEL)
    elif plan == "combo_sewes":
        exp = grant(uid, days, email, level=SIWES_LEVEL)
        grant(uid, days, email, level=FUNZONE_LEVEL)
    elif plan == "combo_padi":
        exp = grant(uid, days, email, level=year)
        grant(uid, days, email, level=FUNZONE_LEVEL)
        if o and o["friend_id"]:
            fexp = grant(o["friend_id"], days, None, level=o["friend_year"] or year)
            grant(o["friend_id"], days, None, level=FUNZONE_LEVEL)
            send_access(o["friend_id"],
                        f"Good news, my friend. Your padi {label(uid)} don pay for <b>Read With Your Padi</b> "
                        f"and your seat don open.\n\nYear {o['friend_year'] or year} + Fun Zone until <b>{fdate(fexp)}</b>. "
                        "Your freebies dey your My Freebies wallet - dem never expire.",
                        level=o["friend_year"] or year)
            send(o["friend_id"], "<b>First steps, padi:</b>\n    1. Tap My links - join your year group + materials channel.\n"
                 "    2. Tap Fun Zone - choose avatar, begin journey, play Daily Quiz with your padi.\n"
                 "    3. Tap Offers - see Side Hustle, earn 10% even before you pay your own money.",
                 {"inline_keyboard":[[{"text":"My links","callback_data":"stu:links"},{"text":"Fun Zone","callback_data":"stu:fun"}],
                  [{"text":"Offers / Side Hustle","callback_data":"stu:offers"}]]})
    else:  # carryover 30d, first class 90d: level + Fun Zone
        exp = grant(uid, days, email, level=year)
        grant(uid, days, email, level=FUNZONE_LEVEL)
    if o:
        _combo_save(o["id"], status="paid", payment_ref=row["ref"])
    return exp

def combo_paid_announce(uid, plan, row):
    o = combo_order(row["combo_order_id"]) if "combo_order_id" in row.keys() else None
    c = COMBO_PACKS[plan]
    picks = _combo_picks(o) if o else []
    send(uid, f"<b>{c['name']} don land.</b> Focus courses: <b>{esc(', '.join(picks) or 'your year')}</b>.\n"
              "Your freebies don enter <b>My Freebies</b> automatically - I go remind you again and again while dem never use, and dem <b>never expire</b>.\n\n"
              "Before you start: you fit swap 1-2 courses. Tap <b>My Combos</b> to swap, or tap Start using when you ready (swaps lock after that).",
         {"inline_keyboard": [[{"text": "My Combos - swap / start", "callback_data": "combo:my"}],
                              [{"text": "Open My Freebies", "callback_data": "stu:freebies"}]]})

def do_my_combos(uid):
    rows = db("SELECT * FROM combo_orders WHERE tg_id=? AND status='paid' ORDER BY id DESC", (uid,), "all")
    if not rows:
        send(uid, "<b>My Combos</b>\n\nNo combo pack yet, my friend. Tap below, pick one wey fit your level and pocket.",
             {"inline_keyboard": [[{"text": "See Combos", "callback_data": "combo:list"}],
                                  [{"text": "See Offers 1-8", "callback_data": "stu:offers"}]]})
        return
    for o in rows:
        c = COMBO_PACKS[o["combo"]]; picks = _combo_picks(o)
        swaps_left = max(0, 2 - (o["swaps_used"] or 0))
        state = "started - swaps locked" if o["started"] else f"not started - {swaps_left} swap(s) left"
        kb = []
        if not o["started"] and swaps_left:
            kb.append([{"text": "Swap a course", "callback_data": f"combo:swap:{o['id']}"}])
        if not o["started"]:
            kb.append([{"text": "Start using", "callback_data": f"combo:begin:{o['id']}"}])
        kb.append([{"text": "Open My Freebies", "callback_data": "stu:freebies"}])
        send(uid, f"<b>{c['name']}</b> - Year {o['year']}\nFocus courses: <b>{esc(', '.join(picks))}</b>\n"
                  f"Pick style: {esc(o['pick_style'] or '-')}\nStatus: {state}",
             {"inline_keyboard": kb})

def combo_swap_menu(uid, oid):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid or o["status"] != "paid" or o["started"] or (o["swaps_used"] or 0) >= 2:
        send(uid, "Swaps don lock for this pack, my friend - either you don start, or 2 swaps don finish.")
        do_my_combos(uid); return
    picks = _combo_picks(o)
    send(uid, "Which course you wan comot? Tap am, then tap the replacement.",
         {"inline_keyboard": [[{"text": f"Remove {c}", "callback_data": f"combo:swapout:{oid}:{c}"}] for c in picks]
          + [[{"text": "Back to My Combos", "callback_data": "combo:my"}]]})

def combo_swap_out(uid, oid, course):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid: return
    picks = _combo_picks(o)
    repl = [c for c in COMBO_COURSES.get(o["year"] or 1, []) if c not in picks]
    rows = []
    for i in range(0, len(repl), 3):
        rows.append([{"text": c, "callback_data": f"combo:swapin:{oid}:{course}:{c}"} for c in repl[i:i+3]])
    send(uid, f"Replace <b>{esc(course)}</b> with which one? Tap am.",
         {"inline_keyboard": rows})

def combo_swap_in(uid, oid, old, new):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid or o["status"] != "paid" or o["started"] or (o["swaps_used"] or 0) >= 2:
        send(uid, "Swaps don lock for this pack, my friend."); return
    picks = _combo_picks(o)
    if old not in picks or new in picks or new not in COMBO_COURSES.get(o["year"] or 1, []):
        send(uid, "That swap no clear. Open My Combos and try again."); return
    picks[picks.index(old)] = new
    _combo_save(oid, picks=json.dumps(picks), swaps_used=(o["swaps_used"] or 0) + 1)
    audit(uid, "combo_swap", uid, f"order {oid}: {old}->{new}")
    send(uid, f"Swap done: <b>{esc(old)}</b> comot, <b>{esc(new)}</b> enter. "
              f"Swaps left: <b>{max(0, 1 - (o['swaps_used'] or 0))}</b>. Focus now: <b>{esc(', '.join(picks))}</b>")
    do_my_combos(uid)

def combo_begin(uid, oid):
    o = combo_order(oid)
    if not o or o["tg_id"] != uid or o["status"] != "paid": return
    _combo_save(oid, started=1)
    send(uid, "You don start. Swaps don lock, but your freebies still dey My Freebies and dem never expire. "
              "Read small-small every day - na so first class dey happen.")
    do_my_combos(uid)

def handle_combo_callback(uid, data):
    parts = data.split(":")
    what = parts[1] if len(parts) > 1 else ""
    if what == "list": do_combos(uid)
    elif what == "my": do_my_combos(uid)
    elif what == "start": combo_start(uid, parts[2])
    elif what == "year": combo_year(uid, int(parts[2]), int(parts[3]))
    elif what == "fyear": combo_year(uid, int(parts[2]), int(parts[3]), friend=True)
    elif what == "style": combo_style(uid, int(parts[2]), parts[3])
    elif what == "style2": combo_pick_style(uid, int(parts[2]))
    elif what == "course": combo_course(uid, int(parts[2]), parts[3])
    elif what == "done": combo_summary(uid, int(parts[2]))
    elif what == "pay":
        o = combo_order(int(parts[2]))
        if o and o["tg_id"] == uid and o["status"] != "paid":
            do_pay(uid, level=combo_level(o), plan=o["combo"], combo_order_id=o["id"])
    elif what == "swap": combo_swap_menu(uid, int(parts[2]))
    elif what == "swapout": combo_swap_out(uid, int(parts[2]), parts[3])
    elif what == "swapin": combo_swap_in(uid, int(parts[2]), parts[3], parts[4])
    elif what == "begin": combo_begin(uid, int(parts[2]))


def do_freebies(uid):
    rows = freebies_of(uid)
    unused = [r for r in rows if not r["used_at"]]
    used = [r for r in rows if r["used_at"]]
    if not rows:
        send(uid, "<b>My Freebies</b>\n\nYour wallet is empty for now, my friend. When a combo pack "
                  "you buy carries freebies, they land here automatically the moment your payment is "
                  "verified - and they <b>never expire</b>. I will announce them here more than once "
                  "and remind you while any is unused, so nothing hides from you.",
             {"inline_keyboard": [[{"text": "See Offers 1-8", "callback_data": "stu:offers"}],
                                  [{"text": "Back", "callback_data": "stu:help"}]]})
        return
    text = "<b>My Freebies wallet</b>\n\n"
    if unused:
        text += f"<b>Ready to use ({len(unused)}) - these never expire:</b>\n" + _freebie_lines(unused) + "\n\n"
    if used:
        text += f"<b>Already used ({len(used)}):</b>\n" + _freebie_lines(used) + "\n\n"
    text += "Tap a button below when you have used one, and I will mark it for you."
    kb = [[{"text": f"Mark used: {_freebie_title(r['type'], r['title'])}"[:60],
            "callback_data": f"freebie:use:{r['id']}"}] for r in unused[:10]]
    kb.append([{"text": "See Offers 1-8", "callback_data": "stu:offers"}])
    send(uid, text, {"inline_keyboard": kb})

def mark_freebie_used(uid, fid):
    row = db("SELECT * FROM freebies WHERE id=? AND tg_id=?", (fid, uid), "one")
    if not row:
        send(uid, "I could not find that freebie in your wallet, my friend.", main_keyboard(uid))
        return False
    if row["used_at"]:
        send(uid, f"<b>{esc(_freebie_title(row['type'], row['title']))}</b> is already marked used.")
        do_freebies(uid)
        return False
    db("UPDATE freebies SET used_at=? WHERE id=? AND used_at IS NULL", (now().isoformat(), fid))
    audit(uid, "freebie_used", uid, row["type"])
    send(uid, f"Done, my friend. <b>{esc(_freebie_title(row['type'], row['title']))}</b> is marked used. "
              "Any freebie still in your wallet never expires, and I will keep reminding you about it.")
    do_freebies(uid)
    return True

def freebie_reminder_job():
    """Daily: repeat the announcement and remind frequently while any
    freebie is unused; stop for each freebie once it is used. Not sent
    on grant day (the immediate announcement already landed)."""
    sent = 0
    rows = db("SELECT * FROM freebies WHERE used_at IS NULL ORDER BY tg_id, granted_at, id", (), "all")
    by_user = {}
    for r in rows:
        granted_day = (r["granted_at"] or "")[:10]
        reminded_day = (r["last_reminded_at"] or "")[:10]
        if granted_day >= today().isoformat() or reminded_day == today().isoformat():
            continue
        by_user.setdefault(r["tg_id"], []).append(r)
    for uid, items in by_user.items():
        if announce_freebies(uid, items, repeat=True):
            for r in items:
                db("UPDATE freebies SET last_reminded_at=?, reminder_count=reminder_count+1 WHERE id=?",
                   (now().isoformat(), r["id"]))
            sent += 1
    return sent

def admin_freebies_text():
    c = freebie_counts()
    lines = [f"<b>Freebies - REFINERY</b>\n\nTotal granted: <b>{c['total']}</b> | "
             f"Unused: <b>{c['unused']}</b> | Used: <b>{c['used']}</b> | Students: <b>{c['students']}</b>"]
    by_type = db("SELECT type, COUNT(*) n, SUM(used_at IS NULL) unused FROM freebies GROUP BY type ORDER BY n DESC", (), "all")
    if by_type:
        lines.append("\n<b>By type:</b>\n" + "\n".join(
            f"    {esc(_freebie_title(r['type']))}: {r['n']} ({r['unused'] or 0} unused)" for r in by_type))
    recent = db("SELECT * FROM freebies ORDER BY id DESC LIMIT 20", (), "all")
    if recent:
        lines.append("\n<b>Latest 20:</b>")
        for r in recent:
            state = "used" if r["used_at"] else "unused"
            lines.append(f"    {label(r['tg_id'])} (<code>{r['tg_id']}</code>) - "
                         f"{esc(_freebie_title(r['type'], r['title']))} - {state} - "
                         f"from {esc(r['source_pack'] or '-')} - granted {(r['granted_at'] or '')[:10]}")
    else:
        lines.append("\nNone granted yet, Emmanuel.")
    try:
        co = db("SELECT status, COUNT(*) n FROM combo_orders GROUP BY status", (), "all")
        lines.append("\n<b>Combo orders:</b> " + (", ".join(f"{r['status']} {r['n']}" for r in co) or "none yet"))
        recent_co = db("SELECT * FROM combo_orders ORDER BY id DESC LIMIT 10", (), "all")
        for r in recent_co:
            lines.append(f"    #{r['id']} {esc(COMBO_PACKS.get(r['combo'],{}).get('name',r['combo']))} - "
                         f"{label(r['tg_id'])} - Year {r['year'] or '-'} - {r['status']} - "
                         f"picks {esc(', '.join(_combo_picks(r)) or '-')} - swaps {r['swaps_used'] or 0}/2"
                         + (" - started" if r["started"] else ""))
    except Exception:
        pass
    return "\n".join(lines)

def _fz_card_seen(uid):
    return bool(db("SELECT v FROM meta WHERE k=?", (f"fz_card_seen:{uid}",), "one"))

def _fz_mark_card_seen(uid):
    db("INSERT INTO meta (k,v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
       (f"fz_card_seen:{uid}", today().isoformat()))
awaiting_email = {}  # uid -> (level, plan)


def renew_markup(level=1):
    return {"inline_keyboard": [[{"text": f"Renew {package(level)['name']}",
                                  "callback_data": f"pay:{package(level)['level']}:monthly"}]]
            + ([[{"text": "Message me", "url": SUPPORT_URL}]] if SUPPORT_URL else [])}


RENEW_MARKUP = renew_markup(1)


def level_keyboard():
    rows = [[{"text": f"PSB Year {lvl}", "callback_data": f"level:{lvl}"}] for lvl in (1, 2, 3, 4)]
    rows.append([{"text": "See all Offers (numbered list)", "callback_data": "stu:offers"}])
    rows.append([{"text": "Fun Zone - begin your journey", "callback_data": "fz:hub"}])
    return {"inline_keyboard": rows}


def choose_level(uid):
    send(uid, "Choose your year below (Years 1-4, each with its own community and materials channel), or tap <b>Offers</b> to compare every package first. Fun Zone, explained above, is the practice arena inside this bot - free demo first, Pass only if you want unlimited.",
         level_keyboard())


def active_subs(uid):
    return [r for r in get_subs(uid) if not r["removed"] and parse_date(r["expiry"]) >= today()]


def onboarding_text(name="friend"):
    """Explain everything BEFORE any button asks for a tap or payment."""
    return (f"Welcome home, {esc(name)}. This is <b>PSB Tutorials for Years 1, 2, 3 and 4</b> - "
      "Plant Science and Biotechnology, every level, not Year 1 alone.\n\n"
      "<b>What you get for your year:</b>\n"
      "    1. Complete theory and practicals for your level: audio lessons, notes and video aids for every topic.\n"
      "    2. Your year community group with topics: Announcements, Recordings and Materials, Group Chat, Questions and Answers, Practicals.\n"
      "    3. Your private materials channel, arranged course by course.\n\n"
      "<b>What is Fun Zone?</b> Fun Zone is the practice arena inside this bot (not a group): daily quiz, "
      "CBT Test Driller with instant marking, flashcard battles with course mates, AI Tutor for midnight questions, "
      "mock exams, viva practice, leaderboard and streaks. Reading alone fit tire person; Fun Zone is where drilling turns reading into marks.\n"
      f"    - <b>Free Demo Access:</b> try Fun Zone free first - daily quiz free every day, plus small free demos of CBT, AI Tutor, viva, battle and mock. No payment to taste it.\n"
      f"    - <b>Fun Zone Pass - {naira(PRICE_FUNZONE)}/month:</b> unlimited drilling, battles, AI Tutor, mock and viva.\n\n"
      "<b>Side Hustle:</b> invite a friend, they make their first payment, 10% enters your wallet in the bot - "
      "even if you are not subscribed. Payout from 2,000 naira available.\n\n"
      "<b>Offers:</b> every package sits in one numbered list in this bot. Tap Offers, read numbers 1 to 8, "
      "then tap a number or type it, for example 1 or 1,4. Semester is best value, Bundle is your year plus Fun Zone, "
      "Exam Crash is 7 focused exam days, Practical Mastery fixes practical reports, SIWES/Project Support guides Years 3-4 logbook, report and defence.\n\n"
      "<b>Combos:</b> inside Offers, tap Combos for 5 fresh packs - Carryover Clearance, Lab Report Saver, "
      "Read With Your Padi, SIWES/Project Buddy, First Class Journey. Pick courses by hand, smart pick or surprise, "
      "swap 1-2 before you start.\n"
      "<b>Complaint:</b> any wahala at all - payment, access, lessons, payout - tap the <b>Complaint</b> button below or type /complaint. E go reach Emmanuel direct for REFINERY and he go reply you here. No suffer in silence.\n\n"
      "<b>My Freebies:</b> your wallet in this bot. Combo freebies land there "
      "automatically after verified payment, are announced more than once, reminded frequently, and never expire.\n\n"
      "Now choose your year below, or tap Offers to compare everything first.")

def _explainer_seen(uid):
    return bool(db("SELECT v FROM meta WHERE k=?", (f"explainer_seen:{uid}",), "one"))

def _explainer_mark_seen(uid):
    db("INSERT INTO meta (k,v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
       (f"explainer_seen:{uid}", today().isoformat()))

def _explainer_file_id():
    if EXPLAINER_VIDEO_FILE_ID:
        return EXPLAINER_VIDEO_FILE_ID
    row = db("SELECT v FROM meta WHERE k='explainer_video_file_id'", (), "one")
    return row["v"] if row else ""

def _cache_explainer_file_id(fid):
    if fid:
        db("INSERT INTO meta (k,v) VALUES ('explainer_video_file_id',?) "
           "ON CONFLICT(k) DO UPDATE SET v=excluded.v", (fid,))

def send_explainer(uid):
    """Send the approved explainer video. Returns True if the video went
    out; False lets the caller fall back to explanation text alone."""
    fid = _explainer_file_id()
    if fid:
        r = tg("sendVideo", chat_id=uid, video=fid, caption=EXPLAINER_CAPTION,
               supports_streaming=True)
        if r.get("ok"):
            _explainer_mark_seen(uid)
            return True
        # Stale file_id: clear cache and fall through to re-upload once.
        db("DELETE FROM meta WHERE k='explainer_video_file_id'")
    if not EXPLAINER_VIDEO_URL:
        return False
    try:
        dl = requests.get(EXPLAINER_VIDEO_URL, timeout=120)
        dl.raise_for_status()
        data = dl.content
        if len(data) < 100000 or b"ftyp" not in data[:16]:
            print("explainer download not a video", len(data))
            return False
        r = requests.post(f"{TG}/sendVideo",
                          data={"chat_id": uid, "caption": EXPLAINER_CAPTION,
                                "supports_streaming": "true"},
                          files={"video": ("PSB-First-Explainer-Every-Section.mp4",
                                           data, "video/mp4")},
                          timeout=180).json()
    except Exception as e:
        print("explainer send error", e)
        return False
    if not r.get("ok"):
        print("explainer sendVideo not ok", r.get("error_code"), r.get("description"))
        return False
    try:
        _cache_explainer_file_id(r["result"]["video"]["file_id"])
    except Exception:
        pass
    _explainer_mark_seen(uid)
    return True

def do_explainer(uid):
    if not send_explainer(uid):
        send(uid, "The explainer video did not load just now, my friend. No wahala - "
                  "the full explanation is below, and you can tap Watch explainer again anytime.",
             main_keyboard(uid))
        send(uid, onboarding_text(), main_keyboard(uid))

def do_start(uid, frm):
    awaiting_email.pop(uid, None)
    extra = ""
    act = active_subs(uid)
    if act:
        extra = "\n\nYou are already active: " + ", ".join(
            f"<b>Year {level_of(r)}</b> until <b>{fdate(parse_date(r['expiry']))}</b>" for r in act)
    # First interface: explainer video FIRST, then explanation, then
    # choose year. Returning students skip the video (Watch explainer
    # button + /explainer replay it anytime).
    if not _explainer_seen(uid):
        send_explainer(uid)  # failure falls back to text below, never blank
    send(uid, onboarding_text(frm.get('first_name') or 'friend') + extra, main_keyboard(uid))
    choose_level(uid)
    if act:
        try: prompt_profile(uid)
        except Exception: pass

def ask_email(uid, level=1, plan="monthly", combo_order_id=None):
    awaiting_email[uid] = (package(level)["level"], plan, combo_order_id) if combo_order_id else (package(level)["level"], plan)
    name = COMBO_PACKS[plan]["name"] if plan in COMBO_PACKS else package(level)["name"]
    send(uid, f"Almost there. Type the email address for your {name} payment receipt, so your proof of payment reaches you safely.",
         main_keyboard(uid))


def do_pay(uid, email=None, level=None, plan="monthly", combo_order_id=None):
    if level is None:
        choose_level(uid)
        return
    pkg = package(level)
    email = (email or get_email(uid) or "").strip().lower()
    if not valid_email(email):
        if email:
            send(uid, "Hmm, that email does not look complete. Check it well, my friend, so your receipt does not go to the wrong place.")
        ask_email(uid, pkg["level"], plan, combo_order_id)
        return
    save_email(uid, email)
    awaiting_email.pop(uid, None)
    note = ""
    row = get_sub(uid, pkg["level"])
    if row and not row["removed"] and parse_date(row["expiry"]) >= today():
        note = (f"Good news: you are active for Year {pkg['level']} until <b>{fdate(parse_date(row['expiry']))}</b>. "
                f"Renewing now <b>adds {pkg['days']} days on top</b>, so you lose nothing.\n\n")
    price, days = plan_terms(pkg["level"], plan)
    url = start_payment(uid, email, level=pkg["level"], plan=plan, combo_order_id=combo_order_id)
    if not url:
        send(uid, "Sorry, my friend, the payment link did not open just now. Give it one minute and try again; your place is still here.", main_keyboard(uid))
        return
    _pname = COMBO_PACKS[plan]["name"] if plan in COMBO_PACKS else pkg["name"]
    send(uid, note + f"One tap and you are inside. Pay <b>{naira(price)}</b> for <b>{_pname}</b> "
                     f"({days} days). Card, bank transfer and USSD all work.\n"
                     f"Receipt email: {esc(email)}\n\nAfter paying, your join links "
                     "arrive here automatically. If they do not show up within a few minutes, tap <b>I have paid</b> and I will check for you.",
         {"inline_keyboard": [[{"text": f"Pay {naira(price)} now", "url": url}],
                              [{"text": "I have paid - check now", "callback_data": "check"}],
                              [{"text": "Change email", "callback_data": f"email:{pkg['level']}"}]]
                             + ([[{"text": "Need help? Message me", "url": SUPPORT_URL}]] if SUPPORT_URL else [])})


def do_check(uid):
    if check_payments(uid):
        return
    send(uid, "I have checked, my friend, and I do not see a confirmed payment yet. Bank transfers sometimes take a few minutes to land. "
              "Try again shortly, and if it still does not show, message support with your receipt; we will sort it out together.",
         support_markup())


def support_markup():
    rows = [[{"text": "Offers - see all packages", "callback_data": "stu:offers"}],
            [{"text": "Fun Zone - begin your journey", "callback_data": "fz:hub"}],
            [{"text": "Pay / Renew", "callback_data": "stu:pay"},
             {"text": "My status", "callback_data": "stu:status"}]]
    if SUPPORT_URL:
        rows.insert(0, [{"text": "Message me on Telegram", "url": SUPPORT_URL}])
    return {"inline_keyboard": rows}


def do_contact(uid):
    send(uid, "<b>Talk to me, I dey hear you.</b>\n\nFastest way: tap <b>Complaint</b> below, pick the category, write am as e be - e go reach me direct for REFINERY and I go reply you here. If it is about a payment, include your receipt or reference so I can help you faster.",
         {"inline_keyboard":[[{"text":"Complaint - talk to Emmanuel","callback_data":"comp:open"}]]})


def do_status(uid):
    rows = [r for r in get_subs(uid) if not r["removed"]]
    if not rows:
        send(uid, "You have not started yet, and that is okay. Your first step is simple: tap <b>Pay</b>, choose your level, and let us begin together. Or tap <b>Fun Zone</b> below and begin free today.", student_markup())
        return
    blocks, renew_level = [], None
    for row in rows:
        lvl = level_of(row)
        exp = parse_date(row["expiry"])
        d = (exp - today()).days
        if d >= 0:
            text = (f"<b>{package(lvl)['name']}</b>\nActive and running\nExpires: <b>{fdate(exp)}</b>\n"
                    f"Days left: <b>{d}</b>\n{bar(d, lvl)}")
            if d <= REMIND_DAYS:
                text += "\nRenew early, my friend, and the new days add on top. No waste."
                renew_level = lvl
        else:
            left = GRACE_DAYS + d + 1
            text = (f"<b>{package(lvl)['name']}</b>\nExpired {-d} day(s) ago ({fdate(exp)})\n"
                    f"Access ends in <b>{left} day(s)</b>. Renew now and keep your momentum; do not let a small gap scatter your reading.")
            renew_level = lvl
        blocks.append(text)
    send(uid, "<b>Your subscriptions, at a glance</b>\n\n" + "\n\n".join(blocks)
         + "\n\nFun Zone is always one tap away below - daily quiz, battles, AI Tutor and more.",
         {"inline_keyboard": ([[{"text": f"Renew {package(renew_level)['name']}",
                                 "callback_data": f"pay:{package(renew_level)['level']}:monthly"}]] if renew_level else [])
          + [[{"text": "Fun Zone - begin your journey", "callback_data": "fz:hub"}],
             [{"text": "My links", "callback_data": "stu:links"},
              {"text": "Help", "callback_data": "stu:help"}]]})


def do_links(uid):
    act = active_subs(uid)
    if act:
        for row in act:
            lvl = level_of(row)
            if lvl == FUNZONE_LEVEL:
                send(uid, "Fun Zone lives <b>right here inside the bot</b> - no group link needed. Tap below and begin.",
                     {"inline_keyboard": [[{"text": "OPEN FUN ZONE", "callback_data": "fz:hub"}]]})
                continue
            links, errs = invite_links(lvl)
            if links:
                send(uid, f"Here you go, my friend: fresh one-time <b>Year {lvl}</b> join links, valid 24 hours. Tap and come inside:",
                     {"inline_keyboard": [[{"text": t, "url": u}] for t, u in links]})
            else:
                alert_admins(f"⚠️ Could not create Year {lvl} links for {label(uid)}: {esc('; '.join(errs))}")
                send(uid, f"Sorry, your Year {lvl} links did not open just now. I have alerted the admin; please hold on small, help is coming.",
                     main_keyboard(uid))
    elif any(not r["removed"] for r in get_subs(uid)):
        send(uid, "Your subscription has expired, but your journey does not have to stop here. Renew and your new links will open.", RENEW_MARKUP)
    else:
        send(uid, "You need an active subscription first, my friend. Tap <b>Pay</b> and let us get you inside.", main_keyboard(uid))


def do_receipts(uid):
    rows = db("SELECT * FROM payments WHERE tg_id=? ORDER BY paid_at DESC LIMIT 10", (uid,), "all")
    if not rows:
        send(uid, "No payments here yet. When you make your first one, your receipt will live here for easy reference.", main_keyboard(uid))
        return
    lines = [f"• Year {level_of(r)}: {naira(r['amount'])} on {fdate(datetime.fromisoformat(r['paid_at']).date())} "
             f"(<code>{esc(r['ref'])}</code>)" for r in rows]
    send(uid, "<b>Your last payments</b>\n\n" + "\n".join(lines), main_keyboard(uid))


def do_help(uid):
    send(uid, "<b>PSB Tutorials Years 1-4 - let me clear the road for you</b>\n\nThis bot serves Plant Science and Biotechnology Years 1, 2, 3 and 4. <b>Fun Zone</b> is the practice arena inside the bot: quiz, CBT drilling, battles, AI Tutor, mock and viva - free demo first, Pass for unlimited. <b>Side Hustle</b> pays 10% when a friend you invite first pays, even if you are not subscribed.\n\n<b>Packages:</b> tap <b>Offers</b> below - every offer is in one numbered list. Tap a number, or type it, for example 1 or 1,4. Each level has its own group and materials channel.\n\n"
              "<b>How do I pay?</b> Tap Pay, choose your level, type your email, and use the button. "
              "Card, bank transfer and USSD all work; choose the one your pocket understands.\n\n"
              "<b>I paid but got no links.</b> Do not panic. Tap I have paid under the payment message, or wait a few minutes for the bank to confirm.\n\n"
              "<b>My link expired.</b> No wahala. Tap My links for fresh ones.\n\n"
              "<b>Can I renew early?</b> Yes, and you lose nothing. Days are added on top of that level's remaining days.\n\n"
              "<b>Your voice matters.</b> Tap <b>Suggest a topic</b> or type /suggest to tell us the course or topic you need most. We read every one and build what students ask for.\n\n"
              "<b>Your profile:</b> tap <b>My profile</b> or /profile so we know your name, level, school and weak courses and can guide you personally. It never blocks your access.\n\n"
              "<b>Fun Zone:</b> tap your avatar <b>Fun Zone</b> button below anytime - it is always on your keyboard - then tap <b>CHOOSE MY AVATAR</b> first and <b>BEGIN YOUR JOURNEY</b> on the card that pops up. Privacy: Telegram Settings, Privacy and Security, Phone Number Nobody, Forwarded Messages Nobody. Free daily quiz, leaderboard and study partner first; CBT drills, battles and AI Tutor on the Pass.\n\n"
              "<b>Combos:</b> tap <b>Offers</b>, then <b>Combos</b> - 5 fresh packs with freebies. /combos opens them, /mycombos shows your pack, swaps and start button.\n\n"
              "<b>My Freebies:</b> tap <b>My Freebies</b> or /freebies for your wallet. Combo-pack freebies land there automatically after verified payment and never expire; I remind you while any is unused.\n\n"
              "<b>Complaint:</b> any wahala - payment, access, lessons, Fun Zone, payout, person matter - tap <b>Complaint</b> below or type /complaint. Write am as e be; Emmanuel go see am for REFINERY and reply you here.\n\n"
              "<b>Reminders:</b> I will gently remind you before each level ends and for a few days after, so access never catches you unawares."
              + (f"\n\nNeed a human? {esc(SUPPORT)}" if SUPPORT else ""), support_markup())


# ============================ Offers (one place) ============================
# Every package in ONE numbered list. Tap a number or type it (1, or 1,4).
_offers_state = {}   # uid -> True while the numbered list is open
_offer_queue = {}    # uid -> [offer numbers still to start, in order]

def offers_list():
    # Every offer carries an explanatory writeup under it (owner rule):
    # what it is, who it is for, what you get - before any tap or payment.
    return [
        (1, f"Semester - {naira(PRICE_SEMESTER)} for 3 months (BEST VALUE)",
         "Your full year level for the whole semester: complete theory and practicals, audio lessons, notes and video aids for every topic, your year community group and private materials channel. Pay once, renew nothing for 3 months, and save " + naira(4999*3-PRICE_SEMESTER) + " against paying monthly. Best if you want peace of mind all semester."),
        (2, f"One Month Level Access - {naira(PACKAGES[1]['price'])}/month",
         "Your full year level for 30 days: complete theory and practicals for your level, audio lessons, notes and video aids for every topic, your year community group and private materials channel. Best if you want to start small and renew month by month; renewing early adds days on top, you lose nothing."),
        (3, f"Year + Fun Zone Bundle - {naira(PRICE_BUNDLE)}/month",
         "Your year level plus Fun Zone together for 30 days: all your lessons (audio, notes, video aids, community, channel) plus the practice arena inside this bot - CBT drilling, flashcard battles, AI Tutor, mock and viva. Save " + naira(4999+PRICE_FUNZONE-PRICE_BUNDLE) + " every month against buying both separately. Best if you want lessons plus drilling in one payment."),
        (4, f"Fun Zone Pass - {naira(PRICE_FUNZONE)}/month",
         "Fun Zone is the practice arena inside this bot (not a group): unlimited CBT Test Driller with instant marking, flashcard battles with course mates, AI Tutor for midnight questions, mock exams, viva practice, leaderboard and streaks, for 30 days. Try Free Demo Access free first, then join Pass only if you want unlimited."),
        (5, f"Exam Crash Pass - {naira(PRICE_CRASH)}/7 days",
         "7 focused days before your exam, inside this bot: mock exams with marking guidance, viva drill practice and CBT drilling to test yourself under time. Best when exam is close and you need sharp revision, not full lessons."),
        (6, f"Practical Mastery - {naira(PRICE_PRACTICAL)}/month",
         "For practical marks, for 30 days: report templates, sample data, calculations and viva answers, step by step, so your practical report presentation no go leak marks. Best if practicals and lab reports are your weak side."),
        (7, f"SIWES/Project Support - {naira(PRICE_SIWES)}/month",
         "For Years 3-4 SIWES and final project, for 30 days: logbook writing, report structure, seminar and defence preparation, and project guidance, with priority answers first. Best if SIWES or project wahala dey near."),
        (8, "Side Hustle - earn 10% cash",
         "Earn money by inviting friends: share your personal link, and 10% of their first payment enters your wallet in this bot, plus 7 days free for you. You can earn even if you are not currently subscribed. Payout from " + naira(2000) + " available, after a 7-day hold."),
    ]

def offers_text():
    lines = ["<b>OFFERS - everything in one place</b>", "",
             "Welcome, my friend. No more hunting through menus. Read the list, then tap a number below, or type the number here, for example <b>1</b> or <b>1,4</b> for two offers.", ""]
    for n, title, brief in offers_list():
        lines.append(f"    {n}. <b>{title}</b>")
        lines.append(f"        {brief}")
    lines += ["", "    <b>Combos - 5 fresh packs + freebies wey never expire</b>",
              "        Tap <b>Combos</b> below to open them. Every combo: pick your year and focus courses (hand pick, smart pick or surprise), swap 1-2 courses before you start, freebies land in My Freebies automatically and never expire."]
    for _i, _key in enumerate(COMBO_ORDER, 1):
        _c = COMBO_PACKS[_key]
        lines.append(f"        {_i}. <b>{_c['name']} - {naira(_c['price'])}</b>")
        lines.append(f"            {_c['brief']}")
        lines.append("            Free: " + ", ".join(f["title"].lower() for f in _c["freebies"]) + ".")
    lines += [
              "", COMPLAINT_LINE,
              "", "My honest advice: number <b>1</b> if you want peace all semester, number <b>3</b> if you want lessons plus drilling, and number <b>8</b> if you want your reading to start paying you back."]
    return "\n".join(lines)

def offers_markup():
    rows = []
    labels = ["1 Semester", "2 One Month Level Access", "3 Bundle", "4 Fun Zone",
              "5 Exam Crash", "6 Practical", "7 SIWES/Project", "8 Side Hustle"]
    for i in range(0, 8, 2):
        rows.append([{"text": labels[i], "callback_data": f"offer:{i+1}"},
                     {"text": labels[i+1], "callback_data": f"offer:{i+2}"}])
    rows.append([{"text": "Combos - 5 fresh packs + freebies", "callback_data": "combo:list"}])
    rows.append([{"text": "Complaint - talk to Emmanuel", "callback_data": "comp:open"}])
    return {"inline_keyboard": rows}

def do_offers(uid):
    _offers_state[uid] = True
    send(uid, offers_text(), offers_markup())

def parse_offer_numbers(text):
    t = (text or "").strip().replace(" ", "")
    if not re.fullmatch(r"[1-8](,[1-8])*", t):
        return None
    out = []
    for x in t.split(","):
        if int(x) not in out:
            out.append(int(x))
    return out

def choose_offers(uid, nums):
    _offers_state.pop(uid, None)
    names = {n: t for n, t, _ in offers_list()}
    if len(nums) > 1:
        send(uid, "<b>You picked " + ", ".join(str(n) for n in nums) + ".</b>\n"
             + "\n".join(f"    {n}. {names[n]}" for n in nums)
             + "\n\nWe will start them one by one, in your order. Nothing is forced; stop anytime with /cancel.")
    _offer_queue[uid] = list(nums)
    start_next_offer(uid)

def offer_continue_prompt(uid):
    q = _offer_queue.get(uid) or []
    if q:
        send(uid, f"One more from your list: offer <b>{q[0]}</b>. Tap below when you are ready, or /cancel to stop here.",
             {"inline_keyboard": [[{"text": f"Continue with offer {q[0]}", "callback_data": "offer:next"}]]})
        return True
    return False

def start_next_offer(uid):
    q = _offer_queue.get(uid) or []
    if not q:
        _offer_queue.pop(uid, None)
        return
    n = q.pop(0)
    _offer_queue[uid] = q
    if n in (1, 2, 3):
        plan = {1: "Semester (3 months)", 2: "One Month Level Access", 3: "Year + Fun Zone Bundle"}[n]
        send(uid, f"<b>Offer {n}: {plan}.</b>\nWhich year are you in? Tap your year below and I will take you straight to payment.",
             {"inline_keyboard": [[{"text": f"Year {lvl}", "callback_data": f"offer:year:{lvl}:{n}"}]
                                  for lvl in (1, 2, 3, 4)]})
    elif n == 8:
        do_refer(uid)
        offer_continue_prompt(uid)
    else:
        level = {4: FUNZONE_LEVEL, 5: CRASH_LEVEL, 6: PRACTICAL_LEVEL, 7: SIWES_LEVEL}[n]
        do_pay(uid, level=level)
        offer_continue_prompt(uid)

def offer_year_chosen(uid, lvl, n):
    plan = {1: "semester", 2: "monthly", 3: "bundle"}[n]
    do_pay(uid, level=lvl, plan=plan)
    offer_continue_prompt(uid)

# ---- Sales script pools: never repeated until the pool is exhausted ----
# {guide} and {cta} are filled per audience (group deep link / private tap).
SIDE_HUSTLE_SCRIPTS = [
 "Welcome, family. Your course mates are already reading with audio lessons and drilling in Fun Zone. What if bringing them here also paid you? That is <b>Side Hustle</b>: invite a friend, they make their first payment, and <b>10% of it enters your wallet</b>, plus 7 days free for you.\n{guide}\n{cta}",
 "Good day, my people. Data money, transport money, handout money - student life no dey smile. <b>Side Hustle</b> lets your PSB reading help your pocket: share your link, a friend pays, you earn <b>10% cash</b>.\n{guide}\n{cta}",
 "Hello, champions. One semester friend through your link means <b>1,299 naira</b> in your wallet. Two friends, and payout opens. That is <b>Side Hustle</b>, built for students who already gist with their course mates.\n{guide}\n{cta}",
 "Welcome home. You do not need a shop or capital to earn here. Your phone and your course mates are enough: <b>Side Hustle</b> pays you <b>10% of every friend's first payment</b>, tracked openly in your wallet.\n{guide}\n{cta}",
 "My friend, hear this well. The same link that helps your friend pass can also help you eat. <b>Side Hustle</b>: they pay, you earn 10%, and 7 free days land on your subscription.\n{guide}\n{cta}",
 "Good evening, family. While some students only spend on data, smart ones let their network pay them back. Join <b>Side Hustle</b>, share your personal link, and watch your wallet grow with every paid friend.\n{guide}\n{cta}",
 "Welcome, scholar. Your wallet shows everything plainly: on hold, available, paid out. No stories. <b>Side Hustle</b> pays 10% when your friend makes their first payment, withdrawable from 2,000 naira.\n{guide}\n{cta}",
 "Hello, my people. Think of the friend who always asks you for notes before exams. Send them your <b>Side Hustle</b> link instead: they get complete audio, notes and drilling, you get <b>10% cash</b>.\n{guide}\n{cta}",
 "Good morning, champions. Ten course mates, one honest recommendation each, and your own semester could pay for itself. That is the quiet power of <b>Side Hustle</b>.\n{guide}\n{cta}",
 "Welcome, family. Earning here is simple and clean: no selling pressure, no chasing anybody. Share your link, the bot tracks it, and <b>10% of their first payment</b> is yours after a 7-day hold.\n{guide}\n{cta}",
 "My people, exam season is when everybody suddenly needs help. Be the friend who already has the answer, and let <b>Side Hustle</b> pay you 10% for pointing them right.\n{guide}\n{cta}",
 "Hello, friend. Your reading group already trusts your judgement. Turn that trust into income with <b>Side Hustle</b>: 10% cash, 7 days free, wallet you can check anytime.\n{guide}\n{cta}",
 "Welcome home, scholar. A monthly friend earns you 499 naira. A semester friend earns you 1,299. Small by small, <b>Side Hustle</b> builds real money from real help.\n{guide}\n{cta}",
 "Good day, family. Nobody said student income must come from stress. <b>Side Hustle</b> rewards you for what you already do: telling your people where the good material is.\n{guide}\n{cta}",
 "Hello, champions. Payout is not a promise in the air: request from 2,000 naira available, admin approves, bank alert follows. Start your <b>Side Hustle</b> wallet today.\n{guide}\n{cta}",
 "Welcome, my friend. The best time to share your link is before tests start scattering everybody. Early birds earn first with <b>Side Hustle</b>.\n{guide}\n{cta}",
 "My people, your status views are worth something. Post your <b>Side Hustle</b> link once, let curious course mates tap, and earn 10% when they pay.\n{guide}\n{cta}",
 "Good evening, scholar. Help a friend escape last-minute cramming and get paid for the rescue. <b>Side Hustle</b> gives you 10% plus 7 free days, every first payment.\n{guide}\n{cta}",
 "Hello, family. Imagine your subscription renewing itself because friends joined through you. That is exactly what <b>Side Hustle</b> was built to do.\n{guide}\n{cta}",
 "Welcome, champion. No capital, no inventory, no wahala. Just your link, your people, and a wallet that grows. <b>Side Hustle</b> is open to every member.\n{guide}\n{cta}",
 "My friend, your course rep days are not needed here; the bot does the tracking. You only share. <b>Side Hustle</b> pays 10% cash on first payments, automatically recorded.\n{guide}\n{cta}",
 "Good morning, family. One good recommendation in your department group can feed your wallet for weeks. Make it count with <b>Side Hustle</b>.\n{guide}\n{cta}",
 "Hello, scholar. Friends who join through you get audio, notes, video aids and Fun Zone. You get 10% and free days. Everybody wins; that is <b>Side Hustle</b>.\n{guide}\n{cta}",
 "Welcome home, my people. Do not just read and pass alone. Bring your circle along, earn 10% each, and let <b>Side Hustle</b> turn your influence into income.\n{guide}\n{cta}",
]
OFFERS_SCRIPTS = [
 "Welcome, family. Everything PSB now sits in one place: the <b>Offers</b> list. Semester, monthly, bundle, Fun Zone, crash, practical, SIWES and Side Hustle, numbered 1 to 8. No more scattered menus.\n{guide}\n{cta}",
 "Good day, my people. Confused about which package fits your pocket? Open <b>Offers</b>, read the numbered list, and type the number. Simple as that.\n{guide}\n{cta}",
 "Hello, champions. Best value first: offer <b>1</b>, semester for 3 months, saves you 1,998 naira. See it beside every other choice in <b>Offers</b> and decide with clear eyes.\n{guide}\n{cta}",
 "Welcome home. Want lessons plus drilling together? Offer <b>3</b>, the Year and Fun Zone Bundle, saves you money every month. Find it in <b>Offers</b>.\n{guide}\n{cta}",
 "My friend, exam is close and panic is rising? Offer <b>5</b>, Exam Crash for 7 days, is built for exactly this week. Open <b>Offers</b> and type 5.\n{guide}\n{cta}",
 "Good evening, family. Practical marks should not leak because of report presentation. Offer <b>6</b>, Practical Mastery, fixes templates, data and calculations. See <b>Offers</b>.\n{guide}\n{cta}",
 "Welcome, scholar. Years 3 and 4, SIWES and project wahala has its own answer: offer <b>7</b>. Logbook, report and defence guidance, inside <b>Offers</b>.\n{guide}\n{cta}",
 "Hello, my people. Reading alone fit tire person. Offer <b>4</b>, Fun Zone Pass, brings CBT drilling, battles and the AI Tutor into your pocket. Open <b>Offers</b>, type 4.\n{guide}\n{cta}",
 "Good morning, champions. Start small with offer <b>2</b>, One Month Level Access, or settle the whole semester with offer <b>1</b>. Both are waiting in <b>Offers</b>, numbered and clear.\n{guide}\n{cta}",
 "Welcome, family. You can even pick two offers at once: type <b>1,4</b> and the bot walks you through them one by one. That is the new <b>Offers</b> list working for you.\n{guide}\n{cta}",
 "My people, no more asking which button does what. One tap on <b>Offers</b> shows every package, every price, every benefit, in order.\n{guide}\n{cta}",
 "Hello, friend. Your pocket and your timetable are different from your neighbour's, so the choice should be yours. Compare all 8 in <b>Offers</b> and type your number.\n{guide}\n{cta}",
 "Welcome home, scholar. Audio in the bus, notes in your room, drilling before sleep. The package that carries it all starts in <b>Offers</b>.\n{guide}\n{cta}",
 "Good day, family. Semester students sleep well: one payment, three months, no renewal chasing. Offer <b>1</b> in <b>Offers</b> is the peace-of-mind choice.\n{guide}\n{cta}",
 "Hello, champions. Battles with course mates, AI Tutor at midnight, mock exams before the real one. That life is offer <b>4</b>, inside <b>Offers</b>.\n{guide}\n{cta}",
 "Welcome, my friend. If practicals are your weak point, do not suffer in silence. Offer <b>6</b> was made for you, and it is one typed number away in <b>Offers</b>.\n{guide}\n{cta}",
 "My people, final year project fear is real, but guidance changes everything. Offer <b>7</b> in <b>Offers</b> walks you from logbook to defence.\n{guide}\n{cta}",
 "Good evening, family. Seven focused days can rescue an exam. Mock, marking guidance, viva drill: offer <b>5</b>, waiting in <b>Offers</b>.\n{guide}\n{cta}",
 "Hello, scholar. Bundle students get the full house: lessons for the head, drilling for the exam hall. Offer <b>3</b>, see it in <b>Offers</b>.\n{guide}\n{cta}",
 "Welcome, champions. Prices are plain, benefits are numbered, and your next step is one tap. That is how <b>Offers</b> respects your time.\n{guide}\n{cta}",
 "My friend, your course mates are not smarter; they are simply more organised. Join them through <b>Offers</b> and pick your number today.\n{guide}\n{cta}",
 "Good morning, family. From first year foundations to final year defence, there is an offer with your name on it. Open <b>Offers</b> and find yours.\n{guide}\n{cta}",
 "Hello, my people. Do not wait until revision week to discover what you needed. Browse <b>Offers</b> now, while choosing is still calm.\n{guide}\n{cta}",
 "Welcome home, scholar. One list, eight doors, and every door leads somewhere useful. Tap <b>Offers</b>, type your number, and walk in.\n{guide}\n{cta}",
]

FREE_TASTING_SCRIPTS = [
 "Welcome, family. You do not need to pay first to know whether Fun Zone can help you. <b>Free Demo Access</b> gives you a real demo today: CBT questions, AI Tutor help and viva practice, so your eyes can see the value before your pocket decides.\n{guide}\n{cta}",
 "Good day, my people. Cramming the night before an exam is painful, but drilling small small every day builds confidence. Try the CBT Driller free today and feel the difference instant marking makes.\n{guide}\n{cta}",
 "Hello, champions. That topic that refused to enter your head at midnight? The AI Tutor is waiting, and your first questions today are free under <b>Free Demo Access</b>. Ask, understand, then decide.\n{guide}\n{cta}",
 "Welcome home. Viva fear is real, but practice removes shame. Use your free viva demo today, answer in your own words, and walk into that practical room calmer.\n{guide}\n{cta}",
 "My friend, reading alone can tire somebody. Battle a course mate with flashcards this week, free, and let friendly competition wake your memory up.\n{guide}\n{cta}",
 "Good evening, family. A mock demo today can show you your weak topics before the real exam exposes them. Five questions, honest marking, clear next step.\n{guide}\n{cta}",
 "Welcome, scholar. Your free tries reset, so today is a fresh chance: CBT, AI Tutor and viva demos are waiting inside Fun Zone. Do not let them waste.\n{guide}\n{cta}",
 "Hello, my people. Smart students test before they commit. <b>Free Demo Access</b> lets you touch the Pass perks first, then join unlimited when the value is clear to you.\n{guide}\n{cta}",
 "Good morning, champions. Five focused minutes of drilling can beat one hour of scattered reading. Start with your free CBT demo and build your streak.\n{guide}\n{cta}",
 "Welcome, family. The Daily Quiz is free every day, and <b>Free Demo Access</b> adds CBT, tutor, viva, battle and mock tastes on top. That is real value before payment.\n{guide}\n{cta}",
 "My people, exam confidence is not magic; it is repeated practice with feedback. Try the marking and guidance free today, then go unlimited when you are ready.\n{guide}\n{cta}",
 "Hello, friend. If a course is worrying you, bring one question to the AI Tutor free today. A clear answer at the right time can save a whole evening.\n{guide}\n{cta}",
 "Welcome home, scholar. Your remaining free tries are shown plainly on the card, no guessing and no trap. Use them, enjoy them, then choose the Pass if you want more.\n{guide}\n{cta}",
 "Good day, family. Course mates who drill daily enter exams differently. Join them with a free demo today and see your own score move.\n{guide}\n{cta}",
 "Hello, champions. Practical viva questions sound easier after you have practised them once. Your free viva demo is that safe first practice.\n{guide}\n{cta}",
 "Welcome, my friend. Do not only hear that Fun Zone is sweet; try it yourself. CBT, AI Tutor, battles, mock and viva are open in small free portions today.\n{guide}\n{cta}",
]
SCRIPT_POOLS = {"side_hustle": SIDE_HUSTLE_SCRIPTS, "offers": OFFERS_SCRIPTS, "free_tasting": FREE_TASTING_SCRIPTS}

def _season_variant():
    m = today().month
    if m in (12, 1):
        return "New season, fresh start, family. "
    if m in (3, 4, 7, 8):
        return "Exam season is near, champions. "
    if m in (9, 10):
        return "New session energy, my people. "
    return "This season, my friend, "

def next_script(pool, audience, guide, cta):
    """Next unused script for this audience; no repeat until pool exhausted,
    then a new cycle (reshuffled) with a date/season variant opening."""
    scripts = SCRIPT_POOLS[pool]
    row = db("SELECT COALESCE(MAX(cycle),0) c FROM script_usage WHERE audience=? AND pool=?",
             (audience, pool), "one")
    cycle = row["c"] if row else 0
    used = {r["idx"] for r in db(
        "SELECT idx FROM script_usage WHERE audience=? AND pool=? AND cycle=?",
        (audience, pool, cycle), "all")}
    fresh = [i for i in range(len(scripts)) if i not in used]
    if not fresh:
        cycle += 1
        fresh = list(range(len(scripts)))
    idx = random.choice(fresh)
    db("INSERT OR IGNORE INTO script_usage (audience,pool,idx,cycle,used_at) VALUES (?,?,?,?,?)",
       (audience, pool, idx, cycle, now().isoformat()))
    text = scripts[idx].format(guide=guide, cta=cta)
    if pool == "side_hustle":
        text += "\nRemember: you can earn even if you are <b>not currently subscribed</b> - starting the bot is enough."
    if pool == "free_tasting":
        text += ("\nWant unlimited? Fun Zone Pass is <b>2,999 naira/month</b> - tap <b>Offers</b> and choose number <b>4</b>."
                 "\nAnd <b>Side Hustle</b> (Offers number <b>8</b>): earn 10% when a friend you invite makes their first payment, "
                 "even if you are <b>not currently subscribed</b>.")
    if cycle > 0:
        text = _season_variant() + text[0].lower() + text[1:]
    return text


# ============================== Admin tools ==============================
ADMIN_CMDS = {"/admin", "/refinery", "/stats", "/members", "/expiring", "/find", "/grant", "/extend", "/revoke",
              "/broadcast", "/announce", "/export", "/backup", "/suggestions", "/students", "/exportstudents"}


def parse_level_token(tok, default=1):
    """Accept 2, y2, year2, level2 (case-insensitive); else default."""
    if tok is None:
        return default
    t = str(tok).strip().lower().replace("year", "").replace("level", "").lstrip("y")
    return int(t) if t in ("1","2","3","4","5","6","7","8") else default


def stats_text():
    t = today()
    subs = db("SELECT tg_id, level, expiry FROM subs WHERE removed=0", (), "all")
    active = soon = grace = unreachable = 0
    per_level = {lvl: 0 for lvl in (1,2,3,4,5,6,7,8)}
    seen_unreachable = set()
    for r in subs:
        d = (parse_date(r["expiry"]) - t).days
        if d >= 0:
            active += 1
            per_level[level_of(r)] += 1
            soon += 1 if d <= 7 else 0
        else:
            grace += 1
        if r["tg_id"] not in seen_unreachable:
            u = db("SELECT blocked FROM users WHERE tg_id=?", (r["tg_id"],), "one")
            if u is None or u["blocked"]:
                unreachable += 1
                seen_unreachable.add(r["tg_id"])
    ym, ymd = t.strftime("%Y-%m"), t.isoformat()
    rm = db("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM payments WHERE substr(paid_at,1,7)=?", (ym,), "one")
    rt = db("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM payments WHERE substr(paid_at,1,10)=?", (ymd,), "one")
    ra = db("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM payments", (), "one")
    users = db("SELECT COUNT(*) c FROM users", (), "one")["c"]
    levels_line = " · ".join(f"Y{lvl}: {per_level[lvl]}" for lvl in (1, 2, 3, 4)) + f" · FunZone: {per_level[5]}"
    text = (f"\U0001F4CA <b>Stats</b>\n\nActive subscriptions: <b>{active}</b> ({levels_line})\nExpiring within 7 days: <b>{soon}</b>\n"
            f"In grace period: <b>{grace}</b>\n\nToday: {naira(rt['s'])} ({rt['c']} payments)\n"
            f"This month: {naira(rm['s'])} ({rm['c']} payments)\nAll time: {naira(ra['s'])} ({ra['c']} payments)\n\n"
            f"People who started the bot: {users}")
    if unreachable:
        text += (f"\n\n\u26a0\ufe0f {unreachable} member(s) cannot receive my messages (they have not started the bot "
                 "or blocked it), so they will get no reminders.")
    return text


def member_lines(rows):
    t = today()
    out = []
    for r in rows:
        d = (parse_date(r["expiry"]) - t).days
        flag = "\u26a0\ufe0f" if d < 0 else ("\u23f3" if d <= REMIND_DAYS else "\u2705")
        out.append(f"{flag} Y{level_of(r)} {label(r['tg_id'])} <code>{r['tg_id']}</code> - {fdate(parse_date(r['expiry']))} ({d}d)")
    return out


def send_long(uid, text):
    for i in range(0, len(text), 3800):
        send(uid, text[i:i + 3800])


def do_members(uid, level=None):
    if level:
        rows = db("SELECT tg_id, level, expiry FROM subs WHERE removed=0 AND level=? ORDER BY expiry", (level,), "all")
        title = f"{_level_name(level)} members"
    else:
        rows = db("SELECT tg_id, level, expiry FROM subs WHERE removed=0 ORDER BY level, expiry", (), "all")
        title = "Members (all levels)"
    send_long(uid, f"\U0001F465 <b>{title}: {len(rows)}</b>\n\n" + ("\n".join(member_lines(rows)) or "None yet."))


def do_expiring(uid, days=7, level=None):
    end = (today() + timedelta(days=days)).isoformat()
    if level:
        rows = db("SELECT tg_id, level, expiry FROM subs WHERE removed=0 AND level=? AND expiry<=? ORDER BY expiry",
                  (level, end), "all")
    else:
        rows = db("SELECT tg_id, level, expiry FROM subs WHERE removed=0 AND expiry<=? ORDER BY level, expiry", (end,), "all")
    send_long(uid, f"\u23f3 <b>Expiring within {days} days (and overdue): {len(rows)}</b>\n\n"
              + ("\n".join(member_lines(rows)) or "Nobody."))


def do_find(uid, q):
    q = q.strip()
    if q.lstrip("-").isdigit():
        row = db("SELECT tg_id FROM users WHERE tg_id=? UNION SELECT tg_id FROM subs WHERE tg_id=?", (int(q), int(q)), "one")
    elif q.startswith("@"):
        row = db("SELECT tg_id FROM users WHERE username=?", (q[1:].lower(),), "one")
    else:
        row = db("SELECT tg_id FROM emails WHERE lower(email)=? ", (q.lower(),), "one")
    if not row:
        send(uid, "I could not find that person yet. They may not have opened @Ustpaymentbot and tapped Start. Tap Find a person and try their @username, ID or email.", admin_markup())
        return
    t = row["tg_id"]
    subs = get_subs(t)
    pay = db("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM payments WHERE tg_id=?", (t,), "one")
    if subs:
        parts = []
        for sub in subs:
            if sub["removed"]:
                parts.append(f"Year {level_of(sub)}: removed (expired)")
            else:
                d = (parse_date(sub["expiry"]) - today()).days
                parts.append(f"Year {level_of(sub)}: until {fdate(parse_date(sub['expiry']))} ({d} days)")
        state = "; ".join(parts)
    else:
        state = "Never subscribed"
    send(uid, f"\U0001F50E <b>{label(t)}</b>\nID: <code>{t}</code>\nEmail: {esc(get_email(t) or 'not given')}\n"
              f"Status: {state}\nPayments: {pay['c']} ({naira(pay['s'])})")


def export_csv():
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["telegram_id", "level", "name", "username", "email", "expires", "days_left", "status"])
    rows = db("SELECT s.tg_id, s.level, s.expiry, s.removed, e.email, u.first_name, u.username FROM subs s "
              "LEFT JOIN emails e ON e.tg_id=s.tg_id LEFT JOIN users u ON u.tg_id=s.tg_id ORDER BY s.level, s.expiry", (), "all")
    for r in rows:
        d = (parse_date(r["expiry"]) - today()).days
        status = "removed" if r["removed"] else ("active" if d >= 0 else "grace")
        w.writerow([r["tg_id"], level_of(r), r["first_name"] or "", r["username"] or "", r["email"] or "", r["expiry"], d, status])
    return out.getvalue().encode("utf-8-sig")


def backup_bytes():
    tmp = DB_PATH + ".bak"
    with lock:
        src, dst = sqlite3.connect(DB_PATH), sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    with open(tmp, "rb") as f:
        data = f.read()
    try:
        os.remove(tmp)
    except OSError:
        pass
    return data


def bulk_send(ids, body, admin_id):
    sent = failed = 0
    for i in ids:
        if send(i, body, html_mode=False):
            sent += 1
        else:
            failed += 1
        time.sleep(0.05)
    send(admin_id, f"\U0001F4E3 Broadcast finished: {sent} delivered, {failed} could not be reached.")



# --- Guided admin flows: buttons + plain English, no syntax to memorise ---
_admin_state = {}  # uid -> {action, step, target, levels, days, body, kind}

def _level_name(lvl):
    return package(lvl)["name"] if lvl in BOT_ONLY_LEVELS else f"Year {lvl}"

def _levels_name(levels):
    if levels == [1, 2, 3, 4]:
        return "All Years (1-4)"
    if levels == [1, 2, 3, 4, 5]:
        return "All access (Years 1-4 + Fun Zone)"
    return ", ".join(_level_name(l) for l in levels)

def admin_markup():
    c=mod_counts()
    return {"inline_keyboard": [
        [{"text": f"Moderator queue ({c['unanswered']})", "callback_data": "a:modqueue"},
         {"text": f"Urgent ({c['urgent']})", "callback_data": "a:modqueue"}],
        [{"text": f"Muted/Banned ({c['muted']+c['banned']})", "callback_data": "a:sanctions"},
         {"text": "Top helpers", "callback_data": "a:helpers"}],
        [{"text": "Weekly digest on/off", "callback_data": "a:digesttoggle"},
         {"text": "Send digest now", "callback_data": "a:digestnow"}],
        [{"text": "Give free access", "callback_data": "a:grant"},
         {"text": "Remove access", "callback_data": "a:revoke"}],
        [{"text": "Find a person", "callback_data": "a:find"},
         {"text": "Stats / money", "callback_data": "a:stats"}],
        [{"text": "Members", "callback_data": "a:members"},
         {"text": "Expiring soon", "callback_data": "a:expiring"}],
        [{"text": "Message active members", "callback_data": "a:broadcast"},
         {"text": "Message everyone", "callback_data": "a:announce"}],
        [{"text": "Suggestions", "callback_data": "a:suggestions"},
         {"text": "Students", "callback_data": "a:students"}],
        [{"text": "Export members", "callback_data": "a:export"},
         {"text": "Backup", "callback_data": "a:backup"}],
        [{"text": "Announce new drop", "callback_data": "a:newdrop"},
         {"text": "Side Hustle payouts", "callback_data": "a:payouts"}],
        [{"text": f"Freebies / Combos ({freebie_counts()['unused']} unused)", "callback_data": "a:freebies"},
         {"text": f"Human queue ({db('SELECT COUNT(*) c FROM human_queue WHERE status=?',('open',),'one')['c']})", "callback_data": "a:humanqueue"}],
        [{"text": f"Complaints ({db('SELECT COUNT(*) c FROM complaints WHERE status=?',('open',),'one')['c']} open)", "callback_data": "a:complaints"}]]}

def _cancel_markup(rows):
    return {"inline_keyboard": rows + [[{"text": "Cancel", "callback_data": "adm:cancel"}]]}

def _ask_who(uid, action):
    verb = {"grant": "give free access to", "revoke": "remove access from",
            "find": "find"}.get(action, action)
    send(uid, f"<b>Who do you want to {verb}?</b>\n\nAny one of these works:\n"
              "    1. Forward any message from the person to me here.\n"
              "    2. Type their @username.\n"
              "    3. Type their Telegram ID number.\n"
              "    4. Type their email address.\n\n"
              "Type /cancel anytime to stop.",
         _cancel_markup([]))

def _ask_level(uid, st):
    who = label(st["target"])
    if st["action"] == "revoke":
        rows = [[{"text": f"Year {l}", "callback_data": f"adm:level:{l}"} for l in (1, 2)],
                [{"text": f"Year {l}", "callback_data": f"adm:level:{l}"} for l in (3, 4)],
                [{"text": "Fun Zone", "callback_data": "adm:level:5"},
                 {"text": "All access", "callback_data": "adm:level:all"}],
                [{"text": "Exam Crash", "callback_data": "adm:level:6"},
                 {"text": "Practical", "callback_data": "adm:level:7"},
                 {"text": "SIWES/Project", "callback_data": "adm:level:8"}]]
        send(uid, f"Remove access for <b>{who}</b>.\n\n<b>Which level?</b>", _cancel_markup(rows))
    else:
        rows = [[{"text": f"Year {l}", "callback_data": f"adm:level:{l}"} for l in (1, 2)],
                [{"text": f"Year {l}", "callback_data": f"adm:level:{l}"} for l in (3, 4)],
                [{"text": "All Years", "callback_data": "adm:level:all"},
                 {"text": "Fun Zone", "callback_data": "adm:level:5"}],
                [{"text": "Exam Crash", "callback_data": "adm:level:6"},
                 {"text": "Practical", "callback_data": "adm:level:7"},
                 {"text": "SIWES/Project", "callback_data": "adm:level:8"}]]
        send(uid, f"Giving free access to <b>{who}</b>.\n\n<b>Which level?</b>", _cancel_markup(rows))

def _ask_days(uid, st):
    send(uid, f"<b>{label(st['target'])}</b> - {_levels_name(st['levels'])}.\n\n<b>For how long?</b>",
         _cancel_markup([[{"text": "7 days", "callback_data": "adm:days:7"},
                          {"text": "30 days", "callback_data": "adm:days:30"}],
                         [{"text": "3 months (semester)", "callback_data": "adm:days:90"},
                          {"text": "365 days", "callback_data": "adm:days:365"}],
                         [{"text": "Custom - type number of days", "callback_data": "adm:days:custom"}]]))

def _ask_confirm(uid, st):
    if st["action"] == "grant":
        until = fdate(today() + timedelta(days=st["days"]))
        text = (f"<b>Please confirm</b>\n\nGive <b>{label(st['target'])}</b> free access to "
                f"<b>{_levels_name(st['levels'])}</b> for <b>{st['days']} days</b> "
                f"(until about {until}; if they already have days left, these add on top).\n\n"
                "I will message them their join links straight away.")
    else:
        text = (f"<b>Please confirm</b>\n\nRemove <b>{label(st['target'])}</b> from "
                f"<b>{_levels_name(st['levels'])}</b> now?")
    send(uid, text, {"inline_keyboard": [[{"text": "Yes, confirm", "callback_data": "adm:confirm"},
                                          {"text": "Cancel", "callback_data": "adm:cancel"}]]})

def _advance_admin(uid):
    st = _admin_state.get(uid)
    if not st:
        return
    if st["action"] in ("grant", "revoke", "find") and not st.get("target"):
        st["step"] = "who"; _ask_who(uid, st["action"]); return
    if st["action"] == "find":
        target = st["target"]; _admin_state.pop(uid, None); do_find(uid, str(target)); return
    if st["action"] in ("grant", "revoke") and not st.get("levels"):
        st["step"] = "level"; _ask_level(uid, st); return
    if st["action"] == "grant" and not st.get("days"):
        st["step"] = "days"; _ask_days(uid, st); return
    st["step"] = "confirm"; _ask_confirm(uid, st)

def start_admin_flow(uid, action, target=None, levels=None, days=None):
    _admin_state[uid] = {"action": action, "step": "who", "target": target,
                         "levels": levels, "days": days}
    _advance_admin(uid)

def _not_found(uid, what):
    send(uid, f"I could not find {what} yet, Emmanuel. No wahala - this usually means the person "
              "has not opened @Ustpaymentbot and tapped <b>Start</b> yet, so I cannot find or message them.\n\n"
              "Ask them to open @Ustpaymentbot and tap Start, then send me their @username, ID or email again here. "
              "I am still waiting in this same flow - or type /cancel to stop.",
         _cancel_markup([]))

def resolve_person_text(text):
    """Return (tg_id or None, description of what was tried)."""
    text = (text or "").strip()
    m = re.search(r"@([A-Za-z0-9_]{3,})", text)
    if m and not valid_email(text):
        row = db("SELECT tg_id FROM users WHERE lower(username)=?", (m.group(1).lower(),), "one")
        return (row["tg_id"] if row else None), f"@{m.group(1)}"
    m = _EMAIL_RE.search(text)
    if m:
        email = m.group(0).lower()
        row = db("SELECT tg_id FROM emails WHERE lower(email)=?", (email,), "one") or \
              db("SELECT tg_id FROM subs WHERE lower(email)=?", (email,), "one")
        return (row["tg_id"] if row else None), email
    nums = re.findall(r"\b\d{2,}\b", text)
    if nums:
        return int(nums[0]), f"ID {nums[0]}"
    return None, "that person"

def parse_access_request(text):
    """Parse plain English / flexible args into target/levels/days (any may be None)."""
    raw = (text or "").strip()
    low = raw.lower()
    target, levels, days = None, None, None
    m = _EMAIL_RE.search(raw)
    if m:
        target, _ = resolve_person_text(m.group(0))
        raw = raw.replace(m.group(0), " "); low = raw.lower()
    else:
        m = re.search(r"@([A-Za-z0-9_]{3,})", raw)
        if m:
            target, _ = resolve_person_text(m.group(0))
            raw = raw.replace(m.group(0), " "); low = raw.lower()
    if re.search(r"\ball\s+(years|levels)\b", low):
        levels = [1, 2, 3, 4]; low = re.sub(r"\ball\s+(years|levels)\b", " ", low)
    elif "fun zone" in low or "funzone" in low:
        levels = [FUNZONE_LEVEL]; low = low.replace("fun zone", " ").replace("funzone", " ")
    else:
        m = re.search(r"\b(?:year|level|y)\s*([1-4])\b", low)
        if m:
            levels = [int(m.group(1))]; low = low[:m.start()] + " " + low[m.end():]
    if "semester" in low:
        days = DAYS_SEMESTER; low = low.replace("semester", " ")
    m = re.search(r"\b(\d+)\s*(days?|weeks?|months?)\b", low)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = n * (7 if unit.startswith("week") else 30 if unit.startswith("month") else 1)
        low = low[:m.start()] + " " + low[m.end():]
    elif re.search(r"\b(for\s+)?(a|one|1)\s+year\b", low):
        days = 365; low = re.sub(r"\b(for\s+)?(a|one|1)\s+year\b", " ", low)
    nums = [int(x) for x in re.findall(r"\b\d+\b", low)]
    if target is None and nums:
        # A long number is an ID; a lone small number is more likely days.
        big = [n for n in nums if n >= 100]
        if levels or days:
            target = nums.pop(0)
        elif big:
            target = big[0]; nums.remove(big[0])
        elif len(nums) >= 2:
            target = nums.pop(0)
    if days is None and nums:
        days = nums[0]
    if levels is None and len(nums) > 1 and nums[1] in (1, 2, 3, 4):
        levels = [nums[1]]
    return {"target": target, "levels": levels, "days": days}

def _finish_grant(uid, st):
    target, levels, days = st["target"], st["levels"], st["days"]
    _admin_state.pop(uid, None)
    lines, messaged = [], True
    for lvl in levels:
        exp = grant(target, days, level=lvl)
        ok = send_access(target, f"Good news, my friend. <b>Access granted - PSB {_level_name(lvl)}</b>\n"
                                 f"Welcome inside. You now have access until <b>{fdate(exp)}</b>.", level=lvl)
        messaged = messaged and ok
        lines.append(f"{_level_name(lvl)} until <b>{fdate(exp)}</b>")
    send(uid, f"Done. <b>{label(target)}</b> now has free access:\n" + "\n".join("    " + x for x in lines)
         + ("" if messaged else "\n\nI could not message them their join links - they likely have not tapped "
                                 "Start on @Ustpaymentbot yet. Ask them to open the bot, tap Start, then tap "
                                 "<b>My links</b> and their links will appear."),
         admin_markup())

def _finish_revoke(uid, st):
    target, levels = st["target"], st["levels"]
    _admin_state.pop(uid, None)
    for lvl in levels:
        remove_member(target, lvl)
        db("UPDATE subs SET removed=1 WHERE tg_id=? AND level=?", (target, lvl))
    send(uid, f"Done. <b>{label(target)}</b> has been removed from {_levels_name(levels)}.", admin_markup())

def _ask_newdrop_year(uid):
    _admin_state[uid]={"action":"newdrop","step":"year"}
    send(uid,"<b>Announce new drop</b>\n\nWhich year community should hear it?",_cancel_markup([[{"text":"All Years","callback_data":"adm:drop:all"}],[{"text":"Year 1","callback_data":"adm:drop:1"},{"text":"Year 2","callback_data":"adm:drop:2"}],[{"text":"Year 3","callback_data":"adm:drop:3"},{"text":"Year 4","callback_data":"adm:drop:4"}]]))
def _announce_thread_id(lvl):
    e=os.environ.get(f"ANNOUNCE_THREAD_ID_Y{lvl}","").strip()
    if e.isdigit(): return int(e)
    r=db("SELECT v FROM meta WHERE k=?",(f"announce_thread:{lvl}",),"one")
    return int(r["v"]) if r and str(r["v"]).isdigit() else None
def post_new_drop(levels, body):
    sent=0
    for lvl in levels:
        gid=PACKAGES[lvl]["group_id"]
        if not gid: continue
        text=f"<b>NEW DROP - Year {lvl}</b>\n\n{esc(body)}"; tid=_announce_thread_id(lvl)
        if tid and tg("sendMessage",chat_id=gid,message_thread_id=tid,text=text,parse_mode="HTML").get("ok"): sent+=1; continue
        if send(gid,"<b>Announcements</b>\n"+text): sent+=1
    return sent
def _broadcast_ids(kind):
    if kind == "announce":
        return [r["tg_id"] for r in db("SELECT tg_id FROM users WHERE blocked=0", (), "all")]
    return [r["tg_id"] for r in db("SELECT DISTINCT tg_id FROM subs WHERE removed=0", (), "all")]

def _ask_broadcast_body(uid, kind):
    _admin_state[uid] = {"action": "broadcast", "step": "body", "kind": kind}
    who = "everyone who started the bot" if kind == "announce" else "active members"
    send(uid, f"<b>Message {who}</b>\n\nType the message in your next message, exactly as students should read it. "
              "I will show you how many people it goes to and ask you to confirm before sending.\n\nType /cancel to stop.",
         _cancel_markup([]))

def _ask_broadcast_confirm(uid, st):
    ids = _broadcast_ids(st["kind"])
    st["step"] = "confirm"; st["count"] = len(ids)
    send(uid, f"<b>Please confirm</b>\n\nSend this to <b>{len(ids)} people</b>?\n\n{esc(st['body'])}",
         {"inline_keyboard": [[{"text": f"Yes, send to {len(ids)}", "callback_data": "adm:confirm"},
                               {"text": "Cancel", "callback_data": "adm:cancel"}]]})

def _members_menu(uid):
    send(uid, "<b>Members - which level?</b>",
         _cancel_markup([[{"text": "All levels", "callback_data": "a:members:all"}],
                         [{"text": "Year 1", "callback_data": "a:members:1"},
                          {"text": "Year 2", "callback_data": "a:members:2"}],
                         [{"text": "Year 3", "callback_data": "a:members:3"},
                          {"text": "Year 4", "callback_data": "a:members:4"}],
                         [{"text": "Fun Zone", "callback_data": "a:members:5"}]]))

def _expiring_menu(uid):
    send(uid, "<b>Who is expiring soon - within how many days?</b>",
         _cancel_markup([[{"text": "7 days", "callback_data": "a:expiring:7"},
                          {"text": "14 days", "callback_data": "a:expiring:14"},
                          {"text": "30 days", "callback_data": "a:expiring:30"}]]))

def _suggestions_menu(uid):
    send(uid, "<b>Student suggestions - which period?</b>",
         _cancel_markup([[{"text": "This week", "callback_data": "a:suggestions:week"},
                          {"text": "This month", "callback_data": "a:suggestions:month"}],
                         [{"text": "All time", "callback_data": "a:suggestions:all"},
                          {"text": "Download CSV", "callback_data": "a:suggestions:csv"}]]))

def handle_admin_text(uid, text):
    """Text inside a guided admin flow. Returns True if consumed."""
    st = _admin_state.get(uid)
    if not st:
        return False
    if st["action"]=="newdrop" and st.get("step")=="body":
        st["body"]=text; st["step"]="confirm"
        who="all Year communities" if st["levels"]==[1,2,3,4] else ", ".join(f"Year {l}" for l in st["levels"])
        send(uid,f"<b>Please confirm</b>\n\nPost this new drop to <b>{who}</b> (Announcements topic where known, else General)?\n\n{esc(text)}",{"inline_keyboard":[[{"text":"Yes, post it","callback_data":"adm:confirm"},{"text":"Cancel","callback_data":"adm:cancel"}]]}); return True
    if st["action"] == "broadcast" and st.get("step") == "body":
        st["body"] = text; _ask_broadcast_confirm(uid, st); return True
    if st.get("step") == "who":
        target, what = resolve_person_text(text)
        if target is None:
            _not_found(uid, what); return True
        st["target"] = target; _advance_admin(uid); return True
    if st.get("step") == "custom_days":
        m = re.search(r"\d+", text)
        if m and 1 <= int(m.group(0)) <= 3650:
            st["days"] = int(m.group(0)); _advance_admin(uid)
        else:
            send(uid, "Please type just the number of days, e.g. 45 - or /cancel.", _cancel_markup([]))
        return True
    if st.get("step") == "level":
        parsed = parse_access_request(text)
        if parsed["levels"] or re.fullmatch(r"\s*[1-4]\s*", text):
            st["levels"] = parsed["levels"] or [int(text.strip())]
            _advance_admin(uid); return True
        send(uid, "Please tap one of the level buttons above, Emmanuel - or type e.g. Year 4.", _cancel_markup([]))
        return True
    if st.get("step") == "days":
        parsed = parse_access_request(text)
        if parsed["days"]:
            st["days"] = parsed["days"]; _advance_admin(uid); return True
        send(uid, "Please tap a duration button above, or type e.g. 30 days.", _cancel_markup([]))
        return True
    if st.get("step") == "confirm":
        if text.strip().lower() in ("yes", "confirm", "ok", "send"):
            return handle_admin_callback(uid, "adm:confirm")
        send(uid, "Tap <b>Yes, confirm</b> above to go ahead, or Cancel - I have not done anything yet.",
             _cancel_markup([]))
        return True
    return False

def handle_admin_forward(uid, msg):
    """Forwarded message in admin private chat. Returns True if consumed."""
    fwd = msg.get("forward_from") or {}
    origin = msg.get("forward_origin") or {}
    if not fwd and origin.get("type") == "user":
        fwd = origin.get("sender_user") or {}
    hidden = msg.get("forward_sender_name") or (origin.get("sender_user_name") if origin.get("type") == "hidden_user" else None)
    if not fwd and not hidden:
        return False
    st = _admin_state.get(uid)
    if fwd.get("id"):
        target = fwd["id"]
        if st and st.get("step") == "who":
            st["target"] = target; _advance_admin(uid); return True
        _admin_state[uid] = {"action": "choose", "step": "choose", "target": target}
        send(uid, f"You forwarded a message from <b>{esc(fwd.get('first_name') or label(target))}</b>"
                  + (f" (@{esc(fwd['username'])})" if fwd.get("username") else "") + ".\n\n<b>What do you want to do?</b>",
             _cancel_markup([[{"text": "Give free access", "callback_data": "adm:choose:grant"},
                              {"text": "Remove access", "callback_data": "adm:choose:revoke"}],
                             [{"text": "Find this person", "callback_data": "adm:choose:find"}]]))
        return True
    # Hidden forward: Telegram does not reveal who it is.
    if st and st.get("step") == "who":
        send(uid, "That forwarded message hides the person's identity, so Telegram will not tell me who they are. "
                  "No wahala: type their @username, Telegram ID or email here instead - I am still in this flow.",
             _cancel_markup([]))
        return True
    send(uid, "That forwarded message hides the person's identity, so Telegram will not tell me who they are. "
              "Tap Give free access below and type their @username, ID or email instead.", admin_markup())
    return True

def handle_admin_callback(uid, data):
    st = _admin_state.get(uid)
    if data == "adm:cancel":
        _admin_state.pop(uid, None)
        send(uid, "Cancelled, Emmanuel. Nothing was changed. What next?", admin_markup())
        return True
    if data.startswith("mod:"):
        handle_mod_callback(uid,data); return True
    if data.startswith("adm:pay:"):
        handle_payout_admin(uid,data); return True
    if data.startswith("adm:choose:") and st:
        action = data.split(":")[-1]
        start_admin_flow(uid, action, target=st.get("target"))
        return True
    if not st:
        send(uid, "That button has expired, Emmanuel. Let us start fresh:", admin_markup())
        return True
    if data.startswith("adm:drop:") and st.get("action")=="newdrop":
        tok=data.split(":")[-1]; st["levels"]=[1,2,3,4] if tok=="all" else [int(tok)]; st["step"]="body"
        send(uid,"<b>Type the announcement</b> exactly as students should read it. I will ask you to confirm before posting.\n\nType /cancel to stop.",_cancel_markup([])); return True
    if data.startswith("adm:level:"):
        tok = data.split(":")[-1]
        if tok == "all":
            st["levels"] = [1, 2, 3, 4, 5] if st["action"] == "revoke" else [1, 2, 3, 4]
        else:
            st["levels"] = [int(tok)]
        _advance_admin(uid); return True
    if data.startswith("adm:days:"):
        tok = data.split(":")[-1]
        if tok == "custom":
            st["step"] = "custom_days"
            send(uid, "Type the number of days, e.g. 45.", _cancel_markup([]))
        else:
            st["days"] = int(tok); _advance_admin(uid)
        return True
    if data == "adm:confirm":
        if st["action"] == "grant":
            _finish_grant(uid, st)
        elif st["action"] == "revoke":
            _finish_revoke(uid, st)
        elif st["action"]=="newdrop":
            levels,body=st["levels"],st["body"]; _admin_state.pop(uid,None); sent=post_new_drop(levels,body)
            send(uid,f"Done, Emmanuel. New drop posted to <b>{sent}</b> communities.",admin_markup())
        elif st["action"] == "broadcast":
            ids = _broadcast_ids(st["kind"]); body = st["body"]
            _admin_state.pop(uid, None)
            send(uid, f"Sending to {len(ids)} people now...")
            threading.Thread(target=bulk_send, args=(ids, body, uid), daemon=True).start()
        return True
    return False

def handle_admin_plain(uid, text):
    """Plain-English admin intents. Always returns True (admins never get a dead end)."""
    low = " " + text.lower().strip() + " "
    if "freebie" in low:
        send_long(uid, admin_freebies_text()); return True
    if "fun zone" in low or "funzone" in low:
        do_funzone_hub(uid); return True
    if "refinery" in low:
        do_admin_menu(uid); return True
    if any(x in low for x in (" give free", " free access", " grant ", " give access", " add free",
                              "let them in free", "free entry")) or low.strip().startswith(("give ", "grant ")):
        p = parse_access_request(text)
        start_admin_flow(uid, "grant", p["target"], p["levels"], p["days"]); return True
    if any(x in low for x in (" remove access", " revoke", " take access", " remove @", " remove them",
                              " kick ")):
        p = parse_access_request(text)
        start_admin_flow(uid, "revoke", p["target"], p["levels"]); return True
    if any(x in low for x in (" find ", " search ", " look up", " who is @")) or low.strip().startswith("find "):
        target, what = resolve_person_text(text)
        if target:
            do_find(uid, str(target))
        elif "@" in text or _EMAIL_RE.search(text):
            _admin_state[uid] = {"action": "find", "step": "who", "target": None}
            _not_found(uid, what)
        else:
            start_admin_flow(uid, "find")
        return True
    if "digest" in low:
        send(uid,mod_digest_text(),admin_markup()); return True
    if "muted" in low or "banned" in low or "sanction" in low:
        send(uid,sanctions_text(),sanctions_markup()); return True
    _mm=re.search(r"\b(unmute|unban|mute|ban)\b\s+(@\w+|\d+)",text.lower())
    if _mm:
        target,_w=resolve_person_text(_mm.group(2))
        if not target:
            send(uid,"I could not find that person, Emmanuel. Ask them to tap Start on the bot, then type e.g. mute @username.",admin_markup()); return True
        verb=_mm.group(1)
        for _lvl in (1,2,3,4):
            _gid=PACKAGES[_lvl]["group_id"]
            if not _gid: continue
            if verb=="mute": set_sanction(target,int(_gid),"mute","admin mute",24)
            elif verb=="ban": set_sanction(target,int(_gid),"ban","admin ban",0)
            elif verb=="unmute": clear_sanction(target,int(_gid),"mute")
            else: clear_sanction(target,int(_gid),"ban")
        send(uid,f"Done, Emmanuel. {label(target)}: {verb} applied in all Year communities.",admin_markup()); return True
    if "moderator" in low or "queue" in low or "unanswered" in low:
        send(uid,mod_queue_text(),mod_queue_markup()); return True
    if "top helper" in low or "helpers" in low:
        send(uid,helpers_text(),admin_markup()); return True
    if "new drop" in low or "announce drop" in low:
        _ask_newdrop_year(uid); return True
    if any(x in low for x in (" broadcast", " announce", " message everyone", " message all",
                              " message members", " message active", " send message to")):
        kind = "announce" if ("everyone" in low or "announce" in low) else "broadcast"
        _ask_broadcast_body(uid, kind); return True
    if "expir" in low:
        _expiring_menu(uid); return True
    if "suggestion" in low:
        _suggestions_menu(uid); return True
    if any(x in low for x in (" stats", " money", " earning", " revenue", " how many", " income",
                              " sales", " payments today")):
        send(uid, stats_text(), admin_markup()); return True
    if "member" in low or "who is active" in low or "list students" in low:
        _members_menu(uid); return True
    if "student" in low and ("database" in low or "summary" in low or "profile" in low):
        send_long(uid, students_report()); return True
    if "export" in low or "spreadsheet" in low or "download members" in low:
        admin_command(uid, "/exportstudents" if "student" in low else "/export", [], ""); return True
    if "backup" in low:
        admin_command(uid, "/backup", [], ""); return True
    if any(x in low for x in (" admin", " menu", " help", " options", " what can you do")):
        do_admin_menu(uid); return True
    send(uid, "I hear you, Emmanuel. I may not have understood that exact sentence, but we are not stuck - "
              "tap what you want below, or copy one of these and adjust it:\n\n"
              "    1. Give free access to @username year 4 for 30 days\n"
              "    2. Find @username\n"
              "    3. Show me the stats\n\n"
              "You can also forward me a message from the person and I will ask what to do with them.",
         admin_markup())
    return True

def handle_student_text(uid, text):
    """Keyword intents for students; True if routed."""
    low = " " + text.lower().strip() + " "
    if "freebie" in low:
        do_freebies(uid); return True
    if "side hustle" in low or "sidehustle" in low:
        do_refer(uid); return True
    if " offer" in low:
        do_offers(uid); return True
    if any(x in low for x in (" how much", " price", " cost", " pay", " payment", " subscribe",
                              " join", " register", " bank transfer", " ussd")):
        do_offers(uid); return True
    if any(x in low for x in (" status", " expired", " expire", " days left", " my subscription",
                              " am i active", " when does")):
        do_status(uid); return True
    if any(x in low for x in (" link", " channel", " group", " enter", " access")):
        do_links(uid); return True
    if "fun zone" in low or "funzone" in low:
        do_funzone_hub(uid); return True
    if "quiz" in low:
        handle_funzone_callback(uid, "quiz"); return True
    if "cbt" in low or "battle" in low or "ai tutor" in low or "mock" in low or "viva" in low:
        handle_funzone_callback(uid, "cbt" if "cbt" in low else "battle" if "battle" in low
                                else "tutor" if "ai tutor" in low else "mock" if "mock" in low else "viva")
        return True
    if "suggest" in low:
        do_suggest(uid); return True
    if "profile" in low:
        do_profile(uid); return True
    if any(x in low for x in (" help", " contact", " teacher", " support", " talk to", " problem",
                              " i paid", " paid but")):
        do_help(uid); return True
    if any(x in low for x in (" hello", " hi ", " hey", " good morning", " good afternoon",
                              " good evening", " start")):
        send(uid, "Welcome home, my friend. I dey here for you - tap below and let us move:",
             student_markup()); return True
    return False

def student_markup():
    return {"inline_keyboard": [[{"text": "Offers - see all packages", "callback_data": "stu:offers"}],
                                [{"text": "Pay / Renew", "callback_data": "stu:pay"},
                                 {"text": "My status", "callback_data": "stu:status"}],
                                [{"text": "My links", "callback_data": "stu:links"},
                                 {"text": "Fun Zone - begin your journey", "callback_data": "fz:hub"}],
                                [{"text": "My Freebies", "callback_data": "stu:freebies"},
                                 {"text": "Help", "callback_data": "stu:help"}]]}


def do_admin_menu(uid):
    _admin_state.pop(uid, None)
    send(uid, refinery_dashboard_text(), admin_markup())

def admin_command(uid, cmd, rest, arg_text):
    if cmd in ("/admin", "/refinery"):
        do_admin_menu(uid)
    elif cmd == "/stats":
        send(uid, stats_text(), admin_markup())
    elif cmd == "/members":
        lvl = parse_level_token(rest[0], None) if rest else None
        if rest and rest[0].lower() in ("5", "funzone", "fun"):
            lvl = FUNZONE_LEVEL
        if lvl:
            do_members(uid, lvl)
        else:
            _members_menu(uid)
    elif cmd == "/expiring":
        if rest and rest[0].isdigit():
            do_expiring(uid, int(rest[0]),
                        parse_level_token(rest[1], None) if len(rest) > 1 else None)
        else:
            _expiring_menu(uid)
    elif cmd == "/find":
        if arg_text:
            target, what = resolve_person_text(arg_text)
            if target:
                do_find(uid, str(target))
            else:
                _admin_state[uid] = {"action": "find", "step": "who", "target": None}
                _not_found(uid, what)
        else:
            start_admin_flow(uid, "find")
    elif cmd in ("/grant", "/extend"):
        if not arg_text:
            start_admin_flow(uid, "grant")
        elif rest[0].isdigit() and (len(rest) == 1 or rest[1].isdigit()):
            # Old style /grant 123 30 4 still works instantly; /grant 123 asks level+days.
            if len(rest) >= 3:
                target, days = int(rest[0]), int(rest[1])
                level = parse_level_token(rest[2], 1)
                start_admin_flow(uid, "grant", target, [level], days)
            elif len(rest) == 2:
                start_admin_flow(uid, "grant", int(rest[0]), None, int(rest[1]))
            else:
                start_admin_flow(uid, "grant", int(rest[0]))
        else:
            p = parse_access_request(arg_text)
            start_admin_flow(uid, "grant", p["target"], p["levels"], p["days"])
    elif cmd == "/revoke":
        if not arg_text:
            start_admin_flow(uid, "revoke")
        elif rest[0].isdigit() and len(rest) >= 2:
            levels = [1, 2, 3, 4, 5] if rest[1].lower() == "all" else [parse_level_token(rest[1], 1)]
            start_admin_flow(uid, "revoke", int(rest[0]), levels)
        elif rest[0].isdigit():
            start_admin_flow(uid, "revoke", int(rest[0]))
        else:
            p = parse_access_request(arg_text)
            start_admin_flow(uid, "revoke", p["target"], p["levels"])
    elif cmd in ("/broadcast", "/announce"):
        if cmd=="/announce" and arg_text.lower() in ("drop","new drop","newdrop"):
            _ask_newdrop_year(uid); return
        kind = "announce" if cmd == "/announce" else "broadcast"
        if arg_text:
            _admin_state[uid] = {"action": "broadcast", "step": "confirm", "kind": kind, "body": arg_text}
            _ask_broadcast_confirm(uid, _admin_state[uid])
        else:
            _ask_broadcast_body(uid, kind)
    elif cmd == "/suggestions":
        if rest and rest[0].lower() in ("week", "month", "all", "done", "csv"):
            do_suggestions(uid, rest[0].lower())
        else:
            _suggestions_menu(uid)
    elif cmd == "/students":
        send_long(uid, students_report())
    elif cmd == "/exportstudents":
        send_document(uid, f"students_{today().isoformat()}.csv", students_csv(),
                      "Full student database (profile, subs, payments, scores, suggestions)")
    elif cmd == "/export":
        send_document(uid, f"members_{today().isoformat()}.csv", export_csv(), "Members spreadsheet (opens in Excel/Sheets)")
    elif cmd == "/backup":
        send_document(uid, f"backup_{today().isoformat()}.db", backup_bytes(), "Database backup - keep it safe and private")



# ================= Community growth + light auto-answer =================
def helper_badge(points):
    return ("Community Champion" if points>=50 else "Top Helper" if points>=25 else
            "Helpful Scholar" if points>=10 else "Rising Helper" if points>=3 else "New Helper")
def helper_points(uid):
    r=db("SELECT points FROM helpers WHERE tg_id=?",(uid,),"one"); return r["points"] if r else 0
def award_helper(uid, pts, kind="answers"):
    if not uid or uid in ADMIN_IDS: return 0
    col="thanks" if kind=="thanks" else "answers"
    db(f"INSERT INTO helpers (tg_id,points,{col},updated) VALUES (?,?,1,?) ON CONFLICT(tg_id) DO UPDATE SET points=points+excluded.points,{col}={col}+1,updated=excluded.updated",
       (uid,pts,now().isoformat()))
    audit(uid,"helper_award",uid,f"{pts} {kind}")
    return helper_points(uid)
def helpers_text(limit=10):
    rows=db("SELECT * FROM helpers WHERE points>0 ORDER BY points DESC LIMIT ?",(limit,),"all")
    if not rows: return "<b>Top Helpers</b>\n\nNo helper points yet. Answer a course mate in Questions and Answers, earn points, and claim your badge here."
    return "<b>Top Helpers - community champions</b>\n\n"+"\n".join(
        f"    {i}. {esc(avatar_label(r['tg_id']))} - {r['points']} points, {r['answers']} answers, badge: <b>{helper_badge(r['points'])}</b>"
        for i,r in enumerate(rows,1))+"\n\nHelp in Questions and Answers to rise. Badges: Rising Helper 3, Helpful Scholar 10, Top Helper 25, Community Champion 50."
def welcome_new_member(chat_id, level, user):
    uid=user.get("id"); name=esc(user.get("first_name") or "friend")
    record_user(user)
    send(chat_id, f"Welcome home, <a href=\"tg://user?id={uid}\">{name}</a>. You are now inside the PSB Year {level} family.\n\n"
        "<b>Your first steps:</b>\n"
        "    1. Open your materials channel for audio, notes and video aids, course by course.\n"
        "    2. Use the topics above: Announcements, Recordings and Materials, Group Chat, Questions and Answers, Practicals.\n"
        "    3. Open the bot, choose your avatar, and play today's free Daily Quiz to start your streak.\n"
        "    4. Ask questions in Questions and Answers - helping others earns Top Helper badges.\n\n"
        "We are glad you are here. Small daily steps, big exam results.",
        {"inline_keyboard":[[{"text":"OPEN FUN ZONE IN BOT","url":"https://t.me/Ustpaymentbot?start=funzone"}],
                            [{"text":"SEE OFFERS","url":"https://t.me/Ustpaymentbot?start=offers"}]]})
    audit(uid,"welcome",uid,f"year{level}")
    return True

_AUTO_QA=[
 ("prices",("how much","price","cost","how do i pay","payment","subscribe","join psb","register"),
  "Prices are clear, my friend: One Month Level Access "+naira(PACKAGES[1]['price'])+"/month, Semester "+naira(PRICE_SEMESTER)+" for 3 months (best value), Year + Fun Zone Bundle "+naira(PRICE_BUNDLE)+"/month, Fun Zone Pass "+naira(PRICE_FUNZONE)+"/month. Tap Offers in the bot and type the number you want.","offers","SEE OFFERS IN BOT"),
 ("start",("how do i start","where do i start","how to start","new here","just joined","first step"),
  "Welcome home. First steps: open your materials channel, pick one course, listen to one audio lesson, then play the free Daily Quiz in the bot to start your streak. Small steps daily.","funzone","START IN BOT"),
 ("lessons",("where are the lessons","where is the audio","materials channel","notes","video aids","recordings","lessons"),
  "Your audio lessons, notes and video aids live in your Year materials channel, arranged course by course. In this community, check Recordings and Materials topic for guidance.","start","OPEN BOT"),
 ("funzone",("fun zone","funzone","daily quiz","cbt","battle","ai tutor","mock exam","viva"),
  "Fun Zone lives inside the bot chat: Daily Quiz free, plus CBT drilling, battles, AI Tutor, mock and viva on the Pass. Tap below, choose your avatar, begin your journey.","funzone","OPEN FUN ZONE IN BOT"),
 ("sidehustle",("side hustle","sidehustle","earn money","referral","wallet","payout"),
  "Side Hustle: share your link, a friend makes their first payment, 10% enters your wallet plus 7 days free. You can earn even if not subscribed. Payout from "+naira(2000)+".","sidehustle","OPEN SIDE HUSTLE IN BOT"),
 ("offers",("offers","packages","bundle","semester plan","exam crash","practical mastery","siwes"),
  "Everything sits in one numbered Offers list in the bot: 1 Semester, 2 Monthly, 3 Bundle, 4 Fun Zone, 5 Exam Crash, 6 Practical, 7 SIWES/Project, 8 Side Hustle. Tap a number or type it.","offers","SEE OFFERS IN BOT"),
]
_auto_seen={}
def classify_question(text):
    low=" "+(text or "").lower()+" "
    for cat,keys,ans,param,label in _AUTO_QA:
        if any(k in low for k in keys): return cat,ans,param,label
    return None
def _is_question(text):
    t=(text or "").strip().lower()
    return t.endswith("?") or t.startswith(("how ","where ","when ","why ","what ","can i","please help","help me","i need help"))
def queue_unanswered(uid, chat_id, text, category="question"):
    urgent = any(k in (text or "").lower() for k in ("paid but","payment failed","scam","fraud","password","threat","harass"))
    cat = "urgent" if urgent else category
    draft=("Thank you for asking, my friend. I have noted this and the admin will answer you here shortly. "
           "Meanwhile, tap Help in the bot for packages, payment and Fun Zone guidance.")
    db("INSERT INTO mod_queue (tg_id,chat_id,category,text,draft,created) VALUES (?,?,?,?,?,?)",
       (uid,chat_id,cat,(text or "")[:500],draft,now().isoformat()))
    qid=db("SELECT last_insert_rowid() id",(),"one")["id"]
    audit(uid,"mod_queue",uid,f"#{qid} {cat}")
    if urgent:
        alert_admins(f"<b>Urgent moderator queue #{qid}</b>\n{label(uid)} (<code>{uid}</code>): {esc((text or '')[:300])}\nOpen REFINERY, Moderator queue.")
    return qid
def group_auto_answer(msg):
    """Cheap auto-answer in known groups; duplicate questions merged/throttled."""
    chat=msg.get("chat") or {}; chat_id=chat.get("id")
    if chat.get("type") not in ("group","supergroup") or chat_id not in known_group_ids(): return False
    frm=msg.get("from") or {}; uid=frm.get("id")
    if not uid or frm.get("is_bot") or uid in ADMIN_IDS: return False
    text=(msg.get("text") or "").strip()
    if not text or text.startswith("/"): return False
    # Top-helper credit: substantive reply, or thanks to a helper
    reply=msg.get("reply_to_message") or {}
    rfrom=(reply.get("from") or {}).get("id")
    low=text.lower()
    if rfrom and rfrom!=uid and any(k in low for k in ("thank","thanks","correct","well done","helpful")):
        pts=award_helper(rfrom,2,"thanks")
        send(chat_id,f"Beautiful. {esc((reply.get('from') or {}).get('first_name') or 'Helper')} earned Top Helper points for helping. Badge now: <b>{helper_badge(pts)}</b> ({pts} points). Keep lifting each other, family.")
        return True
    if reply and rfrom and rfrom!=uid and len(text)>=40 and _is_question(reply.get("text") or ""):
        award_helper(uid,1,"answers")
    hit=classify_question(text)
    if hit:
        cat,ans,param,label=hit
        key=(chat_id,cat); ts=float(msg.get("date") or time.time())
        last,count=_auto_seen.get(key,(0,0))
        if ts-last<600:
            _auto_seen[key]=(ts,count+1)
            if count+1 in (2,5):
                send(chat_id,f"Family, this {cat} question has come up {count+1} times in a few minutes - the answer just above covers it. One answer, everybody benefits.")
            return True
        _auto_seen[key]=(ts,1)
        name=esc(frm.get("first_name") or "friend")
        send(chat_id,f"{name}, {ans}",{"inline_keyboard":[[{"text":label,"url":f"https://t.me/Ustpaymentbot?start={param}"}]]})
        audit(uid,"auto_answer",uid,cat)
        return True
    if _is_question(text) and len(text)>=12:
        # rate limit queue spam: max 3 open per user
        open_n=db("SELECT COUNT(*) c FROM mod_queue WHERE tg_id=? AND status='open'",(uid,),"one")["c"]
        if open_n<3:
            queue_unanswered(uid,chat_id,text)
            send(chat_id,"Good question, my friend. I have passed it to the admin queue so it gets a proper answer, not a rushed one. Watch this space.")
        return True
    return False
def private_auto_answer(uid,text):
    hit=classify_question(text)
    if hit and _is_question(text):
        cat,ans,param,label=hit
        send(uid,ans,student_markup()); audit(uid,"auto_answer_private",uid,cat); return True
    return False
def mod_queue_text():
    rows=db("SELECT * FROM mod_queue WHERE status='open' ORDER BY CASE category WHEN 'urgent' THEN 0 ELSE 1 END,id LIMIT 10",(),"all")
    if not rows: return "<b>Moderator queue</b>\n\nAll clear, Emmanuel. No unanswered questions waiting."
    lines=["<b>Moderator queue - unanswered questions</b>",""]
    for r in rows:
        lines.append(f"    #{r['id']} [{r['category']}] {label(r['tg_id'])}: {esc((r['text'] or '')[:160])}")
        lines.append(f"        Draft: {esc((r['draft'] or '')[:160])}")
    lines.append("\nTap Approve draft to send it, or Dismiss.")
    return "\n".join(lines)
def mod_queue_markup():
    rows=db("SELECT id FROM mod_queue WHERE status='open' ORDER BY id LIMIT 5",(),"all")
    kb=[[{"text":f"Approve draft #{r['id']}","callback_data":f"mod:approve:{r['id']}"},
         {"text":f"Dismiss #{r['id']}","callback_data":f"mod:dismiss:{r['id']}"}] for r in rows]
    kb.append([{"text":"Back to REFINERY","callback_data":"mod:back"}])
    return {"inline_keyboard":kb}
def handle_mod_callback(uid,data):
    if data=="mod:back": do_admin_menu(uid); return True
    if data.startswith("mod:release:"):
        _,_,kind,tgid,chatid=data.split(":")
        clear_sanction(int(tgid),int(chatid),kind)
        send(uid,f"Done, Emmanuel. {tgid} is {'unmuted' if kind=='mute' else 'unbanned'}.",admin_markup())
        return True
    parts=data.split(":")
    if len(parts)==3 and parts[1] in ("approve","dismiss") and parts[2].isdigit():
        qid=int(parts[2]); r=db("SELECT * FROM mod_queue WHERE id=? AND status='open'",(qid,),"one")
        if not r: send(uid,"That queue item is already handled, Emmanuel.",admin_markup()); return True
        if parts[1]=="approve":
            target=r["chat_id"] if r["chat_id"] and str(r["chat_id"]).startswith("-") else r["tg_id"]
            send(target,r["draft"])
            db("UPDATE mod_queue SET status='answered' WHERE id=?",(qid,))
            audit(uid,"mod_draft_approved",r["tg_id"],f"#{qid}")
            send(uid,f"Done. Draft #{qid} sent.",admin_markup())
        else:
            db("UPDATE mod_queue SET status='dismissed' WHERE id=?",(qid,))
            audit(uid,"mod_dismissed",r["tg_id"],f"#{qid}")
            send(uid,f"Dismissed #{qid}.",admin_markup())
        return True
    return False
def inactive_nudge_job():
    sent=0; t=today()
    for r in db("SELECT * FROM users WHERE blocked=0 AND last_active IS NOT NULL",(),"all"):
        uid=r["tg_id"]
        if uid in ADMIN_IDS: continue
        try: days=(t-datetime.fromisoformat(r["last_active"]).date()).days
        except Exception: continue
        if days not in (3,7,14): continue
        k=f"inactive_nudge:{uid}:{days}:{r['last_active'][:10]}"
        if db("SELECT v FROM meta WHERE k=?",(k,),"one"): continue
        name=esc(r["first_name"] or "friend")
        if days==3:
            text=f"Welcome again, {name}. Your first steps are waiting: one audio lesson, one free Daily Quiz, one small win today. Tap Fun Zone and begin your journey."
        elif days==7:
            text=f"We miss you, {name}. One week away can scatter momentum, but one quiz today brings you back. Your streak and your people are waiting."
        else:
            text=f"{name}, it has been two weeks. No shame, only a fresh start: play today's Daily Quiz, check Offers, and let Side Hustle earn while you read. Come back home."
        if send(uid,text,{"inline_keyboard":[[{"text":"Play Daily Quiz","callback_data":"fz:quiz"}],[{"text":"See Offers","callback_data":"stu:offers"}]]}): sent+=1
        db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,t.isoformat()))
    return sent
def challenge_prompt_job():
    t=today()
    if t.weekday() not in (2,5): return False  # Wed + Sat
    k=f"challenge_prompt:{t.isoformat()}"
    if db("SELECT v FROM meta WHERE k=?",(k,),"one"): return False
    prompts=["<b>Midweek Challenge, family.</b> Play today's Daily Quiz, keep your streak alive, and answer one course mate in Questions and Answers to earn Top Helper points.",
             "<b>Weekend Challenge, champions.</b> One mock or CBT drill, one helpful answer to a course mate, one friend invited through Side Hustle. Small actions, big growth."]
    text=prompts[0] if t.weekday()==2 else prompts[1]
    markup={"inline_keyboard":[[{"text":"OPEN FUN ZONE IN BOT","url":"https://t.me/Ustpaymentbot?start=funzone"}],
                               [{"text":"SIDE HUSTLE - EARN 10%","url":"https://t.me/Ustpaymentbot?start=sidehustle"}]]}
    for lvl in (1,2,3,4):
        gid=PACKAGES[lvl]["group_id"]
        if gid: send(gid,text,markup)
    db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,t.isoformat()))
    return True
def showcase_job():
    t=today()
    if t.weekday()!=0: return False
    week=t.strftime("%G-W%V"); k=f"showcase_week:{week}"
    if db("SELECT v FROM meta WHERE k=?",(k,),"one"): return False
    top=db("SELECT * FROM scores WHERE points>0 ORDER BY points DESC LIMIT 3",(),"all")
    helpers=db("SELECT * FROM helpers WHERE points>0 ORDER BY points DESC LIMIT 3",(),"all")
    if not top and not helpers: return False
    lines=["<b>PSB Showcase - stars of the week</b>",""]
    if top:
        lines.append("<b>Top students</b>")
        lines += [f"    {i}. {esc(avatar_label(r['tg_id']))} - {r['points']} points, {streak_of(r['tg_id'])}-day streak" for i,r in enumerate(top,1)]
    if helpers:
        lines.append("<b>Top helpers</b>")
        lines += [f"    {i}. {esc(avatar_label(r['tg_id']))} - {r['points']} helper points, badge {helper_badge(r['points'])}" for i,r in enumerate(helpers,1)]
    lines.append("\nYour name can be here next week: play daily, help others, keep your streak.")
    markup={"inline_keyboard":[[{"text":"OPEN FUN ZONE IN BOT","url":"https://t.me/Ustpaymentbot?start=funzone"}]]}
    for lvl in (1,2,3,4):
        gid=PACKAGES[lvl]["group_id"]
        if gid: send(gid,"\n".join(lines),markup)
    db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,t.isoformat()))
    return True



# ================= Full moderator: sanctions, triage, dashboard =================
_PHONE_RE=re.compile(r"(?<!\d)(?:\+?234|0)[789][01]\d{8}(?!\d)|(?<!\d)\+\d{10,15}(?!\d)")
def mod_detect(text):
    """Return (category, urgent) for serious abuse/fraud patterns, else None."""
    t=" "+(text or "").lower()+" "
    if any(k in t for k in ("send your password","share your password","your password","otp code","send the code","verification code")):
        return ("password_request",True)
    if any(k in t for k in ("pay me","send money to","transfer to my account","my account number","pay into this account","cheap access","discount access","guaranteed pass","exam answers for sale","i am the admin","i am admin, pay")):
        return ("payment_solicitation",True)
    if _PHONE_RE.search(text or ""):
        return ("phone_number",False)
    if any(k in t for k in ("dm me","inbox me","message me privately","come to my dm","private chat me","chat me privately")):
        return ("move_to_dm",False)
    if any(k in t for k in ("scam","fraud","threaten","i will beat","harass")):
        return ("safety",True)
    return None
def _restrict(chat_id,uid,until):
    tg("restrictChatMember",chat_id=chat_id,user_id=uid,until_date=int(until),
       permissions={"can_send_messages":False,"can_send_audios":False,"can_send_documents":False,
                    "can_send_photos":False,"can_send_videos":False,"can_send_video_notes":False,
                    "can_send_voice_notes":False,"can_send_polls":False,"can_send_other_messages":False,
                    "can_add_web_page_previews":False})
def _unrestrict(chat_id,uid):
    tg("restrictChatMember",chat_id=chat_id,user_id=uid,until_date=0,
       permissions={"can_send_messages":True,"can_send_audios":True,"can_send_documents":True,
                    "can_send_photos":True,"can_send_videos":True,"can_send_video_notes":True,
                    "can_send_voice_notes":True,"can_send_polls":True,"can_send_other_messages":True,
                    "can_add_web_page_previews":True})
def set_sanction(uid,chat_id,kind,reason,hours=0):
    until=int(time.time()+hours*3600) if hours else 0
    db("INSERT INTO mod_sanctions (tg_id,chat_id,kind,reason,until,active,created) VALUES (?,?,?,?,?,1,?) "
       "ON CONFLICT(tg_id,chat_id,kind) DO UPDATE SET reason=excluded.reason,until=excluded.until,active=1,created=excluded.created",
       (uid,chat_id,kind,reason,until,now().isoformat()))
    if kind=="mute" and chat_id and str(chat_id).startswith("-"): _restrict(chat_id,uid,until or int(time.time()+86400))
    if kind=="ban" and chat_id and str(chat_id).startswith("-"):
        tg("banChatMember",chat_id=chat_id,user_id=uid)
    audit(0,f"mod_{kind}",uid,f"chat={chat_id} {reason} hours={hours}")
    return until
def clear_sanction(uid,chat_id,kind):
    db("UPDATE mod_sanctions SET active=0 WHERE tg_id=? AND chat_id=? AND kind=?",(uid,chat_id,kind))
    if chat_id and str(chat_id).startswith("-"):
        if kind=="mute": _unrestrict(chat_id,uid)
        if kind=="ban": tg("unbanChatMember",chat_id=chat_id,user_id=uid,only_if_banned=True)
    audit(0,f"mod_un{kind}",uid,f"chat={chat_id}")
def active_sanction(uid,chat_id):
    rows=db("SELECT * FROM mod_sanctions WHERE tg_id=? AND chat_id=? AND active=1",(uid,chat_id),"all")
    for r in rows:
        if r["kind"]=="ban": return r
        if r["kind"]=="mute" and (not r["until"] or r["until"]>time.time()): return r
        if r["kind"]=="mute": db("UPDATE mod_sanctions SET active=0 WHERE tg_id=? AND chat_id=? AND kind='mute'",(uid,chat_id))
    return None
def mod_escalate(uid,chat_id,category,urgent=False):
    """warn -> mute 24h -> report + mute 7d. Returns (count, action)."""
    db("INSERT INTO mod_offences (tg_id,chat_id,category,count,last_at) VALUES (?,?,?,1,?) "
       "ON CONFLICT(tg_id,chat_id,category) DO UPDATE SET count=count+1,last_at=excluded.last_at",
       (uid,chat_id,category,now().isoformat()))
    n=db("SELECT count FROM mod_offences WHERE tg_id=? AND chat_id=? AND category=?",(uid,chat_id,category),"one")["count"]
    # serious fraud/safety jumps straight to mute on first offence in groups
    if urgent and n==1 and str(chat_id).startswith("-"):
        set_sanction(uid,chat_id,"mute",category,24)
        alert_admins(f"<b>Moderator urgent:</b> {label(uid)} (<code>{uid}</code>) muted 24h for {esc(category)} in chat <code>{chat_id}</code>. Open REFINERY dashboard.")
        return n,"mute24"
    if n==1: return n,"warn"
    if n==2:
        set_sanction(uid,chat_id,"mute",category,24); return n,"mute24"
    set_sanction(uid,chat_id,"mute",category,24*7)
    alert_admins(f"<b>Moderator report:</b> {label(uid)} (<code>{uid}</code>) repeat {esc(category)} x{n}, muted 7 days in chat <code>{chat_id}</code>. Open REFINERY dashboard for ban/unmute.")
    return n,"mute7d"
_MOD_RULES={"phone_number":"no phone numbers in the group - protect yourself from spam",
 "password_request":"never ask for passwords or codes - admin will never ask you for them",
 "payment_solicitation":"no payment solicitation - pay only inside the bot, never to a person",
 "move_to_dm":"no moving members to DM - keep discussion here where everybody is safe",
 "safety":"no threats, harassment or fraud talk"}
def moderator_check(msg):
    """Serious-pattern moderation in known groups. True if handled/removed."""
    chat=msg.get("chat") or {}; chat_id=chat.get("id")
    if chat.get("type") not in ("group","supergroup") or chat_id not in known_group_ids(): return False
    frm=msg.get("from") or {}; uid=frm.get("id")
    if not uid or frm.get("is_bot") or uid in ADMIN_IDS: return False
    record_user(frm)
    text=msg.get("text") or msg.get("caption") or ""
    sanc=active_sanction(uid,chat_id)
    if sanc and not mod_detect(text):
        if msg.get("message_id"): tg("deleteMessage",chat_id=chat_id,message_id=msg["message_id"])
        if sanc["kind"]=="ban": tg("banChatMember",chat_id=chat_id,user_id=uid)
        else: _restrict(chat_id,uid,sanc["until"] or int(time.time()+86400))
        audit(uid,"mod_sanction_enforced",uid,f"{sanc['kind']} chat={chat_id}")
        return True
    hit=mod_detect(text)
    # de-escalation for heated language that is not already a violation
    low=text.lower()
    if not hit and any(k in low for k in ("i am angry","this is unfair","nobody is answering","answer me now","useless bot")):
        send(chat_id,"I hear you, my friend, and I am sorry for the frustration. Let us slow down together: state the exact course or problem in one message, and I will queue it for a proper answer. We are on your side here.")
        queue_unanswered(uid,chat_id,text,"deescalation")
        return True
    if not hit: return False
    cat,urgent=hit
    if msg.get("message_id"): tg("deleteMessage",chat_id=chat_id,message_id=msg["message_id"])
    n,action=mod_escalate(uid,chat_id,cat,urgent)
    name=esc(frm.get("first_name") or "Student"); mention=f'<a href="tg://user?id={uid}">{name}</a>'
    if action=="warn":
        send(chat_id,f"{mention}, my friend, that message was removed: {_MOD_RULES[cat]}. This is a warning. Next time is a 24-hour mute, so let us keep this house safe.")
    elif action=="mute24":
        send(chat_id,f"{mention}, you are muted for 24 hours: {_MOD_RULES[cat]}. Come back calmer; we will still welcome you.")
    else:
        send(chat_id,f"{mention}, repeat offence. You are muted for 7 days and reported to admin: {_MOD_RULES[cat]}.")
    audit(uid,"mod_offence",uid,f"{cat} x{n} {action}")
    return True
def private_moderator_check(uid,text):
    if uid in ADMIN_IDS: return False
    hit=mod_detect(text)
    if not hit: return False
    cat,urgent=hit
    n,action=mod_escalate(uid,uid,cat,urgent)
    send(uid,f"My friend, I cannot help with that: {_MOD_RULES[cat]}. "
             "Pay only inside this bot, never share passwords or codes, and keep discussion in the community where you are safe. "
             "Tap Offers or Help below and I will guide you properly.",student_markup())
    if urgent:
        alert_admins(f"<b>Moderator urgent (private):</b> {label(uid)} (<code>{uid}</code>) {esc(cat)} x{n}. Open REFINERY dashboard.")
    return True
def mod_counts():
    open_q=db("SELECT COUNT(*) c FROM mod_queue WHERE status='open'",(),"one")["c"]
    urgent=db("SELECT COUNT(*) c FROM mod_queue WHERE status='open' AND category='urgent'",(),"one")["c"]
    muted=db("SELECT COUNT(*) c FROM mod_sanctions WHERE active=1 AND kind='mute' AND (until=0 OR until>?)",(int(time.time()),),"one")["c"]
    banned=db("SELECT COUNT(*) c FROM mod_sanctions WHERE active=1 AND kind='ban'",(),"one")["c"]
    flagged=db("SELECT COUNT(*) c FROM mod_offences WHERE last_at>?",((now()-timedelta(days=7)).isoformat(),),"one")["c"]
    helpers_n=db("SELECT COUNT(*) c FROM helpers WHERE points>0",(),"one")["c"]
    return {"unanswered":open_q,"urgent":urgent,"muted":muted,"banned":banned,"flagged":flagged,"helpers":helpers_n}
def refinery_dashboard_text():
    c=mod_counts()
    digest=db("SELECT v FROM meta WHERE k='mod_digest_on'",(),"one")
    digest_on = not digest or digest["v"]!="0"
    return ("<b>REFINERY - your control room, Emmanuel</b>\n\n"
      f"<b>Dashboard:</b> Urgent <b>{c['urgent']}</b> | Unanswered <b>{c['unanswered']}</b> | "
      f"Flagged this week <b>{c['flagged']}</b> | Muted <b>{c['muted']}</b> | Banned <b>{c['banned']}</b> | Top helpers <b>{c['helpers']}</b>\n"
      f"Weekly moderator digest: <b>{'ON' if digest_on else 'OFF'}</b>\n\n"
      "Tap one button below. No codes: I guide you step by step. You can also type plain English, e.g. "
      "\"show moderator queue\", \"mute @username\", \"unban @username\", \"give free access to @username year 4 for 30 days\".")
def sanctions_text():
    rows=db("SELECT * FROM mod_sanctions WHERE active=1 ORDER BY created DESC LIMIT 10",(),"all")
    if not rows: return "<b>Muted / banned</b>\n\nNobody is muted or banned right now, Emmanuel."
    lines=["<b>Muted / banned - one tap to release</b>",""]
    for r in rows:
        until=f" until {datetime.fromtimestamp(r['until'],TZ).strftime('%d %b %H:%M')}" if r["until"] else ""
        lines.append(f"    {r['kind'].upper()} {label(r['tg_id'])} (<code>{r['tg_id']}</code>) chat <code>{r['chat_id']}</code>{until} - {esc(r['reason'] or '')}")
    return "\n".join(lines)
def sanctions_markup():
    rows=db("SELECT * FROM mod_sanctions WHERE active=1 ORDER BY created DESC LIMIT 5",(),"all")
    kb=[]
    for r in rows:
        verb="Unmute" if r["kind"]=="mute" else "Unban"
        kb.append([{"text":f"{verb} {r['tg_id']}","callback_data":f"mod:release:{r['kind']}:{r['tg_id']}:{r['chat_id']}"}])
    kb.append([{"text":"Back to REFINERY","callback_data":"mod:back"}])
    return {"inline_keyboard":kb}
def mod_digest_text():
    c=mod_counts()
    cats=db("SELECT category,COUNT(*) n FROM mod_offences WHERE last_at>? GROUP BY category ORDER BY n DESC",((now()-timedelta(days=7)).isoformat(),),"all")
    lines=["<b>Weekly Moderator Digest</b>","",
      f"Urgent open: <b>{c['urgent']}</b> | Unanswered: <b>{c['unanswered']}</b> | Muted: <b>{c['muted']}</b> | Banned: <b>{c['banned']}</b> | Helpers: <b>{c['helpers']}</b>","",
      "<b>Offences this week:</b> "+(", ".join(f"{r['category']}: {r['n']}" for r in cats) or "none"),
      "",helpers_text(5),"","Open REFINERY for one-tap queue, sanctions and drafts."]
    return "\n".join(lines)
def mod_digest_job():
    t=today()
    if t.weekday()!=0: return False
    d=db("SELECT v FROM meta WHERE k='mod_digest_on'",(),"one")
    if d and d["v"]=="0": return False
    week=t.strftime("%G-W%V"); k=f"mod_digest_sent:{week}"
    if db("SELECT v FROM meta WHERE k=?",(k,),"one"): return False
    alert_admins(mod_digest_text())
    db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,t.isoformat()))
    return True


# ============================ Spam protection ============================
# Level GROUPS only (never channels/private chats). Admins exempt.
# The bot is a group admin, so Telegram delivers all group messages to it
# (privacy mode does not hide messages from admins).
_LINK_RE = re.compile(
    r"(https?://|www\.|\bt\.me/|\btelegram\.(me|dog)/|\b(bit\.ly|tinyurl\.com|goo\.gl|"
    r"cutt\.ly|rb\.gy|shorturl\.at|is\.gd|v\.gd|ow\.ly|buff\.ly|rebrand\.ly|bl\.ink)/|"
    r"\b[a-z0-9][a-z0-9-]*\.(com|net|org|io|co|ng|me|ly|xyz|site|online|info|biz|app|link|"
    r"club|top|vip|live|stream|download|click|ru|su|tk|ml|ga|cf|gq|pw|cc|to|tv|fm|gg|gl|sh|"
    r"be|in|us|uk|de|fr|es|it|nl|br|cn|jp|kr|au|ca|za|gh|ke)\b)", re.I)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

# Vulgar/insult words: English + Nigerian pidgin. Matched as whole tokens
# only, so class/pass/assessment/Scunthorpe-style words never trigger.
_BAD_WORDS = {
    "fuck", "fucking", "fucker", "fuckers", "motherfucker", "shit", "bullshit",
    "bitch", "bitches", "bastard", "bastards", "asshole", "assholes", "dick",
    "pussy", "cunt", "whore", "slut", "nigger", "nigga", "niggas", "wanker",
    "idiot", "idiots", "stupid", "fool", "fools", "moron", "imbecile",
    "dumbass", "retard",
    # Nigerian pidgin / local insults
    "mumu", "ode", "olodo", "werey", "ashawo", "olosho", "toto", "preek",
    "yansh", "oloshi", "alakori", "oloriburuku", "madman",
}
_BAD_PHRASES = ("craze man", "mad man", "useless fellow", "useless person",
                "stupid fellow", "stupid person", "foolish fellow",
                "thunder fire you", "god punish you")


def _collapse(word):
    return re.sub(r"(.)\1+", r"\1", word)


_BAD_COLLAPSED = {_collapse(w) for w in _BAD_WORDS}


def contains_link(text, entities=None):
    for e in entities or []:
        if e.get("type") == "text_link":
            if "t.me/Ustpaymentbot" in (e.get("url") or ""):
                continue
            return True
        if e.get("type") == "url":
            return True
    cleaned = _EMAIL_RE.sub(" ", text or "")  # sharing an email is not a link
    cleaned = re.sub(r"(https?://)?(t\.me|telegram\.me)/Ustpaymentbot(\?\S*)?", " ", cleaned, flags=re.I)
    return bool(_LINK_RE.search(cleaned))


def contains_bad_word(text):
    t = (text or "").lower()
    t = t.translate(str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a",
                                   "5": "s", "@": "a", "$": "s"}))
    if any(phrase in t for phrase in _BAD_PHRASES):
        return True
    for tok in re.findall(r"[a-z]+", t):
        if tok in _BAD_WORDS or _collapse(tok) in _BAD_COLLAPSED:
            return True
    return False


_flood = {}        # (chat_id, uid) -> deque[(ts, normalised_text)]
_last_warn = {}    # (chat_id, uid) -> ts


def _flood_reason(chat_id, uid, text, ts):
    """Record this message; return 'flood'/'repeat'/None."""
    key = (chat_id, uid)
    hist = _flood.setdefault(key, deque())
    norm = " ".join((text or "").lower().split())
    while hist and ts - hist[0][0] > max(FLOOD_WINDOW, REPEAT_WINDOW):
        hist.popleft()
    hist.append((ts, norm))
    recent = [t for t, _ in hist if ts - t <= FLOOD_WINDOW]
    if len(recent) > FLOOD_LIMIT:
        hist.clear()
        return "flood"
    if norm and sum(1 for t, x in hist if x == norm and ts - t <= REPEAT_WINDOW) >= REPEAT_LIMIT:
        _flood[key] = deque((t, x) for t, x in hist if x != norm)
        return "repeat"
    return None


_RULES = {
    "link": "no links in this group",
    "badword": "no vulgar or insulting words",
    "flood": "no flooding — slow down",
    "repeat": "no repeating the same message",
}


def _add_strike(chat_id, uid, ts):
    """Increment strikes; mute at the threshold. Returns (strikes, mute_hours).
    Strikes reset after a mute; a repeat mute lasts longer (1h -> 24h)."""
    db("INSERT INTO strikes (tg_id, chat_id, strikes, mutes, last_violation) VALUES (?,?,0,0,?) "
       "ON CONFLICT(tg_id, chat_id) DO UPDATE SET last_violation=excluded.last_violation",
       (uid, chat_id, now().isoformat()))
    db("UPDATE strikes SET strikes=strikes+1 WHERE tg_id=? AND chat_id=?", (uid, chat_id))
    row = db("SELECT strikes, mutes FROM strikes WHERE tg_id=? AND chat_id=?", (uid, chat_id), "one")
    strikes, mutes = row["strikes"], row["mutes"]
    if strikes < STRIKES_PER_MUTE:
        return strikes, 0
    hours = MUTE_HOURS_REPEAT if mutes >= 1 else MUTE_HOURS_FIRST
    until = int(ts + hours * 3600)
    tg("restrictChatMember", chat_id=chat_id, user_id=uid, until_date=until,
       permissions={"can_send_messages": False, "can_send_audios": False,
                    "can_send_documents": False, "can_send_photos": False,
                    "can_send_videos": False, "can_send_video_notes": False,
                    "can_send_voice_notes": False, "can_send_polls": False,
                    "can_send_other_messages": False,
                    "can_add_web_page_previews": False})
    db("UPDATE strikes SET strikes=0, mutes=mutes+1, muted_until=? WHERE tg_id=? AND chat_id=?",
       (until, uid, chat_id))
    return 0, hours


def spam_check(msg):
    """True if the message was removed as spam. Groups only, admins exempt."""
    if not SPAM_PROTECTION:
        return False
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    group_ids = {int(pkg["group_id"]) for pkg in PACKAGES.values() if str(pkg["group_id"]).strip("-").isdigit()}
    if chat.get("type") not in ("group", "supergroup") or chat_id not in group_ids:
        return False
    frm = msg.get("from") or {}
    uid = frm.get("id")
    if not uid or frm.get("is_bot") or uid in ADMIN_IDS:
        return False
    text = msg.get("text") or msg.get("caption") or ""
    entities = msg.get("entities") or msg.get("caption_entities") or []
    ts = float(msg.get("date") or time.time())
    reason = None
    if contains_link(text, entities):
        reason = "link"
    elif contains_bad_word(text):
        reason = "badword"
    flood = _flood_reason(chat_id, uid, text, ts)  # count every message
    reason = reason or flood
    if not reason:
        return False
    if msg.get("message_id"):
        tg("deleteMessage", chat_id=chat_id, message_id=msg["message_id"])
    strikes, mute_hours = _add_strike(chat_id, uid, ts)
    name = esc(frm.get("first_name") or "Student")
    mention = f'<a href="tg://user?id={uid}">{name}</a>'
    if mute_hours:
        send(chat_id, f"{mention}, you are muted for {mute_hours}h: {_RULES[reason]}. "
                      f"We love everybody here, but this house is for PSB study only. Come back calmer, we go still welcome you.")
        alert_admins(f"\U0001F507 Muted {name} (<code>{uid}</code>) in group <code>{chat_id}</code> "
                     f"for {mute_hours}h ({reason}).")
        _last_warn[(chat_id, uid)] = ts
    elif ts - _last_warn.get((chat_id, uid), 0) >= WARN_THROTTLE:
        _last_warn[(chat_id, uid)] = ts
        send(chat_id, f"{mention}, my friend, that message has been removed: {_RULES[reason]}. "
                      f"Strike {strikes}/{STRIKES_PER_MUTE}. {STRIKES_PER_MUTE} strikes means a mute, so let us keep this place clean for everybody.")
    return True



# ============================ Student profile ============================
# Telegram only gives first name/username/id. Everything else is asked,
# gently, after access is granted (never blocking payment/access), and
# editable anytime via /profile. Gender also feeds future avatar/help
# personalisation. Privacy: used only to guide the student; admin-only.
_profile_state = {}  # uid -> {"step": int, "data": dict}
PROFILE_STEPS = ["full_name", "gender", "dob", "school", "department",
                 "study_level", "state", "phone", "weak_courses", "target",
                 "referral_source"]
PROFILE_TARGETS = {"exams": "Semester exams", "siwes": "SIWES / IT",
                   "project": "Final-year project", "general": "General mastery"}
PROFILE_REFERRALS = {"friend": "Friend / course mate", "group": "WhatsApp/Telegram group",
                     "social": "Social media", "teacher": "Teacher / lecturer", "other": "Other"}

def get_student(uid):
    return db("SELECT * FROM students WHERE tg_id=?", (uid,), "one")

def profile_missing(uid):
    r = get_student(uid)
    return not r or not r["profile_complete"]

def student_age(r):
    if not r:
        return None
    if r["dob"]:
        try:
            d = datetime.strptime(r["dob"], "%Y-%m-%d").date(); t = today()
            return t.year - d.year - ((t.month, t.day) < (d.month, d.day))
        except Exception:
            pass
    return r["age"]

def prompt_profile(uid):
    """Gentle, non-blocking prompt (after access / on /start if active)."""
    if not profile_missing(uid) or uid in ADMIN_IDS:
        return False
    send(uid, "One small thing, my friend, so we can guide you like family and not like strangers.\n\n"
              "Tap <b>Complete my profile</b>: your full name, level, school and the courses wey dey worry you. "
              "Two minutes, and your lessons, reminders and study plan fit you personally. "
              "Your details stay private with the admin; they never block your access.",
         {"inline_keyboard": [[{"text": "Complete my profile", "callback_data": "prof:start"}],
                              [{"text": "Later", "callback_data": "prof:later"}]]})
    return True

def _prof_buttons(options):
    return {"inline_keyboard": [[{"text": t, "callback_data": c}] for t, c in options]}

def _ask_profile_step(uid):
    st = _profile_state[uid]; step = PROFILE_STEPS[st["step"]]
    n = f"({st['step']+1}/{len(PROFILE_STEPS)}) "
    skip = [("Skip", "prof:skip")]
    if step == "full_name":
        send(uid, n + "What is your <b>full name</b>? Type am as e dey for your school ID, e.g. Adaeze Chiamaka Okafor.")
    elif step == "gender":
        send(uid, n + "Are you <b>male or female</b>? This helps us personalise your help and avatar later.",
             _prof_buttons([("Male", "prof:gender:male"), ("Female", "prof:gender:female"),
                            ("Prefer not to say", "prof:gender:prefer_not_say")]))
    elif step == "dob":
        send(uid, n + "Your <b>date of birth</b> (YYYY-MM-DD, e.g. 2004-05-17) or just your <b>age</b> (e.g. 21).",
             _prof_buttons(skip))
    elif step == "school":
        send(uid, n + "Which <b>school / university</b> you dey? E.g. Rivers State University.", _prof_buttons(skip))
    elif step == "department":
        send(uid, n + "Your <b>department</b>? E.g. Plant Science and Biotechnology.", _prof_buttons(skip))
    elif step == "study_level":
        send(uid, n + "Your current <b>level / year</b>?",
             _prof_buttons([(f"Year {i}", f"prof:level:{i}") for i in (1, 2, 3, 4)]))
    elif step == "state":
        send(uid, n + "Which <b>state</b> you dey based? E.g. Rivers.", _prof_buttons(skip))
    elif step == "phone":
        send(uid, n + "Your <b>phone / WhatsApp number</b> (optional, for urgent class updates only).",
             _prof_buttons(skip))
    elif step == "weak_courses":
        send(uid, n + "Which <b>courses dey worry you most</b>? List them, e.g. BIO101, CHM201, genetics. "
                      "Na these ones we go attack first together.", _prof_buttons(skip))
    elif step == "target":
        send(uid, n + "Wetin be your <b>main target</b> this semester?",
             _prof_buttons([(v, f"prof:target:{k}") for k, v in PROFILE_TARGETS.items()]))
    elif step == "referral_source":
        send(uid, n + "Last one: how you take <b>hear about us</b>?",
             _prof_buttons([(v, f"prof:ref:{k}") for k, v in PROFILE_REFERRALS.items()]))

def _advance_profile(uid):
    st = _profile_state[uid]; st["step"] += 1
    if st["step"] >= len(PROFILE_STEPS):
        _save_profile(uid)
    else:
        _ask_profile_step(uid)

def _save_profile(uid):
    d = _profile_state.pop(uid, {}).get("data", {})
    cols = ["full_name", "gender", "dob", "age", "school", "department", "study_level",
            "state", "phone", "weak_courses", "target", "referral_source"]
    vals = [d.get(c) for c in cols]
    db(f"INSERT INTO students (tg_id,{','.join(cols)},profile_complete,created,updated) "
       f"VALUES ({','.join('?'*(len(cols)+1))},1,?,?) ON CONFLICT(tg_id) DO UPDATE SET "
       + ",".join(f"{c}=COALESCE(excluded.{c},{c})" for c in cols)
       + ",profile_complete=1,updated=excluded.updated",
       (uid, *vals, now().isoformat(), now().isoformat()))
    if d.get("dob"):
        try:
            dt = datetime.strptime(d["dob"], "%Y-%m-%d")
            db("INSERT INTO birthdays (tg_id,month,day) VALUES (?,?,?) "
               "ON CONFLICT(tg_id) DO UPDATE SET month=excluded.month,day=excluded.day",
               (uid, dt.month, dt.day))
        except Exception:
            pass
    send(uid, "Profile complete, champion. Now we know you, and we fit guide you properly: "
              "right level, right courses, right reminders.\n\n"
              "Anytime you wan update am, tap <b>My profile</b> or type /profile. "
              "Your details stay private with the admin.", main_keyboard(uid))

def start_profile(uid):
    _profile_state[uid] = {"step": 0, "data": {}}
    send(uid, "Beautiful. Two minutes, step by step, and you fit skip any optional one. "
              "Type /cancel anytime to stop; your access no go shake.")
    _ask_profile_step(uid)

def do_profile(uid):
    r = get_student(uid)
    if not r or not r["profile_complete"]:
        start_profile(uid); return
    age = student_age(r)
    lines = [f"<b>Full name:</b> {esc(r['full_name'] or '-')}",
             f"<b>Gender:</b> {esc((r['gender'] or '-').replace('_',' '))}",
             f"<b>Age:</b> {age if age else '-'}",
             f"<b>Email:</b> {esc(get_email(uid) or '-')}",
             f"<b>School:</b> {esc(r['school'] or '-')}",
             f"<b>Department:</b> {esc(r['department'] or '-')}",
             f"<b>Level:</b> {('Year '+str(r['study_level'])) if r['study_level'] else '-'}",
             f"<b>State:</b> {esc(r['state'] or '-')}",
             f"<b>Phone/WhatsApp:</b> {esc(r['phone'] or '-')}",
             f"<b>Weak courses:</b> {esc(r['weak_courses'] or '-')}",
             f"<b>Target:</b> {esc(PROFILE_TARGETS.get(r['target'], r['target'] or '-'))}"]
    send(uid, "<b>Your profile</b>\n\n" + "\n".join(lines),
         {"inline_keyboard": [[{"text": "Update my profile", "callback_data": "prof:start"}]]})

def handle_profile_text(uid, text):
    if uid not in _profile_state:
        return False
    st = _profile_state[uid]; step = PROFILE_STEPS[st["step"]]
    text = " ".join((text or "").split())
    if contains_link(text):
        send(uid, "No links needed here, my friend. Just type the answer clean."); return True
    if step == "full_name":
        if not (2 <= len(text) <= 80) or len(text.split()) < 2:
            send(uid, "Abeg type your full name complete, first name plus surname, e.g. Adaeze Okafor."); return True
        st["data"]["full_name"] = text.title()
    elif step == "dob":
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m and 1950 <= int(m.group(1)) <= today().year - 9:
            try:
                datetime.strptime(text, "%Y-%m-%d"); st["data"]["dob"] = text
            except ValueError:
                send(uid, "That date no balance. Use YYYY-MM-DD, e.g. 2004-05-17, or just your age."); return True
        elif text.isdigit() and 10 <= int(text) <= 80:
            st["data"]["age"] = int(text)
        else:
            send(uid, "Type your date of birth as YYYY-MM-DD (2004-05-17) or just your age (21), or tap Skip."); return True
    elif step == "phone":
        digits = re.sub(r"[^\d+]", "", text)
        if not re.fullmatch(r"\+?\d{10,15}", digits):
            send(uid, "That number no complete. Type am like 08031234567, or tap Skip."); return True
        st["data"]["phone"] = digits
    elif step in ("school", "department", "state", "weak_courses"):
        if not (2 <= len(text) <= 200):
            send(uid, "Small more detail abeg, or tap Skip."); return True
        st["data"][step] = text
    else:  # button steps: nudge
        send(uid, "Tap one of the buttons above, my friend."); return True
    _advance_profile(uid)
    return True

def handle_profile_callback(uid, data):
    if data == "prof:start":
        start_profile(uid); return True
    if data == "prof:later":
        send(uid, "No wahala. Anytime you ready, tap <b>My profile</b> or type /profile.", main_keyboard(uid)); return True
    if uid not in _profile_state:
        return False
    st = _profile_state[uid]; step = PROFILE_STEPS[st["step"]]
    if data == "prof:skip":
        _advance_profile(uid); return True
    if step == "gender" and data.startswith("prof:gender:"):
        st["data"]["gender"] = data.split(":", 2)[2]
    elif step == "study_level" and data.startswith("prof:level:"):
        st["data"]["study_level"] = int(data.rsplit(":", 1)[1])
    elif step == "target" and data.startswith("prof:target:"):
        st["data"]["target"] = data.rsplit(":", 1)[1]
    elif step == "referral_source" and data.startswith("prof:ref:"):
        st["data"]["referral_source"] = data.rsplit(":", 1)[1]
    else:
        return False
    _advance_profile(uid)
    return True

# ---- Admin: compressed student summary + full database CSV export ----
def students_report():
    from collections import Counter
    users = db("SELECT tg_id, joined, last_active FROM users", (), "all")
    profs = db("SELECT * FROM students", (), "all")
    subs = db("SELECT tg_id, level, expiry, removed FROM subs", (), "all")
    pay = db("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s, COUNT(DISTINCT tg_id) u FROM payments", (), "one")
    active = {r["tg_id"] for r in subs if not r["removed"] and parse_date(r["expiry"]) >= today()}
    fun = {r["tg_id"] for r in subs if level_of(r) == FUNZONE_LEVEL and not r["removed"]
           and parse_date(r["expiry"]) >= today()}
    complete = [r for r in profs if r["profile_complete"]]
    def cnt(key, rows=complete):
        c = Counter((r[key] or "unknown") for r in rows)
        return " · ".join(f"{k}: {v}" for k, v in c.most_common(8)) or "none yet"
    bands = Counter()
    for r in complete:
        a = student_age(r)
        bands["unknown" if not a else "<18" if a < 18 else "18-21" if a <= 21
              else "22-25" if a <= 25 else "26+"] += 1
    weak = Counter()
    for r in complete:
        for w in re.findall(r"[A-Za-z]{2,5}\s?-?\d{3}|[A-Za-z]{4,}", r["weak_courses"] or ""):
            weak[w.upper().replace(" ", "").replace("-", "")] += 1
    recent = sum(1 for r in users if r["last_active"]
                 and r["last_active"] >= (now() - timedelta(days=7)).isoformat())
    lines = ["<b>Students — compressed summary</b>", "",
             f"Known users: <b>{len(users)}</b> · active subscribers: <b>{len(active)}</b> · Fun Zone: <b>{len(fun)}</b>",
             f"Profiles complete: <b>{len(complete)}/{len(users)}</b> · active last 7 days: <b>{recent}</b>",
             f"Payments: <b>{pay['c']}</b> from <b>{pay['u']}</b> students · total <b>{naira(pay['s'])}</b>", "",
             f"<b>Gender:</b> {cnt('gender')}",
             f"<b>Level:</b> " + (" · ".join(f"Y{k}: {v}" for k, v in sorted(
                 Counter(r['study_level'] for r in complete if r['study_level']).items())) or "none yet"),
             f"<b>Age bands:</b> " + " · ".join(f"{k}: {bands.get(k,0)}" for k in ("<18","18-21","22-25","26+","unknown")),
             f"<b>School (top):</b> {cnt('school')}",
             f"<b>State (top):</b> {cnt('state')}",
             f"<b>Target:</b> {cnt('target')}",
             f"<b>Heard via:</b> {cnt('referral_source')}",
             "<b>Weak courses (top):</b> " + (" · ".join(f"{k}: {v}" for k, v in weak.most_common(10)) or "none yet"),
             "", "/exportstudents = full CSV · /suggestions = ranked requests"]
    return "\n".join(lines)

def students_csv():
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["telegram_id","telegram_name","username","full_name","gender","dob","age",
                "email","school","department","study_level","state","phone","weak_courses",
                "target","referral_source","profile_complete","joined","last_active",
                "subscriptions","active_levels","payments_count","payments_total_naira",
                "points","quizzes","battles_won","ai_tutor_uses","suggestions_count",
                "referrals_made","birthday","study_partner_level"])
    users = db("SELECT * FROM users ORDER BY joined", (), "all")
    for u in users:
        uid = u["tg_id"]; r = get_student(uid)
        subs = get_subs(uid)
        sub_s = "; ".join(f"Y{level_of(x)}:{'removed' if x['removed'] else x['expiry']}" for x in subs)
        act = ",".join(str(level_of(x)) for x in subs
                       if not x["removed"] and parse_date(x["expiry"]) >= today())
        pay = db("SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM payments WHERE tg_id=?", (uid,), "one")
        sc = db("SELECT * FROM scores WHERE tg_id=?", (uid,), "one")
        ai = db("SELECT COALESCE(SUM(count),0) s FROM ai_usage WHERE tg_id=?", (uid,), "one")["s"]
        sug = db("SELECT COUNT(*) c FROM suggestions WHERE tg_id=?", (uid,), "one")["c"]
        ref = db("SELECT COUNT(*) c FROM referrals WHERE referrer=?", (uid,), "one")["c"]
        bd = db("SELECT month, day FROM birthdays WHERE tg_id=?", (uid,), "one")
        pt = db("SELECT level FROM partners WHERE tg_id=?", (uid,), "one")
        g = lambda k: (r[k] if r and r[k] is not None else "")
        w.writerow([uid, u["first_name"] or "", u["username"] or "", g("full_name"), g("gender"),
                    g("dob"), student_age(r) or "", get_email(uid) or "", g("school"),
                    g("department"), g("study_level"), g("state"), g("phone"), g("weak_courses"),
                    g("target"), g("referral_source"), g("profile_complete") or 0,
                    u["joined"] or "", u["last_active"] or "", sub_s, act, pay["c"], pay["s"],
                    sc["points"] if sc else 0, sc["quizzes"] if sc else 0,
                    sc["battles_won"] if sc else 0, ai, sug, ref,
                    f"{bd['day']:02d}-{bd['month']:02d}" if bd else "",
                    pt["level"] if pt and pt["level"] else ""])
    return out.getvalue().encode("utf-8-sig")


# ============================ Suggestions ============================
SUGGEST_CATEGORIES = ["Course", "Topic", "Practical", "Exam prep", "Other"]
SUGGEST_DAILY_LIMIT = 5
SUGGESTIONS_CHANNEL_ID = os.environ.get("SUGGESTIONS_CHANNEL_ID", "").strip()
_suggest_state = {}  # uid -> category awaiting free text
_STOP = set("the a an and or of for to in on with please add more need want us we i my our this that it is are be can you topic topics course courses lesson lessons material materials video videos audio notes note class classes study reading read help teach teaching explain explanation".split())
_CODE_RE = re.compile(r"\b([A-Za-z]{2,5})\s?-?(\d{3})\b")

def suggest_norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))

def suggest_themes(text):
    """Ranked theme keys: course codes first, then content keywords."""
    codes = [f"{a.upper()}{b}" for a, b in _CODE_RE.findall(text or "")]
    words = [w for w in suggest_norm(text).split()
             if len(w) > 3 and w not in _STOP and not w.isdigit()
             and w.upper() not in codes]
    return codes + words

def student_level(uid):
    act = active_subs(uid)
    return level_of(act[0]) if act else None

def do_suggest(uid, arg_text=""):
    if arg_text:
        save_suggestion(uid, "Other", arg_text)
        return
    rows = [[{"text": c, "callback_data": f"sug:{c}"}] for c in SUGGEST_CATEGORIES]
    send(uid, "Your voice matters here, my friend. This tutorial house is built for you, so tell us plainly: "
              "which course or topic is worrying you most? The ones students ask for are the ones we build next.\n\n"
              "First, choose the type below. Examples: a full course we have not covered, one hard topic inside a course, "
              "a practical you want broken down, or exam-style drilling for a subject.",
         {"inline_keyboard": rows})

def save_suggestion(uid, category, text):
    text = " ".join((text or "").split())[:500]
    if len(text) < 3:
        send(uid, "That one too short, my friend. Write the course or topic name, small explanation join am, so we fit act on it well.")
        return False
    if contains_link(text) or contains_bad_word(text):
        send(uid, "Abeg, send am clean: no links, no insult words. Just the course or topic you need, and we go hear you.")
        return False
    today_s = today().isoformat()
    n = db("SELECT COUNT(*) c FROM suggestions WHERE tg_id=? AND substr(created,1,10)=?",
           (uid, today_s), "one")["c"]
    if n >= SUGGEST_DAILY_LIMIT:
        send(uid, f"You don send {SUGGEST_DAILY_LIMIT} today already, champion. Rest small; tomorrow the box opens again for you. "
                  "Every one you sent is already with us.")
        return False
    norm = suggest_norm(text)
    dup = db("SELECT id FROM suggestions WHERE tg_id=? AND norm=? AND created>=?",
             (uid, norm, (now() - timedelta(days=30)).isoformat()), "one")
    if dup:
        send(uid, "We don receive this same one from you before, and e still dey for our list. No need send am again; "
                  "your voice already counted. Thank you for caring about this house.")
        return False
    db("INSERT INTO suggestions (tg_id, level, category, text, norm, created, status) VALUES (?,?,?,?,?,?,'new')",
       (uid, student_level(uid), category if category in SUGGEST_CATEGORIES else "Other",
        text, norm, now().isoformat()))
    themes = suggest_themes(text)
    similar = 0
    if themes:
        rows = db("SELECT tg_id, text FROM suggestions WHERE tg_id!=?", (uid,), "all")
        similar = len({r["tg_id"] for r in rows if set(suggest_themes(r["text"])) & set(themes)})
    extra = (f"\n\nYou are not alone: {similar} other student(s) don ask for something similar. "
             "The more voices behind a topic, the faster e go rise for our list.") if similar else \
            "\n\nYou be the first voice on this one. If your course mates need am too, tell them to suggest am; numbers move us."
    lv = f"Y{student_level(uid)}" if student_level(uid) else "Y?"
    alert_admins(f"New suggestion [{lv} \u00b7 {esc(category)}] {esc(text[:200])} \u2014 {label(uid)}")
    if SUGGESTIONS_CHANNEL_ID:
        send(SUGGESTIONS_CHANNEL_ID,
             f"[{lv} \u00b7 {esc(category)} \u00b7 {today().isoformat()}] {esc(text)} \u2014 {label(uid)} (<code>{uid}</code>)")
    send(uid, "Received, and thank you. Your suggestion don enter our box, and we read every single one.\n\n"
              f"<b>{esc(category)}:</b> {esc(text)}" + extra, main_keyboard(uid))
    return True

SUGGEST_NOTICES = [
 ("That one topic wey dey scatter your head for night, we wan hear am.\n\n"
  "This house na for you, so no suffer in silence. Open the bot, tap <b>Suggest a topic</b> (or type /suggest), "
  "and tell us the course or topic you need most: a course we never cover, one hard topic, a practical, or exam drilling.\n\n"
  "We read every suggestion, and the topics students ask for most na dem we build next. Your voice fit help your whole class."),
 ("Quick question, family: if you fit add ONE course or topic to this tutorial today, wetin e go be?\n\n"
  "No keep am for mind. Open the bot, tap <b>Suggest a topic</b> or type /suggest, choose the type, write am, done. "
  "Examples: one course code, photosynthesis calculations, practical report wahala, past-question style drilling.\n\n"
  "Every suggestion is counted and ranked. The loudest needs get built first, so make your need loud."),
 ("We dey build this thing with you, no be for you alone.\n\n"
  "Tell us where shoe dey pain you: which topic still no clear, which practical dey fear you, which course you wish say we cover deeper? "
  "Open the bot, tap <b>Suggest a topic</b> or type /suggest and drop am there, clean and simple.\n\n"
  "Your course mates don dey send theirs. Add your voice; together una dey decide wetin we produce next."),
]

def suggestion_notice_job():
    """Every 3 days to Year 1-4 groups only, rotating copy."""
    last = db("SELECT v FROM meta WHERE k='suggest_notice_last'", (), "one")
    if last:
        try:
            if (now() - datetime.fromisoformat(last["v"])).days < 3:
                return False
        except Exception:
            pass
    idx_row = db("SELECT v FROM meta WHERE k='suggest_notice_idx'", (), "one")
    idx = int(idx_row["v"]) if idx_row and str(idx_row["v"]).isdigit() else 0
    text = SUGGEST_NOTICES[idx % len(SUGGEST_NOTICES)]
    for lvl in (1, 2, 3, 4):
        if PACKAGES[lvl]["group_id"]:
            send(PACKAGES[lvl]["group_id"], text)
    for k, v in (("suggest_notice_last", now().isoformat()), ("suggest_notice_idx", str(idx + 1))):
        db("INSERT INTO meta (k,v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=?", (k, v, v))
    return True

def suggestions_report(scope="week"):
    days = {"week": 7, "month": 30}.get(scope)
    if days:
        rows = db("SELECT * FROM suggestions WHERE created>=? ORDER BY created DESC",
                  ((now() - timedelta(days=days)).isoformat(),), "all")
        title = f"last {days} days"
    else:
        rows = db("SELECT * FROM suggestions ORDER BY created DESC", (), "all")
        title = "all time"
    if not rows:
        return f"<b>Suggestions ({title})</b>\n\nNone yet. The box is open; group notices run every 3 days."
    from collections import Counter, defaultdict
    by_level = Counter(r["level"] for r in rows)
    by_cat = Counter(r["category"] for r in rows)
    new_n = sum(1 for r in rows if r["status"] == "new")
    themes = {}
    for r in rows:
        for th in set(suggest_themes(r["text"])):
            t = themes.setdefault(th, {"users": set(), "count": 0, "latest": "", "example": r["text"]})
            t["users"].add(r["tg_id"]); t["count"] += 1
            if r["created"] > t["latest"]:
                t["latest"] = r["created"]
    ranked = sorted(themes.items(), key=lambda kv: (-len(kv[1]["users"]), -kv[1]["count"], kv[0]))[:15]
    lvl = " · ".join(f"Y{l}: {by_level.get(l,0)}" for l in (1,2,3,4)) + f" · unknown: {by_level.get(None,0)}"
    cat = " · ".join(f"{c}: {by_cat.get(c,0)}" for c in SUGGEST_CATEGORIES if by_cat.get(c))
    lines = [f"<b>Suggestions — {title}</b>",
             f"Total: <b>{len(rows)}</b> from <b>{len({r['tg_id'] for r in rows})}</b> students · new/unreviewed: <b>{new_n}</b>",
             f"By level: {lvl}", f"By type: {cat}", "", "<b>Top ranked themes</b> (students asking / mentions):"]
    for i, (th, t) in enumerate(ranked, 1):
        ex = t["example"][:90] + ("..." if len(t["example"]) > 90 else "")
        lines.append(f"    {i}. <b>{esc(th)}</b> — {len(t['users'])} student(s), {t['count']} mention(s), latest {t['latest'][:10]}\n       e.g. {esc(ex)}")
    lines += ["", "<b>Newest 5</b>:"]
    for r in rows[:5]:
        lv = f"Y{r['level']}" if r["level"] else "Y?"
        lines.append(f"    · [{lv} · {esc(r['category'])} · {r['created'][:10]}] {esc(r['text'][:120])}")
    lines += ["", "/suggestions week | month | all | done (mark reviewed) | csv"]
    return "\n".join(lines)

def suggestions_csv():
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["id","created","telegram_id","level","category","status","text"])
    for r in db("SELECT * FROM suggestions ORDER BY created DESC", (), "all"):
        w.writerow([r["id"], r["created"], r["tg_id"], r["level"] or "", r["category"], r["status"], r["text"]])
    return out.getvalue().encode("utf-8-sig")

def suggestions_daily_digest():
    """Daily (from daily_job): if new suggestions, ranked digest to admins
    and to SUGGESTIONS_CHANNEL_ID when set. No-op safely otherwise."""
    n = db("SELECT COUNT(*) c FROM suggestions WHERE status='new'", (), "one")["c"]
    if not n:
        return False
    text = f"<b>Daily suggestions digest</b> \u2014 {n} new since last review\n\n" + suggestions_report("week")
    alert_admins(text)
    if SUGGESTIONS_CHANNEL_ID:
        send(SUGGESTIONS_CHANNEL_ID, text)
    return True

def do_suggestions(uid, scope="week"):
    if scope == "done":
        n = db("UPDATE suggestions SET status='reviewed' WHERE status='new'")
        send(uid, f"Marked {n} suggestion(s) reviewed. Fresh ones will show as new again.")
    elif scope == "csv":
        send_document(uid, f"suggestions_{today().isoformat()}.csv", suggestions_csv(),
                      "All student suggestions (opens in Excel/Sheets)")
    else:
        send_long(uid, suggestions_report(scope if scope in ("week","month","all") else "week"))


# ============================ Fun Zone ============================
UNMUTE_NOTICE = ("Good news travels fast here. Make sure it reaches you.\n"
    "Kindly turn on notifications: tap the group name at the top, tap Notifications, choose Unmute. That is all. "
    "Quiz results, new materials and exam alerts will reach you first, and we would love you to catch every one.")
FUNZONE_UPSELL = ("Reading alone fit tire person, and cramming the night before exam na real pain. Drilling is where marks are won.\n"
    "Your course mates are already testing themselves daily, battling flashcards and asking the AI Tutor at midnight when one topic refuses to enter. Every day outside Fun Zone is a day they pull ahead small small.\n"
    "Fun Zone Pass is \u20a62,999 monthly. Join them today, and study like somebody who means business.")
BIRTHDAY_ASK = ("One more thing, and this one is about you personally.\n\n"
    "We honour our students on their big day, because you are not just a number here. Send us your birthday date and one fine photo of "
    "yourself, and on that day the whole PSB family will celebrate you in the group. "
    "Your photo is used only for your birthday shoutout.\n\nTap /birthday to add yours.")
FREE_PERKS = [
 ("Daily Plant Quiz", "five sharp questions daily to keep your brain exam-ready."),
 ("Plant of the Week", "identify the specimen, learn its secrets, earn points."),
 ("Exam Countdown and Daily Tip", "know your days left and exactly what to revise."),
 ("Leaderboard", "see your rank and chase the top spot."),
 ("Study Partner Pairing", "never revise alone again."),
 ("Side Hustle", "invite a friend who pays, earn 10% cash plus 7 days free."),
 ("Practical Report Templates", "write lab reports the right way, faster."),
 ("Monthly Badge", "recognition for consistent top performers."),
 ("Weekly Revision Checklist", "a clear plan for every week."),
 ("Course Topic Map", "know what to read first and what matters most."),
 ("Group Q and A", "ask questions, get guided answers."),
 ("Birthday Shoutout", "because you matter here."),
 ("Suggestion Box", "tell us the course or topic you need; we build what students ask for. Tap Suggest a topic in the bot."),
]
PAID_PERKS = [
 ("CBT Test Driller", "unlimited timed tests with instant marking, like the real exam hall."),
 ("Flashcard Battles", "challenge 2 to 5 course mates and defend your honour."),
 ("AI Tutor", "ask any PSB question anytime and get a guided answer from your course material."),
 ("Exam Crash Week", "intensive revision when exams are close and time is short."),
 ("SIWES and Project Support", "logbook, report and defence guidance without confusion."),
 ("Offline Monthly Pack", "download once, study anywhere, save your data."),
 ("Certificate", "proof of your performance and consistency."),
 ("Personal Study Plan", "a timetable built around your courses and your time."),
 ("Mock Exams with Marking Scheme", "practise full papers and see exactly where marks are won."),
 ("Viva Drill Simulator", "rehearse oral defence questions before your lecturer asks them."),
 ("Internship and CV Clinic", "present yourself professionally for SIWES and jobs."),
]
def perks_text():
    lines = ["PSB FUN ZONE", "Study is easier when it is not lonely. Look at what is waiting for you:", "", "Free for every subscriber:"]
    lines += [f"    {i}. {n} — {b}" for i, (n, b) in enumerate(FREE_PERKS, 1)]
    lines += ["", f"Fun Zone Pass — {naira(PRICE_FUNZONE)} monthly:"]
    lines += [f"    {i}. {n} — {b}" for i, (n, b) in enumerate(PAID_PERKS, 1)]
    lines += ["", FUNZONE_UPSELL]
    return "\n".join(lines)

def has_funzone(uid):
    r = get_sub(uid, FUNZONE_LEVEL)
    return bool(r and not r["removed"] and parse_date(r["expiry"]) >= today()) or uid in ADMIN_IDS
def has_access(uid, level):
    r = get_sub(uid, level)
    return bool(r and not r["removed"] and parse_date(r["expiry"]) >= today()) or uid in ADMIN_IDS
def package_upsell(uid, level):
    pkg=package(level); per="7 days" if level==CRASH_LEVEL else "month"
    send(uid,f"<b>{pkg['name']} - {naira(pkg['price'])}/{per}</b>\n\n"+PACKAGE_BLURB[level],
      {"inline_keyboard":[[{"text":f"Join {pkg['name']} - {naira(pkg['price'])}","callback_data":f"pay:{level}:monthly"}],
       [{"text":"Back to Fun Zone","callback_data":"fz:hub"}]]})
PACKAGE_BLURB={
 6:"Exam week is not the time to guess. Mock exams with marking guidance, viva drill and CBT drilling for 7 focused days, inside the bot.",
 7:"Practical reports, sample data, calculations and viva answers, arranged step by step so your practical marks stop leaking.",
 8:"For Years 3-4: SIWES placement, logbook, report and defence guidance, plus project structure and priority suggestions answered first."}

def funzone_upsell(uid):
    if has_funzone(uid):
        return
    send(uid, FUNZONE_UPSELL + "\n\n"
              + "\n".join(f"    {i}. {n} — {b}" for i, (n, b) in enumerate(PAID_PERKS[:5], 1)),
         {"inline_keyboard": [[{"text": f"Add Fun Zone — {naira(PRICE_FUNZONE)}/month",
                                 "callback_data": "funzone:pay"}],
                              [{"text": "Start free Daily Quiz", "callback_data": "fz:quiz"},
                               {"text": "See all perks", "callback_data": "funzone:perks"}],
                              [{"text": "Back to Fun Zone", "callback_data": "fz:hub"},
                               {"text": "Later", "callback_data": "funzone:later"}]]})

# ---- Fun Zone avatars (curated, adult, no copyrighted characters) ----
AVATARS = [
    ("\U0001F9B8", "Hero"), ("\U0001F9B8\u200D\u2640\uFE0F", "Heroine"),
    ("\U0001F451", "Queen Botanist"), ("\U0001F33B", "Sunflower Scholar"),
    ("\U0001F6E1\uFE0F", "Plant Guardian"), ("\U0001F52C", "Lab Legend"),
    ("\U0001F985", "Falcon"), ("\U0001F406", "Panther"),
    ("\U0001F680", "Rocket Scholar"), ("\U0001F981", "Lionheart"),
    ("\U0001F989", "Night Owl"), ("\U0001F525", "Blaze"),
]
def _avatar_by_name(name):
    for icon, n in AVATARS:
        if n == name:
            return (icon, n)
    return None
def ensure_avatar(uid):
    r = db("SELECT avatar FROM avatars WHERE tg_id=?", (uid,), "one")
    if r and _avatar_by_name(r["avatar"]):
        return _avatar_by_name(r["avatar"])
    icon, name = random.choice(AVATARS)
    db("INSERT INTO avatars (tg_id,avatar,updated) VALUES (?,?,?) "
       "ON CONFLICT(tg_id) DO UPDATE SET avatar=?, updated=?",
       (uid, name, today().isoformat(), name, today().isoformat()))
    return (icon, name)
def avatar_of(uid):
    r = db("SELECT avatar FROM avatars WHERE tg_id=?", (uid,), "one")
    av = _avatar_by_name(r["avatar"]) if r else None
    return f"{av[0]} {av[1]}" if av else ""
def avatar_label(uid):
    av = avatar_of(uid)
    return f"{av} {label(uid)}" if av else label(uid)
def set_avatar(uid, name):
    av = _avatar_by_name(name)
    if not av:
        return None
    db("INSERT INTO avatars (tg_id,avatar,updated) VALUES (?,?,?) "
       "ON CONFLICT(tg_id) DO UPDATE SET avatar=?, updated=?",
       (uid, name, today().isoformat(), name, today().isoformat()))
    return av
def shuffle_avatar(uid):
    current = avatar_of(uid)
    choices = [a for a in AVATARS if f"{a[0]} {a[1]}" != current] or AVATARS
    icon, name = random.choice(choices)
    return set_avatar(uid, name)
AVATAR_IMAGE_KEYS = {"Hero": "hero-simple", "Heroine": "heroine-simple",
                     "Queen Botanist": "queen-botanist", "Lab Legend": "lab-legend",
                     "Sunflower Scholar": "sunflower-scholar", "Plant Guardian": "plant-guardian"}
def send_avatar_photo(uid, name, caption, markup=None):
    """Send the avatar image if this avatar has one; else plain message. Never dead-ends."""
    key = AVATAR_IMAGE_KEYS.get(name)
    if key:
        try:
            import base64 as _b64
            from avatars_data import AVATAR_IMAGES
            data = _b64.b64decode(AVATAR_IMAGES[key])
            payload = {"chat_id": uid, "caption": caption, "parse_mode": "HTML"}
            if markup:
                payload["reply_markup"] = json.dumps(markup)
            r = requests.post(f"{TG}/sendPhoto", data=payload,
                              files={"photo": (f"{key}.jpg", data, "image/jpeg")}, timeout=60).json()
            if r.get("ok"):
                return True
        except Exception as e:
            print("sendPhoto avatar error", e)
    return send(uid, caption, markup)

def _fz_update_keyboard(uid, icon):
    send(uid, f"Your button below is now <b>{icon} Fun Zone</b> - it stays there. "
              "Tap it anytime and your card pops up with CHOOSE MY AVATAR and BEGIN YOUR JOURNEY.",
         main_keyboard(uid))

def do_avatar(uid):
    icon, name = ensure_avatar(uid)
    rows = [[_fz_btn(f"{i} {n}", f"av:{idx}") for idx, (i, n) in enumerate(AVATARS[r:r+2], r)]
            for r in range(0, len(AVATARS), 2)]
    rows.append([_fz_btn("Shuffle - surprise me", "avatar_shuffle")])
    rows.append([_fz_btn("BEGIN YOUR JOURNEY", "begin")])
    rows.append([_fz_btn("Back to Fun Zone", "hub")])
    send_avatar_photo(uid, name, f"<b>CHOOSE MY AVATAR - tap one below</b>\n\n"
              f"Your avatar now: <b>{icon} {name}</b>. This is how your course mates will know you "
              "on the leaderboard and in battles, right here in the bot. "
              f"Tap any of the {len(AVATARS)} avatars below to change it, or shuffle for a random new one. "
              "When you are happy, tap <b>BEGIN YOUR JOURNEY</b>.",
         {"inline_keyboard": rows})


# ---- Fun Zone interactive hub ----
def funzone_status_line(uid):
    if uid in ADMIN_IDS:
        return "Admin preview is on, Emmanuel: every Fun Zone feature below is open for you to test."
    r = get_sub(uid, FUNZONE_LEVEL)
    if r and not r["removed"] and parse_date(r["expiry"]) >= today():
        return f"You are inside. Your Fun Zone Pass is active until <b>{fdate(parse_date(r['expiry']))}</b>."
    return "You are not on the Fun Zone Pass yet, and that is fine: begin free below, then join when you are ready."

def _fz_btn(text, action):
    return {"text": text, "callback_data": f"fz:{action}"}

def _fz_join_label(uid):
    return "Renew Fun Zone" if has_funzone(uid) and uid not in ADMIN_IDS else f"Join Fun Zone - {naira(PRICE_FUNZONE)}/month"

# ---- Free Demo Access: small daily/weekly taste of Pass perks for non-paying users ----
TASTE_LIMITS={"cbt":(1,"day","CBT Driller (3 questions)"),"tutor":(2,"day","AI Tutor questions"),
 "battle":(1,"week","Flashcard Battle"),"mock":(1,"week","Mock demo (5 questions)"),
 "viva":(1,"day","Viva Drill")}
def _taste_period(kind):
    t=today()
    return t.isoformat() if kind=="day" else f"{t.isocalendar()[0]}-W{t.isocalendar()[1]:02d}"
def taste_remaining(uid, feature):
    if has_funzone(uid): return 999
    limit,kind,_=TASTE_LIMITS[feature]
    r=db("SELECT count FROM taste_usage WHERE tg_id=? AND feature=? AND period=?",
         (uid,feature,_taste_period(kind)),"one")
    return max(0,limit-(r["count"] if r else 0))
def taste_consume(uid, feature):
    if has_funzone(uid): return True
    if taste_remaining(uid,feature)<=0: return False
    limit,kind,_=TASTE_LIMITS[feature]
    db("INSERT INTO taste_usage (tg_id,feature,period,count) VALUES (?,?,?,1) "
       "ON CONFLICT(tg_id,feature,period) DO UPDATE SET count=count+1",
       (uid,feature,_taste_period(kind)))
    return True
def taste_line(uid):
    if has_funzone(uid): return "Free Demo Access: not needed, your Pass is open."
    return ("Free Demo Access left: CBT %d today, AI Tutor %d today, Viva %d today, "
            "Battle %d this week, Mock %d this week." % (
            taste_remaining(uid,"cbt"),taste_remaining(uid,"tutor"),taste_remaining(uid,"viva"),
            taste_remaining(uid,"battle"),taste_remaining(uid,"mock")))
def taste_upsell(uid, feature):
    name=TASTE_LIMITS[feature][2]; when="today" if TASTE_LIMITS[feature][1]=="day" else "this week"
    send(uid, f"Welcome, my friend. Your free demo of <b>{name}</b> is finished for {when}, "
      "and that small demo don show you the value: drilling, instant marking and guided answers "
      "are how marks are won before exam day.\n\n"
      f"    1. <b>Fun Zone Pass - {naira(PRICE_FUNZONE)}/month:</b> unlimited CBT, battles, AI Tutor, mock and viva.\n"
      "    2. <b>How to join:</b> tap Join below, or tap Offers and choose number 4.\n"
      "    3. <b>Side Hustle:</b> invite a friend who pays and earn 10% cash, even if you are not subscribed.\n\n"
      "Your free Daily Quiz still dey for you every day. No let your course mates pull ahead.",
      {"inline_keyboard":[[{"text":f"Join Pass - {naira(PRICE_FUNZONE)}/month","callback_data":"funzone:pay"}],
       [_fz_btn("See Offers (choose 4)","offers"),_fz_btn("Side Hustle","refer")],
       [_fz_btn("Free Demo Access","tasting"),_fz_btn("Back to Fun Zone","hub")]]})
def do_funzone_tasting(uid, message_id=None):
    if has_funzone(uid):
        text=("<b>FREE DEMO ACCESS</b>\n\nYour Fun Zone Pass is already open, so every perk below is unlimited for you. Tap one and play.")
    else:
        text=("<b>FREE DEMO ACCESS</b>\n\nWelcome, my friend. Try the Pass small, free, before you join:\n\n"
          f"    1. <b>CBT Driller:</b> 3 questions daily - {taste_remaining(uid,'cbt')} demo left today\n"
          f"    2. <b>AI Tutor:</b> 2 questions daily - {taste_remaining(uid,'tutor')} left today\n"
          f"    3. <b>Viva Drill:</b> 1 daily - {taste_remaining(uid,'viva')} left today\n"
          f"    4. <b>Flashcard Battle:</b> 1 weekly - {taste_remaining(uid,'battle')} left this week\n"
          f"    5. <b>Mock demo:</b> 5 questions weekly - {taste_remaining(uid,'mock')} left this week\n\n"
          "Daily Quiz is free every day too. Tap a demo below, or join the Pass for unlimited. "
          "Side Hustle still pays you 10% even if you are not subscribed.")
    markup={"inline_keyboard":[
      [_fz_btn(f"Demo CBT ({taste_remaining(uid,'cbt')} left)","cbt"),_fz_btn(f"Demo AI Tutor ({taste_remaining(uid,'tutor')} left)","tutor")],
      [_fz_btn(f"Demo Viva ({taste_remaining(uid,'viva')} left)","viva"),_fz_btn(f"Demo Battle ({taste_remaining(uid,'battle')} left)","battle")],
      [_fz_btn(f"Demo Mock ({taste_remaining(uid,'mock')} left)","mock"),_fz_btn("Daily Quiz free","quiz")],
      [{"text":f"Join Pass - {naira(PRICE_FUNZONE)}/month","callback_data":"funzone:pay"}],
      [_fz_btn("See Offers (choose 4)","offers"),_fz_btn("Side Hustle","refer")],
      [_fz_btn("Back to Fun Zone","hub")]]}
    return _fz_send_card(uid,text,markup,message_id)
def funzone_card1_markup(uid):
    """Card 1: one unmissable next tap."""
    return {"inline_keyboard": [
        [_fz_btn("CHOOSE MY AVATAR", "avatar")],
        [_fz_btn("BEGIN YOUR JOURNEY", "begin")],
        [_fz_btn("See all perks", "perks")],
    ]}

def funzone_free_markup(uid):
    """Card 2: free options, tap one."""
    return {"inline_keyboard": [
        [_fz_btn("Daily Quiz", "quiz"), _fz_btn("Leaderboard", "leaderboard")],
        [_fz_btn("Study Partner", "partner"), _fz_btn("Side Hustle", "refer")],
        [_fz_btn("Birthday", "birthday"), _fz_btn("Templates", "templates")],
        [_fz_btn("Checklist", "checklist"), _fz_btn("Topic Map", "topicmap")],
        [_fz_btn("Free Demo Access", "tasting"), _fz_btn("Suggest a topic", "suggest")],
        [_fz_btn("See Fun Zone Pass options", "pass")],
        [_fz_btn("Back", "hub")],
    ]}

def funzone_pass_markup(uid):
    """Card 3: Pass options + Join."""
    return {"inline_keyboard": [
        [_fz_btn("CBT Driller", "cbt"), _fz_btn("Battles 2-5", "battle")],
        [_fz_btn("AI Tutor", "tutor"), _fz_btn("Mock Exam", "mock")],
        [_fz_btn("Viva Drill", "viva"), _fz_btn("Certificate", "certificate")],
        [_fz_btn("Study Plan", "studyplan"), _fz_btn("Offline Pack", "offline")],
        [_fz_btn("CV Clinic", "cv"), _fz_btn("Certificate + CV", "certcv")],
        [_fz_btn("See all Offers", "offers"), _fz_btn("My links", "links")],
        [_fz_btn("My status", "status")],
        [{"text": _fz_join_label(uid), "callback_data": "funzone:pay"}],
        [_fz_btn("Back to free options", "begin"), _fz_btn("Back to start", "hub")],
    ]}

def funzone_hub_markup(uid):
    # Kept for perks/other callers: simple card entry, not a crowded wall.
    return funzone_card1_markup(uid)

def funzone_back_markup():
    return {"inline_keyboard": [[_fz_btn("Back to Fun Zone", "hub")]]}

def _fz_send_card(uid, text, markup, message_id=None):
    """Pop-up card transition: edit the same message in place when we can."""
    if message_id:
        r = tg("editMessageText", chat_id=uid, message_id=message_id, text=text,
               parse_mode="HTML", disable_web_page_preview=True, reply_markup=markup)
        if r.get("ok"):
            return True
        # Card 1 may be a photo: its text lives in the caption.
        r = tg("editMessageCaption", chat_id=uid, message_id=message_id, caption=text[:1024],
               parse_mode="HTML", reply_markup=markup)
        if r.get("ok"):
            return True
    return send(uid, text, markup)

def do_funzone_hub(uid, message_id=None):
    """Card 1 of 3: welcome card. Tells them exactly where to tap."""
    icon, name = ensure_avatar(uid)
    _fz_mark_card_seen(uid)
    text = ("<b>PSB FUN ZONE</b>\n"
            "Welcome, my friend. Reading alone fit tire person, but here you drill, "
            "battle, ask and grow with your course mates.\n\n"
            f"Your avatar: <b>{icon} {name}</b>\n"
            + funzone_status_line(uid) + "\n" + streak_line(uid) + "\n\n"
            "<b>How to begin:</b>\n"
            "    <b>Step 1: Tap CHOOSE MY AVATAR below</b> and pick your face.\n"
            "    <b>Step 2: Tap BEGIN YOUR JOURNEY</b> and choose Free or Fun Zone Pass.\n"
            "    Step 3: Tap one option and play.\n\n"
            f"Afterwards, your <b>{icon} Fun Zone</b> button stays below - tap it anytime "
            "and this card pops up again with the same 2 options.\n\n"
            "Privacy tip: Telegram Settings, Privacy and Security, set "
            "<b>Phone Number: Nobody</b> and <b>Forwarded Messages: Nobody</b>, "
            "so strangers cannot disturb you.")
    if message_id:
        return _fz_send_card(uid, text, funzone_card1_markup(uid), message_id)
    return send_avatar_photo(uid, name, text, funzone_card1_markup(uid))

def do_funzone_begin(uid, message_id=None):
    """Card 2 of 3: free options."""
    text = ("<b>Step 2 of 3 - Choose where to start</b>\n\n"
            "<b>Free to start:</b> tap ONE option below and we begin at once. "
            "No payment needed for these ones.\n\n"
            "Tap <b>Free Demo Access</b> for a small free demo of CBT, AI Tutor, battles, mock and viva. Want unlimited? Tap "
            "<b>See Fun Zone Pass options</b> at the bottom.")
    return _fz_send_card(uid, text, funzone_free_markup(uid), message_id)

def do_funzone_pass(uid, message_id=None):
    """Card 3 of 3: Pass options + Join."""
    text = ("<b>Step 2 of 3 - Fun Zone Pass options</b>\n\n"
            f"Tap ONE option below. Pass is <b>{naira(PRICE_FUNZONE)}/month</b>: "
            "CBT Driller, Battles, AI Tutor, Mock, Viva and more.\n\n"
            + ("You are already inside, so tap any option and play."
               if has_funzone(uid) else
               "Not on the Pass yet? " + taste_line(uid) + " Tap a perk to taste it free, or Join Fun Zone below."))
    return _fz_send_card(uid, text, funzone_pass_markup(uid), message_id)

def do_perks(uid):
    send(uid, perks_text(), {"inline_keyboard": [
        [_fz_btn("BEGIN YOUR JOURNEY", "begin")],
        [_fz_btn("Back to Fun Zone", "hub")]]})

def do_offline(uid):
    if has_funzone(uid):
        send(uid, "Data no suppose stop your reading. Your offline monthly pack is prepared from your level materials channel. "
                  "Download the notes and audio albums there once, then study anywhere and save your data.",
             funzone_back_markup())
    else:
        funzone_upsell(uid)

def battle_menu(uid):
    if not has_funzone(uid) and taste_remaining(uid,"battle")<=0:
        taste_upsell(uid,"battle"); return
    send(uid, "<b>Flashcard Battles</b>\n\nReading alone is good, but testing yourself against your course mates "
              "shows you where you truly stand. Choose your room size, then share the code with your people.\n\n"
              "Joining a friend instead? Tap Join with a code and type the code I gave them.",
         {"inline_keyboard": [[_fz_btn("2 players", "battle2"), _fz_btn("3 players", "battle3")],
                              [_fz_btn("4 players", "battle4"), _fz_btn("5 players", "battle5")],
                              [_fz_btn("Join with a code", "battlejoin")],
                              [_fz_btn("Back to Fun Zone", "hub")]]})

def handle_funzone_callback(uid, action, message_id=None):
    """Route every Fun Zone card button. Paid features gate to upsell + free options."""
    if action == "hub":
        do_funzone_hub(uid, message_id)
    elif action == "begin":
        do_funzone_begin(uid, message_id)
    elif action == "pass":
        do_funzone_pass(uid, message_id)
    elif action == "tasting":
        do_funzone_tasting(uid, message_id)
    elif action == "perks":
        do_perks(uid)
    elif action == "avatar":
        do_avatar(uid)
    elif action == "avatar_shuffle":
        icon, name = shuffle_avatar(uid)
        send_avatar_photo(uid, name, f"Fresh look, fresh energy. Your new avatar is <b>{icon} {name}</b>. Wear it well in Fun Zone, right here in the bot.",
             {"inline_keyboard": [[_fz_btn("BEGIN YOUR JOURNEY", "begin")],
                                  [_fz_btn("Shuffle again", "avatar_shuffle"), _fz_btn("CHOOSE MY AVATAR", "avatar")],
                                  [_fz_btn("Back to Fun Zone", "hub")]]})
        _fz_update_keyboard(uid, icon)
    elif action.startswith("av:"):
        idx = int(action[3:]) if action[3:].isdigit() else -1
        if 0 <= idx < len(AVATARS):
            icon, name = set_avatar(uid, AVATARS[idx][1])
            send_avatar_photo(uid, name, f"Locked in. You are now <b>{icon} {name}</b> - see you on the leaderboard. "
                              "Now tap <b>BEGIN YOUR JOURNEY</b> below.",
                 {"inline_keyboard": [[_fz_btn("BEGIN YOUR JOURNEY", "begin")],
                                      [_fz_btn("Back to Fun Zone", "hub")]]})
            _fz_update_keyboard(uid, icon)
        else:
            do_avatar(uid)
    elif action == "quiz":
        start_drill(uid, "cbt", 5) if has_funzone(uid) else _free_quiz(uid)
    elif action == "leaderboard":
        send(uid, leaderboard_text(), funzone_back_markup())
    elif action == "partner":
        do_partner(uid)
    elif action == "refer":
        do_refer(uid)
    elif action == "offers":
        do_offers(uid)
    elif action == "payout":
        start_payout(uid)
    elif action == "payout_confirm":
        confirm_payout(uid)
    elif action == "payout_cancel":
        _payout_state.pop(uid,None); do_refer(uid)
    elif action == "birthday":
        do_birthday(uid)
    elif action == "suggest":
        do_suggest(uid)
    elif action == "templates":
        do_practical_tools(uid)
    elif action in ("checklist", "topicmap"):
        send(uid, TEMPLATES["/" + action], funzone_back_markup())
    elif action == "crash":
        if has_access(uid,CRASH_LEVEL) or has_funzone(uid):
            send(uid,"<b>Exam Crash Pass is active.</b> Tap Mock Exam or Viva Drill and begin. Marking guidance follows every mock answer.",{"inline_keyboard":[[_fz_btn("Mock Exam","mock"),_fz_btn("Viva Drill","viva")],[_fz_btn("Back to Fun Zone","hub")]]})
        else: package_upsell(uid,CRASH_LEVEL)
    elif action == "practical":
        do_practical_tools(uid)
    elif action == "siwes":
        do_siwes_tools(uid)
    elif action == "certcv":
        if has_funzone(uid):
            send(uid,"<b>Certificate + CV Clinic</b>\n\nYour Fun Zone Pass includes your completion certificate PDF and a CV builder wey go arrange your draft. Tap one below.",{"inline_keyboard":[[_fz_btn("Get my certificate","certificate"),{"text":"Build my CV","callback_data":"tool:cv"}],[_fz_btn("Back to Fun Zone","hub")]]})
        else: funzone_upsell(uid)
    elif action == "cv":
        if has_funzone(uid):
            send(uid, TEMPLATES["/cv"], {"inline_keyboard":[[{"text":"Build my CV","callback_data":"tool:cv"}],[_fz_btn("Back to Fun Zone","hub")]]})
        else:
            funzone_upsell(uid)
    elif action == "cbt":
        start_drill(uid, "cbt", 10)
    elif action == "mock":
        start_drill(uid, "mock", 20)
    elif action == "viva":
        start_drill(uid, "viva", 10)
    elif action == "battle":
        battle_menu(uid)
    elif action in ("battle2", "battle3", "battle4", "battle5"):
        battle_create(uid, int(action[-1]))
    elif action == "battlejoin":
        if not has_funzone(uid) and taste_remaining(uid,"battle")<=0:
            taste_upsell(uid,"battle")
        else:
            _awaiting[uid] = "battle_code"
            send(uid, "Type the battle code your friend shared, and I will put you inside the room.", funzone_back_markup())
    elif action == "tutor":
        if not has_funzone(uid) and taste_remaining(uid,"tutor")<=0:
            taste_upsell(uid,"tutor")
        else:
            _awaiting[uid] = "tutor"
            send(uid, "That topic wey dey worry you, bring am come. Ask the AI Tutor your PSB question; name the course or topic for the sharpest answer.",
                 funzone_back_markup())
    elif action == "certificate":
        do_certificate(uid)
    elif action == "studyplan":
        do_studyplan(uid)
    elif action == "offline":
        do_offline(uid)
    elif action == "links":
        do_links(uid)
    elif action == "status":
        do_status(uid)
    else:
        do_funzone_hub(uid, message_id)


REFERRAL_RATE=0.10; PAYOUT_MIN=2000; COMMISSION_HOLD_DAYS=7
_payout_state={}; _reject_state={}
def wallet(uid):
    rows=db("SELECT * FROM commissions WHERE referrer=? AND reversed=0",(uid,),"all")
    t=today().isoformat()
    hold=sum(r["amount"] for r in rows if (r["available_at"] or "")>t)
    matured=sum(r["amount"] for r in rows if (r["available_at"] or "")<=t)
    reserved=db("SELECT COALESCE(SUM(amount),0) s FROM payouts WHERE tg_id=? AND status IN ('pending','approved','paid')",(uid,),"one")["s"]
    paid=db("SELECT COALESCE(SUM(amount),0) s FROM payouts WHERE tg_id=? AND status='paid'",(uid,),"one")["s"]
    frozen=bool(db("SELECT tg_id FROM wallet_freezes WHERE tg_id=?",(uid,),"one"))
    return {"hold":hold,"available":0 if frozen else max(0,matured-reserved),"paid":paid,"count":len(rows),"earned":hold+matured,"frozen":frozen}
def reward_referral(referee, level, amount=None, payment_ref=None):
    r=db("SELECT * FROM referrals WHERE referee=?",(referee,),"one")
    if not r or r["referrer"]==referee: return False
    referrer=r["referrer"]; did=False
    if amount:
        cnt=db("SELECT COUNT(*) c FROM payments WHERE tg_id=?",(referee,),"one")["c"]
        if cnt<=1:
            comm=int(amount*REFERRAL_RATE)
            flags=[]
            _em=db("SELECT email FROM payments WHERE tg_id=? ORDER BY paid_at DESC LIMIT 1",(referee,),"one")
            _rem=db("SELECT email FROM emails WHERE tg_id=?",(referrer,),"one")
            if _em and _rem and _em["email"] and _em["email"].lower()==(_rem["email"] or "").lower(): flags.append("same email as referrer")
            if db("SELECT 1 FROM referrals WHERE referee=? AND referrer=?",(referrer,referee),"one"): flags.append("circular referral")
            _rapid=db("SELECT COUNT(*) c FROM commissions WHERE referrer=? AND created>?",(referrer,(now()-timedelta(days=1)).isoformat()),"one")["c"]
            if _rapid>=5: flags.append(f"rapid referrals ({_rapid} in 24h)")
            _samebank=db("SELECT COUNT(DISTINCT p.tg_id) c FROM payouts p WHERE p.tg_id IN (?,?)",(referrer,referee),"one")
            hold_days=21 if flags else COMMISSION_HOLD_DAYS
            if comm>0 and db("INSERT OR IGNORE INTO commissions (referee,referrer,amount,payment_ref,created,available_at,flagged) VALUES (?,?,?,?,?,?,?)",(referee,referrer,comm,payment_ref,now().isoformat(),(today()+timedelta(days=hold_days)).isoformat(),"; ".join(flags) or None))==1:
                audit(referrer,"commission_earned",referee,f"{comm} flags={';'.join(flags)}")
                if flags: alert_admins(f"Side Hustle commission FLAGGED: {naira(comm)} for {label(referrer)} (<code>{referrer}</code>). Reasons: {esc('; '.join(flags))}. Hold extended to 21 days. Open REFINERY, Side Hustle payouts, to freeze the wallet if needed.")
                did=True
                send(referrer,f"You earned money, my friend. Your friend made their first payment of {naira(amount)}, so <b>{naira(comm)}</b> (10%) has entered your Side Hustle wallet. It stays on hold, then becomes available. Tap Side Hustle in Fun Zone to see your wallet.")
                alert_admins(f"Referral commission earned: {naira(comm)} by {label(referrer)} (<code>{referrer}</code>) from first payment {naira(amount)} by {label(referee)} (<code>{referee}</code>). Available after 7-day hold.")
    if level!=FUNZONE_LEVEL and not r["rewarded"]:
        db("UPDATE referrals SET rewarded=1 WHERE referee=?",(referee,))
        exp=grant(referrer,7,level=level); did=True
        send(referrer,f"Good news travels fast, and this one is yours. Your friend joined PSB, so <b>7 days free</b> have been added to your Year {level} subscription, now until <b>{fdate(exp)}</b>. Thank you for bringing your person along. Keep sharing and keep earning.")
    return did
def reverse_commission(payment_ref):
    if not payment_ref: return False
    r=db("SELECT * FROM commissions WHERE payment_ref=? AND reversed=0",(payment_ref,),"one")
    if not r: return False
    db("UPDATE commissions SET reversed=1 WHERE id=?",(r["id"],))
    send(r["referrer"],f"Side Hustle update: a commission of {naira(r['amount'])} was reversed because that payment was refunded. Your wallet has been adjusted.")
    alert_admins(f"Referral commission reversed: {naira(r['amount'])} for {label(r['referrer'])} - payment refunded (ref {esc(payment_ref)}).")
    return True
def do_refer(uid):
    link=f"https://t.me/{BOT_USERNAME}?start=ref_{uid}" if BOT_USERNAME else f"/start ref_{uid}"
    w=wallet(uid)
    rows=[]
    if w["available"]>=PAYOUT_MIN: rows.append([{"text":f"Request payout - {naira(w['available'])}","callback_data":"fz:payout"}])
    rows.append([{"text":"Back to Fun Zone","callback_data":"fz:hub"}])
    send(uid,("<b>Side Hustle - how your wallet works</b>\n\n"
      "You do not need an active subscription to earn: <b>starting this bot is enough</b>. Share your personal link below. When a friend joins through it and makes their <b>first payment</b>, you earn <b>10% of that payment</b> in cash, plus <b>7 days free</b> added to your subscription.\n\n"
      "    1. <b>On hold:</b> new commission waits 7 days, in case the payment is refunded.\n"
      "    2. <b>Available:</b> after 7 days it is yours to withdraw.\n"
      f"    3. <b>Payout:</b> request payment to your bank when available reaches {naira(PAYOUT_MIN)}. The admin approves and sends it.\n"
      "    4. Commission is once per friend, on their first payment only. Renewals do not earn again.\n\n"
      f"<b>Your wallet</b>\nAvailable: <b>{naira(w['available'])}</b>\nOn hold (7 days): {naira(w['hold'])}\nPaid out to you: {naira(w['paid'])}\nFriends who paid: {w['count']}\n\n"
      f"Your link:\n{esc(link)}\n\nShare text:\nPSB Tutorials helped me organise my Plant Science and Biotechnology reading: audio lessons, notes, video aids and Fun Zone quiz battles. Join through my link: {esc(link)}"),
      {"inline_keyboard":rows})
PAYOUT_MAX=50000
def start_payout(uid):
    if db("SELECT tg_id FROM wallet_freezes WHERE tg_id=?",(uid,),"one"):
        send(uid,"Your Side Hustle wallet is paused for a quick admin review. Your money is safe; message support and we will sort it out."); return
    if db("SELECT 1 FROM payouts WHERE tg_id=? AND status IN ('pending','approved')",(uid,),"one"):
        send(uid,"You already have a payout request being processed. Wait for that one to land before requesting another."); return
    _recent=db("SELECT COUNT(*) c FROM payouts WHERE tg_id=? AND created>?",(uid,(now()-timedelta(days=30)).isoformat()),"one")["c"]
    if _recent>=4:
        send(uid,"You have reached the payout request limit for this month. Your balance stays safe in your wallet."); return
    w=wallet(uid)
    if w["available"]<PAYOUT_MIN:
        send(uid,f"Your available balance is {naira(w['available'])}. Payout opens at {naira(PAYOUT_MIN)}. Keep sharing your link, my friend."); return
    _payout_state[uid]={"step":"bank","amount":min(w["available"],PAYOUT_MAX)}
    send(uid,f"<b>Request payout - {naira(w['available'])}</b>\n\nStep 1 of 3: type your <b>bank name</b> (example: GTBank). Type /cancel to stop.")
def handle_payout_text(uid,text):
    st=_payout_state.get(uid)
    if not st: return False
    text=text.strip()
    if st["step"]=="bank":
        st["bank"]=text; st["step"]="acct_no"; send(uid,"Step 2 of 3: type your <b>account number</b> (10 digits).")
    elif st["step"]=="acct_no":
        digits="".join(c for c in text if c.isdigit())
        if len(digits)!=10: send(uid,"That account number does not look complete. Type the 10 digits again, or /cancel."); return True
        st["acct_no"]=digits; st["step"]="acct_name"; send(uid,"Step 3 of 3: type the <b>account name</b> exactly as it is on the bank account.")
    elif st["step"]=="acct_name":
        st["acct_name"]=text; st["step"]="confirm"
        _prof=get_student(uid); _known=((_prof["full_name"] if _prof else "") or first_name(uid) or "").lower()
        _warn="\nNote: this account name looks different from your profile name. Payouts go only to the name you typed; check it well." if _known and not any(tok in text.lower() for tok in _known.split() if len(tok)>2) else ""
        st["name_warn"]=bool(_warn)
        send(uid,f"<b>Please confirm your payout</b>{_warn}\nAmount: <b>{naira(st['amount'])}</b>\nBank: {esc(st['bank'])}\nAccount number: {esc(st['acct_no'])}\nAccount name: {esc(st['acct_name'])}\n\nCheck the number well before you tap confirm.",{"inline_keyboard":[[{"text":"Yes, request payout","callback_data":"fz:payout_confirm"}],[{"text":"Cancel","callback_data":"fz:payout_cancel"}]]})
    return True
def confirm_payout(uid):
    st=_payout_state.pop(uid,None)
    if not st or st.get("step")!="confirm": do_refer(uid); return
    if wallet(uid)["available"]<st["amount"]: send(uid,"Your available balance changed, so this request was not sent. Open Side Hustle to see your wallet."); return
    db("INSERT INTO payouts (tg_id,amount,bank,acct_no,acct_name,created) VALUES (?,?,?,?,?,?)",(uid,st["amount"],st["bank"],st["acct_no"],st["acct_name"],now().isoformat()))
    audit(uid,"payout_requested",uid,f"{st['amount']} {st['bank']} {st['acct_no']} name_warn={st.get('name_warn')}")
    pid=db("SELECT MAX(id) i FROM payouts",(),"one")["i"]
    dup=db("SELECT COUNT(DISTINCT tg_id) c FROM payouts WHERE acct_no=?",(st["acct_no"],),"one")["c"]
    flag=(" WARNING: account number used by more than one member." if dup>1 else "")+(" WARNING: account name differs from profile name." if st.get("name_warn") else "")
    send(uid,f"Payout request sent: <b>{naira(st['amount'])}</b> to {esc(st['bank'])} {esc(st['acct_no'])}. The admin will approve and pay you, and I will message you here.")
    alert_admins(f"<b>Side Hustle payout request #{pid}</b>\n{label(uid)} (<code>{uid}</code>) requests {naira(st['amount'])}\nBank: {esc(st['bank'])}\nAccount: {esc(st['acct_no'])} - {esc(st['acct_name'])}{flag}\nOpen REFINERY (/refinery), tap Side Hustle payouts to approve, mark paid, or reject.")
def payout_prep_text(r):
    """One-screen pack so Emmanuel can transfer in under a minute:
    fraud-check summary + copy-ready bank details. Transfer stays manual."""
    dup=db("SELECT COUNT(DISTINCT tg_id) c FROM payouts WHERE acct_no=?",(r["acct_no"],),"one")["c"]
    frozen=bool(db("SELECT tg_id FROM wallet_freezes WHERE tg_id=?",(r["tg_id"],),"one"))
    flagged=db("SELECT COUNT(*) c FROM commissions WHERE referrer=? AND flagged IS NOT NULL AND flagged<>''",(r["tg_id"],),"one")["c"]
    prof=db("SELECT full_name FROM students WHERE tg_id=?",(r["tg_id"],),"one")
    pname=(prof["full_name"] if prof else "") or ""
    name_ok = bool(pname) and pname.split()[0].lower() in (r["acct_name"] or "").lower()
    checks=[("Duplicate bank account across members", "FAIL - shared with another member" if dup>1 else "OK"),
            ("Wallet frozen", "FAIL - frozen, do not pay" if frozen else "OK"),
            ("Flagged commissions on wallet", f"{flagged} flagged - check first" if flagged else "OK - none"),
            ("Account name vs profile name", "OK" if name_ok else "CHECK - differs or no profile name")]
    verdict="READY TO PAY" if all(v.startswith("OK") for _,v in checks) else "CHECK WARNINGS FIRST"
    lines=[f"<b>Payout prep pack #{r['id']} - {verdict}</b>",
           f"{label(r['tg_id'])} (<code>{r['tg_id']}</code>) - <b>{naira(r['amount'])}</b> - status {r['status']}","",
           "<b>Fraud checks:</b>"]+[f"    - {k}: {v}" for k,v in checks]+["",
           "<b>Copy-ready transfer details (tap to copy):</b>",
           f"Bank: <code>{esc(r['bank'])}</code>",
           f"Account number: <code>{esc(r['acct_no'])}</code>",
           f"Account name: <code>{esc(r['acct_name'])}</code>",
           f"Amount: <code>{r['amount']}</code>",
           f"Narration: <code>PSB Side Hustle payout #{r['id']}</code>","",
           "Honest limit: transfer itself is manual from your bank app. After sending, tap Mark paid."]
    return "\n".join(lines)
def admin_payouts(uid):
    rows=db("SELECT * FROM payouts WHERE status IN ('pending','approved') ORDER BY id",(),"all")
    if not rows: send(uid,"<b>Side Hustle payouts</b>\n\nNo payout requests waiting. All clear, Emmanuel.",admin_markup()); return
    for r in rows:
        dup=db("SELECT COUNT(DISTINCT tg_id) c FROM payouts WHERE acct_no=?",(r["acct_no"],),"one")["c"]
        flag="\nWARNING: account number used by more than one member." if dup>1 else ""
        btns=[]
        if r["status"]=="pending": btns.append({"text":"Approve","callback_data":f"adm:pay:approve:{r['id']}"})
        btns += [{"text":"Prep pack","callback_data":f"adm:pay:prep:{r['id']}"},{"text":"Mark paid","callback_data":f"adm:pay:paid:{r['id']}"},{"text":"Reject","callback_data":f"adm:pay:reject:{r['id']}"}]
        _fr=db("SELECT tg_id FROM wallet_freezes WHERE tg_id=?",(r["tg_id"],),"one")
        btns.append({"text":"Unfreeze wallet" if _fr else "Freeze wallet","callback_data":f"adm:pay:{'unfreeze' if _fr else 'freeze'}:{r['tg_id']}"})
        send(uid,f"<b>Payout #{r['id']} - {r['status']}</b>\n{label(r['tg_id'])} (<code>{r['tg_id']}</code>): <b>{naira(r['amount'])}</b>\nBank: {esc(r['bank'])}\nAccount: {esc(r['acct_no'])} - {esc(r['acct_name'])}{flag}",{"inline_keyboard":[btns]})
def handle_payout_admin(uid,data):
    parts=data.split(":"); action=parts[2]; pid=int(parts[3])
    if action in ("freeze","unfreeze"):
        if action=="freeze":
            db("INSERT OR REPLACE INTO wallet_freezes (tg_id,reason,created) VALUES (?,?,?)",(pid,"admin review",now().isoformat()))
            audit(uid,"wallet_frozen",pid); send(pid,"Your Side Hustle wallet is paused for a quick admin review. Your money is safe.")
            send(uid,f"Wallet frozen for {label(pid)}. Payouts blocked until you unfreeze.",admin_markup())
        else:
            db("DELETE FROM wallet_freezes WHERE tg_id=?",(pid,)); audit(uid,"wallet_unfrozen",pid)
            send(pid,"Good news: your Side Hustle wallet is open again. You can request payout when your available balance reaches the minimum.")
            send(uid,f"Wallet unfrozen for {label(pid)}.",admin_markup())
        return
    r=db("SELECT * FROM payouts WHERE id=?",(pid,),"one")
    if action=="prep":
        if not r: send(uid,"That payout no dey again, Emmanuel.",admin_markup()); return
        send(uid,payout_prep_text(r),{"inline_keyboard":[[{"text":"Approve","callback_data":f"adm:pay:approve:{pid}"},{"text":"Mark paid","callback_data":f"adm:pay:paid:{pid}"}],[{"text":"Back to payouts","callback_data":"a:payouts"}]]}); return
    if not r or r["status"] in ("paid","rejected"): send(uid,"That payout is already closed.",admin_markup()); return
    if action=="reject":
        _reject_state[uid]=pid; send(uid,f"Reject payout #{pid} ({naira(r['amount'])} to {label(r['tg_id'])}). Type the reason in one message, and I will send it to them. /cancel to stop."); return
    status="approved" if action=="approve" else "paid"
    db("UPDATE payouts SET status=?,decided=? WHERE id=?",(status,now().isoformat(),pid)); audit(uid,f"payout_{status}",r["tg_id"],f"#{pid} {r['amount']}")
    if status=="approved": send(r["tg_id"],f"Good news: your payout of <b>{naira(r['amount'])}</b> has been approved. Payment is on the way to {esc(r['bank'])} {esc(r['acct_no'])}.")
    else: send(r["tg_id"],f"Paid. <b>{naira(r['amount'])}</b> has been sent to {esc(r['bank'])} {esc(r['acct_no'])} ({esc(r['acct_name'])}). Thank you for bringing your people to PSB. Keep sharing and keep earning.")
    send(uid,f"Payout #{pid} marked {status}. {label(r['tg_id'])} has been notified.",admin_markup())
def wallet_daily_reminder():
    y=(today()-timedelta(days=1)).isoformat()
    pend=db("SELECT * FROM payouts WHERE status IN ('pending','approved') ORDER BY id",(),"all")
    ycomm=db("SELECT COALESCE(SUM(amount),0) s,COUNT(*) c FROM commissions WHERE reversed=0 AND substr(created,1,10)=?",(y,),"one")
    hold=db("SELECT COALESCE(SUM(amount),0) s FROM commissions WHERE reversed=0 AND available_at>?",(today().isoformat(),),"one")["s"]
    avail=sum(wallet(r["referrer"])["available"] for r in db("SELECT DISTINCT referrer FROM commissions WHERE reversed=0",(),"all"))
    names=", ".join(f"{label(r['tg_id'])} {naira(r['amount'])}" for r in pend) or "none"
    text=(f"<b>Side Hustle wallet - daily reminder</b>\n"
      f"Payout requests waiting: <b>{len(pend)}</b> totalling <b>{naira(sum(r['amount'] for r in pend))}</b> ({names})\n"
      f"Commission earned yesterday: {naira(ycomm['s'])} from {ycomm['c']} paid referral(s)\n"
      f"Total on 7-day hold: {naira(hold)}\nTotal available balances: {naira(avail)}")
    if pend: text+="\nOpen REFINERY (/refinery), tap Side Hustle payouts to approve or mark paid."
    alert_admins(text); return text

# ---- question bank / notes ----
_QBANK = None
_NOTES = None
def _load_json(name):
    for base in (os.path.dirname(os.path.abspath(__file__)), os.getcwd()):
        try:
            with open(os.path.join(base, name), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            continue
    return []
def qbank():
    global _QBANK
    if _QBANK is None:
        _QBANK = _load_json("questions.json") or [
            {"course": "BIO101", "topic": "Cells", "question": "Which organelle produces most ATP?",
             "answer": "Mitochondrion"}]
    return _QBANK
def notes_index():
    global _NOTES
    if _NOTES is None:
        _NOTES = _load_json("notes_index.json")
    return _NOTES
def pick_questions(n, course=None):
    pool = [q for q in qbank() if not course or q.get("course", "").upper() == course.upper()] or qbank()
    return random.sample(pool, min(n, len(pool)))

def add_score(uid, pts, quiz=False, battle=False):
    db("INSERT INTO scores (tg_id,points,quizzes,battles_won) VALUES (?,?,?,?) "
       "ON CONFLICT(tg_id) DO UPDATE SET points=points+?, quizzes=quizzes+?, battles_won=battles_won+?",
       (uid, pts, 1 if quiz else 0, 1 if battle else 0, pts, 1 if quiz else 0, 1 if battle else 0))

def record_quiz_streak(uid, day=None):
    day = day or today()
    r = db("SELECT * FROM streaks WHERE tg_id=?", (uid,), "one")
    if r and r["last_day"] == day.isoformat(): return r["current"]
    cur = (r["current"]+1) if r and r["last_day"]==(day-timedelta(days=1)).isoformat() else 1
    best = max(cur, r["best"] if r else 0)
    db("INSERT INTO streaks (tg_id,current,best,last_day) VALUES (?,?,?,?) ON CONFLICT(tg_id) DO UPDATE SET current=?,best=?,last_day=?",(uid,cur,best,day.isoformat(),cur,best,day.isoformat()))
    return cur
def streak_of(uid):
    r=db("SELECT * FROM streaks WHERE tg_id=?",(uid,),"one")
    return r["current"] if r and r["last_day"] in (today().isoformat(),(today()-timedelta(days=1)).isoformat()) else 0
def streak_line(uid):
    c=streak_of(uid)
    return f"Daily quiz streak: <b>{c} day(s)</b> - keep am alive, one quiz a day." if c else "Daily quiz streak: <b>0 days</b> - play today's quiz and start your fire."
def progress_line(uid):
    sc=db("SELECT * FROM scores WHERE tg_id=?",(uid,),"one")
    return f"Your progress so far: <b>{streak_of(uid)}-day streak</b>, <b>{sc['points'] if sc else 0} leaderboard points</b> from <b>{sc['quizzes'] if sc else 0} quiz(zes)</b>. Renew and keep building; no let your momentum scatter."
def leaderboard_text(limit=10):
    rows = db("SELECT * FROM scores ORDER BY points DESC LIMIT ?", (limit,), "all")
    if not rows:
        return "The leaderboard is waiting for its first champion. Play the daily quiz, my friend, and claim your place before your course mates do."
    return "PSB Leaderboard — see who is putting in the work\n\n" + "\n".join(
        f"    {i}. {avatar_label(r['tg_id'])} — {r['points']} points, {streak_of(r['tg_id'])}-day streak"
        for i, r in enumerate(rows, 1))

# ---- CBT / mock / viva sessions (in-memory) ----
_sessions = {}   # uid -> {kind, qs, idx, score, started}
def start_drill(uid, kind="cbt", n=10, course=None):
    taste=False
    if not has_funzone(uid) and not (kind in ("mock","viva","cbt") and has_access(uid,CRASH_LEVEL)):
        if kind not in TASTE_LIMITS or not taste_consume(uid,kind):
            taste_upsell(uid,kind if kind in TASTE_LIMITS else "cbt"); return
        taste=True; n={"cbt":3,"mock":5,"viva":3}[kind]
    qs = pick_questions(n, course)
    _sessions[uid] = {"kind": kind, "qs": qs, "idx": 0, "score": 0, "started": time.time(), "daily": kind=="cbt" and n==5, "results": []}
    title = {"cbt": "CBT Test Driller", "mock": "Mock Exam", "viva": "Viva Drill"}.get(kind, "Drill")
    send(uid, f"{'Free demo: ' if taste else ''}{title} begins. {len(qs)} questions, no fear. Answer each in your own words, one message per question. This is where confidence is built.")
    _ask(uid)
def _free_quiz(uid):
    qs = pick_questions(5)
    _sessions[uid] = {"kind": "quiz", "qs": qs, "idx": 0, "score": 0, "started": time.time(), "daily": True, "results": []}
    send(uid, "Daily Plant Quiz begins. Five questions, leaderboard points on the line. Small small, na so mastery dey build.")
    _ask(uid)
def _ask(uid):
    s = _sessions.get(uid)
    if not s:
        return
    if s["idx"] >= len(s["qs"]):
        mins = max(1, round((time.time() - s["started"]) / 60))
        add_score(uid, s["score"] * 10, quiz=True)
        streak = record_quiz_streak(uid) if s.get("daily") else streak_of(uid)
        pct=round(100*s["score"]/max(1,len(s["qs"])))
        grade=("First-class level" if pct>=70 else "Strong, keep pushing" if pct>=50 else "Foundation dey build - revise weak areas")
        missed=sorted(set(s.get("missed",[])))
        weak=("\nWeak areas to revise: <b>"+esc(", ".join(missed))+"</b>. Open those topics in your channel, then drill again.") if missed else "\nNo weak area this round - clean work."
        plan=""
        if missed:
            plan="\n\n<b>Your weak-topic plan (next 3 days):</b>"+"".join(
                f"\n    Day {i}: <b>{esc(c)}</b> - hear 1 audio topic, read notes, write 3 exam points from memory, then /cbt {esc(c)}."
                for i,c in enumerate(missed[:3],1))
            plan+="\nDay 4: redo this mock/viva and beat your score."
        review=""
        res=s.get("results",[])
        if res and s.get("kind") in ("mock","viva","cbt","defence"):
            review="\n\n<b>Question-by-question review:</b>"+"".join(
                f"\n    {i}. {'Correct' if r['ok'] else 'Missed'} ({esc(r['course'])}): {esc(r['question'][:90])}\n       Marking point: {esc(r['answer'][:160])}"
                for i,r in enumerate(res,1))
        send_long(uid, f"Daily quiz streak: <b>{streak} day(s)</b>. Finished, {avatar_of(uid)} - well done for showing up. Score: <b>{s['score']}/{len(s['qs'])} ({pct}%)</b> in about {mins} minute(s). {grade}.{weak}{plan}{review}\n"
                  "Consistency beats cramming every time. Come back tomorrow and beat this score.")
        send(uid,"Next step, my friend: revise weak topics above, then drill again.",funzone_back_markup())
        _sessions.pop(uid, None); return
    q = s["qs"][s["idx"]]
    send(uid, f"Question {s['idx']+1}/{len(s['qs'])} ({esc(q.get('course','PSB'))})\n\n{esc(q['question'])}")
def _answer_matches(given, expected):
    g = set(re.findall(r"[a-z0-9]+", given.lower()))
    e = [w for w in re.findall(r"[a-z0-9]+", str(expected).lower()) if len(w) > 3]
    return bool(e) and sum(1 for w in e if w in g) >= max(1, len(e) // 3)
def drill_answer(uid, text):
    s = _sessions.get(uid)
    if not s:
        return False
    q = s["qs"][s["idx"]]
    ok = _answer_matches(text, q.get("answer", ""))
    s.setdefault("results",[]).append({"ok":ok,"course":q.get("course","PSB"),"question":q.get("question",""),"answer":q.get("answer",""),"given":text[:200]})
    hits=notes_search(q.get("question","")+" "+str(q.get("answer","")),limit=1)
    expl=""
    if hits:
        h=hits[0]; expl=f"\n<b>Why:</b> from {esc(h.get('course',''))} {esc(h.get('title',''))} - {esc(str(h.get('text',''))[:280])}"
    if ok:
        s["score"] += 1
        send(uid, f"Correct. Na so, well done.\n<b>Marking scheme:</b> {esc(q.get('answer',''))}{expl}\n"
                  "Exam tip: add one example after your definition - that extra line na extra mark.")
    else:
        s.setdefault("missed",[]).append(q.get("course","PSB"))
        send(uid, "Not quite, but no shame here; this is how we learn.\n"
                  f"<b>Marking scheme:</b> {esc(q.get('answer',''))}{expl}\n"
                  f"<b>Your answer missed:</b> the key point above. Write am once from memory now, e go stick.\n"
                  "Exam tip: define the key term first, then explain with one example - na there marks dey.")
    s["idx"] += 1
    _ask(uid)
    return True

# ---- flashcard battles 2-5 players ----
_battles = {}    # code -> {host, size, players[], qs, idx, scores{}, answered set}
def battle_create(uid, size=2):
    if not has_funzone(uid) and not taste_consume(uid,"battle"):
        taste_upsell(uid,"battle"); return None
    size = max(2, min(5, int(size)))
    code = uuid.uuid4().hex[:6].upper()
    _battles[code] = {"host": uid, "size": size, "players": [uid], "qs": pick_questions(10),
                      "idx": 0, "scores": {uid: 0}, "answered": set(), "started": False}
    ensure_avatar(uid)
    send(uid, f"{avatar_of(uid)} Battle room ready for {size} players. Share this code with your course mates: <b>{code}</b>\n"
              "They tap /battle and enter the code. When the room is full, we begin. Make nobody hide.")
    return code
def battle_join(uid, code):
    b = _battles.get((code or "").strip().upper())
    if not b:
        send(uid, "That battle code was not found, my friend. Check it well and try again."); return False
    if uid in b["players"]:
        send(uid, "You are already inside this battle. Relax, your seat is kept."); return True
    if len(b["players"]) >= b["size"]:
        send(uid, "This battle room is full. No wahala, create your own with /battle and invite your people."); return False
    if not has_funzone(uid) and not taste_consume(uid,"battle"):
        taste_upsell(uid,"battle"); return False
    b["players"].append(uid); b["scores"][uid] = 0
    for p in b["players"]:
        send(p, f"{avatar_label(uid)} don enter the battle ({len(b['players'])}/{b['size']}).")
    if len(b["players"]) == b["size"]:
        b["started"] = True; _battle_ask(code.strip().upper())
    return True
def _battle_ask(code):
    b = _battles[code]; b["answered"] = set()
    if b["idx"] >= len(b["qs"]):
        ranked = sorted(b["scores"].items(), key=lambda kv: -kv[1])
        for uid, pts in ranked:
            add_score(uid, pts * 10, battle=(uid == ranked[0][0]))
        text = "Battle finished. Respect to everybody who showed up.\n\n" + "\n".join(
            f"    {i}. {avatar_label(u)} — {pts}/{len(b['qs'])}" for i, (u, pts) in enumerate(ranked, 1))
        for p in b["players"]:
            send(p, text)
        _battles.pop(code, None); return
    q = b["qs"][b["idx"]]
    for p in b["players"]:
        send(p, f"Battle question {b['idx']+1}/{len(b['qs'])}\n\n{esc(q['question'])}\n\n"
                "Fastest correct answer wins the point. No dulling.")
def battle_answer(uid, text):
    for code, b in list(_battles.items()):
        if b["started"] and uid in b["players"] and uid not in b["answered"]:
            b["answered"].add(uid)
            q = b["qs"][b["idx"]]
            if _answer_matches(text, q.get("answer", "")):
                b["scores"][uid] += 1
                for p in b["players"]:
                    send(p, f"{avatar_label(uid)} takes the point. Sharp. Answer: {esc(q.get('answer',''))}")
                b["idx"] += 1; _battle_ask(code)
            elif len(b["answered"]) == len(b["players"]):
                for p in b["players"]:
                    send(p, f"No correct answer this time; we learn and move. Marking scheme: {esc(q.get('answer',''))}")
                b["idx"] += 1; _battle_ask(code)
            return True
    return False

# ---- study partner ----
def do_partner(uid):
    act = [r for r in active_subs(uid) if level_of(r) in (1, 2, 3, 4)]
    if not act:
        send(uid, "Study Partner pairing opens after you subscribe to a level, so we pair you with your true course mates. Tap Pay / Renew below, or go back and begin free.", {"inline_keyboard": [[{"text": "Pay / Renew", "callback_data": "stu:pay"}], [{"text": "Back to Fun Zone", "callback_data": "fz:hub"}]]})
        return
    level = level_of(act[0])
    mine = db("SELECT * FROM partners WHERE tg_id=?", (uid,), "one")
    if mine and mine["partner"]:
        send(uid, f"Your study partner is {avatar_label(mine['partner'])}. Message them warmly, agree a weekly revision time, and hold each other accountable. Two heads, one goal.")
        return
    other = db("SELECT * FROM partners WHERE waiting=1 AND level=? AND tg_id!=?", (level, uid), "one")
    if other:
        db("INSERT INTO partners (tg_id,level,partner,waiting) VALUES (?,?,?,0) ON CONFLICT(tg_id) DO UPDATE SET partner=?,waiting=0",
           (uid, level, other["tg_id"], other["tg_id"]))
        db("UPDATE partners SET partner=?, waiting=0 WHERE tg_id=?", (uid, other["tg_id"]))
        send(uid, f"Good news, you have a study partner: {avatar_label(other['tg_id'])}. Say hello, agree a weekly revision time, and hold each other accountable.")
        send(other["tg_id"], f"Good news, you have a study partner: {avatar_label(uid)}. Say hello, agree a weekly revision time, and hold each other accountable.")
    else:
        db("INSERT INTO partners (tg_id,level,partner,waiting) VALUES (?,?,NULL,1) ON CONFLICT(tg_id) DO UPDATE SET level=?,waiting=1",
           (uid, level, level))
        send(uid, "You are on the pairing list, my friend. The moment a Year %d course mate joins, I will introduce you. You will not revise alone for long." % level)

# ---- birthday ----
_awaiting = {}  # uid -> state string
def do_birthday(uid):
    _awaiting[uid] = "birthday_date"
    send(uid, BIRTHDAY_ASK + "\n\nFirst, type your birthday as DD/MM, for example 14/02.")
def birthday_date(uid, text):
    m = re.match(r"^\s*(\d{1,2})[/\-](\d{1,2})\s*$", text)
    if not m or not (1 <= int(m.group(1)) <= 31 and 1 <= int(m.group(2)) <= 12):
        send(uid, "Almost there. Please type it as DD/MM, for example 14/02, so we celebrate you on the right day."); return
    db("INSERT INTO birthdays (tg_id,month,day) VALUES (?,?,?) ON CONFLICT(tg_id) DO UPDATE SET month=?,day=?",
       (uid, int(m.group(2)), int(m.group(1)), int(m.group(2)), int(m.group(1))))
    _awaiting[uid] = "birthday_photo"
    send(uid, "Beautiful. Now send one fine photo of yourself, the one wey you like well well, for your birthday shoutout.")
def birthday_photo(uid, file_id):
    db("UPDATE birthdays SET photo_file_id=? WHERE tg_id=?", (file_id, uid))
    _awaiting.pop(uid, None)
    send(uid, "Saved with honour. On your big day, the whole PSB family will celebrate you like the star you are.")

# ---- AI Tutor (Gemini, grounded in notes) ----
def notes_search(query, limit=3):
    words = {w for w in re.findall(r"[a-z]{4,}", query.lower())} - {"topic","what","explain","please","unknown","nowhere","about","with","from","this","that","help"}
    scored = []
    for n in notes_index():
        hay = (n.get("title", "") + " " + n.get("text", "")).lower()
        s = sum(1 for w in words if w in hay)
        if s:
            scored.append((s, n))
    return [n for _, n in sorted(scored, key=lambda x: -x[0])[:limit]]
def ai_tutor(uid, question):
    if not has_funzone(uid) and not taste_consume(uid,"tutor"):
        taste_upsell(uid,"tutor"); return
    day = today().isoformat()
    row = db("SELECT count FROM ai_usage WHERE tg_id=? AND day=?", (uid, day), "one")
    used = row["count"] if row else 0
    if used >= AI_DAILY_LIMIT:
        hits0 = notes_search(question)
        if hits0:
            ctx0 = "\n\n".join(f"[{h.get('course','')} {h.get('title','')}] {h.get('text','')[:500]}" for h in hits0)
            send(uid, f"Today AI Tutor limit ({AI_DAILY_LIMIT}) don reach, but I no go leave you hanging. From your PSB notes:\n\n{esc(ctx0[:3000])}",
                 {"inline_keyboard":[[{"text":"Ask Emmanuel (human)","callback_data":"tool:human"}],[_fz_btn("Back to Fun Zone","hub")]]})
        else:
            qid=queue_human(uid,"ai-tutor-limit",question)
            send(uid, f"Today AI Tutor limit don reach and notes no cover this one. I don queue am for Emmanuel as <b>#{qid}</b> - answer go come here.",
                 funzone_back_markup())
        return
    hits = notes_search(question)
    context = "\n\n".join(f"[{h.get('course','')} {h.get('title','')}] {h.get('text','')[:600]}" for h in hits)
    if not GEMINI_API_KEY:
        if hits:
            send(uid, "I searched your PSB course material for you. Here is what I found:\n\n" + context[:3000] +
                      "\n\nAI Tutor full answers open once the tutor is switched on.")
        else:
            qid=queue_human(uid,"ai-tutor-no-notes",question)
            send(uid, f"I searched well, but I could not find that in your PSB material yet. I don queue am for Emmanuel as <b>#{qid}</b>, and answer go come here. Meanwhile try naming the course or topic.",
                 funzone_back_markup())
        return
    db("INSERT INTO ai_usage (tg_id,day,count) VALUES (?,?,1) ON CONFLICT(tg_id,day) DO UPDATE SET count=count+1",
       (uid, day))
    prompt = ("You are the PSB Tutorials AI Tutor for Plant Science and Biotechnology students in Nigeria. "
              "Answer only from the course material below where possible, explain simply, give one exam tip, "
              "and cite the course/topic. If the material does not cover it, say so honestly.\n\n"
              f"Material:\n{context or '(none found)'}\n\nQuestion: {question}")
    text=None
    for _model in dict.fromkeys([GEMINI_MODEL,"gemini-2.0-flash-lite","gemini-1.5-flash"]):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{_model}:generateContent",
                headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=30).json()
            text = r["candidates"][0]["content"]["parts"][0]["text"]
            if text: break
        except Exception:
            text=None
    if not text:
        if hits:
            send(uid, "AI Tutor network rest small, but your notes answer dey here:\n\n"+esc(context[:3000]),
                 {"inline_keyboard":[[{"text":"Ask Emmanuel (human)","callback_data":"tool:human"}],[_fz_btn("Back to Fun Zone","hub")]]})
        else:
            qid=queue_human(uid,"ai-tutor-error",question)
            send(uid, f"AI Tutor rest small and notes no cover this one. Queued for Emmanuel as <b>#{qid}</b> - no worry, answer go come.",
                 funzone_back_markup())
        return
    send(uid, esc(text)[:3800])

# ---- certificate / study plan / offline / templates ----
def certificate_pdf(name, points):
    lines = ["PSB TUTORIALS", "Certificate of Achievement", "", name,
             "For consistent study and Fun Zone practice",
             f"Leaderboard points: {points}", f"Date: {fdate(today())}",
             "Signed: PSB Tutorials (unofficial, not a university certificate)"]
    content = "BT /F1 20 Tf 72 720 Td " + " ".join(
        f"({re.sub(r'[()]', '', l)}) Tj 0 -32 Td " for l in lines) + "ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out
def do_certificate(uid):
    if not has_funzone(uid):
        funzone_upsell(uid); return
    row = db("SELECT points FROM scores WHERE tg_id=?", (uid,), "one")
    send_document(uid, "PSB_Certificate.pdf",
                  certificate_pdf(first_name(uid), row["points"] if row else 0),
                  "Your PSB certificate, proof that your consistency is showing. Keep earning it.")
def do_studyplan(uid, days=7):
    if not has_funzone(uid):
        funzone_upsell(uid); return
    act = active_subs(uid)
    lvl = level_of(act[0]) if act else 1
    prof=db("SELECT * FROM students WHERE tg_id=?",(uid,),"one")
    weak=[w.strip() for w in re.split(r"[,;]",(prof["weak_courses"] or "") if prof else "") if w.strip()]
    courses=weak or COMBO_COURSES.get(lvl,["BIO101"])[:4]
    days=max(1,min(30,int(days or 7)))
    lines=[f"<b>Your personal study plan, Year {lvl} - {days} day(s)</b>",
           ("Weak courses first: <b>"+esc(", ".join(weak))+"</b>." if weak else "No weak courses on your profile yet - update /profile make plan sharp pass."),
           ""]
    for d in range(1,days+1):
        c=courses[(d-1)%len(courses)]
        lines.append(f"    Day {d}: <b>{esc(c)}</b> - 1 audio lesson + notes, 5 quiz questions, write 3 exam points from memory.")
        if d%3==0: lines.append("        Plus: timed CBT drill for that course (/cbt "+esc(c)+").")
        if d%7==0: lines.append("        Plus: mock exam + review every missed answer marking scheme.")
    lines += ["", "Small daily wins beat last-minute panic, every single time. Type /studyplan 14 for a 14-day plan."]
    send_long(uid,"\n".join(lines))
PRACTICAL_CONTENT=("<b>Practical Mastery</b>\n\n"
 "    1. <b>Report template:</b> title, aim, apparatus, procedure, results table, calculations, discussion, conclusion, precautions.\n"
 "    2. <b>Sample data:</b> record raw readings first, never invent neat numbers; show mean, range and units.\n"
 "    3. <b>Calculations:</b> formula, substitution with units, answer with unit, one sensible decimal place.\n"
 "    4. <b>Viva:</b> know your aim, why each reagent/step was used, sources of error and how you reduced them.\n"
 "Bring any practical question to Suggest a topic and name the course.")
SIWES_CONTENT=("<b>SIWES / Project Support</b>\n\n"
 "    1. <b>Placement:</b> choose a place where real PSB work happens; keep your acceptance letter safe.\n"
 "    2. <b>Logbook:</b> write daily, same day: task, method, what you learned, supervisor signature weekly.\n"
 "    3. <b>Report:</b> introduction, organisation profile, weekly activities, skills gained, challenges, conclusion.\n"
 "    4. <b>Defence:</b> 3-minute summary, know your logbook pages, answer with examples from your own work.\n"
 "    5. <b>Project:</b> clear aim, simple method you can defend, honest data, tidy references.\n"
 "Your suggestions are treated as priority: tap Suggest a topic below.")
TEMPLATES = {
 "/templates": "Practical Report Template — write it like a scientist, not like somebody guessing\n\n    1. Title and date\n    2. Aim\n    3. Apparatus and materials\n    4. Procedure\n    5. Observations and results table\n    6. Calculations\n    7. Discussion\n    8. Conclusion\n    9. Precautions\n\nWrite it clean, label every table, and state units always.",
 "/checklist": "Weekly Revision Checklist — tick them off and watch your confidence grow\n\n    1. Five audio lessons heard\n    2. Notes read for each lesson\n    3. Daily quiz attempted five times\n    4. One CBT drill completed\n    5. Weak topics listed and revisited\n    6. Study partner session held",
 "/topicmap": "Course Topic Map\n\nNo more jumping from topic to topic. Start with foundations, then build:\n    1. Introductory topics in your materials channel index\n    2. Core theory topics\n    3. Practical topics linked to each theory\n    4. Past-question style drills in Fun Zone\n\nFollow the pinned semester index in your channel, in order.",
 "/cv": "Internship and CV Clinic — present yourself like the professional you are becoming\n\n    1. One page, clean and honest\n    2. Education and relevant PSB skills first\n    3. SIWES experience with duties, not just titles\n    4. Laboratory and field techniques you can defend\n    5. Referees who know your work\n\nFun Zone members: bring your draft to the AI Tutor here in the bot for guidance.",
}
PLANTS = ["Hibiscus rosa-sinensis", "Azadirachta indica (neem)", "Moringa oleifera",
          "Carica papaya (pawpaw)", "Manihot esculenta (cassava)", "Zea mays (maize)",
          "Elaeis guineensis (oil palm)", "Theobroma cacao (cocoa)"]
TIPS = ["Define every term before you explain it. Examiners reward clarity.",
        "Draw and label diagrams. A labelled diagram can earn marks words alone cannot.",
        "State units in every calculation, every time.",
        "Answer the question asked, not the one you revised for.",
        "Revise weak topics first while your mind is fresh."]
# ================= Scale-up tools: builders, defence, human queue =================
_tool_state = {}  # uid -> {kind, step, data{}}
def text_pdf(title, body):
    lines=[title,""]
    for para in str(body).split("\n"):
        while len(para)>92:
            cut=para.rfind(" ",0,92); cut=cut if cut>40 else 92
            lines.append(para[:cut]); para=para[cut:].strip()
        lines.append(para)
    esc_pdf=lambda x: x.replace("\\","").replace("(","").replace(")","").encode("latin-1","replace").decode("latin-1")
    pages=[lines[i:i+44] for i in range(0,len(lines),44)] or [[title]]
    objs=["<< /Type /Catalog /Pages 2 0 R >>"]
    kids=" ".join(f"{3+i*2} 0 R" for i in range(len(pages)))
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    font_id=3+len(pages)*2
    for i,pg in enumerate(pages):
        content="BT /F1 11 Tf 56 790 Td 15 TL " + " ".join(f"({esc_pdf(l)}) Tj T* " for l in pg) + "ET"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {4+i*2} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>")
        objs.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out,offsets=b"%PDF-1.4\n",[]
    for i,o in enumerate(objs,1):
        offsets.append(len(out)); out+=f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1","replace")
    xref=len(out)
    out+=f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    out+=b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out+=f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out

SLA_HOURS={"urgent":4,"high":12,"normal":24}
def _priority(kind,text):
    low=(kind+" "+text).lower()
    if any(x in low for x in ("payment","paid","payout","sign","supervisor","placement","urgent","access","locked","removed")): return "urgent"
    if any(x in low for x in ("defence","exam","logbook","report","project")): return "high"
    return "normal"
def _draft_reply(kind,text,name="my friend"):
    low=(kind+" "+text).lower()
    if "sign" in low or "supervisor" in low or "placement" in low:
        return (f"Hello {name}, I don see your matter. Honest talk: bot no fit sign logbook or replace supervisor, "
                "but I go guide you step by step. Send me: organisation name, unit, and wetin your supervisor talk last. "
                "Meanwhile keep logbook up to date daily - no blank weeks.")
    if "payment" in low or "paid" in low or "access" in low:
        return (f"Hello {name}, sorry for the wahala. Send your payment reference or receipt here and I go check am sharp-sharp. "
                "If payment verified, your access go open - tap My links after I reply.")
    if "payout" in low:
        return (f"Hello {name}, your Side Hustle payout dey my queue. I go check fraud flags and bank details, then transfer manually. "
                "Confirm your bank name, account number and account name exactly as bank get am.")
    return (f"Hello {name}, I don read your message well. I dey on top am and go reply with clear next step. "
            "If e urgent pass, write again here - no suffer in silence.")
def _age_hours(created):
    try: return max(0.0,(now()-datetime.fromisoformat(created)).total_seconds()/3600)
    except Exception: return 0.0
def queue_human(uid, kind, text, notify=True):
    pri=_priority(kind,text); due=(now()+timedelta(hours=SLA_HOURS[pri])).isoformat()
    draft=_draft_reply(kind,text,first_name(uid))
    db("INSERT INTO human_queue (tg_id,kind,text,created,priority,draft,sla_due) VALUES (?,?,?,?,?,?,?)",
       (uid,kind,text[:1500],now().isoformat(),pri,draft,due))
    qid=db("SELECT MAX(id) m FROM human_queue WHERE tg_id=?",(uid,),"one")["m"]
    if notify:
        alert_admins(f"<b>Human help #{qid}</b> [{pri}, reply within {SLA_HOURS[pri]}h] ({esc(kind)}) from {label(uid)} (<code>{uid}</code>):\n{esc(text[:800])}\nDraft reply ready in REFINERY - Human queue. Tap Send draft or type your own.")
    return qid
def human_queue_text():
    rows=db("SELECT * FROM human_queue WHERE status='open' ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, id",(),"all")
    if not rows: return "<b>Human queue</b>\n\nEmpty, Emmanuel. No student waiting for human help."
    out=["<b>Human queue - students waiting for you (urgent first)</b>"]
    for r in rows[:20]:
        age=_age_hours(r["created"]); sla=SLA_HOURS.get(r["priority"] or "normal",24)
        flag="OVERDUE" if age>sla else f"{max(0,sla-age):.0f}h left"
        out.append(f"#{r['id']} [{r['priority'] or 'normal'}, {flag}, waiting {age:.0f}h] {label(r['tg_id'])} (<code>{r['tg_id']}</code>) - {esc(r['kind'])}\n{esc(r['text'][:400])}\nDraft: {esc((r['draft'] or '')[:300])}")
    return "\n\n".join(out)
def human_queue_markup():
    rows=db("SELECT id FROM human_queue WHERE status='open' ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, id LIMIT 10",(),"all")
    kb=[[{"text":f"Send draft #{r['id']}","callback_data":f"hq:draft:{r['id']}"},
         {"text":f"Reply #{r['id']}","callback_data":f"hq:reply:{r['id']}"},
         {"text":f"Close #{r['id']}","callback_data":f"hq:close:{r['id']}"}] for r in rows]
    return {"inline_keyboard":kb} if kb else admin_markup()
_hq_reply_state={}
def handle_hq_callback(uid,data):
    parts=data.split(":"); what=parts[1]; qid=int(parts[2])
    r=db("SELECT * FROM human_queue WHERE id=?",(qid,),"one")
    if not r: send(uid,"That queue item no dey again, Emmanuel.",admin_markup()); return
    if what=="close":
        db("UPDATE human_queue SET status='closed',answered=? WHERE id=?",(now().isoformat(),qid))
        send(uid,f"Human queue #{qid} closed, Emmanuel.",admin_markup()); return
    if what=="draft":
        body=r["draft"] or _draft_reply(r["kind"],r["text"],first_name(r["tg_id"]))
        db("UPDATE human_queue SET status='answered',answered=?,reply=? WHERE id=?",(now().isoformat(),body,qid))
        send(r["tg_id"],f"<b>Emmanuel don reply you</b> (human queue #{qid}):\n\n{esc(body)}\n\nIf e never solve finish, tap Complaint or Ask Emmanuel again.",
             {"inline_keyboard":[[{"text":"Complaint","callback_data":"comp:open"}],[_fz_btn("Back to Fun Zone","hub")]]})
        send(uid,f"Draft sent to {label(r['tg_id'])} for #{qid}, Emmanuel. Queue updated.",admin_markup()); return
    if what=="reply":
        _hq_reply_state[uid]=qid
        send(uid,f"Replying human queue <b>#{qid}</b> from {label(r['tg_id'])} ({esc(r['kind'])}):\n{esc(r['text'][:600])}\n\nDraft ready:\n{esc(r['draft'] or '')}\n\nType your reply now, or /cancel.")
def hq_reply_text(uid,text):
    qid=_hq_reply_state.pop(uid,None)
    if not qid: return False
    r=db("SELECT * FROM human_queue WHERE id=?",(qid,),"one")
    if not r: return True
    db("UPDATE human_queue SET status='answered',answered=?,reply=? WHERE id=?",(now().isoformat(),text.strip()[:2000],qid))
    send(r["tg_id"],f"<b>Emmanuel don reply you</b> (human queue #{qid}):\n\n{esc(text.strip())}\n\nIf e never solve finish, tap Complaint or Ask Emmanuel again.",
         {"inline_keyboard":[[{"text":"Complaint","callback_data":"comp:open"}],[_fz_btn("Back to Fun Zone","hub")]]})
    send(uid,f"Reply sent to {label(r['tg_id'])} for #{qid}, Emmanuel.",admin_markup())
    return True
def sla_alert_job():
    """Daily: alert Emmanuel once per day per overdue human/complaint item."""
    sent=0
    for table,label_ in (("human_queue","Human queue"),("complaints","Complaint")):
        for r in db(f"SELECT * FROM {table} WHERE status='open'",(),"all"):
            sla=SLA_HOURS.get(r["priority"] or "normal",24)
            if _age_hours(r["created"])<=sla: continue
            k=f"sla_alert:{table}:{r['id']}:{today().isoformat()}"
            if db("SELECT v FROM meta WHERE k=?",(k,),"one"): continue
            alert_admins(f"<b>SLA overdue - {label_} #{r['id']}</b> [{r['priority'] or 'normal'}] waiting {_age_hours(r['created']):.0f}h (target {sla}h).\n{label(r['tg_id'])}: {esc(r['text'][:300])}\nOpen REFINERY, tap Send draft or Reply - draft don ready.")
            db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,today().isoformat())); sent+=1
    return sent

def _tool_gate(uid, level):
    if has_access(uid,level) or has_funzone(uid) or uid in ADMIN_IDS: return True
    package_upsell(uid,level); return False

def do_siwes_tools(uid):
    if not _tool_gate(uid,SIWES_LEVEL): return
    send(uid,"<b>SIWES / Project Support - your tools</b>\n\nTap one, I go guide you step by step. Honest talk: I fit build your logbook, report and defence prep, but I no fit sign logbook or replace your supervisor. For those ones, tap <b>Ask Emmanuel (human)</b>.\n\n"+SIWES_CONTENT,
     {"inline_keyboard":[[{"text":"Logbook builder","callback_data":"tool:logbook"},{"text":"Report builder","callback_data":"tool:report"}],
      [{"text":"Defence simulator","callback_data":"tool:defence"},{"text":"Supervisor visit prep","callback_data":"tool:visit"}],
      [{"text":"Project topic + chapters","callback_data":"tool:project"},{"text":"Seminar slides outline","callback_data":"tool:seminar"}],
      [{"text":"Placement request letter","callback_data":"tool:letter"},{"text":"Ask Emmanuel (human)","callback_data":"tool:human"}],
      [_fz_btn("Back to Fun Zone","hub")]]})

def do_practical_tools(uid):
    if not _tool_gate(uid,PRACTICAL_LEVEL): return
    send(uid,"<b>Practical Mastery - your tools</b>\n\nTap your report format, then answer my small questions. I go arrange the full report for you, ready to copy or download as PDF.\n\n"+PRACTICAL_CONTENT,
     {"inline_keyboard":[[{"text":"Standard lab format","callback_data":"tool:prac:standard"},{"text":"Microbiology format","callback_data":"tool:prac:micro"}],
      [{"text":"Field / farm format","callback_data":"tool:prac:field"},{"text":"Biochemistry format","callback_data":"tool:prac:biochem"}],
      [{"text":"Anatomy / morphology","callback_data":"tool:prac:anatomy"},{"text":"Ecology / survey","callback_data":"tool:prac:ecology"}],
      [{"text":"Genetics / breeding","callback_data":"tool:prac:genetics"},{"text":"Soil science","callback_data":"tool:prac:soil"}],
      [{"text":"Tissue culture","callback_data":"tool:prac:tissue"},{"text":"Physiology","callback_data":"tool:prac:physio"}],
      [{"text":"Calculation helper","callback_data":"tool:calc"},{"text":"Viva drill","callback_data":"fz:viva"}],
      [{"text":"Ask Emmanuel (human)","callback_data":"tool:human"}],[_fz_btn("Back to Fun Zone","hub")]]})

TOOL_FLOWS={
 "logbook":[("date","Which date? Type <b>today</b>, or the date like 12/01/2026."),
   ("org","Organisation / place of attachment name?"),
   ("task","Wetin you do today? Write am as e happen, no polish needed."),
   ("method","How you do am? Tools, steps, who supervise you?"),
   ("learned","Wetin you learn today, and any challenge?")],
 "report":[("org","Organisation name and wetin dem dey do?"),
   ("unit","Your department / unit there?"),
   ("weeks","How many weeks you spend (or go spend)?"),
   ("skills","Main skills and tasks you handle - list dem.")],
 "project":[("area","Which area sweet you pass? e.g. tissue culture, plant breeding, soil, microbiology, environment."),
   ("interest","Any crop, plant or problem wey you wan work on? Type <b>any</b> if you never decide.")],
 "practical":[("title","Practical title?"),
   ("aim","Aim of the practical?"),
   ("apparatus","Apparatus and materials - list dem."),
   ("procedure","Procedure - how you do am, step by step."),
   ("results","Results / observations - your readings and wetin you see."),
   ("calc","Calculations - write your working, or type <b>none</b>.")],
 "cv":[("skills","Your strongest PSB skills? e.g. tissue culture, microscopy, field survey, data analysis."),
   ("experience","Experience - SIWES, lab, farm, teaching, volunteering. List with place."),
   ("target","Wetin you dey apply for? e.g. internship, lab assistant, NYSC PPA.")],
 "human":[("text","Write wetin you need Emmanuel (human) for. Signing, placement, supervisor matter, anything bot no fit do - write am clear.")],
 "seminar":[("org","Organisation and unit where you do SIWES?"),
   ("skills","Main tasks/skills - list dem, strongest first."),
   ("challenge","One challenge and how you solve am?")],
 "letter":[("org","Organisation you dey apply to for placement?"),
   ("unit","Unit/department you want?"),
   ("period","Placement period, e.g. June to November 2026?")],
}
def tool_start(uid, kind, fmt=""):
    if kind in ("logbook","report","project","seminar","letter") and not _tool_gate(uid,SIWES_LEVEL): return
    if kind=="practical" and not _tool_gate(uid,PRACTICAL_LEVEL): return
    if kind=="cv" and not has_funzone(uid): funzone_upsell(uid); return
    _tool_state[uid]={"kind":kind,"step":0,"data":{"format":fmt}}
    _awaiting[uid]="tool"
    send(uid,f"<b>{esc(kind.title())} builder</b>\n\n{TOOL_FLOWS[kind][0][1]}\n\nType /cancel to stop.")

def _save_tool(uid,kind,title,body):
    db("INSERT INTO tool_entries (tg_id,kind,title,body,created) VALUES (?,?,?,?,?)",(uid,kind,title[:200],body,now().isoformat()))
    return db("SELECT MAX(id) m FROM tool_entries WHERE tg_id=?",(uid,),"one")["m"]

def _tool_done(uid,kind,title,body):
    eid=_save_tool(uid,kind,title,body)
    send_long(uid,f"<b>{esc(title)}</b>\n\n{esc(body)}")
    send(uid,"Saved for you. Download am as PDF, or continue below.",
     {"inline_keyboard":[[{"text":"Download PDF","callback_data":f"tool:pdf:{eid}"},{"text":"Download text","callback_data":f"tool:txt:{eid}"}],
      [{"text":"Weekly logbook summary","callback_data":"tool:weekly"},{"text":"Ask Emmanuel (human)","callback_data":"tool:human"}],
      [_fz_btn("Back to Fun Zone","hub")]]})

def tool_text(uid,text):
    st=_tool_state.get(uid)
    if not st: return False
    kind=st["kind"]; flow=TOOL_FLOWS[kind]
    key=flow[st["step"]][0]; st["data"][key]=text.strip()
    st["step"]+=1
    if st["step"]<len(flow):
        send(uid,flow[st["step"]][1]); return True
    d=st["data"]; _tool_state.pop(uid,None); _awaiting.pop(uid,None)
    if kind=="logbook":
        date=today().strftime("%d/%m/%Y") if d["date"].lower()=="today" else d["date"]
        body=(f"SIWES LOGBOOK ENTRY - {date}\nOrganisation: {d['org']}\n\n"
          f"Activities carried out:\nI was involved in the following work: {d['task']}\n\n"
          f"Method / procedure:\n{d['method']}\n\nSkills and knowledge gained:\n{d['learned']}\n\n"
          "Supervisor's comment / signature: ____________________\n"
          "Note: copy this into your official logbook the same day and get it signed weekly. The bot cannot sign for your supervisor - tap Ask Emmanuel if signing becomes a problem.")
        _tool_done(uid,kind,f"Logbook entry {date}",body)
    elif kind=="report":
        body=(f"SIWES TECHNICAL REPORT - OUTLINE AND DRAFT GUIDE\nOrganisation: {d['org']}\nUnit: {d['unit']}\nDuration: {d['weeks']}\n\n"
          "CHAPTER ONE - INTRODUCTION\nDraft start: This report presents the activities carried out during my Students Industrial Work Experience Scheme (SIWES) at "
          f"{d['org']}, where I was attached to {d['unit']}. The scheme bridges the gap between classroom theory and real workplace practice.\n"
          "Write next: objectives of SIWES, why you chose the organisation, scope of the report.\n\n"
          f"CHAPTER TWO - ORGANISATION PROFILE\nWrite: history, structure, departments, products/services of {d['org']}. Use their official profile, no guesswork.\n\n"
          f"CHAPTER THREE - ACTIVITIES AND SKILLS\nYour main work: {d['skills']}\nWrite week by week from your logbook entries (use Logbook builder weekly summary). For each task: what, how, tools, result.\n\n"
          "CHAPTER FOUR - CHALLENGES AND SOLUTIONS\nWrite: real challenges, how you solved them, what you would do better.\n\n"
          "CHAPTER FIVE - CONCLUSION AND RECOMMENDATIONS\nDraft start: The SIWES programme exposed me to practical applications of Plant Science and Biotechnology and improved my professional conduct, teamwork and technical skills.\n"
          "Write next: recommendations to school, organisation and future students. Add references and appendix (logbook pages, photos with permission).")
        _tool_done(uid,kind,"SIWES report outline + draft",body)
    elif kind=="project":
        topics=project_topics(d["area"],d["interest"])
        body=("PROJECT TOPIC + CHAPTER GUIDE\nArea: "+d["area"]+"\nInterest: "+d["interest"]+"\n\nSuggested topics (pick one you can truly do and defend):\n"
          +"\n".join(f"    {i}. {t}" for i,t in enumerate(topics,1))
          +"\n\nCHAPTER GUIDE\nChapter 1 Introduction: background, problem, aim, objectives, significance.\n"
          "Chapter 2 Literature review: 15-25 recent sources, grouped by theme, not copied.\n"
          "Chapter 3 Materials and methods: design, treatments, replications, data analysis - simple enough to defend.\n"
          "Chapter 4 Results: tables/figures first, then interpretation.\n"
          "Chapter 5 Discussion, conclusion, recommendations, references.\n\n"
          "Confirm the topic with your supervisor before you start spending money. Need human guidance? Tap Ask Emmanuel.")
        _tool_done(uid,kind,"Project topics + chapter guide",body)
    elif kind=="practical":
        fmt=d.get("format") or "standard"
        extra={"micro":"Sterility: flame loops, disinfect bench, incubate at stated temperature, record colony morphology before Gram stain.",
         "field":"Field notes: plot size, spacing, weather, soil type; photograph stages with dates.",
         "biochem":"Reagents: state concentrations, blank/control readings, standard curve where used.",
         "anatomy":"Morphology: labelled diagram, magnification/scale, tissue layers in order, one function per structure.",
         "ecology":"Survey: site description, sampling method, quadrat/transect size, species list with abundance, diversity note.",
         "genetics":"Genetics: parental cross, Punnett square, expected vs observed ratio, chi-square where asked, conclusion on inheritance pattern.",
         "soil":"Soil: sample depth, texture, pH method, organic matter, nutrient readings with units, recommendation for crop.",
         "tissue":"Tissue culture: explant source, sterilisation steps, media composition, incubation conditions, contamination rate, regeneration result.",
         "physio":"Physiology: treatment levels, replicates, growth parameters over time, graph with labelled axes, statistical note.",
         "standard":"Label every table and diagram; state units in every result."}.get(fmt,"Label every table and diagram; state units in every result.")
        body=(f"PRACTICAL REPORT ({fmt} format)\nTitle: {d['title']}\nDate: {today().strftime('%d/%m/%Y')}\n\n"
          f"1. AIM\n{d['aim']}\n\n2. APPARATUS AND MATERIALS\n{d['apparatus']}\n\n3. PROCEDURE\n{d['procedure']}\n\n"
          f"4. OBSERVATIONS AND RESULTS\n{d['results']}\n\n5. CALCULATIONS\n{d['calc'] if d['calc'].lower()!='none' else 'No calculation for this practical.'}\n"
          "Show formula, substitution with units, answer with unit.\n\n"
          "6. DISCUSSION\nExplain your results with theory: what happened, why, sources of error, how you reduced them. "
          f"{extra}\n\n7. CONCLUSION\nState whether the aim was achieved, in 2-3 sentences.\n\n"
          "8. PRECAUTIONS\nHandle glassware/chemicals safely, wear lab coat and gloves where needed, dispose waste properly, wash hands after.")
        _tool_done(uid,kind,f"Practical report: {d['title']}",body)
    elif kind=="cv":
        prof=db("SELECT * FROM students WHERE tg_id=?",(uid,),"one")
        name=(prof["full_name"] if prof and prof["full_name"] else first_name(uid))
        body=(f"{name.upper()}\nPlant Science and Biotechnology\nTarget: {d['target']}\n\n"
          f"PROFILE\nPSB graduate/student with practical strength in {d['skills']}. Careful with records, quick to learn, ready to contribute from day one.\n\n"
          f"CORE SKILLS\n{d['skills']}\n\nEXPERIENCE\n{d['experience']}\n\nEDUCATION\nPlant Science and Biotechnology"
          + (f", {prof['school']}" if prof and prof["school"] else "") +
          "\n\nREFEREES\nAvailable on request (ask them first).\n\nTip: one page, honest claims only - everything here, you must fit defend am for interview.")
        _tool_done(uid,kind,"CV draft",body)
    elif kind=="seminar":
        body=("SIWES SEMINAR SLIDES OUTLINE (10 slides, 10 minutes)\n"
          f"Slide 1 Title: SIWES experience at {d['org']}\nSlide 2 Introduction: wetin SIWES be, objectives\n"
          f"Slide 3 Organisation profile: {d['org']}\nSlide 4 My unit and duties\n"
          f"Slide 5-6 Main tasks and skills: {d['skills']}\nSlide 7 Evidence: logbook pages, photos with permission\n"
          f"Slide 8 Challenge and solution: {d['challenge']}\nSlide 9 Skills gained + link to PSB courses\n"
          "Slide 10 Conclusion, recommendations, thank you.\n\nRule: one idea per slide, big font, practise timing twice.")
        _tool_done(uid,kind,"SIWES seminar outline",body)
    elif kind=="letter":
        prof=db("SELECT * FROM students WHERE tg_id=?",(uid,),"one")
        name=(prof["full_name"] if prof and prof["full_name"] else first_name(uid))
        body=(f"PLACEMENT REQUEST LETTER\n\nDear Sir/Ma,\n\nREQUEST FOR SIWES PLACEMENT\n\n"
          f"I, {name}, a Plant Science and Biotechnology student, humbly request placement at {d['org']} "
          f"({d['unit']}) for {d['period']} under the Students Industrial Work Experience Scheme (SIWES).\n\n"
          "I am eager to learn, diligent with records, and ready to obey workplace rules. "
          "My school SIWES letter is attached for your kind consideration.\n\n"
          "Thank you for your time. I look forward to your favourable response.\n\nYours faithfully,\n"+name+
          "\n\nNote: attach your official school SIWES letter - bot no fit replace school or sign for anybody.")
        _tool_done(uid,kind,"Placement request letter",body)
    elif kind=="human":
        qid=queue_human(uid,"human-help",d["text"])
        send(uid,f"Done, my friend. Your matter don enter Emmanuel human queue as <b>#{qid}</b>. "
                 "He go see am for REFINERY and reply you here. Meanwhile, the bot tools still dey for you.",
             funzone_back_markup())
    return True

def project_topics(area,interest):
    a=(area+" "+interest).lower()
    bank=[("tissue","Effect of different media compositions on in vitro regeneration of "+(interest if interest.lower()!="any" else "a selected crop")),
      ("breed","Evaluation of growth and yield traits of selected genotypes of "+(interest if interest.lower()!="any" else "a local crop")),
      ("soil","Effect of organic amendments on soil properties and growth of a test crop"),
      ("micro","Isolation and characterisation of microorganisms from a selected plant/soil source"),
      ("environ","Assessment of plant diversity and environmental quality in a selected site"),
      ("patho","Incidence and severity of a selected plant disease and its management"),
      ("physio","Effect of water stress on growth and physiological responses of a selected crop"),
      ("biotech","Molecular/biochemical characterisation of a selected plant species")]
    picked=[t for k,t in bank if k in a]
    rest=[t for k,t in bank if t not in picked]
    return (picked+rest)[:5]

def logbook_weekly(uid):
    rows=db("SELECT * FROM tool_entries WHERE tg_id=? AND kind='logbook' ORDER BY id DESC LIMIT 7",(uid,),"all")
    if not rows:
        send(uid,"No logbook entries yet, my friend. Tap Logbook builder and write today own first - small small, na so report dey build.",
             {"inline_keyboard":[[{"text":"Logbook builder","callback_data":"tool:logbook"}]]}); return
    body="SIWES WEEKLY SUMMARY\n\n"+"\n\n".join(r["body"] for r in reversed(rows))
    _tool_done(uid,"weekly","Weekly logbook summary",body)

DEFENCE_QS=[
 ("Tell us about your place of SIWES attachment and your unit.","Name the organisation, unit, duration and your main duties in 3 minutes, with examples."),
 ("What was your most important task during SIWES?","Pick one task: what, how, tools, result, what you learned."),
 ("What challenge did you face and how did you solve it?","Real challenge, your action, outcome - no blame story."),
 ("How did SIWES connect to your PSB courses?","Link 2-3 tasks to named courses and theory."),
 ("Show us evidence of your work.","Logbook pages, report chapters, photos with permission, supervisor remarks."),
 ("What would you do differently if you repeated SIWES?","Honest reflection plus one concrete improvement."),
]
def do_defence(uid):
    if not _tool_gate(uid,SIWES_LEVEL): return
    _sessions[uid]={"kind":"defence","qs":[{"course":"SIWES Defence","question":q,"answer":a} for q,a in DEFENCE_QS],
                    "idx":0,"score":0,"started":time.time(),"daily":False,"missed":[]}
    send(uid,"<b>SIWES Defence Simulator</b>\n\nI go ask you like panel. Answer in your own words, one message per question. "
             "After each answer I show marking guidance - wetin panel wan hear.")
    _ask(uid)

def do_visit_prep(uid):
    if not _tool_gate(uid,SIWES_LEVEL): return
    send(uid,"<b>Supervisor Visit Prep</b>\n\n"
      "    1. Logbook up to date, signed weekly, no blank weeks.\n"
      "    2. Know your unit, your supervisor name, and your daily duties.\n"
      "    3. Prepare 3-minute summary: place, tasks, skills, challenge.\n"
      "    4. Dress neat, ID card ready, be at your duty post.\n"
      "    5. If visit date shifts, inform your school coordinator early - human matter, tap Ask Emmanuel if e hard.\n\n"
      "Practise now with the Defence Simulator.",
     {"inline_keyboard":[[{"text":"Defence simulator","callback_data":"tool:defence"}],
      [{"text":"Ask Emmanuel (human)","callback_data":"tool:human"}],[_fz_btn("Back to Fun Zone","hub")]]})

def do_calc(uid):
    _awaiting[uid]="calc"
    send(uid,"<b>Calculation helper</b>\n\nType numbers separated by space or comma, e.g. <b>12 15 13 14</b>. "
             "I go give mean, range and standard deviation - for your results table.")

def calc_text(uid,text):
    nums=[float(x) for x in re.findall(r"-?\d+(?:\.\d+)?",text)]
    if len(nums)<2:
        send(uid,"Give me at least 2 numbers, my friend, e.g. 12 15 13 14."); return
    mean=sum(nums)/len(nums)
    var=sum((x-mean)**2 for x in nums)/len(nums)
    send(uid,f"<b>Calculation result</b>\n\nValues: {esc(', '.join(str(x) for x in nums))}\n"
             f"Count: {len(nums)}\nMean: <b>{mean:.2f}</b>\nRange: <b>{min(nums)} - {max(nums)}</b>\n"
             f"Standard deviation: <b>{var**0.5:.2f}</b>\n\nWrite am for report as mean plus/minus SD, with unit.",
         funzone_back_markup())

def handle_tool_callback(uid,data):
    what=data[5:]
    if what=="logbook": tool_start(uid,"logbook")
    elif what=="report": tool_start(uid,"report")
    elif what=="project": tool_start(uid,"project")
    elif what=="cv": tool_start(uid,"cv")
    elif what=="human": tool_start(uid,"human")
    elif what=="seminar": tool_start(uid,"seminar")
    elif what=="letter": tool_start(uid,"letter")
    elif what=="defence": do_defence(uid)
    elif what=="visit": do_visit_prep(uid)
    elif what=="weekly": logbook_weekly(uid)
    elif what=="calc": do_calc(uid)
    elif what.startswith("prac:"): tool_start(uid,"practical",what[5:])
    elif what.startswith("pdf:") or what.startswith("txt:"):
        eid=int(what.split(":")[1])
        r=db("SELECT * FROM tool_entries WHERE id=? AND tg_id=?",(eid,uid),"one")
        if not r: send(uid,"That file no dey again, my friend. Build am again from the tools."); return
        if what.startswith("pdf:"):
            send_document(uid,f"PSB_{r['kind']}_{eid}.pdf",text_pdf(r["title"],r["body"]),"Your PSB document, ready to print or submit after your own check.")
        else:
            send_document(uid,f"PSB_{r['kind']}_{eid}.txt",(r["title"]+"\n\n"+r["body"]).encode(),"Your PSB document as text.")
    else: do_siwes_tools(uid)


# ================= Complaint tab: reach Emmanuel direct =================
COMPLAINT_CATS=["Payment / access","Lessons / materials","Fun Zone","SIWES / practical","Side Hustle payout","Person / group wahala","Other"]
_complaint_state={}; _complaint_reply_state={}
def do_complaint(uid):
    send(uid,"<b>Complaint - talk to Emmanuel direct</b>\n\nMy friend, if anything no sweet you - payment, access, lessons, Fun Zone, payout, person wahala - no keep am for mind. "
             "Tap wetin the matter be, write am as e happen, and e go land for Emmanuel REFINERY queue sharp-sharp. He go reply you right here for bot.\n\nWetin happen?",
     {"inline_keyboard":[[{"text":c,"callback_data":f"comp:cat:{i}"}] for i,c in enumerate(COMPLAINT_CATS)]
      +[[_fz_btn("Back to Fun Zone","hub")]]})
def complaint_category(uid,idx):
    cat=COMPLAINT_CATS[idx] if 0<=idx<len(COMPLAINT_CATS) else "Other"
    _complaint_state[uid]=cat
    send(uid,f"<b>{esc(cat)}</b> - noted. Now write the full matter in one message: wetin happen, when, and wetin you want make we do. "
             "If na payment, add your reference. No fear, nobody else go see am.\n\nType /cancel to stop.")
def complaint_text(uid,text):
    cat=_complaint_state.pop(uid,None)
    if not cat: return False
    if len(text.strip())<5:
        _complaint_state[uid]=cat
        send(uid,"Write am small more, my friend, make Emmanuel understand the matter well."); return True
    _pri=_priority(cat,text); _due=(now()+timedelta(hours=SLA_HOURS[_pri])).isoformat()
    db("INSERT INTO complaints (tg_id,category,text,created,priority,draft,sla_due) VALUES (?,?,?,?,?,?,?)",
       (uid,cat,text.strip()[:2000],now().isoformat(),_pri,_draft_reply(cat,text,first_name(uid)),_due))
    cid=db("SELECT MAX(id) m FROM complaints WHERE tg_id=?",(uid,),"one")["m"]
    audit(uid,"complaint",uid,f"#{cid} {cat}")
    alert_admins(f"<b>New complaint #{cid}</b> - {esc(cat)} [{_pri}, reply within {SLA_HOURS[_pri]}h]\nFrom {label(uid)} (<code>{uid}</code>):\n{esc(text.strip()[:900])}\nDraft reply ready in REFINERY - Complaints.")
    send(uid,f"Done, my friend. Your complaint don reach Emmanuel as <b>#{cid}</b> ({esc(cat)}). "
             "He go read am for REFINERY and reply you right here. Thank you for telling us - na so we dey improve.",
     {"inline_keyboard":[[{"text":"Write another complaint","callback_data":"comp:open"}],[_fz_btn("Back to Fun Zone","hub")]]})
    return True
def complaints_text():
    rows=db("SELECT * FROM complaints WHERE status='open' ORDER BY id DESC LIMIT 20",(),"all")
    if not rows: return "<b>Complaints</b>\n\nEmpty, Emmanuel. No student complaint waiting. House dey sweet."
    out=["<b>Complaints - students waiting for your reply (urgent first)</b>"]
    for r in rows:
        age=_age_hours(r["created"]); sla=SLA_HOURS.get(r["priority"] or "normal",24)
        flag="OVERDUE" if age>sla else f"{max(0,sla-age):.0f}h left"
        out.append(f"#{r['id']} [{r['priority'] or 'normal'}, {flag}] {label(r['tg_id'])} (<code>{r['tg_id']}</code>) - {esc(r['category'])}\n{esc(r['text'][:500])}\nDraft: {esc((r['draft'] or '')[:300])}")
    return "\n\n".join(out)
def complaints_markup():
    rows=db("SELECT id FROM complaints WHERE status='open' ORDER BY id DESC LIMIT 10",(),"all")
    kb=[[{"text":f"Send draft #{r['id']}","callback_data":f"comp:draft:{r['id']}"},
         {"text":f"Reply #{r['id']}","callback_data":f"comp:reply:{r['id']}"},
         {"text":f"Close #{r['id']}","callback_data":f"comp:close:{r['id']}"}] for r in rows]
    return {"inline_keyboard":kb} if kb else admin_markup()
def handle_complaint_callback(uid,data):
    parts=data.split(":"); what=parts[1] if len(parts)>1 else ""
    if what=="open": do_complaint(uid)
    elif what=="cat": complaint_category(uid,int(parts[2]))
    elif what=="reply" and uid in ADMIN_IDS:
        cid=int(parts[2]); r=db("SELECT * FROM complaints WHERE id=?",(cid,),"one")
        if not r: send(uid,"That complaint no dey again, Emmanuel.",admin_markup()); return
        _complaint_reply_state[uid]=cid
        send(uid,f"Replying complaint <b>#{cid}</b> from {label(r['tg_id'])} ({esc(r['category'])}):\n{esc(r['text'][:600])}\n\nType your reply now, Emmanuel. E go reach the student for bot, warm and direct. /cancel to stop.")
    elif what=="draft" and uid in ADMIN_IDS:
        cid=int(parts[2]); r=db("SELECT * FROM complaints WHERE id=?",(cid,),"one")
        if not r: send(uid,"That complaint no dey again, Emmanuel.",admin_markup()); return
        body=r["draft"] or _draft_reply(r["category"],r["text"],first_name(r["tg_id"]))
        db("UPDATE complaints SET status='answered',reply=?,replied_at=? WHERE id=?",(body,now().isoformat(),cid))
        send(r["tg_id"],f"<b>Emmanuel don reply your complaint #{cid}</b> ({esc(r['category'])}):\n\n{esc(body)}\n\nIf e never solve finish, tap Complaint again.",
             {"inline_keyboard":[[{"text":"Complaint","callback_data":"comp:open"}],[_fz_btn("Back to Fun Zone","hub")]]})
        send(uid,f"Draft sent to {label(r['tg_id'])} for complaint #{cid}, Emmanuel.",admin_markup())
    elif what=="close" and uid in ADMIN_IDS:
        cid=int(parts[2])
        db("UPDATE complaints SET status='closed' WHERE id=?",(cid,))
        send(uid,f"Complaint #{cid} closed, Emmanuel.",admin_markup())
def complaint_reply_text(uid,text):
    cid=_complaint_reply_state.pop(uid,None)
    if not cid: return False
    r=db("SELECT * FROM complaints WHERE id=?",(cid,),"one")
    if not r: return True
    db("UPDATE complaints SET status='answered',reply=?,replied_at=? WHERE id=?",(text.strip()[:2000],now().isoformat(),cid))
    send(r["tg_id"],f"<b>Emmanuel don reply your complaint #{cid}</b> ({esc(r['category'])}):\n\n{esc(text.strip())}\n\n"
         "If e never solve finish, tap Complaint again and tell us - we no go tire.",
         {"inline_keyboard":[[{"text":"Complaint","callback_data":"comp:open"}],[_fz_btn("Back to Fun Zone","hub")]]})
    send(uid,f"Reply sent to {label(r['tg_id'])} for complaint #{cid}, Emmanuel. Queue updated.",admin_markup())
    return True


def daily_funzone_posts():
    """Daily quiz/plant/tip to level groups; birthday shoutouts; weekly perks/unmute; reminders."""
    t = today()
    qs = pick_questions(5)
    quiz = "Daily Plant Quiz — five questions, five chances to grow\n\n" + "\n".join(
        f"    {i}. {esc(q['question'])}" for i, q in enumerate(qs, 1)) + \
        "\n\nAnswer in the bot with /quiz and earn leaderboard points. Your course mates are already trying; no let them leave you behind."
    plant = PLANTS[t.timetuple().tm_yday % len(PLANTS)]
    tip = TIPS[t.timetuple().tm_yday % len(TIPS)]
    for lvl in (1, 2, 3, 4):
        gid = PACKAGES[lvl]["group_id"]
        if gid:
            send(gid, quiz)
            if t.weekday() == 0:
                send(gid, f"Plant of the Week: {plant}. Look around you, this plant may be closer than you think. Identify its family, economic uses and one "
                          "adaptation. Best answer earns leaderboard points.")
            send(gid, f"Small tip, big difference. Exam tip of the day: {tip}")
    for r in db("SELECT * FROM birthdays WHERE month=? AND day=?", (t.month, t.day), "all"):
        text = (f"Today we honour {avatar_label(r['tg_id'])} on their big day. "
                "Join us in celebrating them with love. Happy birthday from the whole PSB family; we are proud of you.")
        for lvl in (1, 2, 3, 4):
            gid = PACKAGES[lvl]["group_id"]
            if gid:
                if r["photo_file_id"]:
                    tg("sendPhoto", chat_id=int(gid), photo=r["photo_file_id"], caption=text)
                else:
                    send(gid, text)
    # No Fun Zone group posts and no weekly perks/unmute group blast:
    # group_notice_job (every 2 days) carries that, consolidated.
    # Fun Zone reminders: Day 2, Day 7, then weekly, non-members only
    for r in db("SELECT tg_id, joined FROM users WHERE blocked=0", (), "all"):
        uid = r["tg_id"]
        if has_funzone(uid) or not active_subs(uid):
            continue
        try:
            age = (t - datetime.fromisoformat(r["joined"]).date()).days
        except Exception:
            continue
        rem = db("SELECT * FROM funzone_reminders WHERE tg_id=?", (uid,), "one")
        stage = rem["stage"] if rem else 0
        due = (age >= 2 and stage == 0) or (age >= 7 and stage == 1) or \
              (stage >= 2 and rem and rem["last_sent"] and
               (t - datetime.fromisoformat(rem["last_sent"]).date()).days >= 7)
        if due:
            funzone_upsell(uid)
            db("INSERT INTO funzone_reminders (tg_id,joined,last_sent,stage) VALUES (?,?,?,?) "
               "ON CONFLICT(tg_id) DO UPDATE SET last_sent=?, stage=?",
               (uid, r["joined"], t.isoformat(), stage + 1, t.isoformat(), stage + 1))


# ============================ Telegram webhook ============================
_seen = deque(maxlen=1000)
_msg_hits = {}



# ================= Group -> private bot deep links =================
# Fun Zone (quiz/perks/help) runs inside the private bot chat, where
# buttons, answers and payment state belong to one student. Groups are
# for discussion/announcements, so group commands reply with one clear
# button that opens the right place in @Ustpaymentbot.
GROUP_DEEP_LINKS = {
    "/funzone": ("funzone", "OPEN FUN ZONE IN BOT",
                 "<b>Fun Zone opens inside the bot chat</b>, my friend - not here in the group.\n\n"
                 "This group is for discussion and announcements. Tap the button below, "
                 "then tap <b>CHOOSE MY AVATAR</b> and <b>BEGIN YOUR JOURNEY</b> on the card."),
    "/quiz": ("quiz", "START DAILY QUIZ IN BOT",
              "<b>Daily Quiz opens inside the bot chat</b>, so your answers and score stay yours.\n\n"
              "Tap the button below and your quiz begins there at once."),
    "/perks": ("perks", "SEE PERKS IN BOT",
               "<b>Fun Zone perks open inside the bot chat.</b>\n\n"
               "Tap the button below to see every free and Pass perk, then begin your journey."),
    "/help": ("help", "OPEN HELP IN BOT",
              "<b>Help opens inside the bot chat.</b>\n\n"
              "Tap the button below for packages, payment help and Fun Zone guidance."),
    "/offers": ("offers", "SEE OFFERS IN BOT",
              "<b>All offers live in one numbered list inside the bot.</b>\n\n"
              "Tap the button below, read numbers 1 to 8, then tap a number or type it, for example 1 or 1,4. "
              "Side Hustle is number 8: earn 10% cash when a friend you invite makes their first payment."),
    "/sidehustle": ("sidehustle", "OPEN SIDE HUSTLE IN BOT",
              "<b>Side Hustle opens inside the bot.</b>\n\n"
              "Share your personal link; when a friend makes their first payment, 10% enters your wallet, plus 7 days free. "
              "Tap the button below to get your link."),
    "/tasting": ("tasting", "OPEN FREE DEMO ACCESS IN BOT",
              "<b>Free Demo Access opens inside the bot chat</b>, my friend.\n\n"
              "Tap Fun Zone, then BEGIN YOUR JOURNEY, then Free Demo Access. Your remaining free tries are shown on the card. "
              "Want unlimited? Offers number 4. Side Hustle is Offers number 8."),
    "/explainer": ("explainer", "WATCH EXPLAINER IN BOT",
              "<b>Watch the full explainer inside the bot chat</b>, my friend.\n\n"
              "Every section explained before payment: Years 1-4, Fun Zone, Free Demo Access, Offers 1-8 and Side Hustle. Tap below."),
    "/freebies": ("freebies", "OPEN MY FREEBIES IN BOT",
              "<b>Your My Freebies wallet opens inside the bot chat</b>, my friend.\n\n"
              "Combo-pack freebies land there automatically after verified payment and never expire. Tap below."),
    "/start": ("start", "OPEN BOT",
               "<b>Welcome.</b> Your lessons, Fun Zone and payment all live inside the bot chat.\n\n"
               "This group is for discussion and announcements. Tap the button below to begin."),
}


def known_group_ids():
    return {int(pkg["group_id"]) for pkg in PACKAGES.values()
            if str(pkg["group_id"]).strip("-").isdigit()}


def handle_group_command(msg):
    """Reply in known PSB groups with a deep-link button to the private
    bot. Returns True if handled. Unknown groups/commands: silence."""
    chat = msg.get("chat") or {}
    if chat.get("type") not in ("group", "supergroup"):
        return False
    if chat.get("id") not in known_group_ids():
        return False
    frm = msg.get("from") or {}
    if not frm.get("id") or frm.get("is_bot"):
        return False
    text = (msg.get("text") or "").strip()
    if not text.startswith("/"):
        return False
    token = text.split()[0].lower()
    cmd, _, suffix = token.partition("@")
    if suffix and suffix not in ("ustpaymentbot", (BOT_USERNAME or "").lower()):
        return False  # command addressed to another bot
    entry = GROUP_DEEP_LINKS.get(cmd)
    if not entry:
        return False
    param, label, body = entry
    name = esc(frm.get("first_name") or "friend")
    send(chat["id"], f"{name}, {body}",
         {"inline_keyboard": [[{"text": label,
                                "url": f"https://t.me/Ustpaymentbot?start={param}"}]]})
    return True


def on_message(msg):
    if msg.get("chat", {}).get("type") != "private":
        ftc=msg.get("forum_topic_created") or {}
        if str(ftc.get("name","")).strip().lower()=="announcements":
            for lvl in (1,2,3,4):
                if str(PACKAGES[lvl]["group_id"])==str(msg["chat"].get("id")):
                    db("INSERT INTO meta (k,v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(f"announce_thread:{lvl}",str(msg.get("message_id"))))
        for _nm in (msg.get("new_chat_members") or []):
            if not _nm.get("is_bot"):
                for _lvl in (1,2,3,4):
                    if str(PACKAGES[_lvl]["group_id"])==str(msg["chat"].get("id")):
                        welcome_new_member(msg["chat"]["id"],_lvl,_nm)
        if moderator_check(msg):
            return
        if not spam_check(msg):  # existing spam protection unchanged
            if not handle_group_command(msg):
                group_auto_answer(msg)
        return
    frm = msg.get("from") or {}
    uid = frm.get("id")
    if not uid or frm.get("is_bot"):
        return
    record_user(frm)
    if uid not in ADMIN_IDS:
        _now=time.time(); _hits=[t for t in _msg_hits.get(uid,[]) if _now-t<60]; _hits.append(_now); _msg_hits[uid]=_hits
        if len(_hits)>30:
            return
    if uid in ADMIN_IDS and handle_admin_forward(uid, msg):
        return
    if msg.get("photo") and _awaiting.get(uid) == "birthday_photo":
        birthday_photo(uid, msg["photo"][-1]["file_id"]); return
    text = (msg.get("text") or "").strip()
    if not text:
        return
    cmd, rest = "", []
    if text.startswith("/"):
        parts = text.split()
        cmd, rest = parts[0].split("@")[0].lower(), parts[1:]
    pieces = text.split(None, 1)
    arg_text = pieces[1].strip() if len(pieces) > 1 else ""

    if uid in ADMIN_IDS and text.strip().upper()=="REFINERY":
        do_admin_menu(uid); return
    if uid not in ADMIN_IDS and cmd not in ("/cancel",) and uid not in _payout_state and uid not in _profile_state and private_moderator_check(uid,text):
        return
    if uid in _complaint_reply_state and cmd != "/cancel":
        if hq_reply_text(uid, text): return
        complaint_reply_text(uid, text); return
    if uid in _reject_state and cmd != "/cancel":
        pid=_reject_state.pop(uid); r=db("SELECT * FROM payouts WHERE id=?",(pid,),"one")
        if r and r["status"] not in ("paid","rejected"):
            db("UPDATE payouts SET status='rejected',reason=?,decided=? WHERE id=?",(text,now().isoformat(),pid))
            send(r["tg_id"],f"Your payout request of {naira(r['amount'])} was not approved. Reason: {esc(text)}\nYour money stays in your wallet. Correct the detail and request again from Side Hustle.")
            send(uid,f"Payout #{pid} rejected. {label(r['tg_id'])} has been notified with your reason.",admin_markup())
        return
    if uid in _payout_state and cmd != "/cancel":
        handle_payout_text(uid,text); return
    if uid in ADMIN_IDS and uid in _admin_state and cmd not in ADMIN_CMDS and cmd != "/cancel":
        # Inside a guided flow every plain message is an answer (who / days / broadcast text).
        if handle_admin_text(uid, text):
            return
    if cmd == "/start":
        for tok in rest:
            if tok.startswith("ref_") and tok[4:].isdigit() and int(tok[4:]) != uid:
                db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (?,?,?)",
                   (uid, int(tok[4:]), now().isoformat()))
        # Deep links from groups: open the exact place, no hunting.
        param = rest[0].lower() if rest else ""
        if param == "funzone":
            do_funzone_hub(uid)
        elif param == "quiz":
            start_drill(uid, "cbt", 5) if has_funzone(uid) else _free_quiz(uid)
        elif param == "perks":
            do_perks(uid)
        elif param == "help":
            do_help(uid)
        elif param == "offers":
            do_offers(uid)
        elif param == "sidehustle":
            do_refer(uid)
        elif param == "tasting":
            do_funzone_tasting(uid)
        elif param == "explainer":
            do_explainer(uid)
        elif param == "freebies":
            do_freebies(uid)
        elif param == "combos":
            do_combos(uid)
        elif param == "complaint":
            do_complaint(uid)
        else:
            do_start(uid, frm)
    elif cmd == "/profile" or text == PROFILE_BTN:
        do_profile(uid)
    elif cmd == "/suggest" or text == SUGGEST_BTN:
        do_suggest(uid, arg_text if cmd == "/suggest" else "")
    elif cmd in ("/funzone",) or is_fun_btn(text):
        do_funzone_hub(uid)
    elif cmd == "/perks":
        do_perks(uid)
    elif cmd == "/avatar":
        do_avatar(uid)
    elif cmd in ("/refer", "/sidehustle", "/wallet") or text == "Side Hustle":
        do_refer(uid)
    elif cmd == "/offers" or text == OFFERS_BTN:
        do_offers(uid)
    elif cmd == "/tasting":
        do_funzone_tasting(uid)
    elif cmd == "/explainer" or text == EXPLAINER_BTN:
        do_explainer(uid)
    elif cmd == "/freebies" or text == FREEBIES_BTN:
        do_freebies(uid)
    elif cmd == "/combos" or text.lower() == "combos":
        do_combos(uid)
    elif cmd == "/mycombos":
        do_my_combos(uid)
    elif cmd == "/complaint" or text == COMPLAINT_BTN:
        do_complaint(uid)
    elif cmd == "/birthday":
        do_birthday(uid)
    elif cmd == "/quiz":
        start_drill(uid, "cbt", 5) if has_funzone(uid) else _free_quiz(uid)
    elif cmd == "/cbt":
        start_drill(uid, "cbt", 10, rest[0] if rest else None)
    elif cmd == "/mock":
        start_drill(uid, "mock", 20, rest[0] if rest else None)
    elif cmd == "/viva":
        start_drill(uid, "viva", 10, rest[0] if rest else None)
    elif cmd == "/battle":
        if rest and rest[0].isdigit():
            battle_create(uid, int(rest[0]))
        elif rest:
            battle_join(uid, rest[0])
        else:
            battle_menu(uid)
    elif cmd == "/leaderboard":
        send(uid, leaderboard_text())
    elif cmd in ("/helpers","/tophelpers"):
        send(uid, helpers_text())
    elif cmd == "/partner":
        do_partner(uid)
    elif cmd == "/tutor":
        if arg_text:
            ai_tutor(uid, arg_text)
        else:
            _awaiting[uid] = "tutor"
            send(uid, "That topic wey dey worry you, bring am come. Ask the AI Tutor your PSB question; name the course or topic for the sharpest answer.")
    elif cmd == "/certificate":
        do_certificate(uid)
    elif cmd == "/studyplan":
        do_studyplan(uid, int(rest[0]) if rest and rest[0].isdigit() else 7)
    elif cmd in ("/logbook","/siwes"):
        do_siwes_tools(uid)
    elif cmd == "/practical":
        do_practical_tools(uid)
    elif cmd == "/report":
        tool_start(uid,"report")
    elif cmd == "/defence":
        do_defence(uid)
    elif cmd == "/human":
        tool_start(uid,"human")
    elif cmd == "/calc":
        if arg_text: calc_text(uid,arg_text)
        else: do_calc(uid)
    elif cmd == "/offline":
        do_offline(uid)
    elif cmd in TEMPLATES:
        if cmd == "/templates" and not (has_access(uid,PRACTICAL_LEVEL) or has_funzone(uid)):
            package_upsell(uid,PRACTICAL_LEVEL)
        elif cmd == "/cv" and not has_funzone(uid):
            funzone_upsell(uid)
        else:
            send(uid, TEMPLATES[cmd], funzone_back_markup())
    elif cmd == "/pay" or text in (PAY_BTN, "\U0001F4B3 Pay / Renew") or text.startswith("\U0001F4B3 Pay"):
        # /pay [level] [email]  e.g. /pay, /pay 2, /pay 2 name@gmail.com, /pay name@gmail.com (Year 1)
        level, email = None, None
        for tok in rest:
            if "@" in tok:
                email = tok
            elif parse_level_token(tok, None):
                level = parse_level_token(tok)
        do_pay(uid, email, level=level)
    elif cmd == "/email":
        ask_email(uid, parse_level_token(rest[0], 1) if rest else 1)
    elif cmd == "/status" or text in (STATUS_BTN, "\U0001F4C5 My status"):
        do_status(uid)
    elif cmd == "/links" or text in (LINKS_BTN, "\U0001F517 My links"):
        do_links(uid)
    elif cmd == "/receipts":
        do_receipts(uid)
    elif cmd == "/help" or text in (HELP_BTN, "❓ Help"):
        do_help(uid)
    elif cmd == "/contact" or text in (CONTACT_BTN, "\U0001F4AC Contact me"):
        do_contact(uid)
    elif cmd == "/cancel":
        awaiting_email.pop(uid, None); _suggest_state.pop(uid, None); _profile_state.pop(uid, None)
        _awaiting.pop(uid, None); _payout_state.pop(uid,None); _reject_state.pop(uid,None); _combo_state.pop(uid, None); _tool_state.pop(uid, None); _complaint_state.pop(uid, None); _complaint_reply_state.pop(uid, None)
        _admin_state.pop(uid, None)
        if uid in ADMIN_IDS:
            send(uid, "Cancelled, Emmanuel. Nothing was changed. What next?", admin_markup())
        else:
            send(uid, "Cancelled, no wahala. Whenever you are ready, I dey here.", main_keyboard(uid))
    elif uid in ADMIN_IDS and cmd in ADMIN_CMDS:
        admin_command(uid, cmd, rest, arg_text)
    elif uid in _profile_state and handle_profile_text(uid, text):
        pass
    elif uid in _complaint_state:
        complaint_text(uid, text)
    elif uid in _combo_state:
        combo_friend_text(uid, text)
    elif uid in _suggest_state:
        save_suggestion(uid, _suggest_state.pop(uid), text)
    elif _awaiting.get(uid) == "birthday_date":
        birthday_date(uid, text)
    elif _awaiting.get(uid) == "tutor":
        _awaiting.pop(uid, None); ai_tutor(uid, text)
    elif _awaiting.get(uid) == "battle_code":
        _awaiting.pop(uid, None); battle_join(uid, text)
    elif _awaiting.get(uid) == "tool":
        tool_text(uid, text)
    elif _awaiting.get(uid) == "calc":
        _awaiting.pop(uid, None); calc_text(uid, text)
    elif uid in _sessions:
        drill_answer(uid, text)
    elif battle_answer(uid, text):
        pass
    elif uid in ADMIN_IDS and not (uid in awaiting_email and valid_email(text.strip().lower())) and handle_admin_plain(uid, text):
        pass
    elif uid in awaiting_email:
        email = text.strip().lower()
        if valid_email(email):
            _ae = awaiting_email.get(uid, (1, "monthly"))
            lvl, plan = (_ae[0], _ae[1]) if isinstance(_ae, tuple) else (_ae, "monthly")
            do_pay(uid, email, level=lvl, plan=plan,
                   combo_order_id=_ae[2] if isinstance(_ae, tuple) and len(_ae) > 2 else None)
            offer_continue_prompt(uid)
        else:
            send(uid, "That does not look like an email, my friend. Please type it again, e.g. name@gmail.com (or /cancel).")
    elif parse_offer_numbers(text) and (uid in _offers_state or "," in text):
        choose_offers(uid, parse_offer_numbers(text))
    elif handle_student_text(uid, text):
        pass
    elif private_auto_answer(uid, text):
        pass
    elif _is_question(text) and uid not in ADMIN_IDS:
        if db("SELECT COUNT(*) c FROM mod_queue WHERE tg_id=? AND status='open'",(uid,),"one")["c"]<3:
            queue_unanswered(uid,uid,text)
        send(uid,"Good question, my friend. I have passed it to the admin queue for a proper answer. Meanwhile, tap Help below for packages, payment and Fun Zone guidance.",student_markup())
    else:
        send(uid, "I hear you, my friend, and I want to help you well. I may not have understood that exact "
                  "sentence, but no wahala - tap what you need below, or type it simply, e.g. "
                  "\"how much is Year 2?\" or \"my links\".", student_markup())


def on_callback(cq):
    tg("answerCallbackQuery", callback_query_id=cq["id"])
    frm = cq["from"]
    uid, data = frm["id"], cq.get("data", "")
    record_user(frm)
    if data == "pay":
        do_pay(uid)
    elif data == "offer:next":
        start_next_offer(uid)
    elif data.startswith("offer:year:"):
        _p = data.split(":"); offer_year_chosen(uid, int(_p[2]), int(_p[3]))
    elif data.startswith("offer:"):
        choose_offers(uid, [int(data.split(":")[1])])
    elif data.startswith("combo:"):
        handle_combo_callback(uid, data)
    elif data.startswith("tool:"):
        handle_tool_callback(uid, data)
    elif data.startswith("comp:"):
        handle_complaint_callback(uid, data)
    elif data == "bundle:choose":
        send(uid,f"<b>Year + Fun Zone Bundle - {naira(PRICE_BUNDLE)}/month</b>\nYear package {naira(4999)} + Fun Zone {naira(PRICE_FUNZONE)} = {naira(4999+PRICE_FUNZONE)} separately. Bundle saves you {naira(4999+PRICE_FUNZONE-PRICE_BUNDLE)} every month. Choose your year:",
          {"inline_keyboard":[[{"text":f"Year {l} + Fun Zone {naira(PRICE_BUNDLE)}","callback_data":f"pay:{l}:bundle"}] for l in (1,2,3,4)]})
    elif data.startswith("level:"):
        lvl = parse_level_token(data.split(":", 1)[1], 1)
        send(uid, f"Year {lvl}, excellent choice. Choose how you wan begin:\n\n"
                  f"    1. <b>Semester - {naira(PRICE_SEMESTER)} for 3 months (BEST VALUE)</b>\n"
                  f"        Your full Year {lvl} all semester: audio, notes, video aids, community and materials channel. Save {naira(PACKAGES[lvl]['price']*3-PRICE_SEMESTER)}, renew nothing.\n"
                  f"    2. <b>Year + Fun Zone Bundle - {naira(PRICE_BUNDLE)}/month</b>\n"
                  f"        Your Year {lvl} lessons plus Fun Zone practice arena (CBT, battles, AI Tutor, mock, viva) for 30 days. Save {naira(4999+PRICE_FUNZONE-PRICE_BUNDLE)}.\n"
                  f"    3. <b>Monthly - {naira(PACKAGES[lvl]['price'])} for 30 days</b>\n"
                  f"        Your full Year {lvl} for 30 days: audio, notes, video aids, community and materials channel. Renew month by month.\n"
                  f"    4. <b>Add Fun Zone only - {naira(PRICE_FUNZONE)}/month</b>\n"
                  "        Practice arena inside this bot only: unlimited CBT, battles, AI Tutor, mock and viva for 30 days. Free Demo Access free first.",
             {"inline_keyboard": [[{"text": f"Semester (3 months) {naira(PRICE_SEMESTER)} - BEST VALUE","callback_data": f"pay:{lvl}:semester"}],
                                  [{"text": f"Year + Fun Zone Bundle {naira(PRICE_BUNDLE)}/month","callback_data": f"pay:{lvl}:bundle"}],
                                  [{"text": f"Monthly {naira(PACKAGES[lvl]['price'])}","callback_data": f"pay:{lvl}:monthly"}],
                                  [{"text": f"Add Fun Zone {naira(PRICE_FUNZONE)}/month","callback_data": "funzone:pay"}]]})
    elif data.startswith("pay:"):
        parts = data.split(":")
        do_pay(uid, level=parse_level_token(parts[1], 1),
               plan=parts[2] if len(parts) > 2 else "monthly")
    elif data == "funzone:pay":
        do_pay(uid, level=FUNZONE_LEVEL)
    elif data == "funzone:perks":
        do_perks(uid)
    elif data == "funzone:later":
        send(uid, "No pressure at all, my friend. Fun Zone will be here when you are ready, and your free perks are already yours to enjoy.",
             funzone_back_markup())
    elif data.startswith("fz:"):
        _msg = cq.get("message") or {}
        handle_funzone_callback(uid, data[3:], _msg.get("message_id"))
    elif data.startswith("prof:"):
        handle_profile_callback(uid, data)
    elif data.startswith("sug:"):
        cat = data[4:] if data[4:] in SUGGEST_CATEGORIES else "Other"
        _suggest_state[uid] = cat
        send(uid, f"<b>{esc(cat)}</b>, noted. Now write am in one message: the course or topic name, plus small explanation if you like. "
                  "Example: BIO101 cell division, the stages still dey mix for my head.\n\nType /cancel to stop.")
    elif data == "check":
        do_check(uid)
    elif data == "email" or data.startswith("email:"):
        ask_email(uid, parse_level_token(data.split(":", 1)[1], 1) if ":" in data else 1)
    elif data.startswith("stu:"):
        what = data[4:]
        if what == "pay":
            choose_level(uid)
        elif what == "offers":
            do_offers(uid)
        elif what == "status":
            do_status(uid)
        elif what == "links":
            do_links(uid)
        elif what == "fun":
            do_funzone_hub(uid, (cq.get("message") or {}).get("message_id"))
        elif what == "help":
            do_help(uid)
        elif what == "freebies":
            do_freebies(uid)
    elif data.startswith("freebie:use:"):
        fid = int(data.split(":")[-1])
        row = db("SELECT * FROM freebies WHERE id=? AND tg_id=? AND used_at IS NULL", (fid, uid), "one")
        if row:
            send(uid, f"Mark <b>{esc(_freebie_title(row['type'], row['title']))}</b> as used?\n\n"
                      "Only tap Yes after you have truly used it. Keeping it is fine too - it never expires.",
                 {"inline_keyboard": [[{"text": "Yes, mark it used", "callback_data": f"freebie:confirm:{fid}"}],
                                      [{"text": "Keep it for later", "callback_data": "stu:freebies"}]]})
        else:
            do_freebies(uid)
    elif data.startswith("freebie:confirm:"):
        mark_freebie_used(uid, int(data.split(":")[-1]))
    elif data.startswith("mod:") and uid in ADMIN_IDS:
        handle_mod_callback(uid,data)
    elif data.startswith("hq:") and uid in ADMIN_IDS:
        handle_hq_callback(uid, data)
    elif data.startswith("adm:") and uid in ADMIN_IDS:
        handle_admin_callback(uid, data)
    elif data.startswith("a:") and uid in ADMIN_IDS:
        what = data[2:]
        if what == "grant":
            start_admin_flow(uid, "grant")
        elif what == "revoke":
            start_admin_flow(uid, "revoke")
        elif what == "find":
            start_admin_flow(uid, "find")
        elif what == "broadcast":
            _ask_broadcast_body(uid, "broadcast")
        elif what == "announce":
            _ask_broadcast_body(uid, "announce")
        elif what == "payouts":
            admin_payouts(uid)
        elif what == "freebies":
            send_long(uid, admin_freebies_text())
        elif what == "humanqueue":
            send_long(uid, human_queue_text()); send(uid,"Tap Send draft for one-tap reply, or Reply to type your own, Emmanuel.",human_queue_markup())
        elif what == "complaints":
            send_long(uid, complaints_text()); send(uid,"Tap Reply to answer a student direct, Emmanuel.",complaints_markup())
        elif what == "modqueue":
            send(uid,mod_queue_text(),mod_queue_markup())
        elif what == "helpers":
            send(uid,helpers_text(),admin_markup())
        elif what == "sanctions":
            send(uid,sanctions_text(),sanctions_markup())
        elif what == "digesttoggle":
            cur=db("SELECT v FROM meta WHERE k='mod_digest_on'",(),"one")
            new="0" if (not cur or cur["v"]!="0") else "1"
            db("INSERT INTO meta (k,v) VALUES ('mod_digest_on',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(new,))
            send(uid,f"Weekly moderator digest is now <b>{'ON' if new=='1' else 'OFF'}</b>, Emmanuel.",admin_markup())
        elif what == "digestnow":
            send(uid,mod_digest_text(),admin_markup())
        elif what == "newdrop":
            _ask_newdrop_year(uid)
        elif what == "stats":
            send(uid, stats_text(), admin_markup())
        elif what == "members":
            _members_menu(uid)
        elif what.startswith("members:"):
            tok = what.split(":", 1)[1]
            do_members(uid, None if tok == "all" else int(tok))
        elif what == "expiring":
            _expiring_menu(uid)
        elif what.startswith("expiring:"):
            do_expiring(uid, int(what.split(":", 1)[1]))
        elif what == "suggestions":
            _suggestions_menu(uid)
        elif what.startswith("suggestions:"):
            do_suggestions(uid, what.split(":", 1)[1])
        elif what == "export":
            admin_command(uid, "/export", [], "")
        elif what == "students":
            send_long(uid, students_report())
        elif what == "exportstudents":
            admin_command(uid, "/exportstudents", [], "")
        elif what == "backup":
            admin_command(uid, "/backup", [], "")


def on_chat_member(cm):
    chat_id = str(cm.get("chat", {}).get("id"))
    chats = {}
    for lvl, pkg in PACKAGES.items():
        if pkg["group_id"]:
            chats[str(pkg["group_id"])] = (lvl, f"the {pkg['name']} group")
        if pkg["channel_id"]:
            chats[str(pkg["channel_id"])] = (lvl, f"the Year {lvl} channel")
    if chat_id not in chats or not chat_id.strip("-"):
        return
    level, chat_name = chats[chat_id]
    new, old = cm["new_chat_member"], cm["old_chat_member"]
    user = new["user"]
    if user.get("is_bot") or new["status"] not in ("member", "restricted") or old["status"] not in ("left", "kicked"):
        return
    uid = user["id"]
    if uid in ADMIN_IDS:
        return
    _sanc=active_sanction(uid,int(chat_id)) if chat_id.lstrip("-").isdigit() else None
    if _sanc:
        if _sanc["kind"]=="ban": remove_from(chat_id,uid)
        else: _restrict(int(chat_id),uid,_sanc["until"] or int(time.time()+86400))
        alert_admins(f"Moderator: sanctioned {label(uid)} (<code>{uid}</code>) rejoined {chat_name}; {_sanc['kind']} re-applied.")
        return
    sub = get_sub(uid, level)
    if sub and not sub["removed"] and parse_date(sub["expiry"]) >= today() - timedelta(days=GRACE_DAYS):
        if "group" in chat_name:
            welcome_new_member(int(chat_id),level,user)
        return
    who = f"{esc(user.get('first_name') or 'Someone')} (<code>{uid}</code>)"
    if GATEKEEPER:
        remove_from(chat_id, uid)
        alert_admins(f"\U0001F6AB Removed {who}: joined {chat_name} without an active {package(level)['name']} subscription.")
        send(uid, f"You need an active {package(level)['name']} subscription to join, my friend. Open me and tap <b>Pay</b>, and we will get you inside properly.")
    else:
        alert_admins(f"\U0001F440 {who} joined {chat_name} without an active {package(level)['name']} subscription.\n"
                     "Open REFINERY (/refinery) then tap Remove access to remove them, or forward me a message from them.")


@app.route("/telegram", methods=["POST"])
def telegram_webhook():
    if not TG_SECRET or not hmac.compare_digest(request.headers.get("X-Telegram-Bot-Api-Secret-Token") or "", TG_SECRET):
        abort(401)
    upd = request.get_json(silent=True) or {}
    uid = upd.get("update_id")
    if uid in _seen:
        return "ok", 200
    _seen.append(uid)
    try:
        if "message" in upd:
            on_message(upd["message"])
        elif "edited_message" in upd:
            if not moderator_check(upd["edited_message"]):
                spam_check(upd["edited_message"])  # no editing a link in afterwards
        elif "callback_query" in upd:
            on_callback(upd["callback_query"])
        elif "chat_member" in upd:
            on_chat_member(upd["chat_member"])
    except Exception:
        err_alert("telegram handler")
    return "ok", 200


@app.route("/")
def home():
    return "Bot is running", 200


@app.route("/health")
def health():
    return jsonify(ok=True)


@app.route("/export/students.csv")
def export_students_endpoint():
    """Token-protected full student database for Juno's scheduled
    Drive (weekly) + Gmail (month-end) copies. 404 unless EXPORT_TOKEN
    is set in Railway and matches (?token= or X-Export-Token header)."""
    token = request.args.get("token", "") or request.headers.get("X-Export-Token", "")
    if not EXPORT_TOKEN or not hmac.compare_digest(token, EXPORT_TOKEN):
        abort(404)
    return Response(students_csv(), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename=students_{today().isoformat()}.csv"})


# ================== Background jobs: reminders, healing, summaries ==================
def reconcile_and_nudge():
    since = (now() - timedelta(hours=24)).isoformat()
    for r in db("SELECT * FROM refs WHERE processed=0 AND created>?", (since,), "all"):
        age = now() - datetime.fromisoformat(r["created"])
        if age < timedelta(minutes=2):
            continue
        if age < timedelta(hours=6) and process_payment(r["ref"]) == "ok":
            continue
        if age >= timedelta(minutes=60) and not r["nudged"]:
            db("UPDATE refs SET nudged=1 WHERE ref=?", (r["ref"],))
            lvl = level_of(r)
            later = db("SELECT 1 FROM refs WHERE tg_id=? AND level=? AND processed=1 AND created>?",
                       (r["tg_id"], lvl, r["created"]), "one")
            if not later:
                send(r["tg_id"], f"My friend, I noticed you started a Year {lvl} payment but it did not go through. "
                                 "E fit be network, e fit be bank wahala; no let am stop you. Need a hand? Try again below.",
                     {"inline_keyboard": [[{"text": "Try again", "callback_data": f"pay:{lvl}"}]]
                                          + ([[{"text": "Message me", "url": SUPPORT_URL}]] if SUPPORT_URL else [])})


def daily_job():
    t = today()
    removed_today = []
    for row in db("SELECT * FROM subs WHERE removed=0", (), "all"):
        d = (parse_date(row["expiry"]) - t).days
        uid = row["tg_id"]
        lvl = level_of(row)
        name = esc(first_name(uid))
        if d < -GRACE_DAYS:
            remove_member(uid, lvl)
            db("UPDATE subs SET removed=1 WHERE tg_id=? AND level=?", (uid, lvl))
            removed_today.append(f"{uid} (Y{lvl})")
            if lvl == FUNZONE_LEVEL:
                send(uid, f"Hi {name}, your Fun Zone Pass ended. " + progress_line(uid) + " It lives right here in the bot, so renew any time and jump straight back in.", renew_markup(lvl))
            else:
                send(uid, f"Hi {name}, your Year {lvl} subscription ended and you were removed from the "
                          f"Year {lvl} group and channel. We miss you already; renew any time and come back home.", renew_markup(lvl))
        elif d <= REMIND_DAYS and row["last_reminded"] != t.isoformat():
            if d > 1:
                text = f"Hi {name}, gentle reminder from your padi: your Year {lvl} subscription ends in <b>{d} days</b> ({fdate(parse_date(row['expiry']))})."
            elif d == 1:
                text = f"Hi {name}, your Year {lvl} subscription ends <b>tomorrow</b>. No let access cut for middle of reading."
            elif d == 0:
                text = f"Hi {name}, your Year {lvl} subscription ends <b>today</b>. Renew now and keep your flow."
            else:
                text = (f"Hi {name}, your Year {lvl} subscription expired {-d} day(s) ago. "
                        f"You will be removed in <b>{GRACE_DAYS + d + 1} day(s)</b>, but e never too late to renew and stay with your people.")
            send(uid, text + "\n" + progress_line(uid) + f"\nRenew now and relax: the {package(lvl)['days']} days add on top of what you have left, nothing is wasted.",
                 renew_markup(lvl))
            db("UPDATE subs SET last_reminded=? WHERE tg_id=? AND level=?", (t.isoformat(), uid, lvl))
    try:
        private_upsell_job()
    except Exception:
        err_alert("private upsell")
    try:
        daily_funzone_posts()
    except Exception:
        err_alert("funzone daily")
    try:
        suggestions_daily_digest()
    except Exception:
        err_alert("suggestions digest")
    try:
        winback_job()
    except Exception:
        err_alert("winback")
    try:
        inactive_nudge_job()
    except Exception:
        err_alert("inactive nudge")
    try:
        wallet_daily_reminder()
    except Exception:
        err_alert("wallet reminder")
    try:
        freebie_reminder_job()
    except Exception:
        err_alert("freebie reminders")
    try:
        sla_alert_job()
    except Exception:
        err_alert("sla alerts")
    try:
        padi_nudge_job()
    except Exception:
        err_alert("padi nudges")
    try:
        renewal_check_job()
    except Exception:
        err_alert("renewal check")
    summary = f"\u2600\ufe0f <b>Daily summary - {fdate(t)}</b>\n\n" + stats_text()
    if removed_today:
        summary += "\n\n\U0001F6AA Removed today: " + ", ".join(f"<code>{x}</code>" for x in removed_today)
    alert_admins(summary)
    if t.weekday() == 0:
        data = backup_bytes()
        for a in ADMIN_IDS:
            send_document(a, f"weekly_backup_{t.isoformat()}.db", data, "Weekly backup - keep it safe and private")


def padi_nudge_job():
    """Day 1/3/7 nudges to Padi buyers + friends after verified payment."""
    sent=0
    for o in db("SELECT * FROM combo_orders WHERE combo='combo_padi' AND status='paid'",(),"all"):
        try: age=(today()-datetime.fromisoformat(o["updated"] or o["created"]).date()).days
        except Exception: continue
        if age not in (1,3,7): continue
        for who,role in ((o["tg_id"],"buyer"),(o["friend_id"],"friend")):
            if not who: continue
            k=f"padi_nudge:{o['id']}:{who}:{age}"
            if db("SELECT v FROM meta WHERE k=?",(k,),"one"): continue
            msg={1:"Una don enter together - sweet. Today: join your year group + channel (My links), choose avatar for Fun Zone, play Daily Quiz with your padi.",
                 3:"Day 3 check-in, padi pair: una don battle each other for Fun Zone? Flashcards battle 2 players dey wait. Loser buy groundnut.",
                 7:"One week already. Check una streaks and leaderboard - who dey lead? Renewal no far again o, semester na best value for Offers 1."}[age]
            send(who,f"<b>Read With Your Padi - day {age}</b>\n{msg}\n\nWahala? Tap Complaint, Emmanuel go reply here.",
                 {"inline_keyboard":[[_fz_btn("Open Fun Zone","hub")],[{"text":"Complaint","callback_data":"comp:open"}]]})
            db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,today().isoformat())); sent+=1
    return sent
def renewal_check_job():
    """Automation check: expiry reminders sent today + winback due, reported
    to Emmanuel only when something is stuck (expired, no reminder, no winback)."""
    stuck=[]
    for r in db("SELECT * FROM subs WHERE removed=0",(),"all"):
        d=(parse_date(r["expiry"])-today()).days
        if -GRACE_DAYS<=d<=REMIND_DAYS and r["last_reminded"]!=today().isoformat():
            stuck.append(f"{label(r['tg_id'])} Y{level_of(r)} expiry in {d}d, no reminder today")
    if stuck:
        alert_admins("<b>Renewal automation check - attention</b>\n"+"\n".join(esc(x) for x in stuck[:15])+
                     "\nDaily job go retry tomorrow; check bot health if e repeat.")
    return len(stuck)
def winback_job():
    sent=0
    for r in db("SELECT * FROM subs WHERE level IN (1,2,3,4,5)",(),"all"):
        d=(today()-parse_date(r["expiry"])).days
        if d not in (3,14): continue
        uid,lvl=r["tg_id"],level_of(r)
        if any(parse_date(x["expiry"])>=today() for x in get_subs(uid)): continue
        k=f"winback:{uid}:{lvl}:{r['expiry']}:{d}"
        if db("SELECT v FROM meta WHERE k=?",(k,),"one"): continue
        send(uid,f"We miss you, my friend. Your {package(lvl)['name']} access ended {d} days ago. "+progress_line(uid)+"\nCome back and pick up your flow: semester is "+naira(PRICE_SEMESTER)+" for 3 months (best value), or Year + Fun Zone Bundle "+naira(PRICE_BUNDLE)+"/month.",renew_markup(lvl))
        db("INSERT OR IGNORE INTO meta (k,v) VALUES (?,?)",(k,today().isoformat()));sent+=1
    return sent
def private_upsell_job():
    """Weekly private notice. Non-Pass users: Free Demo Access every other
    week (tasting, Side Hustle, tasting, Offers), with their remaining
    tries. Pass holders: Side Hustle / Offers alternating. Scripts
    never repeat for that student until the pool is exhausted."""
    sent=0
    for r in db("SELECT tg_id FROM users WHERE blocked=0",(), "all"):
        uid=r["tg_id"]
        if uid in ADMIN_IDS: continue
        if not active_subs(uid) and has_funzone(uid): continue
        row=db("SELECT v FROM meta WHERE k=?",(f"upsell_last:{uid}",),"one")
        if row:
            try:
                if (today()-parse_date(row["v"])).days<7: continue
            except Exception: pass
        idxr=db("SELECT v FROM meta WHERE k=?",(f"upsell_idx:{uid}",),"one")
        idx=int(idxr["v"]) if idxr and str(idxr["v"]).isdigit() else 0
        if not has_funzone(uid) and idx % 2 == 0:
            text=next_script("free_tasting", f"private:{uid}",
                "How: tap <b>Fun Zone</b>, then <b>BEGIN YOUR JOURNEY</b>, then <b>Free Demo Access</b>. " + taste_line(uid),
                "Tap below now and use your free tries today; small daily drilling is how marks are won.")
            markup={"inline_keyboard":[[{"text":"Free Demo Access - use my tries","callback_data":"fz:tasting"}],
                                       [{"text":"4 - Fun Zone Pass 2,999/month","callback_data":"offer:4"},
                                        {"text":"8 - Side Hustle","callback_data":"offer:8"}]]}
        elif (has_funzone(uid) and idx % 2 == 0) or (not has_funzone(uid) and idx % 4 == 1):
            text=next_script("side_hustle", f"private:{uid}",
                "How: tap <b>Offers</b> below, choose number <b>8 Side Hustle</b>, copy your link and share it with your course mates.",
                "Tap below now and get your link; your next paid friend could be your first payout.")
            markup={"inline_keyboard":[[{"text":"8 - Side Hustle, get my link","callback_data":"offer:8"}],
                                       [{"text":"See all Offers","callback_data":"stu:offers"}]]}
        else:
            text=next_script("offers", f"private:{uid}",
                "How: tap <b>Offers</b> below, read numbers 1 to 8, then tap a number or type it here, for example 1 or 1,4.",
                "Tap below now and pick your number; your future self is already thanking you.")
            markup={"inline_keyboard":[[{"text":"See Offers 1-8","callback_data":"stu:offers"}],
                                       [{"text":"8 - Side Hustle","callback_data":"offer:8"}]]}
        text += "\n\n" + COMPLAINT_LINE
        markup["inline_keyboard"].append([{"text":"Complaint - talk to Emmanuel","callback_data":"comp:open"}])
        send(uid,text,markup)
        for k,v in ((f"upsell_last:{uid}",today().isoformat()),(f"upsell_idx:{uid}",str(idx+1))):
            db("INSERT INTO meta (k,v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(k,v))
        sent+=1
    return sent
GROUP_RULES = ("<b>GROUP RULES — PSB Tutorials</b>\n"
 "Welcome home, family. To keep this house sweet for everybody:\n"
 "    1. No links of any kind.\n"
 "    2. No vulgar or insulting words, and no arguments. We correct with love here.\n"
 "    3. Maximum 3 messages per 10 seconds; no repeating the same message.\n"
 "    4. Text only, and keep discussion on PSB topics.\n"
 "    5. No DM spam: do not message members you do not know. If a stranger disturbs you, report to admin at once.\n"
 "    6. Protect yourself: Telegram Settings, Privacy and Security, set Phone Number to Nobody and Forwarded Messages to Nobody.\n"
 "The bot deletes offences: warning first, then mute 24 hours, repeat = mute 7 days and report to admin. No phone numbers, no DM moving, no payment solicitation, never share passwords or codes. Pay only inside the bot. No excuses, but plenty of love.")

def rules_job():
    last = db("SELECT v FROM meta WHERE k='rules_last'", (), "one")
    if last:
        try:
            if (now() - datetime.fromisoformat(last["v"])).days < 3:
                return
        except Exception:
            pass
    for lvl in (1, 2, 3, 4):
        pkg = PACKAGES[lvl]
        if pkg["group_id"]:
            r = tg("sendMessage", chat_id=pkg["group_id"], text=GROUP_RULES, parse_mode="HTML")
            try:
                mid = r["result"]["message_id"]
                tg("pinChatMessage", chat_id=pkg["group_id"], message_id=mid, disable_notification=True)
            except Exception:
                pass
    db("INSERT INTO meta (k,v) VALUES ('rules_last',?) ON CONFLICT(k) DO UPDATE SET v=?", (now().isoformat(),)*2)


# ---- Periodic group notices (every 2 days, Year 1-4 groups only) ----
# Free Demo Access every other notice, Side Hustle / Offers alternating
# between. Scripts come from 16+24+24 pools, tracked per group in
# script_usage: never repeated until exhausted, then a new cycle with a
# season variant. Bot messages without message_thread_id land in General.
def group_notice_job():
    """Every 2 days: Free Demo Access every other notice, alternating
    Side Hustle and Offers between (tasting, Side Hustle, tasting,
    Offers). Every tasting notice also carries Side Hustle."""
    last = db("SELECT v FROM meta WHERE k='group_notice_last'", (), "one")
    if last:
        try:
            if (now() - datetime.fromisoformat(last["v"])).days < 2:
                return False
        except Exception:
            pass
    idx_row = db("SELECT v FROM meta WHERE k='group_notice_idx'", (), "one")
    idx = int(idx_row["v"]) if idx_row and str(idx_row["v"]).isdigit() else 0
    kind = "free_tasting" if idx % 2 == 0 else ("side_hustle" if idx % 4 == 1 else "offers")
    for lvl in (1, 2, 3, 4):
        gid = PACKAGES[lvl]["group_id"]
        if not gid:
            continue
        if kind == "free_tasting":
            text = next_script("free_tasting", f"group:{lvl}",
                "How: open the bot, tap <b>Fun Zone</b>, then <b>BEGIN YOUR JOURNEY</b>, then <b>Free Demo Access</b>. "
                "Your remaining tries are shown on the card: CBT 1 taste today, AI Tutor 2 today, Viva 1 today, Battle 1 this week, Mock 1 this week. Or type /tasting here.",
                "Tap the button below now: https://t.me/Ustpaymentbot?start=tasting")
            markup = {"inline_keyboard": [[{"text": "OPEN FREE DEMO ACCESS IN BOT",
                                             "url": "https://t.me/Ustpaymentbot?start=tasting"}],
                                            [{"text": "8 - SIDE HUSTLE",
                                              "url": "https://t.me/Ustpaymentbot?start=sidehustle"}]]}
        elif kind == "side_hustle":
            text = next_script("side_hustle", f"group:{lvl}",
                "How: open the bot, tap <b>Offers</b>, choose number <b>8 Side Hustle</b>, copy your link and share it. Or type /sidehustle here.",
                "Tap the button below now: https://t.me/Ustpaymentbot?start=sidehustle")
            markup = {"inline_keyboard": [[{"text": "OPEN SIDE HUSTLE IN BOT",
                                             "url": "https://t.me/Ustpaymentbot?start=sidehustle"}],
                                            [{"text": "FREE DEMO ACCESS",
                                              "url": "https://t.me/Ustpaymentbot?start=tasting"}]]}
        else:
            text = next_script("offers", f"group:{lvl}",
                "How: open the bot, tap <b>Offers</b>, read numbers 1 to 8, then tap a number or type it, for example 1 or 1,4. Or type /offers here.",
                "Tap the button below now: https://t.me/Ustpaymentbot?start=offers")
            markup = {"inline_keyboard": [[{"text": "SEE OFFERS IN BOT",
                                             "url": "https://t.me/Ustpaymentbot?start=offers"}],
                                            [{"text": "FREE DEMO ACCESS",
                                              "url": "https://t.me/Ustpaymentbot?start=tasting"}]]}
        text += "\n\nAny wahala at all? Tap Complaint for bot or type /complaint - Emmanuel go see am direct and reply you. No suffer in silence: https://t.me/Ustpaymentbot?start=complaint"
        markup["inline_keyboard"].append([{"text": "COMPLAINT - TALK TO EMMANUEL", "url": "https://t.me/Ustpaymentbot?start=complaint"}])
        send(gid, text, markup)
    for k, v in (("group_notice_last", now().isoformat()), ("group_notice_idx", str(idx + 1))):
        db("INSERT INTO meta (k,v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=?", (k, v, v))
    return True

def weekly_leaderboard_shoutout():
    t=today()
    if t.weekday()!=0: return False
    week=t.strftime("%G-W%V"); r=db("SELECT v FROM meta WHERE k='leaderboard_shoutout_week'",(),"one")
    if r and r["v"]==week: return False
    rows=db("SELECT * FROM scores WHERE points>0 ORDER BY points DESC LIMIT 5",(),"all")
    if not rows: return False
    text=("<b>Weekly Leaderboard Shoutout</b>\n\nThese champions showed up and put in the work:\n"+"\n".join(f"    {i}. {esc(avatar_label(x['tg_id']))} - {x['points']} points, {streak_of(x['tg_id'])}-day streak" for i,x in enumerate(rows,1))+"\n\nPlay the daily quiz in the bot, keep your streak alive, and claim your place next week.")
    markup={"inline_keyboard":[[{"text":"OPEN FUN ZONE IN BOT","url":"https://t.me/Ustpaymentbot?start=funzone"}]]}
    for lvl in (1,2,3,4):
        gid=PACKAGES[lvl]["group_id"]
        if gid: send(gid,text,markup)
    db("INSERT INTO meta (k,v) VALUES ('leaderboard_shoutout_week',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(week,)); return True
def streak_reminder_job():
    if now().hour<18: return 0
    t=today(); sent=0
    for r in db("SELECT s.* FROM streaks s LEFT JOIN users u ON u.tg_id=s.tg_id WHERE s.current>=1 AND s.last_day=? AND (s.reminded_day IS NULL OR s.reminded_day<>?) AND COALESCE(u.blocked,0)=0",((t-timedelta(days=1)).isoformat(),t.isoformat()),"all"):
        if send(r["tg_id"],f"Your <b>{r['current']}-day daily quiz streak</b> is at risk, my friend. One quick quiz tonight keeps the fire alive. No let today scatter your progress.",{"inline_keyboard":[[{"text":"Play Daily Quiz","callback_data":"fz:quiz"}],[{"text":"Back to Fun Zone","callback_data":"fz:hub"}]]}): sent+=1
        db("UPDATE streaks SET reminded_day=? WHERE tg_id=?",(t.isoformat(),r["tg_id"]))
    return sent
def scheduler():
    while True:
        try:
            reconcile_and_nudge()
            rules_job()
            suggestion_notice_job()
            group_notice_job()
            weekly_leaderboard_shoutout()
            streak_reminder_job()
            challenge_prompt_job()
            showcase_job()
            mod_digest_job()
        except Exception:
            err_alert("reconcile")
        try:
            n = now()
            last = db("SELECT v FROM meta WHERE k='last_run'", (), "one")
            if n.hour >= SUMMARY_HOUR and (not last or last["v"] != n.date().isoformat()):
                db("INSERT INTO meta (k,v) VALUES ('last_run',?) ON CONFLICT(k) DO UPDATE SET v=?",
                   (n.date().isoformat(),) * 2)
                daily_job()
        except Exception:
            err_alert("daily job")
        time.sleep(300)


def setup():
    global BOT_USERNAME
    me = tg("getMe")
    if me.get("ok"):
        BOT_USERNAME = me["result"].get("username", "")
    tg("setMyCommands", commands=[
        {"command": "start", "description": "Welcome and subscribe"},
        {"command": "pay", "description": "Choose level and pay (Years 1-4)"},
        {"command": "status", "description": "Check your days left"},
        {"command": "links", "description": "Get your join links again"},
        {"command": "receipts", "description": "See your payments"},
        {"command": "help", "description": "How it works"},
        {"command": "contact", "description": "Message the teacher"},
        {"command": "funzone", "description": "Fun Zone card - choose avatar, begin journey"},
        {"command": "avatar", "description": "CHOOSE MY AVATAR - pick your Fun Zone face"},
        {"command": "quiz", "description": "Daily plant quiz"},
        {"command": "cbt", "description": "CBT test driller"},
        {"command": "battle", "description": "Flashcard battle 2-5 players"},
        {"command": "tutor", "description": "AI Tutor"},
        {"command": "leaderboard", "description": "Top scorers"},
        {"command": "helpers", "description": "Top helpers and badges"},
        {"command": "partner", "description": "Study partner pairing"},
        {"command": "offers", "description": "Offers - all packages, numbered 1-8"},
        {"command": "sidehustle", "description": "Side Hustle - earn 10% cash plus 7 days"},
        {"command": "tasting", "description": "Free Demo Access - try Fun Zone free"},
        {"command": "refer", "description": "Side Hustle - earn 10% cash plus 7 days"},
        {"command": "birthday", "description": "Birthday shoutout setup"},
        {"command": "suggest", "description": "Suggest a course or topic"},
        {"command": "explainer", "description": "Watch explainer - every section before payment"},
        {"command": "freebies", "description": "My Freebies wallet - never expires"},
        {"command": "logbook", "description": "SIWES logbook, report, defence tools"},
        {"command": "practical", "description": "Practical report builder"},
        {"command": "human", "description": "Ask Emmanuel (human help)"},
        {"command": "complaint", "description": "Complaint - talk to Emmanuel direct"},
        {"command": "profile", "description": "Your student profile"}])
    for a in ADMIN_IDS:
        tg("setMyCommands", scope={"type": "chat", "chat_id": a}, commands=[
            {"command": "refinery", "description": "REFINERY - admin control room"},
            {"command": "admin", "description": "REFINERY - admin control room"},
            {"command": "stats", "description": "Stats and money at a glance"},
            {"command": "members", "description": "Members (tap, choose level)"},
            {"command": "expiring", "description": "Who expires soon (tap, choose days)"},
            {"command": "find", "description": "Find a person (tap, I will guide you)"},
            {"command": "grant", "description": "Give free access (tap, I will guide you)"},
            {"command": "revoke", "description": "Remove access (tap, I will guide you)"},
            {"command": "broadcast", "description": "Message active members (tap, I guide you)"},
            {"command": "announce", "description": "Message everyone (tap, I guide you)"},
            {"command": "export", "description": "Download members spreadsheet"},
            {"command": "backup", "description": "Download database backup"},
            {"command": "suggestions", "description": "Student suggestions (tap, choose period)"},
            {"command": "students", "description": "Students summary at a glance"},
            {"command": "exportstudents", "description": "Download full student database"},
            {"command": "start", "description": "Student view / welcome"}])
    tg("setMyCommands", scope={"type": "all_group_chats"}, commands=[
        {"command": "offers", "description": "See all offers in the bot chat"},
        {"command": "sidehustle", "description": "Side Hustle - earn 10% in the bot chat"},
        {"command": "tasting", "description": "Free Demo Access in the bot chat"},
        {"command": "funzone", "description": "Open Fun Zone in the bot chat"},
        {"command": "quiz", "description": "Start Daily Quiz in the bot chat"},
        {"command": "perks", "description": "See Fun Zone perks in the bot chat"},
        {"command": "help", "description": "Open help in the bot chat"},
        {"command": "explainer", "description": "Watch explainer in the bot chat"},
        {"command": "freebies", "description": "My Freebies wallet in the bot chat"},
        {"command": "start", "description": "Open the bot"}])
    tg("setMyName", name="PSB Tutorials Years 1-4")
    tg("setMyShortDescription", short_description=f"{BUSINESS}: PSB Years 1-4 audio, notes and Fun Zone. Study with advantage."[:120])
    tg("setMyDescription", description=("Welcome to PSB Tutorials for Years 1-4. Complete theory and practicals per level: audio, notes, video aids, community and materials channel. Fun Zone inside the bot is your practice arena: free demo first, then CBT, battles, AI Tutor, mock and viva on the Pass. Side Hustle earns 10%. Tap Start, we explain everything before you pay.")[:500])
    if PUBLIC_URL:
        tg("setWebhook", url=f"{PUBLIC_URL}/telegram", secret_token=TG_SECRET,
           allowed_updates=["message", "edited_message", "callback_query", "chat_member"])
    threading.Thread(target=scheduler, daemon=True).start()


setup()
