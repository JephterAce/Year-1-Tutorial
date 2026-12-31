"""Floating help bot: answers from site content/help, suggests topics.

Deterministic, no AI deciding payments. Prices are the exact approved
prices. Unknown questions escalate to the suggestion system.
"""
import re

HELP = [
    (r"combo|weekend catch|two subjects|waec.jamb ready|brain gym|parent.*duo|surprise pick|smart pick|swap",
     "Combo offers: pick your class first, pick subject(s), then pick "
     "topics yourself, smart pick from weak areas, or surprise pick. "
     "Change 1-2 topics before you start. Weekend Catch-Up ₦2,999, "
     "Two Subjects One Plan ₦9,999, WAEC/JAMB Ready ₦19,999, Holiday "
     "Brain Gym ₦7,999, Parent + Child Duo ₦24,999. Freebies land in "
     "My Freebies automatically, we remind you again and again, dem "
     "never expire. Tap Combo offers on your first page."),
    (r"freebie|my freebies|free gift|gift wallet|unused",
     "My Freebies is your wallet on the first page. Freebies are "
     "added automatically after a verified payment, we announce "
     "them more than once and remind you while they are unused, "
     "and they never expire. Tap My Freebies, see what is waiting, "
     "tap Use when you are ready. Reminders stop once you use one."),
    (r"perk|teach me|tour|show me everything|what can i do|guide me|first page|homepage",
     "Everything available to you sits on your first page, so "
     "nothing hides. Tap Teach me and I guide you step by step: "
     "My AI Twin, My Space, Fun Zone free taste, Side Hustle, "
     "Refinery, parent section, notifications bell, TEST DRILLER, "
     "Search Bank, Updates, Suggestions and your tech level. "
     "Parents get a welcome tour the moment they arrive, plus "
     "Write Admin and Parent Pay. One perk reminder comes daily "
     "by notification and email. Please check your email."),
    (r"search bank|find.*topic|search",
     "Search Bank: type any topic and find its lesson, notes and "
     "practice questions fast. It sits on your first page perk "
     "board. Tap Search Bank, type the topic worrying you, tap "
     "the result."),
    (r"update|jamb news|waec news|school news",
     "Latest School Updates: JAMB, WAEC, NECO and school news "
     "from official sources, checked daily. It sits on your "
     "first page perk board. Read true news, ignore rumours."),
    (r"tech level|beginner|intermediate|expert|too fast|too slow",
     "Your tech level is Beginner, Intermediate or Expert. "
     "Beginner: step by step, plain and slow. Intermediate: "
     "plain words, fewer steps. Expert: still plain terms, no "
     "big grammar. Change it anytime in settings, on your "
     "first page perk board."),
    (r"notification|bell|red number|message.*waiting",
     "The bell with the red number shows messages waiting. Tap "
     "the bell to read them. We also email you: you have a "
     "message, tap to open. Please check your email."),
    (r"refinery|tech skill|graphic design|data analysis|video editing|virtual assistant|ai automation",
     "Refinery is where Think Tank students learn tech skills: Graphic Design, Data Analysis, Video Editing, Virtual Assistance and AI Automation, in Basic, Advanced and Pro levels. Open Refinery from the menu, taste the free Basic lessons, then pick your plan. Advanced and Pro include the community and double certificate."),
    (r"my status|my access|expired|when does.*end|my links|join link",
     "Tap Account to see your access and expiry, then Modules for your topics. If access ended, renew from the topic or service page and your days add on top."),
    (r"parent|report|progress|write admin|gift",
     "Invite your parent from My Space: type their name and email, tap "
     "Invite, then tell them yourself: please check your email. They tap "
     "the link, type the code, no password. Parents see your progress, "
     "get a free deeper weekly report by email, encourage you, pay Fun "
     "Zone NGN 1,999/week or All-Access NGN 3,999/week directly for you "
     "with receipt to both of you, gift one month, learn Refinery tech "
     "skills themselves, and Write Admin without seeing Emmanuel's "
     "email. You can cancel parent access anytime."),
    (r"price|cost|pay|how much|naira|₦",
     "Here are the exact prices, champion: Normal audio ₦999 per topic "
     "(with Short video), Podcast ₦1,999 per topic (Short, Medium and Long "
     "videos), Fun Zone ₦1,999 per week per service, All-Access ₦3,999 per "
     "week for Study Partners and Exam Plan, each examination practice "
     "₦4,999 per week. Refinery tech skills one-time per skill: Basic "
     "₦9,999, Advanced ₦24,999, Pro ₦49,999 best value. You only pay "
     "for what you choose, no wahala."),
    (r"podcast|normal audio|audio|listen",
     "Normal audio is one calm teacher explaining the topic step by step, "
     "₦999 per topic with the Short video. Podcast is two hosts teaching "
     "from basic to pro with questions and answers, ₦1,999 per topic with "
     "Short, Medium and Long videos. Both play inside Think Tank after "
     "payment, stream only."),
    (r"my AI twin|live avatar|my face|my photo|avatar voice|speaking avatar",
     "My AI Twin is your own face inside Think Tank. Upload your own "
     "decent photo, pick exact-professional or playful style, pick "
     "your voice. Free plan: your twin is not moving yet, silent. Fun Zone from "
     "NGN 1,999/week: it moves, gestures and speaks -- greeting you, "
     "celebrating your streak, encouraging you. Parents oversee your "
     "progress with a code you share. Private by default, delete "
     "anytime. Open My AI Twin and meet yourself."),
    (r"fun zone|game|battle|streak|leaderboard",
     "Fun Zone na where learning turn play: daily challenges, battles, "
     "streaks, badges, leaderboards and your My AI Twin avatar moving " "and speaking, ₦1,999 per week per service. "
     "Open Fun Zone from the menu and start with today's challenge."),
    (r"exam|jamb|waec|bece|neco|test driller|practice",
     "TEST DRILLER is your exam practice ground: original exam-style "
     "questions, not copied past questions, for JAMB, WAEC, BECE, NECO and "
     "more, ₦4,999 per week for each examination. Open TEST DRILLER and "
     "pick your exam to begin."),
    (r"register|sign up|account|login|sign in|password",
     "Welcome! Tap Account, create your account with your class, verify "
     "your email, and you are in. If you forget your password, use the "
     "reset link on the account page and check your inbox and spam folder."),
    (r"suggest|request|add.*topic|missing",
     "Your idea fit change everything. Tap Suggest at the top, tell us the "
     "course, topic, practical or exam help you need, and the strongest "
     "student ideas shape what we build next."),
    (r"offline|data|download|low data",
     "Think Tank is built light for Nigerian data: pages load fast, audio "
     "and video stream inside the site after payment, and low-data mode "
     "keeps things lean. Downloads are off so your paid content stays safe."),
    (r"video|watch|youtube",
     "Every topic carries Short, Medium and Long video recommendations from "
     "real teachers. Normal unlocks the Short video; Podcast unlocks all "
     "three, so you fit watch, listen and read the same topic."),
    (r"note|lesson|read|study|topic|subject|class",
     "Open Modules, pick your class and subject, then choose your topic. "
     "Each topic has lesson notes, practice questions, audio and video "
     "recommendations grouped neatly for you."),
]


