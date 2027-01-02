"""Regenerate audio_scripts.json.gz.b64 + audio_generation_manifest.json.

The scripts store is base64 text wrapping gzipped JSON (the snapshot
push is UTF-8 text only; binary files cannot push). write_outputs()
removes any legacy audio_scripts.json.gz so no binary is left behind.

Run after lesson content changes:  python3 build_audio_scripts.py
Deterministic: same lessons in, same script hashes out.
"""
from audio_scripts import write_outputs

if __name__ == "__main__":
    scripts, manifest = write_outputs()
    words = sum(s["words"] for s in scripts)
    print(f"{len(scripts)} scripts ({len(scripts) // 2} topics x 2 styles), "
          f"{words} words, ~{words / 140 / 60:.1f} hours of audio")
