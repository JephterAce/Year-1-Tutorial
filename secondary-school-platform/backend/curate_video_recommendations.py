"""Curate YouTube video recommendations per Think Tank topic.

For every AI-drafted topic (Subject > Class > Topic) find one precisely
topic-matched teaching video in each duration band:
Short <=8 min, Medium 9-25 min, Long 26+ min.

Uses yt-dlp search (metadata only: title/channel/duration - no video
files are downloaded or hosted, free-plan safe). A video is accepted
only if its title shares meaningful words with the topic title; bands
with no good match stay empty (honest gaps, never invented links).

Output: video_recommendations.json beside this script. Resumable:
already-curated topics are skipped unless --force. Checkpointed after
every topic so an interrupted run loses nothing.

Usage: python3 curate_video_recommendations.py [--limit N] [--workers 4]
       [--subject slug] [--force]
"""
import argparse
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from video_lessons import BAND_ORDER, band_for_duration

BASE = Path(__file__).resolve().parent
OUT = BASE / "video_recommendations.json"
STOP = {"and", "the", "of", "to", "in", "for", "a", "an", "with", "on",
        "introduction", "intro", "basics", "basic"}
# Quality educational channels (bonus, not a whitelist).
GOOD_CHANNELS = (
    "khan academy", "freesciencelessons",
    "organic chemistry tutor", "professor dave", 
    "national geographic", "bbc", "byjus", "vedantu", "unacademy",
    "learncbse", "examrace", "waec", "jamb", "myschool", "passnownow",
    "tuteria", "school", "academy", "education", "learning", "tutor",
    "teacher", "classroom", "lessons", "study", "exam", "physics wallah",
    "mathantics", "numberphile", "veritasium",
    "minutephysics", "patrickjmt", "patrickjmt", "professor",
    "mr.", "miss", "dr.", "socratica", " Bozeman".strip().lower(),
)
BAD_TITLE = ("shorts", "#short", "music video", "official audio", "lyrics",
             "live stream", "livestream", "reaction", "prank", "comedy",
             "funny", "meme", "cartoon", "animated", "animation",
             "for kids", "kids", "children", "nursery", "rhyme",
             "gameplay", "trailer", "movie", "full movie", "asmr")
# Owner rule (2026-12-23): NO cartoon-like/animated videos at all, even
# for JSS. Proper teacher/lecture-style channels only.
BAD_CHANNELS = ("amoeba sisters", "crashcourse", "kurzgesagt", "ted-ed",
                "ted ed", "asapscience", "scienceclic", "scishow",
                "minutephysics", "3blue1brown", "extra credits",
                "oversimplified", "simple history", "infographics show",
                "bright side", "cocomelon", "peppa", "blippi",
                "pinkfong", "chuchu", "infobells", "kids", "cartoon",
                "fuseschool", "cognito", "miacademy", "business school 101",
                "animation", "animated", "doodle", "whiteboard animation")


def tokens(text):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
            if len(w) > 2 and w not in STOP}


def score(topic_title, subject, entry):
    title = entry.get("title") or ""
    channel = (entry.get("channel") or entry.get("uploader") or "")
    low = title.lower()
    if any(b in low for b in BAD_TITLE):
        return -1
    if any(b in channel.lower() for b in BAD_CHANNELS):
        return -1
    topic_tokens = tokens(topic_title)
    if not topic_tokens:
        return -1
    overlap = len(topic_tokens & tokens(title)) / len(topic_tokens)
    if overlap < 0.34:  # must be precisely topic-matched
        return -1
    value = overlap * 100
    if tokens(subject) & tokens(title):
        value += 8
    if any(g in channel.lower() for g in GOOD_CHANNELS):
        value += 15
    views = entry.get("view_count") or 0
    if views > 100_000:
        value += 6
    elif views > 10_000:
        value += 3
    return value


def search_topic(topic, results=14, query_suffix="lesson explained"):
    import yt_dlp
    query = (f"ytsearch{results}:{topic['title']} "
             f"{topic['subject']} {query_suffix}")
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True,
            "skip_download": True, "socket_timeout": 20, "retries": 1}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=False)
    entries = [e for e in (info or {}).get("entries", []) if e]
    best = {}
    used = set()
    scored = sorted(
        ((score(topic["title"], topic["subject"], e), e) for e in entries),
        key=lambda pair: pair[0], reverse=True)
    for value, entry in scored:
        if value < 0:
            continue
        band = band_for_duration(entry.get("duration"))
        video_id = entry.get("id")
        if not band or band in best or not video_id or video_id in used:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video_id):
            continue
        best[band] = {
            "video_id": video_id,
            "title": (entry.get("title") or "").strip()[:160],
            "channel": (entry.get("channel") or entry.get("uploader")
                        or "").strip()[:120],
            "duration_seconds": int(entry["duration"]),
            "url": f"https://www.youtube.com/watch?v={video_id}",
        }
        used.add(video_id)
        if len(best) == len(BAND_ORDER):
            break
    return best


