"""Homepage perk board + teaching system. Plain terms, no big grammar.

Emmanuel: every perk visible on the homepage first interface for student,
parent and owner; teach and remind them from time to time by text,
instructional video and email; do not expect them to know; out of sight
is out of mind. Parents: the moment they arrive, tell them what perks
are available and guide them step by step (welcome tour first entry).

Video slots are honest: "video being prepared" with the full script text
ready for production. Nothing is faked as recorded or sent; reminders
are queued for the sender worker.
"""
from datetime import date

from tech_level import adapt_steps, clean_tech_level, guidance

TEACH_ME_LABEL = "Teach me"
VIDEO_BEING_PREPARED = ("Instructional video being prepared. "
                        "Read the steps below; they say the same thing.")
OUT_OF_SIGHT = ("Out of sight is out of mind, so we keep every perk "
                "here on your first page and remind you from time "
                "to time. You do not need to remember anything.")

# audience: student / parent / both. plain = one clear line, no
# ambiguous grammar. steps = teach-me steps. reminders = never-repeated
# scripts (each script id is used once per person, then the pool moves
# on; when the pool finishes it stays finished, never repeats).
PERKS = [
    {"id": "my_ai_twin", "audience": "both", "icon": "🪞",
     "title": "My AI Twin",
     "plain": "Your own face inside Think Tank. Free: not moving yet. "
              "Fun Zone: alive, moving and speaking. Parents: free "
              "and alive.",
     "href_student": "my-ai-twin.html", "href_parent": "parents.html#twin",
     "steps": ["Tap My AI Twin.",
               "Upload your own decent photo. Only you in the photo.",
               "Pick your style: exact and professional, or playful.",
               "Pick your voice. Tap play to hear each voice first.",
               "Your twin greets you. Fun Zone makes it move and speak. "
               "Parents get the live twin free."],
     "video_script": "Scene 1: a student uploads a clear photo. "
                     "Scene 2: the twin appears, neat and smiling. "
                     "Scene 3: free twin is not moving yet; Fun Zone "
                     "twin waves, gestures and says: You can do this. "
                     "Scene 4: a parent creates a free live twin. "
                     "Closing line: Meet yourself. Make your twin alive.",
     "reminders": [
         "Your twin is waiting for your photo. One clear photo, and "
         "you meet yourself inside Think Tank.",
         "Free twin is not moving yet. Fun Zone makes your twin "
         "alive: moving, gesturing, speaking your encouragement.",
         "Pick a voice for your twin today. Warm teacher, playful "
         "friend, calm coach, or energetic champion."]},
    {"id": "my_space", "audience": "student", "icon": "🏠",
     "title": "My Space",
     "plain": "Your own corner on the first page: your twin, streak, "
              "progress and settings.",
     "href_student": "/#mySpace", "href_parent": "parents.html",
     "steps": ["Open Think Tank. My Space is the first thing you see.",
               "See your name, class, streak and progress.",
               "Tap any button there to go straight to that perk."],
     "video_script": "Scene 1: phone opens Think Tank. Scene 2: My "
                     "Space first: twin, streak, progress. Scene 3: "
                     "one tap to every perk. Closing line: Everything "
                     "about you, first page, no searching.",
     "reminders": [
         "My Space is your first page. Your streak and progress are "
         "waiting there. Come and see how far you have come.",
         "One tap from My Space takes you to every perk. No "
         "searching, no confusion.",
         "Your settings live in My Space. Change your tech level "
         "there anytime."]},
    {"id": "fun_zone", "audience": "both", "icon": "🎮",
     "title": "Fun Zone — free taste every day",
     "plain": "Games that make revision sweet. Free taste daily; "
              "Fun Zone pass ₦1,999/week opens everything.",
     "href_student": "fun.html", "href_parent": "parents.html#pay",
     "steps": ["Tap Fun Zone.",
               "Take your free taste for today: quiz and battle.",
               "Win XP, badges and streaks.",
               "Fun Zone pass opens everything, plus your live twin."],
     "video_script": "Scene 1: tired student, long notes. Scene 2: "
                     "Fun Zone quiz, timer, correct answer, XP burst. "
                     "Scene 3: battle with a friend, badge won. "
                     "Closing line: Free taste every day. Fun Zone "
                     "₦1,999 a week opens it all.",
     "reminders": [
         "Your free Fun Zone taste for today is ready. Quiz, battle, "
         "XP. Come and collect it before the day ends.",
         "Streaks grow when you show up daily. Fun Zone makes "
         "showing up feel like play.",
         "Your twin comes alive inside Fun Zone. Free taste first, "
         "then decide."]},
    {"id": "side_hustle", "audience": "student", "icon": "₦",
     "title": "Side Hustle — earn 10%",
     "plain": "Share your link. Earn 10% of a friend's first payment, "
              "even if you are not subscribed.",
     "href_student": "side-hustle.html", "href_parent": "parents.html",
     "steps": ["Tap Side Hustle. Copy your share link.",
               "Send it to a friend who needs help in school.",
               "Friend pays first time. You earn 10% in your wallet.",
               "Request payout from ₦2,000."],
     "video_script": "Scene 1: student copies share link. Scene 2: "
                     "friend registers and pays. Scene 3: wallet shows "
                     "10% earned. Closing line: Help a friend learn. "
                     "Earn while you help.",
     "reminders": [
         "Your Side Hustle link can earn you 10%. Send it to one "
         "friend today.",
         "You earn even if you are not currently subscribed. Your "
         "wallet is open.",
         "₦2,000 is the smallest payout. Two friends paying can "
         "take you close."]},
    {"id": "refinery", "audience": "both", "icon": "⚗",
     "title": "Refinery — tech skills",
     "plain": "Learn Graphic Design, Data Analysis, Video Editing, "
              "Virtual Assistance or AI Automation. Basic ₦9,999, "
              "Advanced ₦24,999, Pro ₦49,999.",
     "href_student": "refinery.html", "href_parent": "parents.html#refinery",
     "steps": ["Tap Refinery. Pick one skill.",
               "Taste the free first Basic lesson.",
               "Basic is head knowledge, no certificate.",
               "Advanced and Pro give double certificate and community."],
     "video_script": "Scene 1: five skill doors open. Scene 2: free "
                     "Basic lesson plays. Scene 3: certificate arrives "
                     "by email. Closing line: School gives you grades. "
                     "Refinery gives you a skill that pays.",
     "reminders": [
         "Refinery free Basic lesson is open. Taste one tech skill "
         "today, pay nothing.",
         "Advanced and Pro students get double certificate: the "
         "provider's own, plus Think Tank's, sent to your email.",
         "Parents can learn Refinery tech skills too. Your child "
         "sees you learning; that is strong motivation."]},
    {"id": "parent_section", "audience": "both", "icon": "👨‍👩‍👧",
     "title": "Parent section and Parent Pay",
     "plain": "Student invites parent by email. Parent sees progress, "
              "free weekly report, and can pay directly for the child.",
     "href_student": "/#mySpace", "href_parent": "parents.html",
     "steps": ["Student: tap Invite my parent in My Space.",
               "Type parent name and email. Tap Invite.",
               "Tell your parent yourself: please check your email.",
               "Parent: tap the link, type the code. No password.",
               "Parent sees progress and can pay. Receipt to both."],
     "video_script": "Scene 1: student invites parent. Scene 2: "
                     "parent checks email, taps link, types code. "
                     "Scene 3: progress and free weekly report. "
                     "Scene 4: Parent Pay, receipt to both. Closing "
                     "line: Parents oversee progress. Effort is seen.",
     "reminders": [
         "Invite your parent from My Space. Then tell them: please "
         "check your email. Their encouragement will reach you here.",
         "Parents: your free deeper weekly report comes by email. "
         "Please check your email every week.",
         "Parent Pay goes straight to your child. Receipt comes to "
         "you and to your child. No stories."]},
    {"id": "notifications", "audience": "both", "icon": "🔔",
     "title": "Notifications",
     "plain": "The bell with the red number. Tap it to see your "
              "messages and updates.",
     "href_student": "my-ai-twin.html#notifications",
     "href_parent": "parents.html#notifications",
     "steps": ["Look for the bell. The red number is how many wait.",
               "Tap the bell. Read your messages.",
               "We also email you: you have a message, tap to open."],
     "video_script": "Scene 1: bell badge shows 3. Scene 2: tap, "
                     "messages open. Scene 3: email arrives, one tap "
                     "back. Closing line: The red number means "
                     "something good is waiting.",
     "reminders": [
         "Check your bell today. The red number shows messages "
         "waiting for you.",
         "We email you when a message arrives. One tap opens it. "
         "Please check your email.",
         "Encouragement from home lands in notifications. Do not "
         "let it sit unread."]},
    {"id": "write_admin", "audience": "parent", "icon": "✉",
     "title": "Write Admin",
     "plain": "Write to Emmanuel here. You do not need his email "
              "address. His reply comes back here and to your email.",
     "href_student": "/#help", "href_parent": "parents.html#write-admin",
     "steps": ["Tap Write Admin on your home screen.",
               "Write subject and message, plain and clear.",
               "Tap Send to Admin.",
               "Please check your email for the reply."],
     "video_script": "Scene 1: parent taps Write Admin. Scene 2: "
                     "writes a short message. Scene 3: reply arrives "
                     "by email. Closing line: Talk to us anytime. "
                     "We reply.",
     "reminders": [
         "Questions about your child? Write Admin is on your home "
         "screen. We reply to your email.",
         "You do not need any email address to reach us. Write "
         "Admin carries your message straight to Emmanuel.",
         "Tell us what your child needs. Write Admin, plain words, "
         "we will answer."]},
    {"id": "test_driller", "audience": "both", "icon": "📝",
     "title": "TEST DRILLER",
     "plain": "Timed exam practice, ₦4,999/week per exam. Original "
              "exam-style questions, not copied past questions.",
     "href_student": "test-centre.html", "href_parent": "parents.html#pay",
     "steps": ["Tap TEST DRILLER. Pick your exam: WAEC, JAMB, NECO.",
               "Answer under time, like the real hall.",
               "See your score and where to improve."],
     "video_script": "Scene 1: exam hall nerves. Scene 2: timed "
                     "practice at home. Scene 3: score improves week "
                     "by week. Closing line: Practise the hall before "
                     "the hall.",
     "reminders": [
         "Exam day should not be your first timed practice. TEST "
         "DRILLER is ready when you are.",
         "Thirty focused minutes in TEST DRILLER beats three hours "
         "of fear. Start one session.",
         "Parents: TEST DRILLER shows you real readiness, not "
         "guesswork."]},
    {"id": "search_bank", "audience": "student", "icon": "🔎",
     "title": "Search Bank",
     "plain": "Type any topic. Find the lesson, notes and questions "
              "for it, fast.",
     "href_student": "search.html", "href_parent": "parents.html",
     "steps": ["Tap Search Bank.",
               "Type the topic that is worrying you.",
               "Tap the result. Learn it step by step."],
     "video_script": "Scene 1: student types a hard topic. Scene 2: "
                     "lesson, notes and questions appear. Scene 3: "
                     "understanding clicks. Closing line: Type it. "
                     "Find it. Understand it.",
     "reminders": [
         "One topic worrying you? Search Bank finds its lesson in "
         "seconds.",
         "Do not carry confusion to the exam hall. Search the "
         "topic, learn it today.",
         "Search Bank also finds practice questions for your "
         "topic. Try one search now."]},
    {"id": "updates", "audience": "both", "icon": "🗞",
     "title": "Latest School Updates",
     "plain": "JAMB, WAEC, NECO and school news from official "
              "sources, checked daily.",
     "href_student": "updates.html", "href_parent": "parents.html",
     "steps": ["Tap Latest School Updates.",
               "Read today's official news.",
               "Share true news. Ignore rumours."],
     "video_script": "Scene 1: rumours flying in a group chat. "
                     "Scene 2: official update opens. Scene 3: family "
                     "plans with facts. Closing line: True news, "
                     "checked daily.",
     "reminders": [
         "Check Latest School Updates today. Official JAMB and "
         "WAEC news, no rumours.",
         "Dates move. Fees change. Updates keeps your family "
         "ahead.",
         "Before you forward that group-chat news, check Updates "
         "first."]},
    {"id": "suggestions", "audience": "both", "icon": "💡",
     "title": "Suggestions",
     "plain": "Tell us what to build next. Strong ideas shape Think "
              "Tank.",
     "href_student": "/#help", "href_parent": "parents.html#write-admin",
     "steps": ["Tap Suggestions, or Write Admin for parents.",
               "Write the topic, skill or help you need.",
               "We read every one. Strong ideas get built."],
     "video_script": "Scene 1: student writes an idea. Scene 2: "
                     "idea becomes a new feature. Scene 3: student "
                     "smiles using it. Closing line: Your voice "
                     "builds this place.",
     "reminders": [
         "What should we build next for you? Send one suggestion "
         "today.",
         "Missing topic? Tell us in Suggestions. That is how "
         "Think Tank grows.",
         "Parents: your suggestion through Write Admin reaches "
         "Emmanuel directly."]},
    {"id": "my_freebies", "audience": "student", "icon": "🎁",
     "title": "My Freebies — never expire",
     "plain": "Free gifts Think Tank adds for you automatically "
              "after payment. They sit in your wallet and never "
              "expire.",
     "href_student": "my-freebies.html", "href_parent": "parents.html",
     "steps": ["Tap My Freebies on your first page.",
               "See what is unused. It never expires.",
               "Tap Use when you are ready.",
               "We announce every freebie more than once and "
               "remind you while it is unused, so it never hides."],
     "video_script": "Scene 1: payment verified, gift lands in My "
                     "Freebies by itself. Scene 2: wallet on first "
                     "page, unused gifts shining. Scene 3: student "
                     "taps Use weeks later, still valid. Closing "
                     "line: Your freebies never expire.",
     "reminders": [
         "Check My Freebies today. Anything unused there never "
         "expires, but using it now helps you now.",
         "A freebie was added for you automatically. It sits in "
         "My Freebies on your first page. We will keep reminding "
         "you until you use it.",
         "Out of sight is out of mind, so My Freebies stays on "
         "your first page. Tap it and see what is waiting."]},
    {"id": "tech_level", "audience": "both", "icon": "🧭",
     "title": "Tech level setting",
     "plain": "Beginner, Intermediate or Expert. We guide you that "
              "way, always in plain terms.",
     "href_student": "/#profile", "href_parent": "parents.html#tech-level",
     "steps": ["Answer: How well do you understand tech?",
               "Beginner: step by step, plain and slow.",
               "Intermediate: plain words, fewer steps.",
               "Expert: still plain words, no big grammar.",
               "Change it anytime in settings."],
     "video_script": "Scene 1: three choices appear. Scene 2: "
                     "Beginner gets every step. Scene 3: Expert gets "
                     "short plain guidance. Closing line: Your pace. "
                     "Your words. No shame.",
     "reminders": [
         "Is our guidance too fast or too slow? Change your tech "
         "level in settings. Beginner, Intermediate or Expert.",
         "Beginner is not shame. It means we guide you step by "
         "step, plain and slow.",
         "Even Expert gets plain terms here. No big grammar for "
         "anybody."]},
]

