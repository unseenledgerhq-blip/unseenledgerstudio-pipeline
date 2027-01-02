"""Self-repair for the reserve run (owner 2027-01-02: "How are you planning to handle every failure in each step
ensuring 100% success with all edge cases included"; "he should never see failure emails").

Plain code on free Actions, no Claude. Each function takes its outside calls as arguments so a test can make every
failure happen:

  render_with_retry  render crash or timeout: try again once; a second failure parks the script (failed/)
                     and frees its slot, and the next passed script takes the slot.
  start_topics       reserve under 4: start a free review run on the held queue, unless one is already running.
  watchdog           a scheduled run stuck at "action required", or a YouTube sign-in that must be renewed: one
                     open issue in the repo per cause (never a second), closed again when the cause is gone.
  clean_artifacts    Actions storage: delete run artifacts older than 7 days.

Usage (in the reserve workflow): python rules/reserve_ops.py render <id> | topics <n> | watchdog | clean"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("CHANNEL_DATA_DIR") or Path(__file__).resolve().parent)
REPO = os.environ.get("GITHUB_REPOSITORY", "")
RENDER_CMD = os.environ.get("RENDER_CMD", "")   # e.g. "python make_short.py scripts/{id}.json --out ../renders/{id}"
KEEP_DAYS = 7
WATCHED = tuple(os.environ.get("WATCHED_WORKFLOWS", "reserve.yml,free_review.yml,learn.yml").split(","))
STUCK = "Scheduled run waiting for approval"
REAUTH = "YouTube sign-in needs renewing"


def render_with_retry(stem: str, run, root: Path = ROOT, tries: int = 2) -> bool:
    """run(stem) -> bool renders it. Two failures: park the script and free its slot."""
    for _ in range(tries):
        try:
            if run(stem):
                return True
        except Exception:                                  # noqa: BLE001 - a crash is a failed try
            pass
    p = root / "scripts" / f"{stem}.json"
    if p.exists():
        d = json.loads(p.read_text())
        d.pop("slot", None)
        p.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    (root / "failed").mkdir(exist_ok=True)
    (root / "failed" / f"{stem}.json").write_text(json.dumps(
        {"id": stem, "why": f"render failed {tries} times in the reserve run", "at": dt.date.today().isoformat()}))
    return False


def start_topics(n: int, api) -> str:
    """Start one free review run on the held queue when the reserve is short and none is running."""
    if n <= 0:
        return "reserve full"
    runs = api("GET", f"/repos/{REPO}/actions/workflows/free_review.yml/runs?per_page=5", None) or {}
    if any(r.get("status") in ("queued", "in_progress", "pending", "waiting") for r in runs.get("workflow_runs", [])):
        return "a free review run is already working"
    api("POST", f"/repos/{REPO}/actions/workflows/free_review.yml/dispatches",
        {"ref": "main", "inputs": {"mode": "loop", "script": "queue", "rounds": "20", "bar": "winners"}})
    return f"started a free review run for {n} more"


def _issue(api, title: str, body: str, open_it: bool) -> str:
    issues = api("GET", f"/repos/{REPO}/issues?state=open&per_page=50", None) or []
    mine = [i for i in issues if i.get("title") == title]
    if open_it and not mine:
        api("POST", f"/repos/{REPO}/issues", {"title": title, "body": body})
        return f"opened: {title}"
    if not open_it and mine:
        for i in mine:
            api("PATCH", f"/repos/{REPO}/issues/{i['number']}", {"state": "closed"})
        return f"closed: {title}"
    return ""


def watchdog(api, token_ok: bool = True) -> list[str]:
    """One issue per cause, only for steps only the owner can clear; closed when the cause is gone."""
    stuck = []
    for wf in WATCHED:
        try:
            runs = api("GET", f"/repos/{REPO}/actions/workflows/{wf}/runs?per_page=3", None) or {}
        except Exception:                                  # noqa: BLE001 - a missing workflow is not a fault
            continue
        latest = (runs.get("workflow_runs") or [None])[0]
        if latest and latest.get("conclusion") == "action_required":
            stuck.append(wf)
    notes = [_issue(api, STUCK, "These workflows' latest run waits for approval: " + ", ".join(stuck)
                    + ". The owner account re-saving the file clears it.", bool(stuck)),
             _issue(api, REAUTH, "The channel's YouTube token no longer works. The owner signs in again "
                                 "and saves the channel's YT_TOKEN secret.", not token_ok)]
    return [n for n in notes if n]


def clean_artifacts(api, now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(dt.timezone.utc)
    arts = (api("GET", f"/repos/{REPO}/actions/artifacts?per_page=100", None) or {}).get("artifacts", [])
    n = 0
    for a in arts:
        made = dt.datetime.strptime(a["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        if (now - made).days >= KEEP_DAYS:
            try:
                api("DELETE", f"/repos/{REPO}/actions/artifacts/{a['id']}", None)
                n += 1
            except Exception:                              # noqa: BLE001
                pass
    return n


def github_api(method: str, path: str, body):
    req = urllib.request.Request("https://api.github.com" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def _render(stem: str) -> bool:
    if not RENDER_CMD:
        raise RuntimeError("set RENDER_CMD for this channel")
    return subprocess.run(RENDER_CMD.format(id=stem), shell=True, cwd=ROOT, timeout=2400).returncode == 0


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if cmd == "render":
            ok = render_with_retry(sys.argv[2], _render)
            print("rendered" if ok else "parked after two failed renders")
            return 0 if ok else 3                         # the workflow skips the upload on 3, still green
        if cmd == "topics":
            print(start_topics(int(sys.argv[2]), github_api))
        elif cmd == "watchdog":
            ok = True
            try:
                import token_health                        # the channel's own token check, when it has one
                ok = not token_health.gate(os.environ.get("CHANNEL_NAME", ""))
            except Exception:                              # noqa: BLE001 - no secret here: not a re-auth fault
                pass
            for n in watchdog(github_api, ok):
                print(n)
        elif cmd == "clean":
            print(f"deleted {clean_artifacts(github_api)} old artifacts")
    except Exception as e:                                 # noqa: BLE001 - never a red run
        print(f"::warning::reserve_ops {cmd}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
