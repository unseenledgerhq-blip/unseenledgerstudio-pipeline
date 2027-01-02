"""Analytics growth loop (ledger/learn.py, owner 2027-01-02: learn from past videos where each stopped, feed it back,
views, subscribers and monetizing). Written before the code; the loop never reaches YouTube in tests."""
import datetime as dt
import json
import socket

import pytest

import learn

PF_LINES = ["How is Planet Fitness so cheap?", "A basic membership costs just $15 a month.",
            "The average Planet Fitness has over 7,000 members.",
            "But NPR found most of its gyms only fit about 300 people at once."]


def spec(title="Why Is IKEA Built Like a Maze?", lines=PF_LINES, fmt=2, story_type="store tricks", **kw):
    return dict({"id": "ulx", "title": title, "format": fmt, "story_type": story_type,
                 "world": {"place": "flat-pack store"}, "scenes": [{"lines": [ln]} for ln in lines]}, **kw)


# ---------------------------------------------------------------- timing: which line was said at second t
def test_parse_duration():
    assert learn.parse_duration("PT31S") == 31.0
    assert learn.parse_duration("PT1M5S") == 65.0
    assert learn.parse_duration("PT2H") == 7200.0
    assert learn.parse_duration("") == 0.0 and learn.parse_duration(None) == 0.0


def test_line_times_from_real_timeline():
    tl = [{"start": 0.0, "dur": 2.0, "lines": ["A b c?"]}, {"start": 2.0, "dur": 4.0, "lines": ["one two", "three four"]}]
    t = learn.line_times({"scenes": []}, 6.0, tl)
    assert [x["line"] for x in t] == ["A b c?", "one two", "three four"]
    assert t[1]["start"] == 2.0 and t[1]["end"] == 4.0 and t[2]["end"] == 6.0
    assert all(x["source"] == "render timeline" for x in t)


def test_line_times_estimated_from_words_fill_the_video():
    t = learn.line_times(spec(), 20.0, None)
    assert len(t) == 4 and t[0]["start"] == 0.0 and abs(t[-1]["end"] - 20.0) < 1e-6
    assert t[3]["end"] - t[3]["start"] > t[0]["end"] - t[0]["start"]      # a longer line takes longer
    assert all(x["source"] == "estimated from words" for x in t)
    assert learn.line_at(t, 0.5)["line"] == PF_LINES[0] and learn.line_at(t, 19.9)["line"] == PF_LINES[3]
    assert learn.line_at([], 3) is None


# ---------------------------------------------------------------- retention: where viewers left
def curve(points):
    return [[round(i / 100, 2), w] for i, w in enumerate(points)]


def test_drop_off_finds_steepest_loss_and_swipe():
    pts = [1.0, 0.95, 0.9] + [0.8] * 30 + [0.45] * 67
    d = learn.drop_off(curve(pts), 30.0)
    assert 9.0 <= d["steepest"]["at_s"] <= 10.5, d
    assert d["steepest"]["loss"] == pytest.approx(0.35, abs=0.01)
    assert d["swipe_loss"] == pytest.approx(0.2, abs=0.01)                    # lost by 3 s
    assert d["kept_at_end"] == pytest.approx(0.45, abs=0.01)
    assert 9.0 <= d["half_life_s"] <= 10.5


def test_drop_off_ignores_the_last_seconds_and_empty_curves():
    pts = [1.0] * 97 + [0.2] * 3                                               # everyone leaves at the very end
    d = learn.drop_off(curve(pts), 30.0)
    assert d["steepest"]["loss"] < 0.05
    assert learn.drop_off([], 30.0) == {}
    assert learn.drop_off(curve([1.0] * 100), 0) == {}


# ---------------------------------------------------------------- views over time: when views stopped
def test_views_curve_and_stall_day():
    start = dt.date(2026, 12, 20)
    daily = {(start + dt.timedelta(days=i)).isoformat(): v for i, v in enumerate([200, 30, 10, 1, 0, 1, 0])}
    c = learn.views_curve(daily, today=dt.date(2026, 12, 27))
    assert c["day1"] == 200 and c["day3"] == 240 and c["total"] == 242
    assert c["stalled_on"] == "2026-12-23" and c["views_at_stall"] == 240


def test_views_curve_still_growing_and_too_new():
    start = dt.date(2026, 12, 29)
    daily = {(start + dt.timedelta(days=i)).isoformat(): v for i, v in enumerate([100, 300, 500])}
    assert learn.views_curve(daily, today=dt.date(2027, 1, 1))["stalled_on"] is None
    assert learn.views_curve({}, today=dt.date(2027, 1, 1)) == {"total": 0, "stalled_on": None}