PERK_BY_ID = {p["id"]: p for p in PERKS}

# Parent welcome tour: the moment parents arrive, tell them every perk
# available to them and guide them step by step. Order is the order a
# parent meets them on the home screen.
PARENT_WELCOME_TOUR = [
    {"perk": "parent_section", "title": "Welcome, parent",
     "say": "Welcome, parent, to Think Tank. This page shows your child's "
            "progress, plain and clear. No password. Just your code. "
            "We will show you everything available to you, step by "
            "step. Tap Next."},
    {"perk": "my_ai_twin", "title": "Your FREE live AI Twin",
     "say": "Children pay Fun Zone for a live twin. Yours is free "
            "and alive, to encourage you. Use your best photo: face "
            "the camera, good light, only you in the photo. Pick "
            "style and voice. Your twin will greet you and speak "
            "your encouragement to your child."},
    {"perk": "parent_section", "title": "Progress and free weekly report",
     "say": "See your child's streak, XP, level and weak areas here. "
            "Your deeper weekly report is free and comes to your "
            "email every week. Please check your email."},
    {"perk": "parent_section", "title": "Parent Pay",
     "say": "You can pay Fun Zone ₦1,999 a week or All-Access "
            "₦3,999 a week directly for your child, or gift one "
            "month. Access goes straight to your child. Receipt "
            "comes to you and to your child. No stories."},
    {"perk": "notifications", "title": "Chat your child + bell",
     "say": "Chat only your own child here. Nobody else sees it. "
            "Kind words build champions. The bell with the red "
            "number shows messages waiting; tap it to read. We "
            "also email you: you have a message, tap to open. "
            "Please check your email."},
    {"perk": "write_admin", "title": "Write Admin",
     "say": "Write to Emmanuel here anytime. You do not need his "
            "email address. His reply comes back here and to your "
            "email."},
    {"perk": "refinery", "title": "Refinery tech skills for you",
     "say": "You can learn tech skills yourself: Graphic Design, "
            "Data Analysis, Video Editing, Virtual Assistance, AI "
            "Automation. Basic ₦9,999, Advanced ₦24,999, Pro "
            "₦49,999. Your child sees you learning. That is strong "
            "motivation."},
    {"perk": "tech_level", "title": "Your tech level",
     "say": "Tell us: how well do you understand tech? Beginner, "
            "Intermediate or Expert. Beginner gets every step, plain "
            "and slow. Expert still gets plain terms. Change it "
            "anytime. That is everything. Welcome home."},
]

