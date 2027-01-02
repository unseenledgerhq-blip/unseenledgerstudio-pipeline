"""Format v2 (2026-12-30): question first, about 30 s, the place drawn in 3D-style isometric with acting people,
no spoken brand line, old 45-50 s scripts parked."""
import copy

import pytest
import json
import sys
from pathlib import Path

import cairo

ROOT = Path(__file__).resolve().parent.parent / "ledger"
sys.path.insert(0, str(ROOT))
import format2  # noqa: E402
from scenes import SceneTime  # noqa: E402
from topics import ledger as L  # noqa: E402
from topics import iso  # noqa: E402

V2 = ["ul017_ikea_maze", "ul001_costco_hot_dog"]   # ul019 posted Dec 30 under the earlier 95-word limit


def load(stem):
    return json.loads((ROOT / "scripts" / f"{stem}.json").read_text())


def test_v2_scripts_pass_the_gate():
    for stem in V2:
        assert format2.structure(load(stem)) == [], stem


def test_review_gates_hold_a_weak_short():
    import gates
    s = load("ul017_ikea_maze")
    s.pop("owner_ok", None)
    s.pop("hold", None)
    items = {k: 9 for k in gates.TOPIC_RUBRIC}
    good = {"topic": {s["id"]: {"lines_hash": gates.lines_hash(s), "reviewers": {
        "a": {"overall": 9, "items": items}, "b": {"overall": 9, "items": items}}}}, "video": {}}
    assert gates.topic(s, good)[0]
    weak = copy.deepcopy(good)
    weak["topic"][s["id"]]["reviewers"]["b"]["items"] = dict(items, dialogue=7)
    assert not gates.topic(s, weak)[0]                       # one weak line fails, whatever the overall
    changed = copy.deepcopy(s)
    changed["scenes"][1]["lines"] = ["Something else entirely."]
    assert not gates.topic(changed, good)[0]                 # a score is only for the exact lines it was given
    assert not gates.video(s, good)[0]                       # no video review yet
    assert any(x.startswith("review gate") for x in format2.check(changed))   # unscored lines are held
    s["hold"] = "owner rejected"
    assert any(x.startswith("held:") for x in format2.check(s))


def test_story_flow_catches_a_broken_story():
    import flow
    s = load("ul001_costco_hot_dog")
    assert flow.story_ok(s) == []
    bad = copy.deepcopy(s)
    bad["scenes"][-1]["lines"] = ["So next time you grab that hot dog, remember:"]
    assert any("dangles" in p for p in flow.story_ok(bad))
    nofacts = dict(s, facts=[])
    assert flow.facts_ok(nofacts)
    emoji = dict(s, title="Why Costco's Hot Dog Is Still $1.50 \U0001F914")
    assert flow.title_ok(emoji)


def test_steady_camera_catches_a_punch():
    import steady
    calm = [(f, 0, [("iso", 180 * (1 + 0.0005 * f), 500 + f * 2.0, 900.0)]) for f in range(60)]
    assert steady.check(calm) == []
    punch = [(f, 0, [("iso", 180 * (1.0 if f < 30 else 1.3), 500.0, 900.0)]) for f in range(60)]
    assert steady.check(punch)


def test_old_scripts_are_parked():
    for p in (ROOT / "scripts").glob("*.json"):
        s = json.loads(p.read_text())
        if s.get("format") != 2:
            assert format2.check(s)[0].startswith("format 1"), p.stem


def test_gate_catches_the_old_habits():
    s = load("ul017_ikea_maze")
    bad = copy.deepcopy(s)
    bad["title"] = "IKEA Maze Secret #ikea #business"
    bad["scenes"][1]["lines"] = ["This is Unseen Ledger, where we follow the money."]
    bad["scenes"][0]["lines"] = ["IKEA has been building stores since the 1950s in many countries around the world."]
    probs = " | ".join(format2.check(bad))
    assert "hashtags" in probs and "brand" in probs and "question" in probs
    long = copy.deepcopy(s)                                   # owner 2027-01-02: no length limit
    long["scenes"][2]["lines"] = long["scenes"][2]["lines"] * 6
    assert not any("spoken words" in x for x in format2.check(long))
    short = copy.deepcopy(s)                                  # a floor remains: a Short must say enough
    for sc in short["scenes"]:
        sc["lines"] = sc["lines"][:1]
        sc["lines"] = [" ".join(sc["lines"][0].split()[:3])]
    assert any("spoken words" in x for x in format2.check(short))