# ---------------------------------------------------------------- what to learn from
def test_features():
    f = learn.features(spec())
    assert f["format"] == "v2" and f["title"] == "question" and f["hook"] == "question"
    assert f["story_type"] == "store tricks" and f["place"] == "yes"
    old = learn.features(spec(title="McDonald's Is Secretly a Landlord #mcdonalds #business",
                              lines=["McDonald's owns the land.", "Rent."], fmt=None, story_type=None, world={}))
    assert old["format"] == "v1" and old["title"] == "statement" and old["hook"] == "statement" and old["place"] == "no"


def videos_fixture():
    v = {}
    for i, (views, pct, stay) in enumerate([(1100, 70, 0.7), (600, 65, 0.65), (400, 60, 0.6)]):
        v[f"q{i}"] = {"title": f"Why Is Thing{i} So Cheap?", "script": f"v2_{i}", "published": "2026-12-28",
                      "privacy": "public", "views": views, "avg_view_pct": pct, "stay_rate": stay}
    for i, (views, pct) in enumerate([(20, 40), (30, 45), (15, 38), (25, 50)]):
        v[f"s{i}"] = {"title": f"Brand{i} Is Secretly a Bank #b #business", "script": f"v1_{i}",
                      "published": "2026-12-20", "privacy": "public", "views": views, "avg_view_pct": pct}
    v["new"] = {"title": "Why New?", "script": "n", "published": "2027-01-01", "privacy": "public", "views": 3}
    v["priv"] = {"title": "Why Private?", "script": "p", "published": "2026-12-20", "privacy": "private", "views": 0}
    return v


def specs_fixture(stem):
    if stem.startswith("v2_"):
        return spec(title="Why?")
    return spec(title="X Is Secretly Y #x #business", lines=["X owns it.", "Rent."], fmt=None, story_type="hidden",
                world={})


def test_outcome_scores_skip_new_and_private():
    s = learn.outcome_scores(videos_fixture(), today=dt.date(2027, 1, 2))
    assert set(s) == {"q0", "q1", "q2", "s0", "s1", "s2", "s3"}
    assert s["q0"] > s["q2"] > s["s1"] > 0


def test_learn_weights_favor_what_retains_and_predict():
    w = learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))
    assert w["scored"] == 7
    assert w["lifts"]["format"]["v2"]["lift"] > 1 > w["lifts"]["format"]["v1"]["lift"]
    assert w["lifts"]["title"]["question"]["n"] == 3
    good = learn.predict(spec(), w)
    bad = learn.predict(specs_fixture("v1_0"), w)
    assert good > 1 > bad
    assert learn.predict(spec(), {}) == 1.0                                    # nothing learned yet: neutral


def test_shrinkage_keeps_one_video_from_deciding():
    v = videos_fixture()
    v["q0"]["script"] = "odd"
    w = learn.learn_weights(v, lambda s: spec(story_type="one-off") if s == "odd" else specs_fixture(s),
                            today=dt.date(2027, 1, 2))
    one = w["lifts"]["story_type"]["one-off"]
    assert one["n"] == 1 and one["lift"] < 3                                   # 1 Short can't claim a huge lift


def test_prefer_reorders_only_when_confident():
    w = learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))
    loader = {"a": specs_fixture("v1_0"), "b": spec()}.get
    assert learn.prefer(["a", "b"], w, loader) == ["b", "a"]
    assert learn.prefer(["a", "b"], dict(w, confident=False), loader) == ["a", "b"]
    assert learn.prefer(["a", "b"], {}, loader) == ["a", "b"]
    assert learn.prefer(["a", "zz"], w, lambda s: None) == ["a", "zz"]         # unreadable script: order kept


def test_lessons_name_the_line_where_viewers_left():
    analysis = {"videos": {"q0": {"title": "How Is Planet Fitness So Cheap?", "views": 1100,
                                  "drop": {"steepest": {"at_s": 9.5, "loss": 0.3}, "swipe_loss": 0.2},
                                  "drop_line": {"line": PF_LINES[3], "source": "estimated from words"}}}}
    w = learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))
    text = learn.lessons(analysis, w)
    assert any("9.5 s" in x and "300 people" in x for x in text)
    assert any("question" in x.lower() for x in text)
    assert len(" ".join(text)) < 1500                                          # short: goes into free prompts


def test_audience_notes_and_prompt_block_never_raise():
    assert learn.audience_notes(spec(), {}) == []
    assert isinstance(learn.prompt_block(spec(), weights={}, analysis={}), str)
    w = learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))
    notes = learn.audience_notes(specs_fixture("v1_0"), w)
    assert notes and "predicted" in notes[0]


# ---------------------------------------------------------------- monetization tracker
def test_ypp_rules_switch_on_feb_1_2027():
    assert learn.ypp_rules(dt.date(2027, 1, 31))["full"]["shorts_views_90d"] == 10_000_000
    r = learn.ypp_rules(dt.date(2027, 2, 1))["full"]
    assert r["shorts_views_90d"] == 20_000_000 and r["watch_hours"] == 8000 and r["subs"] == 1000


