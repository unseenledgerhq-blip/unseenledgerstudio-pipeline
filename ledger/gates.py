"""The two quality gates, shared with Gus Asks Why (blobbyworldllc-lab/gus-asks-why-pipeline topics/gates.py, owner
2026-12-28/30: "Is it not a universal rule? ... make sure it's perfectly aligned"). Keep the two in step.

Gate 1, the script (before any storyboard render): at least two independent reviewers score EVERY line of
TOPIC_RUBRIC 0-10. Pass: every reviewer overall >= PASS and every line >= ITEM_MIN. A missing line fails.
A score counts only for the exact narration it was given (lines_hash): change a line and it is scored again.
Gate 2, the video (after one low-res render of that exact script): the same, on VIDEO_RUBRIC, keyed by script_hash.
What each line means: docs/RUBRIC.md. gates.audience(spec) adds code-only notes from real viewer data
(ledger/learn.py: predicted score vs the channel median, lines like the ones viewers left on): advisory, no tokens. Scores live in ledger/gate_scores.json:
  {"topic": {"<script id>": {"lines_hash": ..., "date": ..., "reviewers": {"<name>": {"overall": 9, "items": {...}}}}},
   "video": {"<script_hash>": {"id": "<script id>", "date": ..., "reviewers": {...}}}}
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCORES = ROOT / "gate_scores.json"
PASS = 8.0                   # Gus pass mark (owner 2026-12-28: "above 7.5 or 8")
MIN_REVIEWERS = 2
ITEM_MIN = 7.5
VIDEO_KEYS = ("title", "scenes", "world", "narrator")
# Gus lines, plus "place" (owner 2026-12-30: "It looks like an office building", the place must read in 1 second)
TOPIC_RUBRIC = ("topic_potential", "hook", "what", "number", "how", "interesting", "clarity", "dialogue",
                "payoff_loop", "storyboard", "place", "cold_open")
VIDEO_RUBRIC = ("hook", "acting_motion", "steady_camera", "clarity", "pacing", "voice_sound", "payoff_loop",
                "title_frame0", "place")


FREE = ROOT / "free_reviews" / "_gate_scores.json"   # written by the free review run (its workflow saves free_reviews/)


def load(path: Path | None = None) -> dict:
    """The scores. With no path: ledger/gate_scores.json plus the free review run's scores, newer date winning."""
    p = path or SCORES
    out = json.loads(p.read_text()) if p.exists() else {"topic": {}, "video": {}}
    if path is None and FREE.exists():
        free = json.loads(FREE.read_text())
        for kind in ("topic", "video"):
            for key, entry in (free.get(kind) or {}).items():
                old = out.setdefault(kind, {}).get(key)
                if not old or str(entry.get("date", "")) >= str(old.get("date", "")):
                    out[kind][key] = entry
    return out


def lines_of(spec: dict) -> list[str]:
    return [ln for sc in spec.get("scenes") or [] for ln in sc.get("lines") or []]


def lines_hash(spec: dict) -> str:
    return hashlib.sha256(json.dumps(lines_of(spec), ensure_ascii=False).encode()).hexdigest()[:16]


def script_hash(spec: dict) -> str:
    blob = json.dumps({k: spec.get(k) for k in VIDEO_KEYS}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _passes(entry: dict | None, rubric: tuple) -> tuple[bool, str]:
    if not entry:
        return False, "not reviewed yet"
    marks = entry.get("reviewers", {})
    # free reviewers carry the mark calibrated on the posted winners ("pass", "item_min"); others use 8 and 7.5
    pass_mark = float(entry.get("pass", PASS))
    item_min = float(entry.get("item_min", ITEM_MIN))
    if len(marks) < MIN_REVIEWERS:
        return False, f"only {len(marks)} reviewer(s), needs {MIN_REVIEWERS}"
    for name, m in marks.items():
        items = m.get("items", {}) if isinstance(m, dict) else {}
        missing = [k for k in rubric if k not in items]
        if missing:
            return False, f"{name} did not score {', '.join(missing)} (every rubric line must be scored)"
        weak = [f"{k} {items[k]}" for k in rubric if items[k] < item_min]
        if weak:
            return False, f"{name}: under {item_min} on {', '.join(weak)}"
    low = min(float(m["overall"]) for m in marks.values())
    if low < pass_mark:
        return False, f"lowest reviewer score {low} is under {pass_mark}"
    return True, f"lowest reviewer score {low}"


def topic(spec: dict, scores: dict | None = None) -> tuple[bool, str]:
    entry = (scores or load()).get("topic", {}).get(spec.get("id", ""))
    if entry and entry.get("lines_hash") != lines_hash(spec):
        return False, "the script changed since it was scored: score it again"
    return _passes(entry, TOPIC_RUBRIC)


def video(spec: dict, scores: dict | None = None) -> tuple[bool, str]:
    return _passes((scores or load()).get("video", {}).get(script_hash(spec)), VIDEO_RUBRIC)


def audience(spec: dict) -> list[str]:
    """What real viewers did, for the final check and the reviewers (ledger/learn.py). Advisory; never raises."""
    try:
        import learn
        return learn.audience_notes(spec)
    except Exception:  # noqa: BLE001
        return []
