"""Video recommendations: external embeds only (free-plan safe).

Per topic, neatly grouped Subject > Class > Topic, three duration bands
(like the PSB Telegram project): Short (<=8 min), Medium (9-25 min),
Long (26+ min). Normal purchase unlocks Short; Podcast purchase unlocks
Short + Medium + Long. Video files are NEVER hosted in Render/Neon/repo:
curated YouTube/Vimeo links only, lazy poster-first embed (data-light:
poster only until tapped). Curated links live in
video_recommendations.json (verified title/channel/duration, honest
gaps) and admin DB slots (topic_video_slots) override them per band.
"""
import re
from urllib.parse import parse_qs, urlparse

VIDEO_SLOTS = {"normal": 1, "podcast": 3}  # legacy slot limits
# Duration bands (seconds): Short <=8m, Medium 9-25m, Long 26m+.
VIDEO_BANDS = {
    "short": {"label": "Short", "range_label": "≤8 min", "slot_index": 1,
              "min_seconds": 0, "max_seconds": 8 * 60},
    "medium": {"label": "Medium", "range_label": "9–25 min", "slot_index": 2,
               "min_seconds": 9 * 60, "max_seconds": 25 * 60 + 59},
    "long": {"label": "Long", "range_label": "26+ min", "slot_index": 3,
             "min_seconds": 26 * 60, "max_seconds": None},
}
BAND_ORDER = ("short", "medium", "long")
SLOT_TO_BAND = {v["slot_index"]: k for k, v in VIDEO_BANDS.items()}
# Upsell gate: Normal -> Short only; Podcast -> all three bands.
STYLE_UNLOCKED_BANDS = {"normal": ("short",),
                        "podcast": ("short", "medium", "long")}


def band_for_duration(duration_seconds):
    """Band key for a verified duration, or None if unknown/invalid."""
    try:
        seconds = int(duration_seconds)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    if seconds <= VIDEO_BANDS["short"]["max_seconds"]:
        return "short"
    if seconds < VIDEO_BANDS["long"]["min_seconds"]:
        return "medium"
    return "long"


def unlocked_bands(owned_styles):
    bands = []
    for style in owned_styles or ():
        for band in STYLE_UNLOCKED_BANDS.get(style, ()):
            if band not in bands:
                bands.append(band)
    return [b for b in BAND_ORDER if b in bands]


def duration_label(duration_seconds):
    try:
        seconds = int(duration_seconds)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}:{secs:02d}"


def validate_band(band, duration_seconds=None):
    band = str(band or "").strip().lower()
    if band not in VIDEO_BANDS:
        raise VideoLessonError(
            "invalid_video_band",
            "Choose a video band: Short (≤8 min), Medium (9–25 min) "
            "or Long (26+ min).")
    if duration_seconds is not None:
        actual = band_for_duration(duration_seconds)
        if actual is not None and actual != band:
            raise VideoLessonError(
                "video_band_duration_mismatch",
                f"That video is {duration_label(duration_seconds)} long, "
                f"which is the {VIDEO_BANDS[actual]['label']} band, "
                f"not {VIDEO_BANDS[band]['label']}.")
    return band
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


def public_video(row, locked=False):
    band = row.get("band") or SLOT_TO_BAND.get(row.get("slot_index"))
    meta = VIDEO_BANDS.get(band, {})
    out = {"audio_style": row.get("audio_style"),
           "slot_index": row.get("slot_index"),
           "band": band, "band_label": meta.get("label"),
           "band_range": meta.get("range_label"),
           "provider": row.get("provider"),
           "title": row.get("title") or "Recommended teaching video - watch the idea explained",
           "channel_name": row.get("channel_name"),
           "duration_seconds": row.get("duration_seconds"),
           "duration_label": duration_label(row.get("duration_seconds")),
           "poster_url": row.get("poster_url"),
           "status": row.get("status", "ready"), "locked": locked}
    if not locked:
        out["embed_url"] = row.get("embed_url")
    return out


def curated_recommendations(subject_slug, class_level, topic_title):
    """Verified curated links for one topic from the bundled JSON.

    Returns {band: row} only for bands actually filled (honest gaps:
    missing bands are absent, never invented). Cached after first read.
    """
    import json
    from pathlib import Path
    global _CURATED_CACHE
    try:
        cache = _CURATED_CACHE
    except NameError:
        cache = _CURATED_CACHE = {}
        path = Path(__file__).resolve().parent / "video_recommendations.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        for entry in data.get("topics", []):
            key = (entry.get("subject_slug"), entry.get("class_level"),
                   entry.get("topic_title"))
            cache[key] = entry.get("videos", {})
    videos = cache.get((subject_slug, class_level, topic_title), {})
    rows = {}
    for band in BAND_ORDER:
        video = videos.get(band)
        if not video or not video.get("video_id"):
            continue
        rows[band] = {
            "audio_style": "podcast",
            "slot_index": VIDEO_BANDS[band]["slot_index"], "band": band,
            "provider": "youtube", "video_id": video["video_id"],
            "title": video.get("title"), "channel_name": video.get("channel"),
            "duration_seconds": video.get("duration_seconds"),
            "embed_url": ("https://www.youtube-nocookie.com/embed/"
                          f"{video['video_id']}?rel=0&modestbranding=1"
                          "&iv_load_policy=3"),
            "poster_url": f"https://i.ytimg.com/vi/{video['video_id']}/hqdefault.jpg",
            "status": "ready"}
    return rows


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
        f"Think Tank Podcast notes - {record.get('topic_title','Topic')} (revise small small, your padi)",
        f"{record.get('class_level','')} {record.get('subject','')}",
        "AI-drafted, unofficial, not NERDC-authorised. Teacher review required.",
        "", "CHAPTERS"] +
        [f"{c['at_seconds']//60:02d}:{c['at_seconds']%60:02d} {c['label']}"
         for c in chapters] +
        ["", "MEMORY TRICK", mnemonic or "Say the chapter titles in order, out loud, until they stick.",
         "", "EXAM TRAPS / Q&A"] + traps +
        ["", "FULL TRANSCRIPT", script])
    return {"transcript": script, "notes": notes, "chapters": chapters,
            "exam_traps": traps, "mnemonic": mnemonic,
            "estimated_minutes": round(total_words / 140, 1)}