def test_ypp_progress_and_eta():
    tot = {"subs": 50, "shorts_views_90d": 300_000, "watch_hours_365d": 10.0, "uploads_90d": 20,
           "pace": {"subs_per_day": 5.0, "shorts_views_per_day": 100_000.0, "watch_hours_per_day": 0.0}}
    p = learn.ypp_progress(tot, dt.date(2027, 2, 5))
    full, early = p["tiers"]["full"], p["tiers"]["early"]
    assert full["subs"]["pct"] == 5.0 and full["shorts_views_90d"]["pct"] == 1.5
    assert full["eligible"] is False and full["eta_days"] == 197                  # 19.7M more at 100k a day
    assert early["subs"]["need"] == 500 and early["eta_days"] == 90               # 450 subs at 5 a day
    tot["pace"] = {}
    assert learn.ypp_progress(tot, dt.date(2027, 2, 5))["tiers"]["full"]["eta_days"] is None


# ---------------------------------------------------------------- never red: retries, quota, clean skips
class HttpErr(Exception):
    def __init__(self, status, reason=""):
        super().__init__(f"<HttpError {status} {reason}>")
        self.resp = type("R", (), {"status": status})()
        self.content = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()


def test_retry_transient_then_ok():
    calls = []

    def fn():
        calls.append(1)
        if len(calls) < 3:
            raise socket.timeout("slow")
        return "ok"
    assert learn.retry(fn, tries=4, sleep=lambda s: None) == "ok" and len(calls) == 3


def test_retry_quota_is_a_clean_skip_not_a_retry():
    calls = []

    def fn():
        calls.append(1)
        raise HttpErr(403, "quotaExceeded")
    with pytest.raises(learn.Skip) as e:
        learn.retry(fn, tries=4, sleep=lambda s: None)
    assert "quota" in str(e.value) and len(calls) == 1


def test_retry_gives_up_with_skip_after_5xx():
    with pytest.raises(learn.Skip):
        learn.retry(lambda: (_ for _ in ()).throw(HttpErr(503)), tries=3, sleep=lambda s: None)


