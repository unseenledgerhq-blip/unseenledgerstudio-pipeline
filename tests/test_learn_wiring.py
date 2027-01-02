"""This repo's wiring of the analytics loop (ledger/learn.py): gates, free review prompts, upload records,
seeded timelines and the workflow template. The portable core is tested in tests/test_learn.py."""
import datetime as dt
import json
from pathlib import Path

import learn
from test_learn import spec, specs_fixture, videos_fixture

def test_gates_audience_is_advisory(tmp_path, monkeypatch):
    import gates
    monkeypatch.setattr(learn, "OUT", tmp_path)
    assert gates.audience(spec()) == []
    (tmp_path / "weights.json").write_text(json.dumps(
        learn.learn_weights(videos_fixture(), specs_fixture, today=dt.date(2027, 1, 2))))
    assert gates.audience(spec())[0].startswith("predicted")


def test_upload_record_keeps_the_render_timeline(tmp_path):
    import importlib
    import sys
    sys.path.insert(0, str(learn.ROOT.parent))
    up = importlib.import_module("shorts.upload_short")
    (tmp_path / "ul1").mkdir()
    (tmp_path / "ul1" / "timeline.json").write_text(json.dumps([{"painter": "l_iso", "start": 0, "dur": 2,
                                                                   "lines": ["Why?"]}]))
    assert up.timeline_for(str(tmp_path), "ul1") == [{"start": 0, "dur": 2, "lines": ["Why?"]}]
    assert up.timeline_for(str(tmp_path), "nope") == []


def test_seeded_timelines_match_the_posted_scripts():
    for f in (learn.ROOT / "learned" / "timelines").glob("*.json"):
        tl = json.loads(f.read_text())
        assert [ln for s in tl for ln in s["lines"]] == learn.spoken_lines(learn.load_spec(f.stem)), f.stem


def test_free_review_prompt_carries_viewer_lessons(monkeypatch):
    import free_review
    seen = []
    monkeypatch.setattr(learn, "prompt_block", lambda s: "What real viewers did: X")
    monkeypatch.setattr(free_review, "told_list", lambda stem="": "")
    monkeypatch.setattr(free_review, "ask_a", lambda p, i: seen.append(p) or {"overall": 7})
    monkeypatch.setattr(free_review, "ask_b", lambda p, i: seen.append(p) or {"overall": 7})
    free_review.review(spec(), b"")
    assert len(seen) == 2 and all("What real viewers did" in p for p in seen)


def test_workflow_template_is_never_red_and_least_privilege():
    y = (Path(learn.ROOT) / "workflows" / "learn.yml").read_text()
    assert "[skip ci]" in y and "toJSON(secrets)" not in y and "secrets.YT_TOKEN_UNSEEN_LEDGER" in y
    assert "steps.tests.outputs.ok == '1'" in y and "|| true" in y
    assert "ledger/scripts" not in y                                             # never touches what posts