STUDENT_TOUR = [
    {"perk": "my_space", "title": "Welcome. This is your first page",
     "say": "Welcome. Everything available to you sits here. "
            "My Space first: your twin, streak and progress. "
            "Tap Next. Short tour, about 2 minutes."},
    {"perk": "my_ai_twin", "title": "My AI Twin",
     "say": "Upload your own decent photo. Pick style and voice. "
            "Free twin is not moving yet. Fun Zone makes it alive, "
            "moving and speaking."},
    {"perk": "fun_zone", "title": "Fun Zone + TEST DRILLER",
     "say": "Fun Zone: free taste every day, quiz and battle. "
            "Pass is ₦1,999 a week. TEST DRILLER: timed exam "
            "practice, ₦4,999 a week per exam."},
    {"perk": "side_hustle", "title": "Side Hustle + My Freebies + Refinery",
     "say": "Side Hustle: share your link, earn 10% of a friend's "
            "first payment. My Freebies: gifts added automatically "
            "after payment, announced more than once, never expire. "
            "Refinery: learn a tech skill, free Basic taste first."},
    {"perk": "parent_section", "title": "Invite your parent",
     "say": "Invite your parent from My Space. Then tell them: "
            "please check your email. They see your progress and "
            "can pay directly for you."},
    {"perk": "notifications", "title": "Notifications bell",
     "say": "The bell with the red number shows messages waiting, "
            "including encouragement from home. Tap it to read. "
            "We also email you: tap to open."},
    {"perk": "search_bank", "title": "Search, Updates, Suggestions",
     "say": "Search Bank finds any topic fast. Updates brings "
            "true JAMB and WAEC news. Suggestions: tell us what "
            "to build next."},
    {"perk": "tech_level", "title": "Your tech level",
     "say": "Beginner, Intermediate or Expert. We guide you that "
            "way, always plain terms. Change anytime. That is "
            "everything. Welcome home."},
]


