"""Growth rules for Unseen Ledger Shorts (owner 2026-12-27: "increase the views ... D-O-N-E, done").

Shorts are pushed on how many viewers stay past the first second and how many watch it again. So every new or
rewritten script must:
  hook    open on the number or the twist in its first 3 words (said inside the first second), 10 words or fewer,
          no warm-up ("Did you know", "Here's", "Today", "Ever wonder", "Welcome", "Let's", "So")
  length  20-25 seconds: WORDS spoken words in total (the brand and follow lines included)
  loop    the last spoken line repeats the hook's number or key word and runs straight back into it, so the
          replay feels like one story (the follow line moves before it)
  title   opens with the searchable topic keyword (one of the script's topic tags, e.g. "Printer ink", "Hot dog"),
          not the brand; the brand may follow if it fits; 50 characters or fewer before the hashtags
Free and stdlib only. Used by refill.py (new scripts), tighten.py (rewrites of queued ones), quality.py (grade)."""
from __future__ import annotations

import re

WORDS = (52, 70)            # checked; asked for as 55-66 (about 20-25 s at the narrator's ~2.75 words a second)
ASK = (WORDS[0] + 3, WORDS[1] - 4)
HOOK_MAX_WORDS = 10
HOOK_WINDOW = 3             # the number or twist must be among the first 3 spoken words (about 1 second)
TITLE_MAX = 50
FILLER = re.compile(r"^(did you know|here'?s|here is|today|ever wonder(ed)?|welcome|let'?s|so,?\s|in this|"
                    r"have you|guess what|you won'?t believe|imagine)\b", re.I)
NUMBER_WORDS = set("zero one two three four five six seven eight nine ten eleven twelve twenty thirty fifty hundred "
                   "thousand million billion trillion half double twice triple".split())
TWIST_WORDS = set("never free losing loses lost nobody nothing secretly secret banned illegal backwards fake "
                  "doesn't isn't can't won't don't didn't wasn't zero worthless broke".split())
STOP = set("a an the of to in on is are do does did you your why how what which can it its and or for with this "
           "that so be at by from as was were they them their our we us just every one".split())


def _words(line: str) -> list[str]:
    return re.findall(r"[$]?[\w'.,%-]+", str(line))


def _has_number(tok: str) -> bool:
    t = tok.lower().strip(".,")
    return bool(re.search(r"[$\d%]", t)) or t in NUMBER_WORDS


def hook_problems(first_line: str) -> list[str]:
    w = _words(first_line)
    p = []
    if not w:
        return ["hook: scene 1 needs a first line"]
    if len(w) > HOOK_MAX_WORDS:
        p.append(f"hook: first line has {len(w)} words; keep it {HOOK_MAX_WORDS} or fewer")
    if FILLER.search(str(first_line).strip()):
        p.append(f'hook: no warm-up words, open on the number or the twist itself: "{first_line}"')
    head = w[:HOOK_WINDOW]
    if not any(_has_number(t) or t.lower().strip(".,") in TWIST_WORDS for t in head):
        p.append(f"hook: put the number or the twist in the first {HOOK_WINDOW} words (said inside the first "
                 f'second), e.g. "$8.2 billion. That\'s what..." or "Never. Costco..." : "{first_line}"')
    return p


def keys(line: str) -> set[str]:
    """Numbers and content words a line can be matched on."""
    out = set()
    for t in _words(line):
        t = t.lower().strip(".,'")
        if re.search(r"\d", t):
            out.add(re.sub(r"[^\d.]", "", t).strip("."))
        elif len(t) > 3 and t not in STOP:
            out.add(re.sub(r"'s$", "", t))
    return {k for k in out if k}


def loop_problems(first_line: str, last_line: str, follow_line: str) -> list[str]:
    if not last_line or last_line == follow_line:
        return [f'loop: end on a line after "{follow_line}" that leads straight back into the first line']
    p = []
    if len(_words(last_line)) > 12:
        p.append(f'loop: last line too long, keep it 12 words or fewer: "{last_line}"')
    if not keys(first_line) & keys(last_line):
        p.append(f'loop: the last line must repeat the hook\'s number or key word so the replay runs on from it: '
                 f'"{last_line}" vs "{first_line}"')
    return p


def brand_of(title: str) -> str:
    m = re.search(r"#(\w+)", str(title))
    return m.group(1).lower() if m and m.group(1).lower() != "business" else ""


GENERIC_TAGS = {"business", "money", "shorts", "business model", "finance", "economics"}
TITLE_WINDOW = 3


def _flat(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def topic_tags(tags, title: str) -> list[str]:
    """The script's search tags minus the brand (its hashtag and the first tag) and generic words."""
    tags = [str(x) for x in (tags or []) if str(x).strip()]
    brand = {_flat(brand_of(title))} | ({_flat(tags[0])} if tags else set())
    return [x for x in tags if _flat(x) not in brand and x.lower() not in GENERIC_TAGS and len(_flat(x)) > 2]


def title_problems(title: str, tags=None) -> list[str]:
    t = str(title)
    head = re.split(r"\s#", t, maxsplit=1)[0].strip()
    p = []
    b = brand_of(t)
    if "#business" not in t or not b:
        p.append('title: end with "#<brand> #business"')
    if len(head) > TITLE_MAX:
        p.append(f"title: {len(head)} characters before the hashtags; keep it {TITLE_MAX} or fewer")
    words = head.split()
    if b and words and _flat(words[0]).startswith(_flat(b)[:5]):
        p.append(f'title: open with the topic people search for, not the brand ("{b}" can come after): "{head}"')
    topics = topic_tags(tags, t)
    lead = _flat("".join(words[:TITLE_WINDOW]))
    if topics and not any(_flat(x) in lead for x in topics):
        p.append(f'title: put a search keyword ({", ".join(topics[:4])}) in the first {TITLE_WINDOW} words: "{head}"')
    return p


def last_spoken(scenes: list[dict]) -> str:
    lines = (scenes[-1].get("lines") or []) if scenes else []
    return lines[-1] if lines else ""


def script_problems(s: dict, follow_line: str) -> list[str]:
    sc = s.get("scenes") or []
    if not sc or not sc[0].get("lines"):
        return ["hook: scene 1 needs a first line"]
    first = sc[0]["lines"][0]
    return (hook_problems(first) + loop_problems(first, last_spoken(sc), follow_line)
            + title_problems(s.get("title", ""), s.get("tags")))


def follow_index(lines: list[str], follow_line: str) -> int | None:
    for i, x in enumerate(lines):
        if x.strip() == follow_line:
            return i
    return None
