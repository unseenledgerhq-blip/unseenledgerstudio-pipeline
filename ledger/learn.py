"""Analytics growth loop: learn from every past Short, feed it back into the next ones. Free, no Claude at runtime.

Owner 2027-01-02: "completely independently looking at analytics ... learning from the past videos, identifying
which video stopped where with views ... continuously keep improving ... views going up, subscribers going up, and
we are monetizing." Also: "pass this logic to new channel factory. So these rules are universally applicable."

What one run does (GitHub Actions "Analytics loop", ledger/workflows/learn.yml, 4 times a day):
  1. Pull (YouTube Data API + YouTube Analytics API, key with yt-analytics.readonly):
     per-video views, engaged views, % watched, watch minutes, subscribers gained; each Short's daily views since it
     went up; each Short's retention curve (100 points); channel totals by content type for the YPP tracker.
  2. Learn (plain code):
     - views over time and the day views stopped growing ("stalled_on");
     - where viewers left: swipe-away by 3 s, the steepest loss after that, and the script line spoken then
       (the render's own timeline when the upload record keeps it, else estimated from the words);
     - an outcome score per Short: views vs the channel median ^0.5 x % watched ^0.3 x stay rate ^0.2;
     - lifts: how much each script trait (format, question title, question hook, story type, place, length)
       raises the score, shrunk toward 1 so one Short can't decide (K pseudo-Shorts at lift 1);
     - plain lessons for the free reviewers' prompts.
  3. Track monetization against the YouTube Partner Program bars (rules change on 2027-02-01) with an ETA at the
     last 7 days' pace.
  4. Write JSON under OUT (ledger/learned/). Posts nothing to anyone.
Used by: next_script.py (learn.prefer: the queued script predicted to retain best posts first, once 6+ Shorts are
scored), free_review.py (learn.prompt_block in every reviewer prompt), gates.py (gates.audience: code-only notes).

Never red: every call has retries with backoff; quota and permission errors are clean skips (no retry); any part
that fails leaves the others; main() always returns 0 and writes _status.json with the reason.
Channel-agnostic (channel factory): set CHANNEL / TOKEN_ENV / paths by env (LEARN_CHANNEL, LEARN_TOKEN_ENV,
LEARN_OUT, LEARN_SCRIPTS, LEARN_UPLOADS) or edit the constants below; nothing else is channel-specific.
Usage: python ledger/learn.py [--with-stats]  (needs the channel key in YT_TOKEN_UNSEEN_LEDGER or ALL_SECRETS)
       python ledger/learn.py --offline  (learn from the last saved uploads/_stats.json, no network)"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import socket
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHANNEL = os.environ.get("LEARN_CHANNEL", "Unseen Ledger")
TOKEN_ENV = os.environ.get("LEARN_TOKEN_ENV", "YT_TOKEN_UNSEEN_LEDGER")
OUT = Path(os.environ.get("LEARN_OUT", ROOT / "learned"))
SCRIPTS = Path(os.environ.get("LEARN_SCRIPTS", ROOT / "scripts"))
UPLOADS = Path(os.environ.get("LEARN_UPLOADS", ROOT / "uploads"))
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"

MIN_AGE_DAYS = 2          # a Short is scored once it is 2 days old
SHORT_MAX_S = 180         # longer uploads (the weekly long video) are not learned from as Shorts
K_SHRINK = 2              # pseudo-Shorts at lift 1 added to every trait group
CONFIDENT_N = 6           # scored Shorts before learn.prefer reorders the queue
MAX_CURVES = 40           # per-video analytics calls per run (quota guard)
SWIPE_S = 3.0             # loss by this second = swiped away
STEEP_WINDOW_S = 1.5      # steepest loss measured over this span
STALL_MIN, STALL_PCT = 3, 0.03
PAUSE_WORDS = 1.0         # pause after each line, in word-lengths, for estimated timing
DAYS = 86400

# YouTube Partner Program bars. Official page (support.google.com/youtube/answer/72851) gives the current bars and
# says the programme changes on 2027-02-01; the new bars are as reported (shortsgate.app/ypp-requirements-2027,
# checked 2027-01-02). Edit here if YouTube publishes other numbers.
YPP = [
    {"from": "2000-01-01",
     "full": {"subs": 1000, "watch_hours": 4000, "shorts_views_90d": 10_000_000},
     "early": {"subs": 500, "uploads_90d": 3, "watch_hours": 3000, "shorts_views_90d": 3_000_000}},
    {"from": "2027-02-01",
     "full": {"subs": 1000, "watch_hours": 8000, "shorts_views_90d": 20_000_000},
     "early": {"subs": 500, "uploads_90d": 3, "watch_hours": 3000, "shorts_views_90d": 3_000_000}},
]


class Skip(Exception):
    """A part that can't run now (quota, permission, outage): recorded, never red."""


