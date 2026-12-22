"""Video teaching aids: external embeds only (free-plan safe).

Normal audio includes 1 explanatory video per topic; Podcast includes
2-3. Video files are NEVER hosted in Render/Neon/repo: the admin pastes
a YouTube (unlisted) or Vimeo link per slot and students get a lazy,
poster-first embed (data-light: poster only until tapped).
"""
import re
from urllib.parse import parse_qs, urlparse

VIDEO_SLOTS = {"normal": 1, "podcast": 3}  # podcast: up to 3, min target 2
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_VIMEO_ID = re.compile(r"^\d{6,12}$")


class VideoLessonError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def parse_video_url(url):
    """Validate a YouTube/Vimeo link; return provider/id/embed/poster.

    Only youtube.com, youtu.be, youtube-nocookie.com and vimeo.com hosts
    are accepted, so an admin cannot embed an arbitrary site. Embeds use
    youtube-nocookie and Vimeo dnt=1 for student privacy.
    """
    raw = str(url or "").strip()
    if not raw or len(raw) > 500:
        raise VideoLessonError("invalid_video_url",
                               "Paste a YouTube or Vimeo video link.")
    parsed = urlparse(raw if "://" in raw else "https://" + raw)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host in ("youtube.com", "m.youtube.com", "youtube-nocookie.com",
                "youtu.be"):
        if host == "youtu.be":
            video_id = parsed.path.strip("/").split("/")[0]
        elif parsed.path.startswith(("/embed/", "/shorts/", "/live/")):
            video_id = parsed.path.split("/")[2]
        else:
            video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        if not _YT_ID.match(video_id or ""):
            raise VideoLessonError("invalid_video_url",
                                   "That YouTube link has no valid video id.")
        return {"provider": "youtube", "video_id": video_id,
                "embed_url": f"https://www.youtube-nocookie.com/embed/{video_id}?rel=0&modestbranding=1&iv_load_policy=3",
                "poster_url": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                "watch_url": f"https://www.youtube.com/watch?v={video_id}"}
    if host in ("vimeo.com", "player.vimeo.com"):
        parts = [p for p in parsed.path.split("/") if p]
        video_id = parts[-1] if parts else ""
        if not _VIMEO_ID.match(video_id):
            raise VideoLessonError("invalid_video_url",
                                   "That Vimeo link has no valid video id.")
        return {"provider": "vimeo", "video_id": video_id,
                "embed_url": f"https://player.vimeo.com/video/{video_id}?dnt=1&download=0&title=0&byline=0&portrait=0",
                "poster_url": None,
                "watch_url": f"https://vimeo.com/{video_id}"}
    raise VideoLessonError(
        "unsupported_video_provider",
        "Use a YouTube (unlisted is fine) or Vimeo link - video files are "
        "not hosted on Think Tank, to keep the free plan light.")


def validate_slot(style, slot_index):
    if style not in VIDEO_SLOTS:
        raise VideoLessonError("invalid_audio_style",
                               "Choose Normal or Podcast style.")
    try:
        index = int(slot_index)
    except (TypeError, ValueError):
        raise VideoLessonError("invalid_video_slot", "Video slot must be a number.")
    if not 1 <= index <= VIDEO_SLOTS[style]:
        raise VideoLessonError(
            "invalid_video_slot",
            f"{style.title()} allows {VIDEO_SLOTS[style]} video(s) per topic "
            f"(slots 1-{VIDEO_SLOTS[style]}).")
    return index


def public_video(row):
    return {"audio_style": row["audio_style"], "slot_index": row["slot_index"],
            "provider": row["provider"], "title": row.get("title") or
            f"Video {row['slot_index']}", "embed_url": row["embed_url"],
            "poster_url": row.get("poster_url"), "status": row["status"]}


def build_podcast_notes(record):
    """On-site transcript + notes, chapters, mnemonics, exam traps.

    Built from the podcast script itself (no extra cost): chapters are
    estimated by word position at 140 wpm, exam traps are the script's
    Q&A lines, mnemonic is first-letters of key signposts in the script.
    """
    script = (record or {}).get("script") or ""
    lines = [ln.strip() for ln in script.splitlines() if ln.strip()]
    total_words = max(1, sum(len(ln.split()) for ln in lines))
    chapters, seen = [], 0
    markers = ("basic", "advanced", "pro level", "question", "faq",
               "exam trap", "recap", "key terms")
    for ln in lines:
        low = ln.lower()
        if any(m in low for m in markers) and len(chapters) < 12:
            label = re.sub(r"^(host \d|teacher):\s*", "", ln, flags=re.I)[:70]
            chapters.append({"at_seconds": int(seen / 140 * 60),
                             "label": label})
        seen += len(ln.split())
    traps = [re.sub(r"^(host \d|teacher):\s*", "", ln, flags=re.I)
             for ln in lines if "?" in ln][:10]
    signposts = [c["label"].split(":")[0] for c in chapters[:6]]
    mnemonic = "".join(w[0].upper() for w in
                       " ".join(signposts).split() if w[:1].isalpha())[:10]
    notes = "\n".join([
        f"Think Tank Podcast notes - {record.get('topic_title','Topic')}",
        f"{record.get('class_level','')} {record.get('subject','')}",
        "AI-drafted, unofficial, not NERDC-authorised. Teacher review required.",
        "", "CHAPTERS"] +
        [f"{c['at_seconds']//60:02d}:{c['at_seconds']%60:02d} {c['label']}"
         for c in chapters] +
        ["", "MEMORY TRICK", mnemonic or "Say the chapter titles in order.",
         "", "EXAM TRAPS / Q&A"] + traps +
        ["", "FULL TRANSCRIPT", script])
    return {"transcript": script, "notes": notes, "chapters": chapters,
            "exam_traps": traps, "mnemonic": mnemonic,
            "estimated_minutes": round(total_words / 140, 1)}
