"""Installed into every channel as tests/test_universal_rules.py by the channel factory. It fails the build when
a universal rule is missing from the channel's code (owner 2027-01-02: "hard coded in the code itself ... so it
never gets missed"). Do not edit in a channel: change it in the factory and re-run install_rules.py."""
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
RULES = REPO / "rules"
sys.path.insert(0, str(RULES))
import concepts  # noqa: E402
import pipeline_guard as G  # noqa: E402

WIRING = json.loads((RULES / "wiring.json").read_text())
STEPS = [k for k in WIRING if not k.startswith("_")]


@pytest.mark.parametrize("step", STEPS)
def test_every_step_calls_its_guard(step):
    w = WIRING[step]
    f = REPO / w["file"]
    assert f.exists(), f"{step}: {w['file']} is missing"
    src = f.read_text()
    for call in w["must_call"]:
        assert call in src, f"{step}: {w['file']} must call {call} (universal rule, channel factory)"


def test_the_guard_files_are_present():
    for name in ("concepts.py", "dupes.py", "pipeline_guard.py", "free_models.py", "learn.py", "UNIVERSAL_RULES.md",
                 "reserve.py", "reserve_ops.py", "agent_bridge.py"):
        assert (RULES / name).exists(), name


def test_a_repeat_concept_is_blocked_before_any_review(monkeypatch):
    monkeypatch.setattr(concepts, "taken", lambda exclude_stem="", online=True: [
        {"where": "on the channel", "id": "v1", "stem": "", "title": "Why Rolex Makes Fewer Watches on Purpose",
         "tags": ["rolex"]}])
    with pytest.raises(G.Blocked):
        G.before_review({"id": "new", "title": "Why Ferrari Limits Production on Purpose", "tags": ["ferrari"]})


def test_nothing_passes_without_a_calibrated_bar(tmp_path):
    with pytest.raises(G.Blocked):
        G.pass_bar(tmp_path / "none.json")
    (tmp_path / "cal.json").write_text('{"bar": null}')
    with pytest.raises(G.Blocked):
        G.pass_bar(tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 7.2}')
    assert G.pass_bar(tmp_path / "cal.json") == 7.2


def test_a_held_or_low_script_never_posts(monkeypatch, tmp_path):
    monkeypatch.setattr(concepts, "posted_duplicate", lambda *a, **k: None)
    (tmp_path / "cal.json").write_text('{"bar": 7.2}')
    with pytest.raises(G.Blocked):
        G.may_post({"id": "a", "title": "t", "hold": "waiting"}, 9.0, tmp_path / "cal.json")
    with pytest.raises(G.Blocked):
        G.may_post({"id": "a", "title": "t"}, 7.0, tmp_path / "cal.json")
    G.may_post({"id": "a", "title": "t"}, 7.3, tmp_path / "cal.json")


def test_a_failing_job_stays_green_with_a_saved_reason(tmp_path):
    def boom():
        raise RuntimeError("HTTP 429 quota")
    assert G.never_red(boom, tmp_path / "status.json") is None
    st = json.loads((tmp_path / "status.json").read_text())
    assert st["state"] == "skipped" and "429" in st["why"]


def test_free_reviewers_clean_pasted_keys_and_pick_current_models(monkeypatch):
    import free_models as M
    monkeypatch.setenv("GEMINI_API_KEYS", '\ufeff"k1",\r\nk2')
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert M.gemini_keys() == ["k1", "k2"]
    b, a = M.pick_gemini({"models": [{"name": "models/gemini-9.1-flash", "supportedGenerationMethods": ["generateContent"]},
                                     {"name": "models/gemini-9.1-pro", "supportedGenerationMethods": ["generateContent"]}]})
    assert b == "gemini-9.1-flash" and a == ["gemini-9.1-pro"]


def test_every_channel_posts_two_a_day_from_a_reserve_of_four():
    """Owner 2027-01-02: "Any day 2 shorts gets posted for all channels no exceptions"; "Make it 4 in reserve"."""
    import reserve
    assert reserve.RESERVE >= 4, "the reserve must hold at least 4 Shorts"
    assert len(reserve.SLOTS_ET) >= 2, "every channel posts at least 2 Shorts a day"
    assert reserve.LEAD_H >= 3, "a Short is uploaded private at least a few hours before its slot"
    tpl = REPO / "workflow_templates" / "reserve.yml"
    assert tpl.exists() and "cron" in tpl.read_text(), "the reserve workflow template is missing"


def test_pc_steps_go_to_antigravity_through_the_inbox_and_only_its_own_answer_counts(tmp_path):
    """Owner 2027-01-02: never hand him an Antigravity paste; send it and read the answer yourself."""
    import agent_bridge as B
    p = B.task(tmp_path, "t1", project="p", channel="c", repo="o/r", account_email="a@b.c", github_user="o",
               what="commit a workflow", commands=["git push"])
    assert json.loads(p.read_text())["status"] == "pending"
    with pytest.raises(B.Incomplete):
        B.task(tmp_path, "t2", project="p", channel="", repo="o/r", account_email="a@b.c", github_user="o",
               what="x", commands=["y"])
    assert B.answer(tmp_path, "t1") is None
    (tmp_path / "t1.result.json").write_text('{"status": "replied"}')          # a cloud runner, not Antigravity
    assert B.answer(tmp_path, "t1") is None
    (tmp_path / "t1.result.json").write_text('\ufeff{"status": "done", "output": "REPO COMMIT: abc"}')
    assert B.answer(tmp_path, "t1")["output"] == "REPO COMMIT: abc"
