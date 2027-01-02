"""Send a PC step to Antigravity and read its answer, for every channel (channel factory v4; owner 2027-01-02:
"never hand the owner an Antigravity paste or ask him to fetch its answer"; "You can post it antigravity directly").

A cloud session writes a task file into agent_inbox/ of a repo Antigravity watches (today
blobbyworldllc-lab/gus-asks-why-pipeline, see its AGENT_BRIDGE.md), commits and pushes it to main, then pulls and
reads agent_inbox/<id>.result.json. Only "done" or "failed" is Antigravity's answer; a cloud runner's "replied" is
not. Plain code, no Claude.

  task(inbox, id, ...)  -> path of the written task (every required field checked first)
  answer(inbox, id)     -> the result dict once Antigravity has answered, else None"""
from __future__ import annotations

import json
from pathlib import Path

REQUIRED = ("id", "from", "project", "channel", "repo", "account_email", "github_user", "task", "commands", "status")
ANSWERED = ("done", "failed")


class Incomplete(ValueError):
    pass


def task(inbox: str | Path, id: str, *, project: str, channel: str, repo: str, account_email: str,
         github_user: str, what: str, commands: list[str], sender: str = "claude-duet") -> Path:
    t = {"id": id, "from": sender, "project": project, "channel": channel, "repo": repo,
         "account_email": account_email, "github_user": github_user, "task": what, "commands": list(commands),
         "status": "pending"}
    missing = [k for k in REQUIRED if not t.get(k)]
    if missing:
        raise Incomplete("task is missing " + ", ".join(missing))
    if any(w in " ".join(commands).lower() for w in ("password", "api_key=", "token=")):
        raise Incomplete("a task never carries a secret: let the PC read it where it is kept")
    p = Path(inbox) / f"{id}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(t, indent=1) + "\n")
    return p


def answer(inbox: str | Path, id: str) -> dict | None:
    p = Path(inbox) / f"{id}.result.json"
    if not p.exists():
        return None
    try:
        r = json.loads(p.read_text(encoding="utf-8-sig"))
    except ValueError:
        return None
    return r if r.get("status") in ANSWERED else None
