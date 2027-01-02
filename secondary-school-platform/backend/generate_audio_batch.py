#!/usr/bin/env python3
"""Batch-generate topic audio MP3s with the Muse TTS CLI (parent/owner run).

This runs OUTSIDE the deployed app (no TTS keys/cost in production). It
reads audio_scripts.json.gz.b64 (base64 text; audio_scripts.load_scripts
decodes it, with a legacy audio_scripts.json.gz fallback) plus
audio_generation_manifest.json, synthesises
each pending script to its manifest output_filename under --out-dir, and
skips files that already exist, so it is safe to stop and resume.

  Normal  -> tts speak --text-stdin (single teacher voice)
  Podcast -> tts synthesize-script (Host 1 / Host 2 voices)

Examples:
  python3 generate_audio_batch.py --dry-run
  python3 generate_audio_batch.py --style podcast --subject biology --limit 5
  python3 generate_audio_batch.py --out-dir ~/think-tank-audio --jobs 2

After generation, upload each MP3 through the admin NotebookLM audio-slot
endpoint (POST /api/v1/admin/audio-slots/<slot_id>/upload) or host the
folder and bulk-upload, then approve the assets so slots become ready.
436 MP3s are far too large for the repo: keep them in private storage.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio_scripts import MANIFEST_PATH, load_scripts  # noqa: E402

DEFAULT_TTS = "/opt/hatch/bin/tts"
DEFAULT_NORMAL_VOICE = "avocado_v2:okeyo"   # Kenyan English, engaging
DEFAULT_HOST1_VOICE = "avocado_v2:okeyo"
DEFAULT_HOST2_VOICE = "avocado_v2:MAI_01"   # Aria


def select(items, style=None, subject=None, class_level=None, limit=None):
    chosen = [i for i in items
              if (not style or i["audio_style"] == style)
              and (not subject or i["subject_slug"] == subject)
              and (not class_level or i["class_level"] == class_level)]
    return chosen[:limit] if limit else chosen


def command_for(record, out_path, args):
    """TTS CLI argv for one script (podcast needs a temp script file)."""
    if record["audio_style"] == "podcast":
        return [args.tts, "synthesize-script",
                "--speaker", f"Host 1={args.host1_voice}",
                "--speaker", f"Host 2={args.host2_voice}",
                "--language", "en", "--format", "mp3",
                "--output", str(out_path)]  # --script appended by caller
    return [args.tts, "speak", "--text-stdin",
            "--voice", args.normal_voice,
            "--language", "en", "--format", "mp3",
            "--output", str(out_path)]


def generate_one(record, args):
    out_path = Path(args.out_dir) / record["output_filename"]
    if out_path.exists() and out_path.stat().st_size > 0 and not args.force:
        return record["output_filename"], "skipped (exists)"
    if args.dry_run:
        return record["output_filename"], "would generate"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".tmp.mp3")
    try:
        if record["audio_style"] == "podcast":
            with tempfile.NamedTemporaryFile(
                    "w", suffix=".txt", encoding="utf-8", delete=False) as fh:
                fh.write(record["script_text"])
                script_path = fh.name
            cmd = command_for(record, tmp_path, args) + ["--script", script_path]
            result = subprocess.run(cmd, capture_output=True, text=True,
                                    timeout=args.timeout)
            Path(script_path).unlink(missing_ok=True)
        else:
            result = subprocess.run(
                command_for(record, tmp_path, args),
                input=record["script_text"], capture_output=True, text=True,
                timeout=args.timeout)
        if result.returncode != 0 or not tmp_path.exists() \
                or tmp_path.stat().st_size == 0:
            detail = (result.stderr or result.stdout or "").strip()[-300:]
            tmp_path.unlink(missing_ok=True)
            return record["output_filename"], f"FAILED: {detail}"
        tmp_path.replace(out_path)
        return record["output_filename"], f"done ({out_path.stat().st_size} bytes)"
    except Exception as exc:  # keep the batch going; resume skips successes
        tmp_path.unlink(missing_ok=True)
        return record["output_filename"], f"FAILED: {type(exc).__name__}: {exc}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default="generated-audio")
    parser.add_argument("--style", choices=["normal", "podcast"])
    parser.add_argument("--subject", help="subject slug, e.g. biology")
    parser.add_argument("--class-level", choices=["SS1", "SS2", "SS3"])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--jobs", type=int, default=1,
                        help="parallel TTS renders (keep small; rate limits)")
    parser.add_argument("--tts", default=DEFAULT_TTS)
    parser.add_argument("--normal-voice", default=DEFAULT_NORMAL_VOICE)
    parser.add_argument("--host1-voice", default=DEFAULT_HOST1_VOICE)
    parser.add_argument("--host2-voice", default=DEFAULT_HOST2_VOICE)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--force", action="store_true",
                        help="regenerate even if the MP3 exists")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["items"]
    scripts = {(s["subject_slug"], s["class_level"], s["topic_title"],
                s["audio_style"]): s for s in load_scripts()}
    chosen = select(manifest, args.style, args.subject,
                    args.class_level, args.limit)
    records = []
    for item in chosen:
        record = scripts[(item["subject_slug"], item["class_level"],
                          item["topic_title"], item["audio_style"])]
        if record["script_sha256"] != item["script_sha256"]:
            raise SystemExit("Manifest/script hash mismatch; rerun "
                             "build_audio_scripts.py")
        records.append(record)
    minutes = sum(r["estimated_minutes"] for r in records)
    print(f"{len(records)} scripts selected, ~{minutes:.0f} minutes of audio, "
          f"out-dir={args.out_dir}{' (dry run)' if args.dry_run else ''}")
    failures = 0
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for filename, status in pool.map(lambda r: generate_one(r, args), records):
            print(f"{status}: {filename}", flush=True)
            failures += status.startswith("FAILED")
    print(f"Finished: {len(records) - failures} ok/skipped, {failures} failed. "
          "Re-run to resume; existing MP3s are skipped.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