def answer(question):
    q = (question or "").strip()[:500]
    if len(q) < 2:
        return {"reply": "Ask me anything, champion. Which topic dey "
                "confuse you, or wetin you wan find for Think Tank?",
                "topics": [], "escalate": False}
    topics = []
    try:
        from search_bank import search_bank
        result = search_bank(q)
        seen = set()
        for item in (result.get("exact") or []) + (result.get("related") or []):
            key = (item.get("title"), item.get("class_level"))
            if key in seen or item.get("kind") == "question":
                continue
            seen.add(key)
            topics.append({"title": item.get("title"),
                           "subject": item.get("subject"),
                           "class_level": item.get("class_level"),
                           "url": item.get("url") or "/modules"})
            if len(topics) >= 5:
                break
    except Exception:
        topics = []
    for pattern, reply in HELP:
        if re.search(pattern, q, re.I):
            return {"reply": reply, "topics": [], "escalate": False}
    if topics:
        return {"reply": "I don find am for you, champion. These topics "
                "match wetin you ask. Tap one and make e clear for your "
                "head well well. Still stuck? Suggest am and we go build "
                "more help around am.",
                "topics": topics, "escalate": False}
    return {"reply": "Good question, champion. I never get that one yet, "
            "but no wahala: send am as a suggestion and our team go look "
            "into am. Your question fit help plenty other students too.",
            "topics": [], "escalate": True}