def test_rule23_every_note_is_said():
    import sync
    for stem in V2:
        assert sync.script_problems(load(stem)) == [], stem


def _frame(stem, k, t):
    s = load(stem)
    L.prepare(s)
    sc = s["scenes"][k]
    n = len(sc["lines"])
    sc = dict(sc, start=0.0, dur=4.0, sstart=[i * 1.6 for i in range(n)], sdur=[1.5] * n)
    st = SceneTime(t=t, dur=4.0, sent=0, sp=0.5, sstart=sc["sstart"], talk=0.5, T=t, sc=sc)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, L.W, L.H)
    c = cairo.Context(surf)
    L.PAINTERS["l_iso"](c, st)
    return surf, st


def test_iso_frame_is_bright_and_full():
    import numpy as np
    surf, _ = _frame("ul017_ikea_maze", 0, 1.0)
    a = np.frombuffer(surf.get_data(), np.uint8).reshape(L.H, L.W, 4)[..., :3].astype(float)
    assert a.mean() > 150                       # no dark, near-empty frames
    assert (np.abs(np.diff(a, axis=1)).sum(axis=2) > 60).mean() > 0.02   # lots of drawn detail


def test_character_moves_from_second_zero():
    s = load("ul017_ikea_maze")
    L.prepare(s)
    sc = s["scenes"][0]
    n = len(sc["lines"])
    ss, sd = [i * 1.6 for i in range(n)], [1.5] * n
    st0 = SceneTime(t=0.0, dur=3.2, sent=0, sp=0, sstart=ss, talk=0, T=0.0, sc=dict(sc, sdur=sd))
    st1 = SceneTime(t=0.5, dur=3.2, sent=0, sp=0, sstart=ss, talk=0, T=0.5, sc=dict(sc, sdur=sd))
    pos = []
    for st in (st0, st1):
        state = iso.new_state(sc["_world"])
        for ev in sc["beats"]:
            iso.apply(state, ev, iso.when(st, ev), st.t, st.dur, st=st)
        pos.append((state["actors"]["you"]["x"], state["actors"]["you"]["y"]))
    assert pos[0] != pos[1]


def test_world_keeps_building_across_scenes():
    s = load("ul017_ikea_maze")
    L.prepare(s)
    assert len(s["scenes"][-1]["_prior"]) > len(s["scenes"][1]["_prior"]) > 0
    assert len(s["scenes"][1]["_prev_cam"]) == 3 and s["scenes"][1]["_prev_cam"] != s["scenes"][1]["cam"]


def test_render_rule_in_repo_doc():
    doc = (ROOT.parent / "AGENTS.md").read_text()
    assert "2160x3840" in doc and "3840x2160" in doc and "useVideoConfig" in doc


def test_scorer_check_and_calibration_math():
    import datetime as dt
    import calibrate
    import scorer_check
    stats = {"videos": {f"v{i}": {"script": f"s{i}", "published": "2026-12-01", "views": v}
                        for i, v in enumerate((10, 50, 200, 900, 5))}}
    scores = {"topic": {f"s{i}": {"reviewers": {"a": {"overall": o}, "b": {"overall": o + 0.5}}}
                        for i, o in enumerate((5, 6, 7, 8, 4))}}
    rows = scorer_check.pairs(stats, scores, dt.date(2026, 12, 30))
    assert len(rows) == 5 and scorer_check.agreement(rows) == 1.0          # higher score, more views: agrees
    assert calibrate.auc([8, 9], [3, 4]) == 1.0 and calibrate.auc([3], [8]) == 0.0
    cal = {"ours": [{"id": "w", "views": 500}, {"id": "f", "views": 2}], "anchors": [{"id": "z", "views": 10 ** 7}]}
    res = calibrate.measure(cal, {"r": {"w": 8, "f": 3, "z": 9}})
    assert res["auc"] == 1.0 and res["anchors"] == 1.0 and res["trusted"]