# ---------------------------------------------------------------- small helpers
def load_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return {} if default is None else default


def save_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=False) + "\n")


def parse_duration(iso) -> float:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", str(iso or ""))
    if not m or not iso:
        return 0.0
    d, h, mi, s = (float(x) if x else 0.0 for x in m.groups())
    return d * DAYS + h * 3600 + mi * 60 + s


def spoken_lines(spec: dict) -> list[str]:
    return [str(ln) for sc in (spec or {}).get("scenes") or [] for ln in sc.get("lines") or []]


def _nwords(s: str) -> int:
    return len(str(s).split())


# ---------------------------------------------------------------- which line was said at second t
def line_times(spec: dict, duration: float, timeline: list | None) -> list[dict]:
    """[{start, end, line, source}] for every spoken line. A scene's lines share its time by word count."""
    out = []
    if timeline:
        for sc in timeline:
            lines = [str(x) for x in sc.get("lines") or []]
            t0, dur = float(sc.get("start", 0)), float(sc.get("dur", 0))
            tot = sum(_nwords(x) for x in lines) or 1
            t = t0
            for ln in lines:
                end = t + dur * _nwords(ln) / tot
                out.append({"start": round(t, 2), "end": round(end, 2), "line": ln, "source": "render timeline"})
                t = end
        return out
    lines = spoken_lines(spec)
    if not lines or duration <= 0:
        return []
    weight = [_nwords(x) + PAUSE_WORDS for x in lines]
    tot, t = sum(weight), 0.0
    for ln, w in zip(lines, weight):
        end = t + duration * w / tot
        out.append({"start": round(t, 2), "end": round(end, 2), "line": ln, "source": "estimated from words"})
        t = end
    out[-1]["end"] = round(duration, 6)
    return out


def line_at(times: list[dict], t: float) -> dict | None:
    for x in times or []:
        if x["start"] <= t < x["end"]:
            return x
    return times[-1] if times and t >= times[-1]["end"] else None


# ---------------------------------------------------------------- retention: where viewers left
def _value_at(pts: list, t: float, start: float) -> float:
    prev_t, prev_w = 0.0, start
    for pt, w in pts:
        if pt >= t:
            if pt == prev_t:
                return w
            return prev_w + (w - prev_w) * (t - prev_t) / (pt - prev_t)
        prev_t, prev_w = pt, w
    return prev_w


def drop_off(curve: list, duration: float) -> dict:
    """curve: [[elapsed ratio 0-1, audience watch ratio]]. Returns swipe loss by 3 s, the steepest loss after it
    (seconds, share of the starting audience), the share kept near the end and the half-life in seconds."""
    pts = sorted((float(t), float(w)) for t, w in curve or [])
    if len(pts) < 3 or duration <= 0:
        return {}
    start = max(1.0, pts[0][1]) if pts[0][0] > 0.02 else pts[0][1]
    if start <= 0:
        return {}
    step = (pts[-1][0] - pts[0][0]) / max(1, len(pts) - 1) or 0.01
    win = max(1, round((STEEP_WINDOW_S / duration) / step))
    best = (0.0, None)
    for i in range(len(pts) - win):
        t_i, t_j = pts[i][0], pts[i + win][0]
        if t_i * duration < SWIPE_S - 0.5 or t_j > 0.95:
            continue
        loss = pts[i][1] - pts[i + win][1]
        if loss > best[0]:
            seg = range(i, i + win)
            j = max(seg, key=lambda k: pts[k][1] - pts[k + 1][1])
            best = (loss, pts[j + 1][0])
    end_pts = [w for t, w in pts if t <= 0.95]
    half = next((t for t, w in pts if w < 0.5 * start), None)
    return {"swipe_loss": round((start - _value_at(pts, SWIPE_S / duration, start)) / start, 3),
            "steepest": {"at_s": round((best[1] or 0) * duration, 1), "loss": round(best[0] / start, 3)},
            "kept_at_end": round((end_pts[-1] if end_pts else pts[-1][1]) / start, 3),
            "half_life_s": round(half * duration, 1) if half is not None else None}


