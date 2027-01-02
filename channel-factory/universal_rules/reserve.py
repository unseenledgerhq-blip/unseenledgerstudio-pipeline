"""Ready reserve, for every channel (channel factory v4) (owner 2027-01-02: "The queue always has 2 private shorts in reserve which keeps filling up. Any day
2 shorts gets posted for all channels no exceptions"; "Make it 4 in reserve. All queues fill up at 4").

Plain code, no Claude. Every Short in the reserve has passed both gates and the render gate, and is uploaded private
with YouTube's publishAt set to its slot, so YouTube makes it public on time by itself. Slots are 12:00 and 18:30 US
Eastern, every day. The reserve run (every 15 minutes on free Actions) does, in order:

  1. late()      - a slot that passed 10+ minutes ago whose video is still private: make it public (retried every
                   run); after 2 hours, the next reserve Short takes that slot's place at once.
  2. plan()      - the next Short to upload: a script that passed both gates, not posted, not a repeat, with the
                   first free slot at least LEAD_H hours ahead. Its hold is released and its slot written in.
  3. self_check() - every slot in the next 48 hours has a Short; how many topics to start when the reserve is short.

Usage: python rules/reserve.py plan|check|late   (plan prints the script id to upload, or nothing)"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import os
ROOT = Path(os.environ.get("CHANNEL_DATA_DIR") or Path(__file__).resolve().parent)
CHANNEL = os.environ.get("CHANNEL_NAME", "")   # the channel name upload code signs in with
ET = ZoneInfo("America/New_York")
SLOTS_ET = ("12:00", "18:30")   # 2 Shorts a day, every day (owner 2027-01-02)
RESERVE = 4                     # Shorts uploaded private with a slot, ahead of time (owner: "Make it 4 in reserve")
LEAD_H = 3                      # uploaded at least this many hours before its slot ("at least few hours")
HORIZON_H = 48                  # the self-check covers the next 48 hours
LATE_MIN = 10                   # a slot 10 minutes past with a still-private video is late
GIVE_UP_H = 2                   # after 2 hours of failed publishing, the next reserve Short takes the slot
UTC = dt.timezone.utc


def _iso(t: dt.datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def slots(now: dt.datetime, hours: float, slots_et=SLOTS_ET) -> list[dt.datetime]:
    """Every slot from now to now + hours, in UTC, oldest first."""
    out, day = [], now.astimezone(ET).date()
    end = now + dt.timedelta(hours=hours)
    while True:
        for s in slots_et:
            h, m = (int(x) for x in s.split(":"))
            t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET).astimezone(UTC)
            if now <= t <= end:
                out.append(t)
        day += dt.timedelta(days=1)
        if dt.datetime(day.year, day.month, day.day, tzinfo=ET).astimezone(UTC) > end:
            return out


def records(root: Path = ROOT) -> dict[str, dict]:
    out = {}
    for p in sorted((root / "uploads").glob("*.json")):
        if p.name.startswith("_"):
            continue
        try:
            out[p.stem] = json.loads(p.read_text())
        except ValueError:
            continue
    return out


def reserve(now: dt.datetime, root: Path = ROOT) -> list[dict]:
    """Uploaded Shorts still waiting for their slot (private with a future publishAt), oldest slot first."""
    out = [dict(r, stem=k) for k, r in records(root).items()
           if r.get("publish_at") and r.get("privacy") != "public" and _parse(r["publish_at"]) > now]
    return sorted(out, key=lambda r: r["publish_at"])


def taken(root: Path = ROOT) -> set[str]:
    t = {r["publish_at"] for r in records(root).values() if r.get("publish_at")}
    for p in (root / "scripts").glob("*.json"):       # a slot written into a script that is being uploaded
        try:
            s = json.loads(p.read_text()).get("slot")
        except ValueError:
            continue
        if s and not (root / "uploads" / p.name).exists():
            t.add(s)
    return t


def free_slot(now: dt.datetime, root: Path = ROOT) -> str | None:
    """The first slot at least LEAD_H hours ahead that no Short holds (looking up to 14 days out)."""
    used = taken(root)
    for t in slots(now + dt.timedelta(hours=LEAD_H), 24 * 14):
        if _iso(t) not in used:
            return _iso(t)
    return None


def passed(spec: dict) -> bool:
    """Both review gates passed and nothing but its hold stops it (format v2 checks included)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gates
    if not (gates.topic(spec)[0] and gates.video(spec)[0]):
        return False
    try:                                                   # a channel's own format checks, when it has them
        import format2
    except ImportError:
        return True
    return not [p for p in format2.check(spec) if not p.startswith("held")]


