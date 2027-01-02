import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ledger"))
import free_review as F  # noqa: E402


def _spec():
    return {"id": "t", "hold": "held", "scenes": [
        {"q": "WHY X?", "lines": ["Why x?"], "beats": []},
        {"lines": ["It costs $5."], "hi": ["$5"], "beats": [{"do": "note", "text": "ONLY $5", "say": "$5"}]}]}


def test_parse_json_takes_the_object_out_of_fences_and_prose():
    assert F.parse_json('Sure:\n```json\n{"overall": 7.5, "scores": {"hook": 7}}\n```') == \
        {"overall": 7.5, "scores": {"hook": 7}}
    with pytest.raises(ValueError):
        F.parse_json("no json here")


def test_rewrite_changes_only_lines_highlights_question_and_notes():
    s = _spec()
    new = F.apply_rewrite(s, {"scenes": [{"lines": ["Why is x cheap?"]}, {"lines": ["It costs just $5."], "hi": ["$5"]}],
                              "q": "why is x cheap?", "notes": {"ONLY $5": "JUST $5"}})
    assert new["scenes"][0]["lines"] == ["Why is x cheap?"] and new["scenes"][0]["q"] == "WHY IS X CHEAP?"
    assert new["scenes"][1]["beats"][0] == {"do": "note", "text": "JUST $5", "say": "$5"}
    assert s["scenes"][0]["lines"] == ["Why x?"]                      # the original is untouched


def test_rewrite_that_drops_a_scene_or_line_is_refused():
    with pytest.raises(ValueError):
        F.apply_rewrite(_spec(), {"scenes": [{"lines": ["One."]}]})
    with pytest.raises(ValueError):
        F.apply_rewrite(_spec(), {"scenes": [{"lines": ["One.", "Two."]}, {"lines": ["Three."]}]})


def test_plateau_stops_after_three_rounds_without_a_rise():
    assert not F.plateaued([6.0, 6.5, 6.4])
    assert not F.plateaued([6.0, 6.5, 6.4, 6.6])
    assert F.plateaued([6.0, 6.9, 6.6, 6.7, 6.8])


def test_loop_refuses_a_script_that_can_post(tmp_path, monkeypatch):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "x.json").write_text('{"id": "x", "scenes": []}')
    monkeypatch.setattr(F, "ROOT", tmp_path)
    with pytest.raises(SystemExit):
        F.loop("x", 1, 8.0)


def test_gemini_keys_rotate_from_the_list_then_the_single_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "k1, k2\nk3")
    monkeypatch.setenv("GEMINI_API_KEY", "k2")
    assert F.gemini_keys() == ["k1", "k2", "k3"]
    monkeypatch.delenv("GEMINI_API_KEYS")
    assert F.gemini_keys() == ["k2"]