# ---------------------------------------------------------------- views over time
def views_curve(daily: dict, today: dt.date | None = None) -> dict:
    """daily {date: views that day} -> day1, day3, day7, total, and the day views stopped growing."""
    today = today or dt.date.today()
    days = sorted((d, int(v or 0)) for d, v in (daily or {}).items() if d < today.isoformat())
    if not days:
        return {"total": 0, "stalled_on": None}
    vals = [v for _, v in days]
    cum = [sum(vals[:i + 1]) for i in range(len(vals))]
    out = {"day1": cum[0], "day3": cum[min(2, len(cum) - 1)], "day7": cum[min(6, len(cum) - 1)],
           "total": cum[-1], "stalled_on": None}
    for i in range(1, len(vals) - 1):
        cut = max(STALL_MIN, STALL_PCT * cum[i - 1])
        if all(v < cut for v in vals[i:]):
            out.update(stalled_on=days[i][0], views_at_stall=cum[i - 1])
            break
    return out


# ---------------------------------------------------------------- learning
def _title_head(title: str) -> str:
    return re.split(r"\s#", str(title or ""), maxsplit=1)[0].strip()


def features(spec: dict) -> dict:
    spec = spec or {}
    lines = spoken_lines(spec)
    f = {"format": "v2" if spec.get("format") == 2 else "v1",
         "title": "question" if _title_head(spec.get("title", "")).endswith("?") else "statement",
         "place": "yes" if (spec.get("world") or {}).get("place") else "no"}
    if lines:
        f["hook"] = "question" if lines[0].rstrip().endswith("?") else "statement"
        f["length"] = "up to 90 words" if sum(_nwords(x) for x in lines) <= 90 else "over 90 words"
    st = spec.get("story_type")
    if not st:
        try:
            import rank
            st = rank.type_of(str(spec.get("id", "")), spec)
        except Exception:  # noqa: BLE001
            st = "other"
    f["story_type"] = str(st).strip().lower() or "other"
    return f