class PerkError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def perks_for(audience):
    if audience not in ("student", "parent"):
        raise PerkError("invalid_audience",
                        "Pick student or parent.")
    return [p for p in PERKS if p["audience"] in (audience, "both")]


def perk_payload(perk, audience, level):
    return {
        "id": perk["id"], "icon": perk["icon"], "title": perk["title"],
        "plain": perk["plain"],
        "href": perk["href_parent" if audience == "parent"
                     else "href_student"],
        "tap_label": "Tap to use",
        "teach_steps": adapt_steps(perk["steps"], level),
        "video": {"status": "being_prepared",
                  "note": VIDEO_BEING_PREPARED,
                  "script": perk["video_script"]},
    }


def daily_reminder(audience, level, on=None, used_script_ids=()):
    """Rotating daily perk card. Never repeats a script for a person:
    used ids are skipped; pool finished -> honest finished note."""
    on = on or date.today()
    pool = []
    for perk in perks_for(audience):
        for i, text in enumerate(perk["reminders"]):
            pool.append({"script_id": f"{perk['id']}:{i}",
                         "perk_id": perk["id"],
                         "title": perk["title"], "text": text,
                         "href": perk["href_parent"
                                      if audience == "parent"
                                      else "href_student"]})
    fresh = [s for s in pool if s["script_id"] not in set(used_script_ids)]
    if not fresh:
        return {"finished": True,
                "text": "You have heard every perk reminder. Every "
                        "perk still sits on your first page. Tap "
                        "Teach me anytime to hear it again.",
                "date": on.isoformat()}
    pick = fresh[on.toordinal() % len(fresh)]
    return dict(pick, finished=False, date=on.isoformat(),
                note="One perk reminder a day. We teach, we remind. "
                     "Out of sight is out of mind.")