def test_voice_check_flags_rushed_narration():
    import numpy as np
    import voice
    sr = 24000
    burst = lambda s: np.full(int(sr * s), 0.3, np.float32)          # noqa: E731
    gap = lambda s: np.zeros(int(sr * s), np.float32)                 # noqa: E731
    natural = np.concatenate([burst(3.0), gap(0.35), burst(3.0), gap(0.35), burst(3.0)])
    ok = voice.check(natural, sr, words=24, sentences=3)
    assert not ok["problems"] and ok["pauses"] == 2
    rushed = np.concatenate([burst(4.0), gap(0.1), burst(4.0)])
    bad = voice.check(rushed, sr, words=30, sentences=3)
    assert any("too fast" in p for p in bad["problems"]) and any("pauses" in p for p in bad["problems"])


def _sign_world(cam, safe=True, extra=None):
    return {"floor": {"w": 10, "d": 10}, "walls": True, "sign_safe": safe,
            "props": [{"id": "sg", "kind": "board", "text": "SHOP", "x": 5.0, "y": 0.4, "z": 2.4, "size": 0.4}] + (extra or []),
            "actors": {"you": {"x": 5.0, "y": 5.0}}}


def _draw_iso(world, cam, q=None, beats=None, t=1.0):
    sc = {"painter": "l_iso", "cam": cam, "lines": ["Hi there."], "beats": beats or []}
    if q:
        sc["q"] = q
    spec = {"id": "t", "format": 2, "module": "ledger", "world": world, "scenes": [sc]}
    L.prepare(spec)
    sc = dict(spec["scenes"][0], start=0.0, dur=2.0, sstart=[0.0], sdur=[1.5])
    st = SceneTime(t=t, dur=2.0, sent=0, sp=0.5, sstart=sc["sstart"], talk=0.5, T=t, sc=sc)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, L.W, L.H)
    c = cairo.Context(surf)
    L.PAINTERS["l_iso"](c, st)                   # the painter runs the layout check itself (raises LayoutError)
    return surf


def test_sign_safe_fails_a_sign_cut_by_the_frame_and_passes_a_whole_one():
    import layout as LY
    _draw_iso(_sign_world([5.0, 3.0, 1.2]), [5.0, 3.0, 1.2])          # whole sign, nothing on it: passes
    with pytest.raises(LY.LayoutError):
        _draw_iso(_sign_world([8.0, 1.0, 2.6]), [8.0, 1.0, 2.6])      # the sign is cut by the frame edge


def test_sign_safe_is_off_unless_the_world_asks():
    _draw_iso(_sign_world([8.0, 1.0, 2.6], safe=False), [8.0, 1.0, 2.6])


def test_close_up_props_and_price_drop_draw():
    props = [{"id": "b", "kind": "bottle", "x": 4.0, "y": 3.0, "w": 0.3, "d": 0.3, "h": 0.9, "color": "red"},
             {"kind": "bottles", "x": 5.0, "y": 3.0, "w": 2.0, "d": 0.3, "h": 0.8, "n": 6},
             {"kind": "pile", "x": 2.0, "y": 4.0, "w": 1.2, "d": 1.0, "h": 1.6, "color": "red"},
             {"id": "pt", "kind": "tag", "text": "PRICE", "drop_text": "LOWER", "x": 5.0, "y": 4.0, "z": 1.6, "size": 0.4}]
    w = _sign_world([5.0, 4.0, 1.2], extra=props)
    state = iso.new_state(w)
    iso.apply(state, {"do": "drop", "id": "pt"}, 0.0, 1.0, 2.0)
    assert state["drops"]["pt"] == 1.0
    _draw_iso(w, [5.0, 4.0, 1.2], beats=[{"do": "drop", "id": "pt", "at": 0.0}])


def test_drive_moves_a_car_along_its_path_and_it_stays():
    assert iso.along_pt([[0, 0], [3, 0], [3, 4]], 5.0) == (3.0, 2.0)
    assert iso.along_pt([[0, 0], [3, 0]], 99.0) == (3, 0)
    w = _sign_world([5.0, 4.0, 1.2], extra=[{"id": "car", "kind": "car", "x": 1.0, "y": 6.0, "w": 1.8, "d": 0.9,
                                             "color": "blue"}])
    state = iso.new_state(w)
    iso.apply(state, {"do": "drive", "id": "car", "path": [[4.0, 6.0]], "speed": 2.0}, 0.0, 1.0, 2.0)
    assert state["drives"]["car"] == ([[4.0, 6.0]], 2.0)
    iso.apply(state, {"do": "drive", "id": "car", "path": [[4.0, 6.0]]}, 0.0, 1.0, 2.0, prior=True)
    assert state["drives"]["car"][1] > 90
    _draw_iso(w, [5.0, 4.0, 1.2], beats=[{"do": "drive", "id": "car", "path": [[4.0, 6.0]], "at": 0.0}])