class Req:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class FakeYT:
    def __init__(self, vids):
        self.vids = vids

    def channels(self):
        return type("C", (), {"list": lambda s, **k: Req(lambda: {"items": [{"id": "UC1", "statistics": {
            "subscriberCount": "7"}, "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})})()

    def playlistItems(self):
        vids = self.vids
        return type("P", (), {"list": lambda s, **k: Req(lambda: {"items": [
            {"contentDetails": {"videoId": v}} for v in vids]})})()

    def videos(self):
        vids = self.vids
        return type("V", (), {"list": lambda s, **k: Req(lambda: {"items": [
            {"id": v, "snippet": {"title": f"Why {v}?", "publishedAt": "2026-12-28T17:00:00Z"},
             "statistics": {"viewCount": "100"}, "status": {"privacyStatus": "public"},
             "contentDetails": {"duration": "PT30S"}} for v in k["id"].split(",")]})})()


class FakeYA:
    def __init__(self, fail=None):
        self.fail, self.calls = fail, []

    def reports(self):
        ya = self

        class R:
            def query(self, **k):
                ya.calls.append(k)

                def run():
                    if ya.fail:
                        raise ya.fail
                    if k.get("dimensions") == "elapsedVideoTimeRatio":
                        return {"rows": [[i / 100, 1 - i / 200] for i in range(1, 101)]}
                    if k.get("dimensions") == "day":
                        return {"columnHeaders": [{"name": "day"}, {"name": "views"}],
                                "rows": [["2026-12-28", 60], ["2026-12-29", 40]]}
                    if k.get("dimensions") == "video":
                        return {"columnHeaders": [{"name": n} for n in ("video", "views", "engagedViews",
                                "estimatedMinutesWatched", "averageViewPercentage", "subscribersGained")],
                                "rows": [["a", 100, 70, 40, 66.0, 2]]}
                    return {"columnHeaders": [{"name": "creatorContentType"}, {"name": "views"},
                                              {"name": "engagedViews"}, {"name": "estimatedMinutesWatched"}],
                            "rows": [["SHORTS", 100, 70, 40], ["VIDEO_ON_DEMAND", 4, 4, 120]]}
                return Req(run)
        return R()


def test_pull_with_fakes_builds_every_part():
    raw = learn.pull(FakeYT(["a"]), FakeYA(), today=dt.date(2027, 1, 2), sleep=lambda s: None)
    assert raw["status"]["videos"] == "ok" and raw["subs"] == 7
    a = raw["videos"]["a"]
    assert a["duration_s"] == 30.0 and a["engaged_views"] == 70 and a["subs_gained"] == 2
    assert a["daily_views"] == {"2026-12-28": 60, "2026-12-29": 40} and len(a["curve"]) == 100
    assert raw["totals"]["shorts_engaged_views_90d"] == 70 and raw["totals"]["long_watch_hours_365d"] == 2.0


def test_pull_analytics_down_still_gives_views():
    raw = learn.pull(FakeYT(["a"]), FakeYA(fail=HttpErr(403, "forbidden")), today=dt.date(2027, 1, 2),
                     sleep=lambda s: None)
    assert raw["status"]["videos"] == "ok" and raw["videos"]["a"]["views"] == 100
    assert raw["status"]["analytics"].startswith("skipped")


def test_run_writes_files_and_keeps_history(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "OUT", tmp_path)
    monkeypatch.setattr(learn, "load_spec", lambda stem: spec())
    monkeypatch.setattr(learn, "script_of_video", lambda: {"a": "ul019_planet_fitness"})
    monkeypatch.setattr(learn, "timeline_of", lambda stem: None)
    raw = learn.pull(FakeYT(["a"]), FakeYA(), today=dt.date(2027, 1, 2), sleep=lambda s: None)
    learn.write_all(raw, today=dt.date(2027, 1, 2))
    learn.write_all(dict(raw, videos={"a": dict(raw["videos"]["a"], views=150)}), today=dt.date(2027, 1, 3))
    for name in ("videos.json", "history.json", "weights.json", "ypp.json", "lessons.json", "_status.json"):
        assert (tmp_path / name).exists(), name
    hist = json.loads((tmp_path / "history.json").read_text())
    assert hist["a"] == {"2027-01-02": 100, "2027-01-03": 150}
    v = json.loads((tmp_path / "videos.json").read_text())["videos"]["a"]
    assert v["drop_line"]["line"] in PF_LINES and v["script"] == "ul019_planet_fitness"


def test_main_never_raises_without_a_key(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "OUT", tmp_path)
    monkeypatch.delenv("YT_TOKEN_UNSEEN_LEDGER", raising=False)
    monkeypatch.delenv("ALL_SECRETS", raising=False)
    assert learn.main([]) == 0
    st = json.loads((tmp_path / "_status.json").read_text())
    assert st["state"] == "skipped" and "key" in st["why"]


def test_offline_mode_learns_from_saved_stats(tmp_path, monkeypatch):
    # needs a channel's own saved stats; the factory pack has none (it runs in each channel repo)
    if not list(learn.STATS.parent.glob(learn.STATS.name)) if hasattr(learn, "STATS") else True:
        pytest.skip("no saved stats in this repo (channel factory copy)")
    monkeypatch.setattr(learn, "OUT", tmp_path)
    assert learn.main(["--offline"]) == 0
    assert json.loads((tmp_path / "weights.json").read_text())["scored"] >= 1


def test_long_video_is_not_learned_from_and_same_split_is_one_lesson():
    v = videos_fixture()
    v["long"] = {"title": "Week recap", "script": "", "published": "2026-12-20", "privacy": "public",
                 "views": 9999, "duration_s": 600}
    assert "long" not in learn.outcome_scores(v, today=dt.date(2027, 1, 2))
    w = learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))
    text = learn.lessons({}, w)
    assert sum("3 vs 4 Shorts" in x for x in text) == 1                          # format, title, hook, place: 1 line


def test_queue_order_uses_saved_weights_and_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "OUT", tmp_path)
    assert learn.queue_order(["a", "b"]) == ["a", "b"]                          # nothing learned yet
    w = learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))
    (tmp_path / "weights.json").write_text(json.dumps(w))
    monkeypatch.setattr(learn, "load_spec", {"a": specs_fixture("v1_0"), "b": spec()}.get)
    assert learn.queue_order(["a", "b"]) == ["b", "a"]
    monkeypatch.setattr(learn, "load_spec", lambda s: 1 / 0)
    assert learn.queue_order(["a", "b"]) == ["a", "b"]


def test_refresh_stats_passes_only_the_channel_key(monkeypatch):
    rank = pytest.importorskip("rank")             # the channel's own story-type ranker (not in the factory pack)
    seen = {}
    monkeypatch.delenv("ALL_SECRETS", raising=False)
    monkeypatch.setattr(rank, "main", lambda: {})
    assert learn.refresh_stats('{"t": 1}', run=lambda cmd, **k: seen.update(k)) == "ok"
    assert json.loads(seen["env"]["ALL_SECRETS"]) == {learn.TOKEN_ENV: '{"t": 1}'}
    assert learn.refresh_stats("k", run=lambda *a, **k: 1 / 0).startswith("skipped")
