# Analytics growth loop (universal, every channel)

Owner 2027-01-02: "learning from the past videos, identifying which video stopped where with views ... continuously
keep improving" and "pass this logic to new channel factory. So these rules are universally applicable."

Source of truth: unseenledgerhq-blip/unseenledgerstudio-pipeline, PR #32 (ledger/learn.py). Free, no Claude at runtime.

Files
- learn.py: pull (YouTube Data + Analytics APIs), learn, YPP tracker, writes JSON to OUT. Channel-agnostic.
- test_learn.py: the portable tests (27). Put learn.py on sys.path in the new repo's conftest.
- learn.yml: workflow template (tests first, guarded pull, conflict-safe save, always green).

Set per channel (env or the constants at the top of learn.py)
- LEARN_CHANNEL (display name), LEARN_TOKEN_ENV (repo secret holding the channel key; needs
  yt-analytics.readonly), LEARN_OUT (where JSON goes), LEARN_SCRIPTS (script JSONs with scenes[].lines,
  title, format, story_type, world.place), LEARN_UPLOADS (upload records {video_id, timeline}).
- In learn.yml: the secret name and the paths in the save step.

Wire-up in each channel (3 small calls, all never raise)
- Posting order: `rest = learn.queue_order(rest)` before the story-type picker.
- Reviewer prompts: append `learn.prompt_block(spec)` to every free reviewer prompt.
- Final check: `learn.audience_notes(spec)` (advisory notes from real viewer data).
- Upload records: save the render's timeline.json as "timeline" so the drop line is exact.

Rules it carries
- Test-first; never red (retries with backoff, quota/permission = clean skip, main() returns 0, status in
  OUT/_status.json); least tokens (all code on free GitHub Actions); posts nothing.
- A Short is learned from at 2+ days old; uploads over 180 s are not; trait lifts are shrunk (K=2) so one
  Short can't decide; the queue is reordered only once 6+ Shorts are scored.
- YPP bars switch on 2027-02-01 (1,000 subs + 8,000 watch hours/365 d or 20M Shorts views/90 d; early tier
  500 subs + 3 uploads/90 d + 3,000 h or 3M Shorts views). Edit YPP in learn.py if YouTube publishes others.