def test_sedan_squeeze_bottles_with_labels_and_dollar_tag_draw():
    props = [{"kind": "car", "x": 2.0, "y": 6.0, "w": 1.8, "d": 0.9, "color": "red", "face": -1},
             {"kind": "bottles", "x": 4.0, "y": 3.0, "w": 2.0, "d": 0.4, "h": 1.0, "n": 3, "shape": "squeeze",
              "labels": ["A", "B", "C"]},
             {"id": "pt", "kind": "tag", "text": "$3.49", "drop_text": "$2.29", "x": 5.0, "y": 4.0, "z": 1.6, "size": 0.4}]
    _draw_iso(_sign_world([5.0, 4.0, 1.2], extra=props), [5.0, 4.0, 1.2],
              beats=[{"do": "drop", "id": "pt", "at": 0.0}])


def test_folded_tops_draw_on_a_table():
    props = [{"kind": "counter", "x": 4.0, "y": 3.0, "w": 1.5, "d": 1.0, "h": 0.8, "color": "white"},
             {"kind": "tops", "x": 4.0, "y": 3.0, "w": 1.5, "d": 1.0, "z": 0.8, "n": 2, "colors": ["blue", "red"]}]
    _draw_iso(_sign_world([5.0, 4.0, 1.2], extra=props), [5.0, 4.0, 1.2])


def test_clothes_rack_draws():
    props = [{"kind": "clothesrack", "x": 3.0, "y": 2.0, "w": 0.8, "d": 2.4, "h": 1.6, "n": 6}]
    _draw_iso(_sign_world([5.0, 4.0, 1.2], extra=props), [5.0, 4.0, 1.2])


def test_checkout_register_draws():
    """Free video reviewers (Jan 2) asked for a visible till in the clothing store."""
    import numpy as np
    props = [{"kind": "register", "x": 4.0, "y": 3.0, "w": 1.2, "d": 0.8, "h": 0.9, "color": "pink"}]
    def px(surf):
        return np.ndarray((L.H, L.W, 4), np.uint8, surf.get_data()).astype(int)
    a = px(_draw_iso(_sign_world([5.0, 4.0, 1.2], extra=props), [5.0, 4.0, 1.2]))
    b = px(_draw_iso(_sign_world([5.0, 4.0, 1.2]), [5.0, 4.0, 1.2]))
    assert (np.abs(a - b).sum(axis=-1) > 30).mean() > 0.005          # the till is really drawn
    box = px(_draw_iso(_sign_world([5.0, 4.0, 1.2], extra=[dict(props[0], kind="counter")]), [5.0, 4.0, 1.2]))
    assert (np.abs(a - box).sum(axis=-1) > 30).mean() > 0.001        # more than a plain counter: the register on top


def test_a_shown_prop_can_be_up_in_frame_zero():
    """Free reviewers (Jan 2) scored the first frame low: the price tag was still popping in at 0 s."""
    import numpy as np
    tag = {"id": "h", "kind": "tag", "text": "$50", "x": 5.0, "y": 4.0, "z": 1.8, "size": 0.9, "hidden": True}

    def px(surf):
        return np.ndarray((L.H, L.W, 4), np.uint8, surf.get_data()).astype(int)
    base = px(_draw_iso(_sign_world([5.0, 4.0, 1.2], extra=[dict(tag)]), [5.0, 4.0, 1.2], beats=[], t=0.0))
    pop = px(_draw_iso(_sign_world([5.0, 4.0, 1.2], extra=[dict(tag)]), [5.0, 4.0, 1.2],
                       beats=[{"do": "show", "id": "h", "at": 0.0, "instant": True}], t=0.0))
    assert (np.abs(pop - base).sum(axis=-1) > 30).mean() > 0.002