def tour_payload(audience, level):
    steps = PARENT_WELCOME_TOUR if audience == "parent" else STUDENT_TOUR
    level = clean_tech_level(level)
    out = []
    for i, s in enumerate(steps, 1):
        say = s["say"]
        if level == "beginner":
            say = (f"Step {i} of {len(steps)}. " + say +
                   " Take your time. One tap at a time.")
        out.append({"step": i, "of": len(steps), "perk": s["perk"],
                    "title": s["title"], "say": say})
    return {"audience": audience, "tech_level": level,
            "guidance": guidance(level), "steps": out,
            "teach_me_label": TEACH_ME_LABEL,
            "compulsory": True, "can_skip": False,
            "max_steps": 8, "about_minutes": 2,
            "instruction": "Short tour, about 2 minutes. Tap Next, "
                           "Next, Next till the end. You cannot "
                           "skip it. After, tap Teach me anytime "
                           "to see it again.",
            "first_entry_note": (
                "Parents: this welcome tour is compulsory the "
                "first time you arrive. Tap Next till the end. "
                "After, tap Teach me anytime to see it again."
                if audience == "parent" else
                "This tour is compulsory the first time you "
                "arrive. Tap Next till the end. After, tap "
                "Teach me anytime to see it again.")}


def board(audience, level="beginner", on=None, used_script_ids=(),
          tour_state=None, unread_count=None):
    level = clean_tech_level(level)
    perks = [perk_payload(p, audience, level) for p in perks_for(audience)]
    if unread_count is not None:
        for p in perks:
            if p["id"] == "notifications":
                p["unread_count"] = int(unread_count)
                p["badge"] = str(int(unread_count))
    return {
        "audience": audience, "tech_level": level,
        "guidance": guidance(level),
        "heading": ("Everything available to you, parent. "
                    "All on this first page."
                    if audience == "parent" else
                    "Everything available to you. "
                    "All on this first page."),
        "note": OUT_OF_SIGHT,
        "perks": perks,
        "daily_reminder": daily_reminder(audience, level, on,
                                          used_script_ids),
        "tour": tour_payload(audience, level),
        "tour_state": tour_state or {"completed": False,
                                     "show_first_entry": True,
                                     "replay_count": 0},
        "teach_me_label": TEACH_ME_LABEL,
    }


