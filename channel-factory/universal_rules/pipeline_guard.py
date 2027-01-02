"""The universal rules in code, for every channel (owner 2027-01-02: "it should be part of any code logic inside
that project. So it's hard coded in the code itself ... so it never gets missed").

Every channel calls these, and tests/test_universal_rules.py fails the build if a step does not:
  before_review(script)  - first, before any review round, debate or render: a repeat concept is refused (code only).
  pass_bar(calibration)  - the pass mark is the calibrated bar (weakest posted winner on the free reviewers);
                           with no calibration nothing passes.
  may_post(script, low, calibration) - right before a post: no hold, still a new concept against the live channel,
                           and the free reviewers' lower score at or above the bar.
  never_red(fn, status)  - wraps a job's main: any quota, outage or bad input is saved as a skip, the job stays green.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import concepts  # noqa: E402


class Blocked(Exception):
    """A rule stopped this step; the reason is in the message."""


def _load(script) -> tuple[dict, str]:
    if isinstance(script, (str, Path)):
        p = Path(script)
        return json.loads(p.read_text()), p.stem
    return dict(script), str(script.get("id", ""))


def before_review(script, online: bool = True) -> None:
    spec, stem = _load(script)
    hit = concepts.duplicate(spec, concepts.taken(exclude_stem=stem, online=online), stem=stem)
    if hit:
        raise Blocked(f"duplicate concept: {hit['where']} {hit['id']} (\"{hit['title']}\"): {hit['why']}")


def pass_bar(calibration) -> float:
    p = Path(calibration)
    bar = json.loads(p.read_text()).get("bar") if p.exists() else None
    if bar is None:
        raise Blocked("not calibrated yet: score the posted winners with the free reviewers first")
    return float(bar)


def may_post(script, low: float | None, calibration, online: bool = True) -> None:
    spec, stem = _load(script)
    if spec.get("hold"):
        raise Blocked(f"held: {spec['hold']}")
    hit = concepts.posted_duplicate(spec, exclude_stem=stem, online=online)
    if hit:
        raise Blocked(f"duplicate concept: {hit['where']} {hit['id']}: {hit['why']}")
    bar = pass_bar(calibration)
    if low is None or float(low) < bar:
        raise Blocked(f"free review {low} is under the calibrated bar {bar}")


def never_red(fn, status, *args, **kwargs):
    """Run fn; on any error save {state: skipped, why} to status and return None (the job stays green)."""
    status = Path(status)
    status.parent.mkdir(parents=True, exist_ok=True)
    try:
        out = fn(*args, **kwargs)
        state = {"state": "done", "result": out if isinstance(out, (dict, list, str, int, float)) else str(out)}
    except BaseException as e:                          # noqa: BLE001 - reported, never a red job
        if isinstance(e, KeyboardInterrupt):
            raise
        out = None
        state = {"state": "skipped", "why": f"{type(e).__name__}: {e}"[:1500],
                 "where": traceback.format_exc().strip().splitlines()[-3:]}
        print(f"::warning::skipped: {state['why']}")
    state["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    status.write_text(json.dumps(state, indent=1, default=str) + "\n")
    return out