def ready(root: Path = ROOT) -> list[str]:
    """Scripts that passed every check and are not uploaded, set aside or repeats, in id order."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    out = []
    for p in sorted((root / "scripts").glob("*.json")):
        if (root / "uploads" / p.name).exists() or (root / "failed" / p.name).exists():
            continue
        try:
            spec = json.loads(p.read_text())
        except ValueError:
            continue
        if not passed(spec):
            continue
        import concepts
        if concepts.posted_duplicate(spec, exclude_stem=p.stem):
            continue
        out.append(p.stem)
    return out


def plan(now: dt.datetime, root: Path = ROOT) -> dict:
    """The next Short to upload into the reserve, with its slot; releases its hold. {} when the reserve is full
    or nothing has passed yet."""
    for stem in ready(root):
        p = root / "scripts" / f"{stem}.json"
        spec = json.loads(p.read_text())
        if spec.get("publish") == "now":                  # owner 2027-01-02: "I need to post now"
            spec.pop("hold", None)
            p.write_text(json.dumps(spec, indent=1, ensure_ascii=False))
            return {"id": stem, "slot": "now"}
    if len(reserve(now, root)) >= RESERVE:
        return {}
    for stem in ready(root):                              # one picked earlier and still being uploaded
        sl = json.loads((root / "scripts" / f"{stem}.json").read_text()).get("slot")
        if sl and _parse(sl) - now >= dt.timedelta(minutes=15):
            return {"id": stem, "slot": sl}
    for stem in ready(root):
        slot = free_slot(now, root)
        if not slot:
            return {}
        p = root / "scripts" / f"{stem}.json"
        spec = json.loads(p.read_text())
        spec.pop("hold", None)                             # owner 2027-01-01: "Yes, post as they pass"
        spec["slot"] = slot
        p.write_text(json.dumps(spec, indent=1, ensure_ascii=False))
        return {"id": stem, "slot": slot}
    return {}


def self_check(now: dt.datetime, root: Path = ROOT) -> dict:
    """Which slots in the next 48 hours have a Short, and how many new topics to start now."""
    held = {r["publish_at"]: r["stem"] for r in reserve(now, root)}
    want = [_iso(t) for t in slots(now, HORIZON_H)]
    rd = ready(root)
    short = max(0, RESERVE - len(held) - len(rd))
    return {"slots": {s: held.get(s, "") for s in want}, "missing": [s for s in want if s not in held],
            "reserve": len(held), "ready": rd, "start_topics": short}


def late(now: dt.datetime, root: Path = ROOT) -> list[dict]:
    """Slots already past LATE_MIN minutes whose video the record still shows as not public."""
    out = []
    for k, r in records(root).items():
        if not r.get("publish_at") or r.get("privacy") == "public" or r.get("publish_failed"):
            continue
        age = (now - _parse(r["publish_at"])).total_seconds() / 60
        if age >= LATE_MIN:
            out.append(dict(r, stem=k, late_min=round(age), give_up=age >= GIVE_UP_H * 60))
    return out


def fix_late(now: dt.datetime, yt_status, yt_publish, root: Path = ROOT) -> list[str]:
    """For each late slot: read its real status; public already -> record it; else make it public. After
    GIVE_UP_H hours of failures, mark it and move the next reserve Short into the slot (publish it now)."""
    notes = []
    for r in late(now, root):
        rec = root / "uploads" / f"{r['stem']}.json"
        d = json.loads(rec.read_text())
        try:
            st = yt_status(r["video_id"])
            if st != "public":
                yt_publish(r["video_id"])
                st = yt_status(r["video_id"])
        except Exception as e:                             # noqa: BLE001 - retried next run, never a red run
            st = f"error: {e}"[:200]
        if st == "public":
            d["privacy"] = "public"
            notes.append(f"{r['stem']}: public")
        elif r["give_up"]:
            d["publish_failed"] = st
            nxt = reserve(now, root)
            if nxt:
                try:
                    yt_publish(nxt[0]["video_id"])
                    n = root / "uploads" / f"{nxt[0]['stem']}.json"
                    nd = json.loads(n.read_text())
                    nd["privacy"] = yt_status(nxt[0]["video_id"])
                    nd["moved_from"] = nd.get("publish_at")
                    nd["publish_at"] = r["publish_at"]
                    n.write_text(json.dumps(nd, indent=1))
                    notes.append(f"{r['stem']}: gave up ({st}); {nxt[0]['stem']} took its slot")
                except Exception as e:                     # noqa: BLE001
                    notes.append(f"{r['stem']}: gave up; next reserve Short failed too: {e}"[:200])
        else:
            notes.append(f"{r['stem']}: still {st}, retrying next run")
        rec.write_text(json.dumps(d, indent=1))
    return notes


def main() -> int:
    now = dt.datetime.now(UTC)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "plan":
        p = plan(now)
        print(p.get("id", ""))
    elif cmd == "check":
        c = self_check(now)
        print(json.dumps(c, indent=1))
        if c["missing"]:
            print(f"::warning::{len(c['missing'])} slot(s) in the next 48 hours have no Short yet; "
                  f"reserve {c['reserve']} of {RESERVE}, {len(c['ready'])} ready")
    elif cmd == "late":
        import youtube_auth                                # the channel's own: youtube_auth.youtube(name) -> API client
        yt = youtube_auth.youtube(CHANNEL)

        def status(vid):
            return yt.videos().list(part="status", id=vid).execute()["items"][0]["status"]["privacyStatus"]

        def publish(vid):
            st = yt.videos().list(part="status", id=vid).execute()["items"][0]["status"]
            yt.videos().update(part="status", body={"id": vid, "status": {
                "privacyStatus": "public", "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids", False),
                "containsSyntheticMedia": True}}).execute()
        for n in fix_late(now, status, publish):
            print(n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