def outcome_scores(videos: dict, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    rows = {}
    for vid, v in (videos or {}).items():
        try:
            age = (today - dt.date.fromisoformat(str(v.get("published"))[:10])).days
        except ValueError:
            continue
        if float(v.get("duration_s") or 0) > SHORT_MAX_S:
            continue
        if v.get("privacy") == "public" and age >= MIN_AGE_DAYS:
            rows[vid] = v
    if not rows:
        return {}
    med = lambda key: statistics.median([float(v[key]) for v in rows.values() if v.get(key)] or [0]) or None
    mv, mp, ms = med("views"), med("avg_view_pct"), med("stay_rate")
    out = {}
    for vid, v in rows.items():
        s = math.sqrt(max(float(v.get("views") or 0), 0.5) / (mv or 1))
        if mp and v.get("avg_view_pct"):
            s *= (float(v["avg_view_pct"]) / mp) ** 0.3
        if ms and v.get("stay_rate"):
            s *= (float(v["stay_rate"]) / ms) ** 0.2
        out[vid] = round(s, 4)
    return out


def learn_weights(videos: dict, loader, today: dt.date | None = None) -> dict:
    scores = outcome_scores(videos, today)
    groups: dict = {}
    for vid, s in scores.items():
        v = videos[vid]
        sp = None
        try:
            sp = loader(v.get("script")) if v.get("script") else None
        except Exception:  # noqa: BLE001
            sp = None
        sp = sp or {"title": v.get("title", ""), "id": v.get("script", "")}
        for k, val in features(sp).items():
            groups.setdefault(k, {}).setdefault(val, []).append(math.log(s))
    lifts = {k: {val: {"lift": round(math.exp(sum(L) / (len(L) + K_SHRINK)), 3), "n": len(L)}
                 for val, L in vals.items()} for k, vals in groups.items()}
    return {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%MZ"), "scored": len(scores),
            "confident": len(scores) >= CONFIDENT_N, "k_shrink": K_SHRINK, "scores": scores, "lifts": lifts}


def predict(spec: dict, weights: dict) -> float:
    """Predicted score vs the channel median (1.0 = median). Mean of the learned log-lifts of the script's traits."""
    lifts = (weights or {}).get("lifts") or {}
    logs = [math.log(lifts[k][v]["lift"]) for k, v in features(spec).items()
            if k in lifts and v in lifts[k] and lifts[k][v].get("lift", 0) > 0]
    return round(math.exp(sum(logs) / len(logs)), 3) if logs else 1.0


def prefer(order: list[str], weights: dict, loader) -> list[str]:
    """next_script.py: queued scripts predicted to retain best first (stable), only once CONFIDENT_N are scored."""
    if not order or not (weights or {}).get("confident"):
        return list(order)

    def p(stem):
        try:
            sp = loader(stem)
        except Exception:  # noqa: BLE001
            sp = None
        return predict(sp, weights) if sp else 1.0
    pred = {s: p(s) for s in order}
    return sorted(order, key=lambda s: (-pred[s], order.index(s)))


def queue_order(stems: list[str]) -> list[str]:
    """next_script.py entry point: learn.prefer with the saved weights and the queued scripts. Never raises."""
    try:
        return prefer(stems, load_json(OUT / "weights.json"), load_spec)
    except Exception:  # noqa: BLE001
        return list(stems)


LABEL = {"format": "Format", "title": "Titles", "hook": "First lines", "story_type": "Story type",
         "place": "A real place on screen", "length": "Scripts"}


def lessons(analysis: dict, weights: dict) -> list[str]:
    """Short plain lessons for the free reviewers' prompts (and the owner's dashboard)."""
    out = []
    vids = (analysis or {}).get("videos") or {}
    drops = [v for v in vids.values() if (v.get("drop") or {}).get("steepest", {}).get("loss", 0) >= 0.05
             and v.get("drop_line")]
    for v in sorted(drops, key=lambda v: -v["drop"]["steepest"]["loss"])[:3]:
        d, ln = v["drop"]["steepest"], v["drop_line"]
        est = " (timing estimated)" if ln.get("source") != "render timeline" else ""
        out.append(f'"{v.get("title")}": {round(100 * d["loss"])}% of viewers left around {d["at_s"]} s, '
                   f'during "{ln["line"]}"{est}.')
    sw = [v["drop"]["swipe_loss"] for v in vids.values() if (v.get("drop") or {}).get("swipe_loss") is not None]
    if len(sw) >= 2:
        out.append(f"Typical swipe-away in the first 3 s: {round(100 * statistics.median(sw))}% of viewers.")
    seen: dict = {}                                     # traits that split the same Shorts the same way: one line
    for k, vals in ((weights or {}).get("lifts") or {}).items():
        ok = {val: x for val, x in vals.items() if x["n"] >= 2}
        if len(ok) >= 2:
            hi = max(ok, key=lambda val: ok[val]["lift"])
            lo = min(ok, key=lambda val: ok[val]["lift"])
            r = ok[hi]["lift"] / ok[lo]["lift"]
            if r >= 1.3:
                key = (ok[hi]["n"], ok[lo]["n"], round(r, 1))
                seen.setdefault(key, []).append(f'{LABEL.get(k, k)} "{hi}" over "{lo}"')
    for (n_hi, n_lo, r), names in sorted(seen.items(), key=lambda x: -x[0][2]):
        out.append(f"{'; '.join(names)}: {r:.1f}x the score ({n_hi} vs {n_lo} Shorts, views x % watched).")
    return out[:8]


def _drop_words(analysis: dict) -> float | None:
    w = [_nwords(v["drop_line"]["line"]) for v in ((analysis or {}).get("videos") or {}).values()
         if v.get("drop_line") and (v.get("drop") or {}).get("steepest", {}).get("loss", 0) >= 0.1]
    return statistics.median(w) if len(w) >= 3 else None


def audience_notes(spec: dict, weights: dict | None = None, analysis: dict | None = None) -> list[str]:
    """Code-only notes from real viewer data, for gates.audience and the reviewers. Never raises."""
    try:
        weights = load_json(OUT / "weights.json") if weights is None else weights
        if not (weights or {}).get("lifts"):
            return []
        p = predict(spec, weights)
        f = features(spec)
        lifts = weights["lifts"]
        parts = sorted(((k, v, lifts[k][v]["lift"]) for k, v in f.items() if k in lifts and v in lifts[k]),
                       key=lambda x: x[2])
        why = ", ".join(f"{LABEL.get(k, k).lower()} {v} x{lift:.2f}" for k, v, lift in parts[:2])
        notes = [f"predicted {p:.2f}x the channel median from {weights.get('scored', 0)} scored Shorts"
                 + (f" (weakest traits: {why})" if why else "")]
        cap = _drop_words(load_json(OUT / "videos.json") if analysis is None else analysis)
        if cap:
            long = [ln for ln in spoken_lines(spec) if _nwords(ln) > cap]
            if long:
                notes.append(f"{len(long)} line(s) longer than {int(cap)} words, the typical line viewers left on: "
                             f'"{long[0]}"')
        return notes
    except Exception:  # noqa: BLE001
        return []


def prompt_block(spec: dict, weights: dict | None = None, analysis: dict | None = None) -> str:
    """Text for the free reviewers: what real viewers did. Empty when nothing is learned yet."""
    try:
        weights = load_json(OUT / "weights.json") if weights is None else weights
        analysis = load_json(OUT / "videos.json") if analysis is None else analysis
        tips = lessons(analysis, weights)
        notes = audience_notes(spec, weights, analysis)
        if not tips and not notes:
            return ""
        return ("What real viewers did on this channel (YouTube Analytics; use it when you score hook, "
                "clarity, pacing and topic_potential):\n" + "\n".join(f"- {x}" for x in tips + notes))
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- monetization
def ypp_rules(day: dt.date) -> dict:
    rules = [r for r in YPP if r["from"] <= day.isoformat()]
    return rules[-1]


def ypp_progress(tot: dict, today: dt.date) -> dict:
    rules = ypp_rules(today)
    pace = tot.get("pace") or {}
    have = {"subs": tot.get("subs", 0), "watch_hours": tot.get("watch_hours_365d", 0.0),
            "shorts_views_90d": tot.get("shorts_views_90d", 0), "uploads_90d": tot.get("uploads_90d", 0)}
    per_day = {"subs": pace.get("subs_per_day"), "watch_hours": pace.get("watch_hours_per_day"),
               "shorts_views_90d": pace.get("shorts_views_per_day"), "uploads_90d": None}

    def eta(key, need):
        left = need - have[key]
        if left <= 0:
            return 0
        r = per_day[key]
        return math.ceil(left / r) if r and r > 0 else None

    tiers = {}
    for name, bar in (("full", rules["full"]), ("early", rules["early"])):
        t = {k: {"have": round(have[k], 1), "need": need, "pct": round(min(100.0, 100.0 * have[k] / need), 1)}
             for k, need in bar.items()}
        e = {k: eta(k, need) for k, need in bar.items()}
        alt = [e[k] for k in ("watch_hours", "shorts_views_90d") if e[k] is not None]
        either = min(alt) if alt else None
        must = [e["subs"]] + ([e["uploads_90d"]] if "uploads_90d" in bar else [])
        t["eligible"] = all(x == 0 for x in must) and either == 0
        t["eta_days"] = None if either is None or any(x is None for x in must) else max([either] + must)
        tiers[name] = t
    return {"rules_from": rules["from"], "rules_source": "support.google.com/youtube/answer/72851; 2027-02-01 bars "
            "as reported by shortsgate.app/ypp-requirements-2027", "pace": pace, "tiers": tiers}


# ---------------------------------------------------------------- calls that never go red
def _reason(e: Exception) -> tuple[int | None, str]:
    status = getattr(getattr(e, "resp", None), "status", None)
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    reason = ""
    try:
        body = json.loads(getattr(e, "content", b"") or b"{}")
        reason = ((body.get("error") or {}).get("errors") or [{}])[0].get("reason", "")
    except (ValueError, AttributeError, TypeError):
        pass
    return status, reason or str(e)[:160]


def retry(fn, tries: int = 4, sleep=time.sleep, base: float = 2.0):
    last = ""
    for k in range(tries):
        try:
            return fn()
        except (socket.timeout, TimeoutError, ConnectionError) as e:
            last = f"network: {e}"
        except Exception as e:  # noqa: BLE001
            status, reason = _reason(e)
            if status is None:
                raise
            if "quota" in reason.lower() or "dailyLimit" in reason:
                raise Skip(f"quota: {reason}") from e
            if status in (400, 401, 403, 404) and "rateLimit" not in reason:
                raise Skip(f"no permission or bad request ({status}): {reason}") from e
            last = f"{status} {reason}"
        if k < tries - 1:
            sleep(base * 2 ** k)
    raise Skip(f"gave up after {tries} tries: {last}")


def _rows(r: dict) -> list[dict]:
    cols = [c["name"] for c in r.get("columnHeaders") or []]
    return [dict(zip(cols, row)) for row in r.get("rows") or []]


def pull(yt, ya, today: dt.date | None = None, sleep=time.sleep) -> dict:
    today = today or dt.date.today()
    status, videos = {}, {}
    call = lambda req: retry(req.execute, sleep=sleep)
    ch = call(yt.channels().list(part="contentDetails,statistics", mine=True))["items"][0]
    subs = int((ch.get("statistics") or {}).get("subscriberCount", 0))
    ids, tok = [], None
    while True:
        r = call(yt.playlistItems().list(part="contentDetails", maxResults=50, pageToken=tok,
                                         playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"]))
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        tok = r.get("nextPageToken")
        if not tok:
            break
    for k in range(0, len(ids), 50):
        r = call(yt.videos().list(part="snippet,statistics,status,contentDetails", id=",".join(ids[k:k + 50])))
        for v in r.get("items", []):
            s = v.get("statistics") or {}
            videos[v["id"]] = {"title": v["snippet"]["title"], "published": v["snippet"]["publishedAt"][:10],
                               "privacy": v["status"]["privacyStatus"],
                               "duration_s": parse_duration((v.get("contentDetails") or {}).get("duration")),
                               "views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                               "comments": int(s.get("commentCount", 0))}
    status["videos"] = "ok"
    totals, channel_daily = {}, []
    end = today.isoformat()
    first = min([v["published"] for v in videos.values()] or [end])
    q = lambda **kw: call(ya.reports().query(ids="channel==MINE", endDate=end, **kw))
    try:
        for d in _rows(q(startDate=first, dimensions="video", sort="-views", maxResults=200,
                         metrics="views,engagedViews,estimatedMinutesWatched,averageViewPercentage,"
                                 "subscribersGained")):
            v = videos.get(d.get("video"))
            if v is None:
                continue
            views = int(d.get("views") or 0)
            v.update(analytics_views=views, engaged_views=int(d.get("engagedViews") or 0),
                     watch_minutes=float(d.get("estimatedMinutesWatched") or 0),
                     avg_view_pct=round(float(d.get("averageViewPercentage") or 0), 1),
                     subs_gained=int(d.get("subscribersGained") or 0))
            if views:
                v["stay_rate"] = round(v["engaged_views"] / views, 3)
        for days, key in ((90, "90d"), (365, "365d")):
            start = (today - dt.timedelta(days=days)).isoformat()
            for d in _rows(q(startDate=start, dimensions="creatorContentType",
                             metrics="views,engagedViews,estimatedMinutesWatched")):
                kind = str(d.get("creatorContentType", "")).upper()
                if kind == "SHORTS":
                    totals[f"shorts_views_{key}"] = int(d.get("views") or 0)
                    totals[f"shorts_engaged_views_{key}"] = int(d.get("engagedViews") or d.get("views") or 0)
                elif kind == "VIDEO_ON_DEMAND":
                    totals[f"long_watch_hours_{key}"] = round(float(d.get("estimatedMinutesWatched") or 0) / 60, 2)
        channel_daily = _rows(q(startDate=(today - dt.timedelta(days=28)).isoformat(), dimensions="day",
                                metrics="views,engagedViews,subscribersGained,subscribersLost"))
        done = 0
        for vid in sorted((x for x in videos if videos[x]["privacy"] == "public"),
                          key=lambda x: videos[x]["published"], reverse=True)[:MAX_CURVES]:
            v = videos[vid]
            r = q(startDate=v["published"], dimensions="day", metrics="views", filters=f"video=={vid}")
            v["daily_views"] = {str(d["day"]): int(d.get("views") or 0) for d in _rows(r) if "day" in d}
            rr = q(startDate=v["published"], dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio",
                   filters=f"video=={vid}")
            v["curve"] = [[round(float(t), 2), round(float(w), 4)] for t, w in rr.get("rows") or []]
            done += 1
        status["analytics"] = f"ok: {done} curves"
    except Skip as e:
        status["analytics"] = f"skipped: {e}"
    return {"at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%MZ"), "channel_id": ch.get("id", ""),
            "subs": subs, "videos": videos, "totals": totals, "channel_daily": channel_daily, "status": status}


# ---------------------------------------------------------------- files
def load_spec(stem: str) -> dict | None:
    p = SCRIPTS / f"{stem}.json"
    return load_json(p) or None if p.exists() else None


def script_of_video() -> dict:
    out = {}
    for f in UPLOADS.glob("*.json"):
        if not f.name.startswith("_"):
            vid = load_json(f).get("video_id")
            if vid:
                out[vid] = f.stem
    return out


def timeline_of(stem: str) -> list | None:
    """The render's own line timings: kept in the upload record since 2027-01-02, or seeded in OUT/timelines."""
    rec = load_json(UPLOADS / f"{stem}.json").get("timeline")
    return rec or load_json(OUT / "timelines" / f"{stem}.json", default=[]) or None


def _pace(raw: dict, today: dt.date) -> dict:
    rows = [d for d in raw.get("channel_daily") or [] if str(d.get("day", "")) < today.isoformat()][-7:]
    if rows:
        n = len(rows)
        return {"subs_per_day": round(sum(int(d.get("subscribersGained") or 0) - int(d.get("subscribersLost") or 0)
                                          for d in rows) / n, 2),
                "shorts_views_per_day": round(sum(int(d.get("engagedViews") or d.get("views") or 0)
                                                  for d in rows) / n, 1),
                "days": n, "source": "YouTube Analytics, all views (Shorts and long)"}
    hist = sorted(load_json(OUT / "daily_totals.json").items())
    if len(hist) >= 2:
        (d0, a), (d1, b) = hist[max(0, len(hist) - 8)], hist[-1]
        n = max(1, (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days)
        return {"subs_per_day": round((b.get("subs", 0) - a.get("subs", 0)) / n, 2),
                "shorts_views_per_day": round((b.get("views", 0) - a.get("views", 0)) / n, 1),
                "days": n, "source": "saved daily totals (public views)"}
    return {}


def write_all(raw: dict, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    stems = script_of_video()
    hist = load_json(OUT / "history.json")
    analysis = {}
    for vid, v in (raw.get("videos") or {}).items():
        v = dict(v, script=v.get("script") or stems.get(vid, ""))
        hist.setdefault(vid, {})[today.isoformat()] = int(v.get("views") or 0)
        daily = v.pop("daily_views", None)
        if not daily:                                   # no analytics: day gains from our own snapshots
            snaps = sorted(hist[vid].items())
            daily = {d: b - a for (_, a), (d, b) in zip(snaps, snaps[1:])}
            if snaps and snaps[0][0] == v.get("published"):
                daily[snaps[0][0]] = snaps[0][1]
        v["views_over_time"] = views_curve(daily, today)
        curve = v.pop("curve", None)
        if curve and v.get("duration_s"):
            v["drop"] = drop_off(curve, v["duration_s"])
            sp = load_spec(v["script"]) if v["script"] else None
            times = line_times(sp or {}, v["duration_s"], timeline_of(v["script"]) if v["script"] else None)
            ln = line_at(times, v["drop"].get("steepest", {}).get("at_s", 0)) if v["drop"] else None
            if ln:
                v["drop_line"] = ln
            v["curve10"] = [w for t, w in curve if round(float(t) * 100) % 10 == 0][:10]
        if v.get("views"):
            v["subs_per_1k_views"] = round(1000 * v.get("subs_gained", 0) / v["views"], 2)
        analysis[vid] = v
    weights = learn_weights(analysis, load_spec, today)
    for vid, s in weights["scores"].items():
        analysis[vid]["score"] = s
    videos_doc = {"updated": raw.get("at"), "channel_id": raw.get("channel_id"), "subscribers": raw.get("subs"),
                  "videos": dict(sorted(analysis.items(), key=lambda x: x[1].get("published", ""), reverse=True))}
    tot = raw.get("totals") or {}
    pub90 = [v for v in analysis.values() if v.get("privacy") == "public" and v.get("published", "")
             >= (today - dt.timedelta(days=90)).isoformat()]
    daily_tot = load_json(OUT / "daily_totals.json")
    daily_tot[today.isoformat()] = {"subs": raw.get("subs", 0),
                                    "views": sum(int(v.get("views") or 0) for v in analysis.values()
                                                 if v.get("privacy") == "public"),
                                    "shorts_engaged_views_90d": tot.get("shorts_engaged_views_90d"),
                                    "long_watch_hours_365d": tot.get("long_watch_hours_365d")}
    save_json(OUT / "daily_totals.json", dict(sorted(daily_tot.items())))
    ypp_in = {"subs": raw.get("subs", 0), "uploads_90d": len(pub90),
              "shorts_views_90d": tot.get("shorts_engaged_views_90d",
                                          sum(int(v.get("views") or 0) for v in pub90)),
              "watch_hours_365d": tot.get("long_watch_hours_365d", 0.0), "pace": _pace(raw, today)}
    ypp = dict(ypp_progress(ypp_in, today), updated=raw.get("at"),
               shorts_views_counted="engaged views (Shorts)" if "shorts_engaged_views_90d" in tot
               else "public views of Shorts posted in the last 90 days (analytics not pulled)")
    save_json(OUT / "videos.json", videos_doc)
    save_json(OUT / "history.json", hist)
    save_json(OUT / "weights.json", weights)
    save_json(OUT / "lessons.json", {"updated": raw.get("at"), "lessons": lessons(videos_doc, weights)})
    save_json(OUT / "ypp.json", ypp)
    parts = raw.get("status") or {}
    state = "ok" if all(str(x).startswith("ok") for x in parts.values()) else "partial"
    save_json(OUT / "_status.json", {"at": raw.get("at"), "state": state, "parts": parts})
    return {"state": state, "videos": len(analysis), "scored": weights["scored"]}


def offline_raw() -> dict:
    """The last saved uploads/_stats.json as a pull (no network): views, % watched, stay rate, 10-point curves."""
    st = load_json(UPLOADS / "_stats.json")
    vids = {}
    for vid, v in (st.get("videos") or {}).items():
        x = {k: v[k] for k in ("title", "published", "privacy", "script", "views", "likes", "comments",
                               "avg_view_pct", "stay_rate", "subs_gained", "engaged_views") if k in v}
        if v.get("avg_view_s") and v.get("avg_view_pct"):
            x["duration_s"] = round(100 * float(v["avg_view_s"]) / float(v["avg_view_pct"]), 1)
        if v.get("curve10") and x.get("duration_s"):
            x["curve"] = [[round(0.1 * (i + 1), 2), w] for i, w in enumerate(v["curve10"])]
        vids[vid] = x
    daily = load_json(UPLOADS / "_stats_daily.json")
    for d, row in daily.items():                        # seed channel totals so the pace has a start
        cur = load_json(OUT / "daily_totals.json")
        if d not in cur:
            cur[d] = {"subs": row.get("subscribers", 0), "views": row.get("views", 0)}
            save_json(OUT / "daily_totals.json", dict(sorted(cur.items())))
    return {"at": st.get("checked", ""), "channel_id": st.get("channel_id", ""), "subs": st.get("subscribers", 0),
            "videos": vids, "totals": {}, "channel_daily": [],
            "status": {"videos": "ok: offline from uploads/_stats.json", "analytics": "ok: saved curves only"}}


def _key() -> str:
    raw = os.environ.get(TOKEN_ENV) or ""
    if not raw:
        try:
            raw = json.loads(os.environ.get("ALL_SECRETS") or "{}").get(TOKEN_ENV) or ""
        except ValueError:
            raw = ""
    return raw.strip().lstrip("\ufeff")


def _skip(why: str) -> int:
    prev = load_json(OUT / "_status.json")
    save_json(OUT / "_status.json", dict(prev, state="skipped", why=why[:300],
                                          at=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%MZ")))
    print(f"analytics loop skipped: {why}")
    return 0


def refresh_stats(key: str, run=None) -> str:
    """--with-stats: also refresh this repo's daily stats and story-type ranking (ledger/stats.py, ledger/rank.py)
    so the ranking stays current on days no Short posts. Only where those files exist; never raises."""
    import subprocess
    run = run or subprocess.run
    if not (ROOT / "stats.py").exists():
        return "no stats.py here"
    env = dict(os.environ)
    if not env.get("ALL_SECRETS"):
        env["ALL_SECRETS"] = json.dumps({TOKEN_ENV: key})
    try:
        run([sys.executable, str(ROOT / "stats.py")], cwd=str(ROOT.parent), env=env, timeout=300, check=False)
        import rank
        rank.main()
        return "ok"
    except Exception as e:  # noqa: BLE001
        return f"skipped: {str(e)[:160]}"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        if "--offline" in argv:
            print(write_all(offline_raw()))
            return 0
        key = _key()
        if not key:
            return _skip(f"no channel key ({TOKEN_ENV} secret) in this run")
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        creds = Credentials.from_authorized_user_info(json.loads(key))
        if not creds.valid:
            retry(lambda: creds.refresh(Request()))
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        stats_state = refresh_stats(key) if "--with-stats" in argv else None
        raw = pull(yt, ya)
        if stats_state:
            raw["status"]["stats_and_ranking"] = stats_state
        if creds.scopes and ANALYTICS_SCOPE not in set(creds.scopes):
            raw["status"]["analytics"] = "skipped: key lacks yt-analytics.readonly"
        print(write_all(raw))
        return 0
    except Skip as e:
        return _skip(str(e))
    except Exception as e:  # noqa: BLE001 - never red: the reason is saved for the next run and the owner's view
        return _skip(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
