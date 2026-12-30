# Unseen Ledger: rules for any AI or person working in this repo

Owner: Vijay. He does no creative or review work; the pipeline must decide, check and fix itself.
Least Claude credits: everything that repeats (render, upload, stats, ranking) runs free on GitHub Actions with no
Claude. Claude only for judgment (new scripts, weekly review). Never edit `.github/workflows/` (owner rule).
Every workflow run posts a public Short: there is no test mode, so test with local renders, never extra runs.
Merges that only change scripts or code use `[skip ci]` in the commit title unless a post is wanted.

## Format v2 (2026-12-30) - the only format that may post
Gate: `ledger/format2.py` (next_script.py skips anything that fails; gate.py re-checks the render).
Why: Shorts 1-13 (45-50 s, spoken brand line at 9 s, dark frame with one emoji, company-accounts angle) got
3-248 views. Near-1M Shorts in the niche (see docs/V2_STUDY.md) do the opposite.
1. Topic: the viewer's own question about a place or thing they know ("Why is IKEA built like a maze?",
   "Why is Planet Fitness so cheap?"), answered by the money reason. Not a company's accounts ("X is secretly
   a landlord", 10-K stamps): those angles get 10+ AI clones a day at under 100 views.
2. Second 0: a character is already moving in the place; the question is spoken in the first ~2 s and shown big
   at the top. No warm-up, no "did you know".
3. A wrong first guess by ~5 s ("You'd think it's bad design. It's not."), the reveal at 60-70%.
4. Every scene is painter `l_iso` (ledger/topics/iso.py): one persistent 3D-style isometric world (shelves,
   counters, machines as shaded blocks with one clean outline) and flat-cartoon people (look A) who act out
   exactly what is said when it is said (walk, jog, pick, look back, shrug, crowds arriving and leaving, coins
   flowing to the till). The world keeps building; nothing resets. Steady camera: eased glides only, never
   shake, zoom punch or flash.
5. 45-80 spoken words, 32 s max rendered. One checked number on screen when said. No spoken brand line and no
   "Follow" line: a small UNSEEN LEDGER corner logo is on every frame.
6. Last line answers and loops: "That's why IKEA is built like a maze." while the camera glides back to the
   first shot, so the replay is seamless.
7. Title = the question, 50 characters or fewer, one emoji, no hashtags (they go in the description by code).
8. Rule 23: every on-screen text is said in its own scene; no visual before its word. Facts only from the
   script's sources; never invent figures.
9. No duplicate topics (posted or queued): `ledger/dupes.py`. No background music; sound effects only (footsteps,
   pops, coin clinks, a thunk on the number); no swoosh/whoosh sounds.
10. Measure: `ledger/stats.py` logs views, % watched, engaged views (stay rate = engaged/views) and the retention
    curve at 10% steps for the newest Shorts. Judge v2 by stay rate and % watched, not by views on day 1.

## Storyboard first, then one render (owner 2026-12-30)
"Check what is missing and build that exactly frame by frame. You check with the reviewer and then you build
it, so you reduce the number of reruns."
1. List what the last review said is missing.
2. Write a second-by-second storyboard: for every 2-3 s beat, what is on screen, the framing (subject at 30%+
   of the frame), what each character does, the narration line, the on-screen text. One text layer at a time.
3. Two independent reviewers score the storyboard; revise it on paper until both rate it 9.5 (or say honestly
   why it can't get there). No render before that.
4. Build the script JSON exactly from the approved storyboard, render once at low resolution (two renders at
   most), check the frames against the storyboard, then have the reviewers score the render.
5. A Short posts only when the render's review score passes `format2.REVIEW_PASS` (8/10) or the owner says so
   (`"owner_ok": true`). Scores live in the script's `"review"` field.
6. Never delete a Short people are watching: `shorts/upload_short.py` keeps any video at 100+ views when
   replacing or cleaning up (the Costco Short was lost this way). `ledger/stats.py` keeps the analytics of
   videos no longer on the channel under `gone_videos`.

## Owner's universal render rule (2026-12-29, every channel, every video)
- Long videos: Remotion composition `MainVideo` at 4K 3840x2160 (16:9), 30 or 60 fps, text inside the TV safe
  zone with at least 10% padding on all sides.
- Shorts: Remotion composition `YouTubeShort` at 4K 2160x3840 (9:16), 30 or 60 fps; keep key elements out of
  the bottom 20% and the right 15% (Shorts buttons).
- Never hardcode pixel sizes: read width/height from `useVideoConfig()` and scale (e.g.
  `fontSize: Math.round(height * 0.05)`).
- Keep GitHub Actions minutes low: render at lower resolution and upscale to 4K with free tools only after the
  video passes review.
- This repo's renderer is Python cairo, not Remotion yet. It follows the same rules: `l_iso` sizes all come from
  W/H and the camera zoom (no fixed pixels), and `ledger/layout.py` fails any frame with text in the bottom 20%
  or the right-15% button zone. A Remotion port must keep the comp names and sizes above.

## Video rules that always apply
Accurate facts or nothing; plain words a 10-year-old gets; not too fast, not too slow (2-3 s per beat); no
repeated shots; graphics show what the narration says at that moment; money said the way people talk.
