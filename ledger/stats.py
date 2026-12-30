"""Pull every Unseen Ledger Short's views, likes, comments and retention into ledger/uploads/_stats.json.

Free and daily: runs inside the 5 AM ET GitHub Actions job (called from ledger/refill.py). No Claude.
- Views, likes, comments: YouTube Data API.
- Retention (average % of the Short watched, average seconds watched): YouTube Analytics API, one call.
  It needs the channel key to include the yt-analytics.readonly permission. Until the key is re-made with
  shorts/connect_channel.py, retention is left out and _stats.json says why; views still update.
- One line per day goes in ledger/uploads/_stats_daily.json (channel totals), so the trend is kept.
Files live in ledger/uploads/ with a leading "_" so the workflow's own commit step saves them and the
duplicate checks (ledger/dupes.py) skip them. Never blocks the day's Short.
Usage (needs the channel login in ALL_SECRETS): python ledger/stats.py"""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "uploads" / "_stats.json"
DAILY = ROOT / "uploads" / "_stats_daily.json"
CHANNEL = "Unseen Ledger"
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"


def retention(creds, start: str) -> tuple[dict, str]:
    """{video_id: {"avg_view_pct", "avg_view_s", "analytics_views"}} and a status line.
    Analytics data runs about 2-3 days behind, so a brand-new Short has no retention yet."""
    scopes = set(creds.scopes or [])
    if scopes and ANALYTICS_SCOPE not in scopes:
        return {}, "needs re-sign-in: channel key lacks yt-analytics.readonly (run shorts/connect_channel.py)"
    from googleapiclient.discovery import build
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        r = ya.reports().query(ids="channel==MINE", startDate=start, endDate=dt.date.today().isoformat(),
                               metrics="views,averageViewDuration,averageViewPercentage,subscribersGained",
                               dimensions="video", sort="-views", maxResults=200).execute()
        cols = [c["name"] for c in r.get("columnHeaders", [])]
        out = {}
        for row in r.get("rows", []) or []:
            d = dict(zip(cols, row))
            out[d["video"]] = {"avg_view_pct": round(float(d["averageViewPercentage"]), 1),
                               "avg_view_s": round(float(d["averageViewDuration"]), 1),
                               "analytics_views": int(d["views"]),
                               "subs_gained": int(d.get("subscribersGained") or 0)}
        return out, f"ok: {len(out)} videos"
    except Exception as e:  # noqa: BLE001 - missing permission or API not enabled: views still update
        msg = str(e)
        if "insufficient" in msg.lower() or "403" in msg:
            msg = "needs re-sign-in or YouTube Analytics API enabled: " + msg[:160]
        return {}, msg[:240]


def shorts_depth(creds, start: str, vids: list[str]) -> dict:
    """Format v2 measurement (2026-12-30): engaged views (YouTube counts a Shorts view as "engaged" only when the
    viewer did not swipe straight past; engaged/views is the stay rate) and the retention curve of the newest
    Shorts (audienceWatchRatio at 10% steps of the video), so we see the exact second people leave.
    Free Analytics API calls; any error just leaves these out."""
    from googleapiclient.discovery import build
    out = {}
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        end = dt.date.today().isoformat()
        try:
            r = ya.reports().query(ids="channel==MINE", startDate=start, endDate=end, metrics="engagedViews,views",
                                   dimensions="video", maxResults=200).execute()
            cols = [c["name"] for c in r.get("columnHeaders", [])]
            for row in r.get("rows", []) or []:
                d = dict(zip(cols, row))
                v = int(d.get("views") or 0)
                out.setdefault(d["video"], {})["engaged_views"] = int(d.get("engagedViews") or 0)
                if v:
                    out[d["video"]]["stay_rate"] = round(int(d.get("engagedViews") or 0) / v, 2)
        except Exception as e:  # noqa: BLE001
            print(f"engaged views skipped: {str(e)[:160]}")
        for vid in vids[:8]:
            try:
                r = ya.reports().query(ids="channel==MINE", startDate=start, endDate=end,
                                       metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio",
                                       filters=f"video=={vid}").execute()
                rows = r.get("rows", []) or []
                if rows:
                    curve = {round(float(t), 2): round(float(w), 2) for t, w in rows}
                    pts = [curve[k] for k in sorted(curve) if round(k * 100) % 10 == 0]
                    out.setdefault(vid, {})["curve10"] = pts
            except Exception as e:  # noqa: BLE001
                print(f"retention curve skipped for {vid}: {str(e)[:120]}")
                break
    except Exception as e:  # noqa: BLE001
        print(f"shorts depth skipped: {str(e)[:160]}")
    return out


