# Audio lessons: scripts, generation, queue/cache

Prices (chosen by the student **before** payment, on the lesson page):
Normal audio **₦1,000/topic** (incl. after-exam revision listening),
Podcast audio **₦2,000/topic** (two hosts, basic → advanced → pro,
Q&A/FAQ, direct AI teaching). Server-priced in `backend/audio_lessons.py`,
charged through the existing Paystack sandbox checkout; fulfilment grants
exactly the chosen style. Legacy entitlements (no style) keep both.

## Data in the repo (no MP3s — 436 files are too large)

- `backend/audio_scripts.json.gz.b64` — 436 teaching scripts (218 topics ×
  both styles), built deterministically from `ai_drafted_lessons/*.json`
  by `backend/build_audio_scripts.py`. It is base64 text wrapping the
  gzipped JSON because the snapshot push is UTF-8 text only (binary
  files cannot push); `audio_scripts.load_scripts()` decodes the `.b64`
  and falls back to a legacy `audio_scripts.json.gz` if one is present.
  To inspect by hand: `base64 -d backend/audio_scripts.json.gz.b64 | gunzip`.
  Normal = direct single-teacher
  teaching; Podcast = `Host 1:`/`Host 2:` dialogue. Source-bounded: all
  teaching content comes from the lesson; only framing/Q&A questions are
  added. Labelled AI-drafted, unofficial, not NERDC-authorised — teacher
  review is still required before a topic is published or sold.
- `backend/audio_generation_manifest.json` — per script: topic, style,
  `script_sha256`, words, estimated minutes (~5 min/topic, ~37 hours
  total), `output_filename`, `status: pending`.
- `backend/audio_lesson_seed.json` + migration `031` — one upload slot
  per topic/style in `topic_audio_slots`, all `pending`.

## Batch generation (parent/owner, outside production)

```bash
cd backend
python3 generate_audio_batch.py --dry-run
python3 generate_audio_batch.py --style normal  --out-dir ~/think-tank-audio
python3 generate_audio_batch.py --style podcast --out-dir ~/think-tank-audio
```

Uses `/opt/hatch/bin/tts` (`speak --text-stdin` for Normal,
`synthesize-script` with Host 1/Host 2 voices for Podcast; voices are
flags). Resumable: existing MP3s are skipped. Then upload each MP3 via
`POST /api/v1/admin/audio-slots/<slot_id>/upload` (admin operations page
has the slot picker; MP3/M4A/WAV ≤ 100 MB validated) and approve the
asset — the slot flips to `ready`. NotebookLM-generated files use the
same slot path.

## On-demand queue/cache

`POST /api/v1/topics/<topic_id>/audio/<style>/request` (signed-in,
CSRF, **entitled to that style only**):

1. **Cache hit** — a ready, approved asset exists → `200 {status:"ready",
   asset_id}`; the player then uses the existing signed
   `POST .../audio/<asset_id>/access` + private stream. Every later
   entitled student is also a cache hit; audio is generated once.
2. **Cache miss** — one deduped row is queued in
   `audio_generation_requests` (migration `032`, unique per topic+style,
   repeat requests only bump `request_count`) →
   `202 {status:"queued", audio_status:"pending"}`. The student honestly
   sees "audio pending".
3. **Fulfilment** — owner/parent batch-generates (above), uploads to the
   slot, approves → slot `ready`, queue row marked `ready` on next
   request (cache hit). No TTS key, cost, or generation latency ever
   runs inside the production request path.

`GET /api/v1/topics/<topic_id>/audio/<style>/request` returns the same
status without queueing. Before migration 032 is applied the endpoint
still answers ready/pending honestly (queueing is skipped).