def all_topics():
    topics = []
    for path in sorted((BASE / "ai_drafted_lessons").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for lesson in data["lessons"]:
            topics.append({"subject": data["subject"],
                           "subject_slug": data["subject_slug"],
                           "class_level": lesson["class_level"],
                           "topic_title": lesson["title"],
                           "title": lesson["title"]})
    return topics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--subject", default="")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--fill-gaps", action="store_true",
                        help="retry topics missing a band, deeper search")
    args = parser.parse_args()

    existing = {}
    if OUT.exists():
        data = json.loads(OUT.read_text(encoding="utf-8"))
        for entry in data.get("topics", []):
            existing[(entry["subject_slug"], entry["class_level"],
                      entry["topic_title"])] = entry
    topics = all_topics()
    if args.subject:
        topics = [t for t in topics if t["subject_slug"] == args.subject]
    if args.fill_gaps:
        todo = [t for t in topics
                if len(existing.get((t["subject_slug"], t["class_level"],
                                     t["topic_title"]), {})
                       .get("videos", {})) < len(BAND_ORDER)]
    else:
        todo = [t for t in topics if args.force or
                (t["subject_slug"], t["class_level"], t["topic_title"])
                not in existing]
    if args.limit:
        todo = todo[:args.limit]
    print(f"topics total={len(topics)} already={len(existing)} "
          f"todo={len(todo)}", flush=True)
    lock = threading.Lock()
    done = [0]

    def save():
        entries = sorted(existing.values(), key=lambda e: (
            e["subject_slug"], e["class_level"], e["topic_title"]))
        filled = {b: sum(1 for e in entries if b in e["videos"])
                  for b in BAND_ORDER}
        OUT.write_text(json.dumps({
            "label": "Curated YouTube recommendations; verified "
                     "title/channel/duration at curation time. "
                     "Missing bands are honest gaps.",
            "bands": {"short": "Short ≤8 min", "medium": "Medium 9–25 min",
                      "long": "Long 26+ min"},
            "counts": {"topics_curated": len(entries),
                       "topics_total": 1190, "filled": filled,
                       "filled_total": sum(filled.values()),
                       "slots_total": 3570},
            "topics": entries}, indent=1, ensure_ascii=False),
            encoding="utf-8")

    def work(topic):
        try:
            if args.fill_gaps:
                # Deeper rounds: several query phrasings (WAEC/JAMB and
                # class-level variants surface Nigerian teacher channels
                # the generic query misses); merge until bands are full.
                videos = {}
                for suffix in ("full lesson tutorial",
                               "WAEC JAMB lesson explained",
                               f"{topic['class_level']} lesson lecture",
                               "tutorial class notes"):
                    found = search_topic(topic, results=30,
                                         query_suffix=suffix)
                    for band, video in found.items():
                        videos.setdefault(band, video)
                    if len(videos) == len(BAND_ORDER):
                        break
                prior = existing.get((topic["subject_slug"],
                                      topic["class_level"],
                                      topic["topic_title"]), {})
                merged = dict(videos)
                merged.update(prior.get("videos", {}))  # keep first picks
                videos = merged
            else:
                videos = search_topic(topic)
        except Exception as exc:  # keep going; topic stays a gap to retry
            print(f"FAIL {topic['subject_slug']} {topic['class_level']} "
                  f"{topic['topic_title']}: {type(exc).__name__}", flush=True)
            return
        with lock:
            existing[(topic["subject_slug"], topic["class_level"],
                      topic["topic_title"])] = {
                "subject": topic["subject"],
                "subject_slug": topic["subject_slug"],
                "class_level": topic["class_level"],
                "topic_title": topic["topic_title"], "videos": videos}
            done[0] += 1
            save()
            if done[0] % 25 == 0:
                filled = sum(len(e["videos"]) for e in existing.values())
                print(f"done {done[0]}/{len(todo)} filled={filled}",
                      flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, todo))
    save()
    filled = {b: sum(1 for e in existing.values() if b in e["videos"])
              for b in BAND_ORDER}
    print(f"FINISH curated_topics={len(existing)} filled={filled} "
          f"total={sum(filled.values())}/3570", flush=True)


if __name__ == "__main__":
    main()