def script_of_video() -> dict:
    """video_id -> script id, from the upload records."""
    out = {}
    for f in (ROOT / "uploads").glob("*.json"):
        if f.name.startswith("_"):
            continue
        try:
            vid = json.loads(f.read_text()).get("video_id")
        except ValueError:
            continue
        if vid:
            out[vid] = f.stem
    return out


def main() -> int:
    sys.path.insert(0, str(ROOT.parent))
    from shorts.upload_short import channel_creds
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    creds = channel_creds(CHANNEL)
    if not creds.valid:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="contentDetails,statistics", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, tok = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50, pageToken=tok).execute()
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        tok = r.get("nextPageToken")
        if not tok:
            break
    stem_of = script_of_video()
    vids = {}
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics,status", id=",".join(ids[k:k + 50])).execute()
        for v in r["items"]:
            s = v.get("statistics", {})
            vids[v["id"]] = {"title": v["snippet"]["title"], "published": v["snippet"]["publishedAt"][:10],
                             "privacy": v["status"]["privacyStatus"], "script": stem_of.get(v["id"], ""),
                             "views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                             "comments": int(s.get("commentCount", 0))}
    start = min([v["published"] for v in vids.values()] or [dt.date.today().isoformat()])
    ret, status = retention(creds, start)
    gone = {}
    for vid, extra in ret.items():
        if vid in vids:
            vids[vid].update(extra)
        else:                                         # deleted or removed: its lifetime numbers stay on record
            gone[vid] = dict(extra, script=stem_of.get(vid, ""))
    if status.startswith("ok"):
        newest = sorted((v for v in vids if vids[v]["privacy"] == "public"), key=lambda v: vids[v]["published"],
                        reverse=True)
        for vid, extra in shorts_depth(creds, start, newest).items():
            if vid in vids:
                vids[vid].update(extra)
    now = dt.datetime.now(dt.timezone.utc)
    subs = int(ch["statistics"].get("subscriberCount", 0))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    # a recorded upload that is no longer on the channel (removed outside the pipeline, e.g. the Costco Short
    # e-yJ8AT03os, gone by 2026-12-23): listed here so it is seen; never re-posted automatically
    missing = {vid: stem for vid, stem in stem_of.items() if vid not in vids}
    if missing:
        print("recorded but no longer on the channel:", missing)
    OUT.write_text(json.dumps({"checked": now.strftime("%Y-%m-%d %H:%MZ"),
                               "source": "YouTube Data API + YouTube Analytics API",
                               "channel_id": ch.get("id", ""),   # shorts/connect_channel.py checks a new key by this id
                               "retention": status, "subscribers": subs, "missing_from_channel": missing,
                               "gone_videos": gone,
                               "videos": vids}, indent=1) + "\n")
    try:
        daily = json.loads(DAILY.read_text()) if DAILY.exists() else {}
    except ValueError:
        daily = {}
    pub = [v for v in vids.values() if v["privacy"] == "public"]
    pcts = sorted(v["avg_view_pct"] for v in pub if "avg_view_pct" in v)
    daily[now.date().isoformat()] = {"subscribers": subs, "public_videos": len(pub),
                                     "views": sum(v["views"] for v in pub),
                                     "median_view_pct": pcts[len(pcts) // 2] if pcts else None}
    DAILY.write_text(json.dumps(dict(sorted(daily.items())), indent=1) + "\n")
    print(f"stats: {len(vids)} videos, retention {status}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Exception, SystemExit) as e:  # noqa: BLE001 - never block the day's Short
        if isinstance(e, SystemExit) and e.code in (0, None):
            raise
        print(f"stats skipped: {e}")
