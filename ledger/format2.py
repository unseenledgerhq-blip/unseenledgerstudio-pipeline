"""Format v2 gate (2026-12-30): the only Shorts the daily job may post.

Why: the 13 Shorts posted through Dec 29 ran 45-50 s, opened on a 9 s statement, spoke "This is Unseen Ledger"
at second 9-12 and ended on "Follow Unseen Ledger", on a dark frame with one small emoji. They got 3-248 views.
The near-1M Shorts in this niche (Zack D. Films, "This was designed", Mark Tilbury; see docs/V2_STUDY.md)
ask the viewer's own question in the first second, show the actual place with people acting it out, run about
30 s and end the moment it is answered, looping back to the question. PR #4's rules only reached the
auto-writer, so none of them ever shipped; this gate makes them hard rules for every script.

check(script) -> list of problems (empty = may post). next_script.py skips any script that fails; gate.py
re-checks the rendered length."""
from __future__ import annotations

import re

import flow
import gates

# Owner 2027-01-02: "There is no time limit. The only thing is you have to win ... keep the audience hooked."
# No word or length cap: the reviewers' hook, pacing and retention lines (and ledger/learn.py drop-offs) judge length.
WORDS = (45, None)            # a floor so a Short says enough; no ceiling
SHORTS_LIMIT_S = 180.0        # YouTube's own limit for a Short (3 minutes); longer is not a Short at all
MAX_S = SHORTS_LIMIT_S
TITLE_MAX = 50
BANNED_LINES = ("this is unseen ledger", "follow unseen ledger", "did you know", "here's", "today we")
V2_PAINTERS = {"l_iso"}
REVIEW_PASS = gates.PASS               # 2 independent reviewers, lowest score; the owner's Gus pass mark (2026-12-28)


def spoken_words(s: dict) -> int:
    return sum(len(line.split()) for sc in s.get("scenes", []) for line in sc.get("lines", []))


def check(s: dict) -> list[str]:
    p = []
    if s.get("format") != 2:
        return ["format 1 script (old 45-50 s style): parked, rewrite it as format 2"]
    scenes = s.get("scenes") or []
    if not scenes:
        return ["no scenes"]
    bad = sorted({sc.get("painter") for sc in scenes} - V2_PAINTERS)
    if bad:
        p.append(f"painters {bad}: format 2 shows the place itself (l_iso) in every scene")
    if not s.get("world"):
        p.append('needs a "world" (the place the story happens in)')
    n = spoken_words(s)
    if n < WORDS[0] or (WORDS[1] is not None and n > WORDS[1]):
        p.append(f"{n} spoken words; format 2 needs at least {WORDS[0]}")
    first = (scenes[0].get("lines") or [""])[0].strip()
    if len(first.split()) > 12:
        p.append("first line over 12 words: the hook must land inside 2-3 seconds")
    if not scenes[0].get("q"):
        p.append('scene 1 needs "q": the hook on screen from the first second')
    elif len(scenes[0]["q"]) > 34:
        p.append("scene 1 q over 34 characters: it must read in one glance")
    for sc in scenes:
        for line in sc.get("lines", []):
            low = line.lower()
            for b in BANNED_LINES:
                if b in low:
                    p.append(f'banned line "{line}": no spoken brand or follow lines (corner logo instead)')
    title = s.get("title", "")
    if "#" in title:
        p.append("title has hashtags: put them in the description")
    if len(title) > TITLE_MAX:
        p.append(f"title {len(title)} characters; keep it {TITLE_MAX} or fewer")
    if not re.match(r"^(Why|How|What)\b", title):
        p.append("title must be the viewer's question (Why/How/What ...)")
    beats = [ev for sc in scenes for ev in sc.get("beats", [])]
    if not any((ev.get("do") or ev.get("kind")) in ("walk", "jog", "pick", "crowd") for ev in beats[:6]):
        p.append("scene 1-2 has no action: a character must already be moving at second 0")
    acted = [sc for sc in scenes if any((ev.get("do") or ev.get("kind")) not in ("note", "cam") for ev in
                                         sc.get("beats", []))]
    if len(acted) < len(scenes) - 1:
        p.append("a scene where nobody acts: every scene needs the characters doing what is said")
    if not s.get("sources"):
        p.append("no sources")
    if s.get("hold"):                                  # the owner rejected it: never posts, whatever its score
        p.append(f"held: {s['hold']}")
    p += flow.structure(s)                             # the story flow shared with Gus Asks Why
    if not s.get("owner_ok"):                          # the owner can post a Short himself ("owner_ok": true)
        for fn, label in ((gates.topic, "gate 1, the script"), (gates.video, "gate 2, the video")):
            good, why = fn(s)
            if not good:
                p.append(f"review {label}: {why}")
    return p


def structure(s: dict) -> list[str]:
    """Every format rule except the two review gates and a hold (used by tests and while a script is being improved)."""
    return [x for x in check(s) if not x.startswith(("review ", "held:"))]


def ok(s: dict) -> bool:
    return not check(s)