# --- storage (migration 050; best-effort before it is applied) ---

def _table(conn, name):
    try:
        r = conn.execute("SELECT to_regclass(%s) AS t",
                         ("public." + name,)).fetchone()
        return bool(r and r.get("t"))
    except Exception:
        return False


def tour_state(conn, actor_type, actor_key):
    if not _table(conn, "perk_tour_progress"):
        return {"completed": False, "show_first_entry": True,
                "replay_count": 0, "available": False}
    row = conn.execute(
        "SELECT completed_at, replay_count FROM perk_tour_progress "
        "WHERE actor_type=%s AND actor_key=%s",
        (actor_type, str(actor_key))).fetchone()
    if not row:
        return {"completed": False, "show_first_entry": True,
                "replay_count": 0, "available": True}
    done = bool(row.get("completed_at"))
    return {"completed": done, "show_first_entry": not done,
            "replay_count": int(row.get("replay_count") or 0),
            "available": True}


def complete_tour(conn, actor_type, actor_key, replay=False):
    if not _table(conn, "perk_tour_progress"):
        return {"completed": True, "stored": False,
                "message": "Tour finished. Well done. Tap Teach me "
                           "anytime to see it again."}
    conn.execute(
        """INSERT INTO perk_tour_progress(actor_type,actor_key,
             completed_at,replay_count)
           VALUES(%s,%s,now(),%s)
           ON CONFLICT(actor_type,actor_key) DO UPDATE SET
             completed_at=now(),
             replay_count=perk_tour_progress.replay_count+%s,
             updated_at=now()""",
        (actor_type, str(actor_key), 1 if replay else 0,
         1 if replay else 0))
    return {"completed": True, "stored": True,
            "message": "Tour finished. Well done. Tap Teach me "
                       "anytime to see it again."}


