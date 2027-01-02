# Unseen Ledger: rules for any AI or person working in this repo

Owner: Vijay. He does no creative or review work; the pipeline decides, checks and fixes itself. The only outcome
that counts: "a published video that passes all checks." Older notes and the reasons behind past changes are in
`docs/HISTORY.md`; this file holds only the current rules and flow.

## Current flow (2027-01-02)
1. Topic: a new idea only. `ledger/concepts.py` (plain code, no tokens) refuses any concept already told on the
   channel (every upload from the YouTube API and the public feed, every queued script): same idea with a new
   brand, same brand with the same words, or the same title topic. It runs first, before any round.
2. Script and storyboard (below), then rounds on free GitHub Actions: `ledger/free_review.py` via the
   "Free review loop" workflow. Two free reviewers (GitHub Models gpt-4.1, else Gemini 2.5 Pro; and Gemini 2.5
   Flash, 6 keys rotated) score the storyboard sheet; a free rewrite applies their fixes; format2, flow and the
   layout check run on each rewrite; up to 20 rounds, stop after 3 with no rise. The told-ideas list is in every
   prompt. Pass mark: the calibrated bar in `ledger/free_calibration.json` (the weakest posted winner's score).
3. Claude makes one final check (gate 1 and gate 2 in `ledger/gates.py`); then the hold comes off and the
   script posts at the noon slot (owner: "Yes, post as they pass").
4. Render, gate, duplicate checks again (`next_script.py`, `shorts/upload_short.py`), upload, stats: all free.
5. Learn (owner 2027-01-02: "learning from the past videos, identifying which video stopped where with views ...
   continuously keep improving"): `ledger/learn.py` on the free "Analytics loop" workflow, 4 times a day. Views
   over time and the day they stalled, retention curve, the second and script line where viewers left, subs per
   video, YPP progress with an ETA (bars change 2027-02-01), trait lifts (views x % watched). Output in
   `ledger/learned/`. It feeds back: `next_script.py` posts the script predicted to retain best first,
   `free_review.py` puts the lessons in every reviewer prompt, `gates.audience()` gives the final check the
   same notes. Upload records keep the render timeline so the drop line is exact.

6. Reserve (owner 2027-01-02: "Any day 2 shorts gets posted ... no exceptions"; "Make it 4 in reserve"):
   `ledger/reserve.py` keeps 4 Shorts that passed every check uploaded private with their slot (12:00 and 18:30
   ET) set at least 3 hours ahead; YouTube publishes each on time. The reserve workflow (template
   `ledger/workflows/reserve.yml`, every 15 minutes) repairs late slots, checks the next 48 hours, starts free
   review runs when short, and handles each failure in `ledger/reserve_ops.py` (tests in tests/test_reserve*.py).

## Working rules
- Least Claude tokens, same quality (owner 2027-01-01, permanent): anything code or a free model can do runs on
  free GitHub Actions; Claude only for the final judgment. Never edit `.github/workflows/`: workflow templates
  live in `ledger/workflows/` and the owner account commits them.
- Test-driven, never red (owner 2027-01-02: "I hate seeing failed pipelines, failures, missed logic"): write the
  failing test first, then the code. Every external call has retries, a fallback and a saved skip state
  (`ledger/free_reviews/_status.json`); a job never ends red on a quota or an outage.
- A push to main touching `ledger/scripts/**` without `[skip ci]` starts a run that posts a public Short: there is
  no test mode. Merges that only change scripts or code use `[skip ci]` unless a post is wanted.
- A script with `"hold"` never posts.

## Format v2 (2026-12-30) - the only format that may post
Gate: `ledger/format2.py` (next_script.py skips anything that fails; gate.py re-checks the render).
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
5. At least 45 spoken words and no length cap (owner 2027-01-02: "There is no time limit ... keep the audience hooked"); only YouTube's 3-minute Shorts limit. Hook, pacing and retention judge length. One checked number on screen when said. No spoken brand line and no
   "Follow" line: a small UNSEEN LEDGER corner logo is on every frame.
6. Last line answers and loops: "That's why IKEA is built like a maze." while the camera glides back to the
   first shot, so the replay is seamless.
7. Title = the question, 50 characters or fewer, one emoji, no hashtags (they go in the description by code).
8. Rule 23: every on-screen text is said in its own scene; no visual before its word. Facts only from the
   script's sources; never invent figures.
9. No duplicate concepts (posted, on the channel or queued): `ledger/concepts.py` and `ledger/dupes.py`. No background music; sound effects only (footsteps,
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
5. A Short posts only when both gates in `ledger/gates.py` pass (below) or the owner says so (`"owner_ok": true`).
   A script the owner rejected carries `"hold"` and never posts until it is rewritten and the hold is removed.
6. Never delete a Short people are watching: `shorts/upload_short.py` keeps any video at 100+ views when
   replacing or cleaning up. `ledger/stats.py` keeps the analytics of
   videos no longer on the channel under `gone_videos`.

## Shared with Gus Asks Why: the story flow and the two gates (owner 2026-12-30)
"Is it not a universal rule? ... in my other channel, Gus asks why, it is already set up correctly ... make sure
it's perfectly aligned." These rules are the same as blobbyworldllc-lab/gus-asks-why-pipeline (AGENTS.md,
topics/flow.py, topics/gates.py, topics/RUBRIC.md, codeart/steady.py). Change them in both repos together.

**The story (every Short, `ledger/flow.py` story_ok).** The owner: "How should it explain? ... And then here is the
aha idea behind it. It should build up correctly, cohesively." Each script carries a `story` map:
1. `question`: the question a viewer already wonders, in line 0 or 1, with a "?".
2. `tension`: why it seems impossible or wrong.
3. `how`: how it works, built step by step; every line follows from the one before.
4. `aha`: the idea that flips how you see it.
5. `number`: one checked number, written in digits, that is in a fact's claim.
6. `payoff`: the last line, the answer that closes the loop back to the question. Never a dangling "remember:".
No quote dumps, no name without saying who they are (CEO, co-founder, professor: tag them on screen), no list of
numbers, no jargon a 12-year-old wouldn't know. Every fact is `facts: [{claim, source(http)}]`.

**The place (`world.place`, rubric line `place`).** "It looks like an office building": a viewer must know the
real place in 1 second from the drawing alone. Warehouse club: steel pallet racks to the roof, cardboard cases
on pallets, flatbed carts, a red food-court counter under a "HOT DOG + SODA $1.50" board, a store-name sign.
Flat-pack store: blue walls with a yellow band, one winding path with floor arrows, showroom rooms, marketplace
bins. Budget gym: purple walls with a yellow band, rows of treadmills with belts and screens, purple front desk.
Use the brand's colours and a plain-text name sign; never copy a logo.

**Gate 1, the script, before any render (`ledger/gates.py`, scores in `ledger/gate_scores.json`).** Two
independent reviewers score every line of `TOPIC_RUBRIC` 0-10: topic_potential, hook, what, number, how,
interesting, clarity, dialogue (sounds like a real person, each line follows the last), payoff_loop, storyboard
(every line acted on screen, matching its words at that moment), place, cold_open. `cold_open` comes only from a
third, blind reviewer who sees just the first 5 seconds (six frames and the words said). Pass: every reviewer
overall >= 8 and every line >= 7.5; a missing line fails. A score counts only for the exact lines it was given.
Reviewers score the read-aloud script and the storyboard frames together; aim for 9.5.

**Gate 2, the video, after one render of that exact script.** Two reviewers score `VIDEO_RUBRIC`: hook,
acting_motion, steady_camera, clarity, pacing, voice_sound, payoff_loop, title_frame0, place. Same pass mark.

**Steady camera (`ledger/steady.py`, from Gus).** A scene opens on its own framing (a cut); inside a scene the
camera only pushes or pans slowly. make_short checks the place camera of every frame before drawing and fails
on a jump, shake, bounce or zoom punch. Never an action twice (`flow.storyboard_ok`). Title: one plain
Why/How/What question ending in "?", no emoji, no hashtags.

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

<!-- universal-rules v2 -->
## Universal rules (every channel, every Short and long video; from the channel factory)
Read `rules/UNIVERSAL_RULES.md` before planning, scripting, storyboarding, rendering or reviewing any video. The
gate code in `rules/` (gates.py, flow.py, steady.py, frames.py, voice.py, calibrate.py, scorer_check.py) is shared by every
channel: change it in the channel factory and re-run `install_rules.py`, so all channels stay in step. A fix found
on one channel goes to all of them. Nothing posts unless the script gate, the frame pass (section 7) and the video
gate all pass (`rules/gate_scores.json`) or the owner says so.
In this repo the live code is in `ledger/` (gates.py, flow.py, steady.py, voice.py, calibrate.py, scorer_check.py) and the
live scores are `ledger/gate_scores.json`, which the posting run reads. `rules/` is the channel factory's copy, kept
for reference and in step with `ledger/`; record scores only in `ledger/gate_scores.json`.