def record_tap(conn, actor_type, actor_key, perk_id):
    if perk_id not in PERK_BY_ID:
        raise PerkError("unknown_perk", "That perk is not on the board.")
    if not _table(conn, "perk_taps"):
        return {"perk_id": perk_id, "stored": False}
    conn.execute(
        """INSERT INTO perk_taps(actor_type,actor_key,perk_id,taps)
           VALUES(%s,%s,%s,1)
           ON CONFLICT(actor_type,actor_key,perk_id) DO UPDATE SET
             taps=perk_taps.taps+1, last_tap_at=now()""",
        (actor_type, str(actor_key), perk_id))
    return {"perk_id": perk_id, "stored": True,
            "href": PERK_BY_ID[perk_id]["href_parent"
                                         if actor_type == "parent"
                                         else "href_student"]}


def used_scripts(conn, actor_type, actor_key):
    if not _table(conn, "perk_reminder_history"):
        return []
    rows = conn.execute(
        "SELECT script_id FROM perk_reminder_history "
        "WHERE actor_type=%s AND actor_key=%s",
        (actor_type, str(actor_key))).fetchall()
    return [r["script_id"] for r in rows or []]


def queue_daily_reminder(conn, actor_type, actor_key, email, level,
                         on=None):
    """Queue today's reminder as notification + email. Never repeats
    a script for this person. Honest: queued, sender worker delivers."""
    on = on or date.today()
    used = used_scripts(conn, actor_type, actor_key)
    pick = daily_reminder(actor_type, level, on, used)
    if pick.get("finished") or not _table(conn, "perk_reminder_queue"):
        return {"queued": 0, "reminder": pick, "stored": False}
    queued = 0
    for channel in ("notification", "email"):
        if channel == "email" and not email:
            continue
        cur = conn.execute(
            """INSERT INTO perk_reminder_queue(actor_type,actor_key,
                 to_email,perk_id,script_id,channel,title,body,
                 scheduled_for)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(actor_type,actor_key,channel,scheduled_for)
               DO NOTHING RETURNING id""",
            (actor_type, str(actor_key), email, pick["perk_id"],
             pick["script_id"], channel,
             "Think Tank perk reminder: " + pick["title"],
             pick["text"] + " Tap to open: " + pick["href"], on))
        if cur.fetchone():
            queued += 1
    if queued:
        conn.execute(
            """INSERT INTO perk_reminder_history(actor_type,actor_key,
                 script_id) VALUES(%s,%s,%s)
               ON CONFLICT DO NOTHING""",
            (actor_type, str(actor_key), pick["script_id"]))
    return {"queued": queued, "reminder": pick, "stored": True,
            "note": "Queued for notification and email. Please check "
                    "your email."}
