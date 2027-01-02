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


# ---- reviewer A falls back to Gemini, and a run never ends red (owner 2027-01-02: "no failures") ----

def test_reviewer_a_uses_the_models_token_from_all_secrets(monkeypatch):
    monkeypatch.setenv("ALL_SECRETS", '{"GH_MODELS_TOKEN": "pat1"}')
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_run")
    assert F.models_token() == "pat1"
    monkeypatch.setenv("ALL_SECRETS", "{}")
    assert F.models_token() == "ghs_run"


def test_reviewer_a_falls_back_to_a_gemini_model_when_github_models_sends_no_json(monkeypatch):
    calls = []

    def fake_post(url, body, headers, tries=4):
        calls.append(url)
        if "models.github.ai" in url:
            raise RuntimeError("models.github.ai HTTP 200 sent no JSON: 'OK'")
        return {"candidates": [{"content": {"parts": [{"text": '{"overall": 7.1}'}]}}]}
    monkeypatch.setattr(F, "_post", fake_post)
    monkeypatch.setenv("GEMINI_API_KEYS", "k1")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    assert F.ask_a("score it") == {"overall": 7.1}
    assert "models.github.ai" in calls[0] and F.FALLBACK_A[0] in calls[1]
    assert F.reviewer_a_used() == F.FALLBACK_A[0]


def test_reviewer_b_model_differs_from_reviewer_a_fallback():
    assert F.FALLBACK_A[0] != F.os.environ.get("FREE_MODEL_B", "gemini-2.5-flash")


def test_a_failed_calibrate_or_loop_exits_green_with_a_skip_record(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "STATUS", tmp_path / "status.json")
    monkeypatch.setattr(F, "CAL", tmp_path / "free_calibration.json")
    monkeypatch.setattr(F, "calibrate", lambda: (_ for _ in ()).throw(RuntimeError("every Gemini key is at its limit")))
    monkeypatch.setattr(sys, "argv", ["free_review.py", "calibrate"])
    F.main()                                                # must not raise or exit non-zero
    st = F.json.loads((tmp_path / "status.json").read_text())
    assert st["state"] == "skipped" and "limit" in st["why"]


def test_a_duplicate_concept_is_refused_before_any_review_round(monkeypatch, tmp_path):
    import concepts
    p = tmp_path / "ul099_dup.json"
    p.write_text(F.json.dumps({"id": "ul099_dup", "hold": "held", "title": "Why Ferrari Builds Fewer Cars",
                               "tags": ["ferrari"], "scenes": []}))
    monkeypatch.setattr(F, "ROOT", tmp_path.parent if False else F.ROOT)
    monkeypatch.setattr(concepts, "check_script", lambda path, online=True: {
        "where": "posted", "id": "ul007", "title": "Why Rolex Makes Fewer Watches", "why": "same idea (scarcity)"})
    monkeypatch.setattr(F, "review", lambda *a, **k: pytest.fail("a duplicate must never get a review round"))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    with pytest.raises(F.Duplicate) as e:
        F.loop("ul099_dup", 20, 8.0)
    assert "scarcity" in str(e.value)


def test_reviewer_prompts_carry_the_list_of_told_concepts(monkeypatch):
    seen = []
    monkeypatch.setattr(F, "ask_a", lambda prompt, image=None: seen.append(prompt) or {"overall": 7})
    monkeypatch.setattr(F, "ask_b", lambda prompt, image=None: seen.append(prompt) or {"overall": 7})
    monkeypatch.setattr(F, "told_list", lambda stem="": "- Why Rolex Makes Fewer Watches [posted; idea: scarcity]")
    F.review({"id": "x", "title": "t", "scenes": []}, b"")
    assert all("Why Rolex Makes Fewer Watches" in p and "already told" in p for p in seen)


def test_keys_pasted_from_a_windows_env_file_are_cleaned(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", '\ufeff"k1",\r\nk2 ')
    monkeypatch.setenv("GEMINI_API_KEY", "GEMINI_API_KEY=k3")
    assert F.gemini_keys() == ["k1", "k2", "k3"]
    monkeypatch.setenv("GITHUB_TOKEN", "\ufefftok\r\n")
    monkeypatch.delenv("ALL_SECRETS", raising=False)
    assert F.models_token() == "tok"


# ---- Gemini model names change; pick what the API lists today (run 53235934916: gemini-2.0-flash retired) ----

_LIST = {"models": [
    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent", "countTokens"]},
    {"name": "models/gemini-3.8-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-pro", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.9-pro-preview", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-flash-tts", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]}]}


def test_pick_gemini_takes_the_newest_stable_flash_for_b_and_a_pro_for_a():
    b, a = F.pick_gemini(_LIST)
    assert b == "gemini-3.8-flash"
    assert a[0] == "gemini-3.8-pro" and "gemini-3.9-pro-preview" in a and b not in a


def test_a_retired_model_reply_names_its_replacement():
    msg = 'HTTP 404: {"error": {"message": "This model models/gemini-2.0-flash is no longer available. Please update your code to use models/gemini-3.8-flash for the latest"}}'
    assert F.replacement_model(msg) == "gemini-3.8-flash"


def test_gemini_moves_to_the_named_replacement_when_a_model_is_retired(monkeypatch):
    seen = []

    def fake_post(url, body, headers, tries=4):
        seen.append(url)
        if "gemini-old" in url:
            raise RuntimeError('generativelanguage.googleapis.com HTTP 404: no longer available. Please update your '
                               'code to use models/gemini-new for the latest')
        return {"candidates": [{"content": {"parts": [{"text": '{"overall": 8}'}]}}]}
    monkeypatch.setattr(F, "_post", fake_post)
    monkeypatch.setenv("GEMINI_API_KEYS", "k1")
    assert F.gemini("p", None, "gemini-old") == {"overall": 8}
    assert "gemini-new" in seen[-1]


def test_model_list_failure_falls_back_to_fixed_names(monkeypatch):
    monkeypatch.setattr(F, "_get", lambda url, headers: (_ for _ in ()).throw(RuntimeError("down")))
    F._MODELS.clear()
    b, a = F.gemini_models()
    assert b and a and b not in a


def test_reviewer_a_ends_on_a_free_flash_model_when_every_pro_is_at_its_limit(monkeypatch):
    F._MODELS.clear()
    F._MODELS["pick"] = ("gemini-3.8-flash", ["gemini-2.5-pro"])
    tried = []

    def fake_gemini(prompt, image, model, _retry_depth=0):
        tried.append(model)
        if "pro" in model:
            raise RuntimeError("every Gemini key is at its limit: HTTP 429")
        return {"overall": 7.4}
    monkeypatch.setattr(F, "gemini", fake_gemini)
    monkeypatch.setattr(F, "_post", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sent no JSON: 'OK'")))
    assert F.ask_a("p") == {"overall": 7.4}
    assert tried[-1] not in ("gemini-2.5-pro",) and "flash" in tried[-1]
    F._MODELS.clear()


def test_the_model_pick_is_logged_for_the_record(monkeypatch):
    F._MODELS.clear()
    F._MODELS["pick"] = ("gemini-3.8-flash", ["gemini-3.8-pro"])
    F._MODELS["listed"] = ["gemini-3.8-flash", "gemini-3.8-pro"]
    info = F.model_info()
    assert info["b"] == "gemini-3.8-flash" and info["a_fallbacks"] == ["gemini-3.8-pro"] and info["listed"]
    F._MODELS.clear()


def test_a_quota_reply_is_summed_up_in_a_few_words():
    e = ('generativelanguage.googleapis.com HTTP 429: {"error": {"code": 429, "message": "You exceeded your current '
         'quota, please check your plan. * Quota exceeded for metric: generate_content_free_tier_requests, limit: 0, '
         'model: gemini-2.5-pro"}}')
    assert F.short_error(e) == "HTTP 429 free-tier limit 0 (generate_content_free_tier_requests)"


def test_a_skip_before_calibration_still_leaves_files_the_workflow_can_save(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "STATUS", tmp_path / "free_reviews" / "_status.json")
    monkeypatch.setattr(F, "CAL", tmp_path / "free_calibration.json")
    monkeypatch.setattr(F, "calibrate", lambda: (_ for _ in ()).throw(RuntimeError("quota")))
    monkeypatch.setattr(sys, "argv", ["free_review.py", "calibrate"])
    F.main()
    cal = F.json.loads((tmp_path / "free_calibration.json").read_text())
    assert cal["bar"] is None
    with pytest.raises(SystemExit):
        F.bar_value("winners")           # an uncalibrated bar never lets a script pass


def test_reviewer_b_moves_to_a_second_github_model_when_every_gemini_key_is_over_quota(monkeypatch):
    F._MODELS.clear()
    F._MODELS["pick"] = ("gemini-3.8-flash", ["gemini-3.8-pro"])
    monkeypatch.setattr(F, "gemini", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("HTTP 429 quota")))
    used = []

    def fake_post(url, body, headers, tries=4):
        used.append(body["model"])
        return {"choices": [{"message": {"content": '{"overall": 7.9}'}}]}
    monkeypatch.setattr(F, "_post", fake_post)
    assert F.ask_b("p") == {"overall": 7.9}
    assert used == [F.FALLBACK_B_GITHUB] and F.FALLBACK_B_GITHUB != F.os.environ.get("FREE_MODEL_A", "openai/gpt-4.1")
    F._MODELS.clear()


# ---- run 53242294667: a read timeout in round 1 ended the whole loop ----

def test_a_timeout_or_dropped_connection_is_retried_then_reported_as_a_runtime_error(monkeypatch):
    calls = []

    def slow(req, timeout=0):
        calls.append(1)
        raise TimeoutError("The read operation timed out")
    monkeypatch.setattr(F.urllib.request, "urlopen", slow)
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError) as e:
        F._real_post("https://example.invalid/x", {}, {}, tries=3)
    assert len(calls) == 3 and "timed out" in str(e.value)


def test_the_loop_keeps_its_rounds_when_a_later_round_cannot_be_scored(monkeypatch, tmp_path):
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec.update({"id": "ul098_t", "title": "Why X?"})
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "LOG", tmp_path / "logs")
    import concepts
    monkeypatch.setattr(concepts, "check_script", lambda path, online=True: None)
    monkeypatch.setattr(F, "storyboard", lambda path: b"")
    scores = iter([{"a": {"overall": 7.0, "top_fixes": ["x"]}, "b": {"overall": 7.1}, "low": 7.0}])

    def review(spec, image):
        try:
            return next(scores)
        except StopIteration:
            raise RuntimeError("generativelanguage.googleapis.com timed out")
    monkeypatch.setattr(F, "review", review)
    monkeypatch.setattr(F, "ask_a", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("timed out")))
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    log = F.loop("ul098_t", 20, 8.5)
    assert log["rounds"][0]["a"] == 7.0 and "could not score" in log["rounds"][-1]["result"]
    assert (tmp_path / "logs" / "ul098_t.json").exists() and log["best_low"] == 7.0


# ---- gate 1 and gate 2 recorded by the free reviewers once the loop reaches the calibrated bar ----

def _items(v):
    return {k: v for k in F.ITEMS}


def test_gate_one_is_recorded_with_every_rubric_line_and_the_blind_cold_open(monkeypatch, tmp_path):
    import gates
    scores = tmp_path / "gate_scores.json"
    monkeypatch.setattr(gates, "SCORES", scores)
    monkeypatch.setattr(gates, "FREE", tmp_path / "free" / "_gate_scores.json")
    spec = _spec()
    spec["id"] = "ul098_t"
    r = {"a": {"scores": _items(8.8), "overall": 8.9}, "b": {"scores": _items(8.6), "overall": 8.6}, "low": 8.6}
    F.record_topic(spec, r, {"cold_open": 8.2, "overall": 8.2}, models={"a": "m1", "b": "m2", "cold": "m3"})
    ok, why = gates.topic(spec)
    assert ok, why
    entry = gates.load()["topic"]["ul098_t"]
    assert entry["reviewers"]["free-a"]["items"]["cold_open"] == 8.2 and "free" in entry["note"]


def test_gate_one_fails_honestly_when_a_line_is_low(monkeypatch, tmp_path):
    import gates
    scores = tmp_path / "gate_scores.json"
    monkeypatch.setattr(gates, "SCORES", scores)
    monkeypatch.setattr(gates, "FREE", tmp_path / "free" / "_gate_scores.json")
    spec = _spec()
    spec["id"] = "ul098_t"
    low = _items(8.8)
    low["number"] = 7.0
    F.record_topic(spec, {"a": {"scores": low, "overall": 8.9}, "b": {"scores": _items(8.6), "overall": 8.6},
                          "low": 8.6}, {"cold_open": 8.0}, models={})
    assert gates.topic(spec)[0] is False


def test_cold_open_and_video_frame_times():
    assert F.cold_times() == ["0.0", "1.0", "2.0", "3.0", "4.0", "5.0"]
    t = F.video_times(30.0, n=18)
    assert t[0] == "0.0" and len(t) == 18 and float(t[-1]) < 30.0


def test_words_in_first_five_seconds_come_from_the_timeline():
    tl = [{"start": 0.0, "dur": 3.0, "lines": ["Why do prices end in 9?"]},
          {"start": 3.0, "dur": 4.0, "lines": ["You'd think it's a trick."]},
          {"start": 7.0, "dur": 4.0, "lines": ["It isn't."]}]
    assert F.first_words(tl) == "Why do prices end in 9? You'd think it's a trick."


def test_gate_two_is_recorded_under_the_script_hash(monkeypatch, tmp_path):
    import gates
    scores = tmp_path / "gate_scores.json"
    monkeypatch.setattr(gates, "SCORES", scores)
    monkeypatch.setattr(gates, "FREE", tmp_path / "free" / "_gate_scores.json")
    spec = _spec()
    spec["id"] = "ul098_t"
    va = {"scores": {k: 8.7 for k in gates.VIDEO_RUBRIC}, "overall": 8.7}
    vb = {"scores": {k: 8.5 for k in gates.VIDEO_RUBRIC}, "overall": 8.5}
    F.record_video(spec, va, vb, models={})
    assert gates.video(spec)[0] is True


def test_the_loop_runs_both_gates_when_it_reaches_the_bar(monkeypatch, tmp_path):
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec.update({"id": "ul098_t", "title": "Why X?"})
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "LOG", tmp_path / "logs")
    import concepts
    monkeypatch.setattr(concepts, "check_script", lambda path, online=True: None)
    monkeypatch.setattr(F, "storyboard", lambda path: b"")
    monkeypatch.setattr(F, "review", lambda s, i: {"a": {"overall": 8.9, "scores": {}}, "b": {"overall": 8.6, "scores": {}},
                                                   "low": 8.6})
    ran = []
    monkeypatch.setattr(F, "run_gates", lambda stem, r, bar: ran.append((stem, bar)) or {"topic": True, "video": True})
    log = F.loop("ul098_t", 20, 8.5)
    assert ran == [("ul098_t", 8.5)] and log["gates"] == {"topic": True, "video": True}


def test_free_scores_count_with_the_main_scores_and_the_newer_date_wins(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(gates, "SCORES", tmp_path / "gate_scores.json")
    monkeypatch.setattr(gates, "FREE", tmp_path / "free.json")
    (tmp_path / "gate_scores.json").write_text('{"topic": {"a": {"date": "2026-12-30", "x": 1}}, "video": {}}')
    (tmp_path / "free.json").write_text('{"topic": {"a": {"date": "2027-01-02", "x": 2}, "b": {"date": "2027-01-02"}}}')
    got = gates.load()["topic"]
    assert got["a"]["x"] == 2 and "b" in got
    assert gates.load(tmp_path / "gate_scores.json")["topic"]["a"]["x"] == 1


# ---- a script over the length cap never reaches the bar ----

def test_layout_check_reports_the_spoken_length(monkeypatch, tmp_path):
    out = F.OUT / "lc" / "ul098_t"
    out.mkdir(parents=True, exist_ok=True)
    (out / "timeline.json").write_text('[{"start": 0, "dur": 20.0}, {"start": 20.0, "dur": 13.4}]')
    monkeypatch.setattr(F, "_run", lambda args, timeout=0: F.subprocess.CompletedProcess(args, 0, "layout check passed\n", ""))
    ok, why, secs = F._real_layout_check(tmp_path / "ul098_t.json")
    assert ok and abs(secs - 33.4) < 0.01


def test_an_over_length_script_gets_a_cut_fix_and_cannot_reach_the_bar(monkeypatch, tmp_path):
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec.update({"id": "ul098_t", "title": "Why X?"})
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "LOG", tmp_path / "logs")
    import concepts
    monkeypatch.setattr(concepts, "check_script", lambda path, online=True: None)
    monkeypatch.setattr(F, "storyboard", lambda path: b"")
    monkeypatch.setattr(F, "review", lambda s, i: {"a": {"overall": 9.0, "top_fixes": []}, "b": {"overall": 9.0},
                                                   "low": 9.0})
    monkeypatch.setattr(F, "layout_check", lambda path: (True, "layout check passed", 190.4))
    asked = []
    monkeypatch.setattr(F, "ask_a", lambda prompt, image=None: asked.append(prompt) or {"scenes": []})
    monkeypatch.setattr(F, "run_gates", lambda *a: pytest.fail("an over-length script must not reach the gates"))
    log = F.loop("ul098_t", 3, 8.5)
    assert "180" in asked[0] and "190.4" in asked[0]
    assert all("reached the bar" not in r.get("result", "") for r in log["rounds"])


def test_gates_refuse_a_render_over_the_cap_before_any_review(monkeypatch, tmp_path):
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec["id"] = "ul098_t"
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "OUT", tmp_path / "out")

    def fake_run(args, timeout=0):
        d = F.Path(args[args.index("--out") + 1])
        d.mkdir(parents=True, exist_ok=True)
        (d / "timeline.json").write_text('[{"start": 0, "dur": 190.4, "lines": ["x"]}]')
        (d / "qc.json").write_text('{"duration_s": 190.4}')
        return F.subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(F, "_run", fake_run)
    monkeypatch.setattr(F, "ask_b", lambda *a, **k: pytest.fail("no review for a render over the cap"))
    out = F.run_gates("ul098_t", {"low": 9.0}, 8.5)
    assert out["video"] is False and "190.4" in out["why"]


# ---- owner 2027-01-02: no length cap (tests/test_no_length_cap.py); rewrite keeps timed words ----

def test_the_rewrite_is_told_which_words_the_animation_is_timed_to():
    spec = _spec()
    spec["scenes"][1]["beats"].append({"do": "glow", "say": "costs"})
    lean = F.lean_script(spec)
    assert lean["scenes"][1]["must_say"] == ["$5", "costs"]
    assert "must_say" in F.REWRITE


def test_a_refused_rewrite_is_retried_once_with_the_reason(monkeypatch):
    spec = _spec()
    asked = []
    replies = iter([{"scenes": [{"lines": ["Why x?"]}, {"lines": ["It is cheap."]}]},
                    {"scenes": [{"lines": ["Why x?"]}, {"lines": ["It costs just $5."]}]}])
    monkeypatch.setattr(F, "ask_a", lambda prompt, image=None: asked.append(prompt) or next(replies))
    monkeypatch.setattr(F, "script_problems", lambda s: [] if "$5" in " ".join(s["scenes"][1]["lines"]) else
                        ["beat says '$5' but scene lines never say it"])
    cand, probs = F.rewrite(spec, "- fix")
    assert probs == [] and cand["scenes"][1]["lines"] == ["It costs just $5."]
    assert len(asked) == 2 and "refused" in asked[1] and "$5" in asked[1]


# ---- run 53258016887: gate 1 passed, gate 2's reviewer timed out; the next run resumes at gate 2 ----

def test_the_loop_resumes_at_gate_two_when_gate_one_already_passes(monkeypatch, tmp_path):
    import gates
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec.update({"id": "ul098_t", "title": "Why X?"})
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "LOG", tmp_path / "logs")
    import concepts
    monkeypatch.setattr(concepts, "check_script", lambda path, online=True: None)
    monkeypatch.setattr(gates, "topic", lambda s, scores=None: (True, "lowest reviewer score 8.5"))
    monkeypatch.setattr(gates, "video", lambda s, scores=None: (False, "not reviewed yet"))
    monkeypatch.setattr(F, "review", lambda *a: pytest.fail("gate 1 already passed: no new round"))
    ran = []
    monkeypatch.setattr(F, "video_gate", lambda stem, bar: ran.append(stem) or {"video": True})
    log = F.loop("ul098_t", 20, 8.5)
    assert ran == ["ul098_t"] and log["gates"]["video"] is True and log["gates"]["topic"] is True


def test_a_reviewer_call_is_retried_after_a_timeout(monkeypatch):
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    tries = []

    def flaky(prompt, image=None):
        tries.append(1)
        if len(tries) < 3:
            raise RuntimeError("TimeoutError: The read operation timed out")
        return {"overall": 8.6}
    assert F.patient(flaky, "p", b"") == {"overall": 8.6} and len(tries) == 3


# ---- gate 2 calibrated like gate 1: the free reviewers judge stills, so the posted winners set the video bar ----

def test_gates_use_an_entrys_own_calibrated_pass_mark(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(gates, "SCORES", tmp_path / "s.json")
    monkeypatch.setattr(gates, "FREE", tmp_path / "f.json")
    spec = _spec()
    spec["id"] = "ul098_t"
    items = {k: 6.0 for k in gates.VIDEO_RUBRIC}
    entry = {"id": "ul098_t", "date": "2027-01-02", "pass": 5.8, "item_min": 4.0,
             "reviewers": {"free-a": {"overall": 6.0, "items": items}, "free-b": {"overall": 5.9, "items": items}}}
    (tmp_path / "f.json").write_text(F.json.dumps({"topic": {}, "video": {gates.script_hash(spec): entry}}))
    assert gates.video(spec)[0] is True
    entry["pass"] = 6.2
    (tmp_path / "f.json").write_text(F.json.dumps({"topic": {}, "video": {gates.script_hash(spec): entry}}))
    assert gates.video(spec)[0] is False


def test_an_entry_without_its_own_mark_keeps_the_fixed_8(monkeypatch, tmp_path):
    import gates
    items = {k: 7.9 for k in gates.VIDEO_RUBRIC}
    e = {"reviewers": {"a": {"overall": 7.9, "items": items}, "b": {"overall": 7.9, "items": items}}}
    assert gates._passes(e, gates.VIDEO_RUBRIC)[0] is False


def test_video_calibration_takes_the_weakest_winner(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5}')
    vals = iter([(6.5, 6.3, 5.0), (6.0, 6.1, 4.5), (6.8, 6.6, 5.5)])

    def fake(stem):
        a, b, lo = next(vals)
        sc = {k: max(lo, a - 0.5) for k in gates.VIDEO_RUBRIC}
        sc["acting_motion"] = lo
        return {"overall": a, "scores": sc}, {"overall": b, "scores": dict(sc)}
    monkeypatch.setattr(F, "video_scores", fake)
    cal = F.calibrate_video()
    assert cal["video"]["bar"] == 6.0 and cal["video"]["item_min"] == 4.5 and cal["bar"] == 8.5


def test_gate_two_calibrates_first_when_it_has_no_video_bar(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    monkeypatch.setattr(gates, "FREE", tmp_path / "f.json")
    monkeypatch.setattr(gates, "SCORES", tmp_path / "s.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5}')
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec["id"] = "ul098_t"
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    done = []
    monkeypatch.setattr(F, "calibrate_video", lambda: done.append(1) or (tmp_path / "cal.json").write_text(
        '{"bar": 8.5, "video": {"bar": 6.0, "item_min": 4.5, "samples": 3}}'))
    v = {"overall": 6.2, "scores": {k: 5.0 for k in gates.VIDEO_RUBRIC}}
    monkeypatch.setattr(F, "video_scores", lambda stem, made=None: (v, v))
    out = F.video_gate("ul098_t", 8.5, made=(tmp_path, [], {}))
    assert done == [1] and out["video"] is True and out["video_bar"] == 6.0


# ---- gate 2 readings move ~0.3 between runs of near-identical videos: average several readings ----

def test_average_of_readings():
    a = {"overall": 6.0, "scores": {"hook": 6.0, "pacing": 5.0}, "top_fixes": ["x"]}
    b = {"overall": 6.6, "scores": {"hook": 7.0, "pacing": 6.0}, "top_fixes": ["y"]}
    m = F.average([a, b])
    assert m["overall"] == 6.3 and m["scores"] == {"hook": 6.5, "pacing": 5.5} and m["top_fixes"] == ["x", "y"]


def test_video_scores_average_several_readings_per_reviewer(monkeypatch, tmp_path):
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec["id"] = "ul098_t"
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "_sheet", lambda *a, **k: b"")
    vals = iter([5.0, 7.0, 6.0, 6.0, 6.0, 6.0])
    monkeypatch.setattr(F, "patient", lambda fn, prompt, image=None: {"overall": next(vals), "scores": {}})
    va, vb = F.video_scores("ul098_t", made=(tmp_path, [{"start": 0, "dur": 30, "lines": ["x"]}], {"duration_s": 30}))
    assert F.SAMPLES == 3 and va["overall"] == 6.0 and vb["overall"] == 6.0


def test_gate_two_recalibrates_when_the_winners_were_read_a_different_number_of_times(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5, "video": {"bar": 6.1, "item_min": 5.2}}')
    with pytest.raises(SystemExit):
        F.video_cal()
    (tmp_path / "cal.json").write_text('{"bar": 8.5, "video": {"bar": 6.1, "item_min": 5.2, "samples": 3}}')
    assert F.video_cal()["bar"] == 6.1


def test_reviewer_b_tries_other_flash_models_when_one_is_busy(monkeypatch):
    F._MODELS.clear()
    F._MODELS["pick"] = ("gemini-3.8-flash", ["gemini-2.5-pro", "gemini-3.7-flash", "gemini-3.6-flash"])
    tried = []

    def fake_gemini(prompt, image, model, _retry_depth=0):
        tried.append(model)
        if model == "gemini-3.8-flash":
            raise RuntimeError("HTTP 503 This model is currently experiencing high demand")
        return {"overall": 6.3}
    monkeypatch.setattr(F, "gemini", fake_gemini)
    assert F.ask_b("p") == {"overall": 6.3}
    assert tried[0] == "gemini-3.8-flash" and tried[1] == "gemini-3.6-flash"   # not A's usual flash if another exists
    F._MODELS.clear()


# ---- Jan 2: reviewer A answered from gemini-3.7-flash one run and gemini-2.5-pro the next, so a Short's score
# ---- was set against a bar read by another model. A run keeps the model that answered, and gate 2 reads the
# ---- winners again whenever the bar was read by other models.

def test_reviewer_a_keeps_the_model_that_answered_first_in_a_run(monkeypatch):
    F._MODELS.clear()
    F._STICK.clear()
    monkeypatch.setattr(F, "gemini_models", lambda: ("flash-b", ["pro-1", "pro-2", "flash-x"]))
    monkeypatch.setattr(F, "_post", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("HTTP 200 sent no JSON")))
    up = {"pro-1": False}
    used = []

    def fake_gemini(prompt, image, model):
        used.append(model)
        if model == "pro-1" and not up["pro-1"]:
            raise RuntimeError("HTTP 503 busy")
        return {"overall": 6.0}
    monkeypatch.setattr(F, "gemini", fake_gemini)
    F.ask_a("x")
    assert F.reviewer_a_used() == "pro-2"
    up["pro-1"] = True                                  # pro-1 is back, but this run stays on pro-2
    used.clear()
    F.ask_a("x")
    assert used == ["pro-2"] and F.reviewer_a_used() == "pro-2"


def test_reviewer_b_keeps_the_model_that_answered_first_in_a_run(monkeypatch):
    F._MODELS.clear()
    F._STICK.clear()
    monkeypatch.setattr(F, "gemini_models", lambda: ("flash-b", ["pro-1", "flash-x", "flash-y"]))
    up = {"flash-b": False}
    used = []

    def fake_gemini(prompt, image, model):
        used.append(model)
        if model == "flash-b" and not up["flash-b"]:
            raise RuntimeError("HTTP 503 busy")
        return {"overall": 6.0}
    monkeypatch.setattr(F, "gemini", fake_gemini)
    F.ask_b("x")
    first = F.reviewer_b_used()
    assert first != "flash-b"
    up["flash-b"] = True
    used.clear()
    F.ask_b("x")
    assert used == [first] and F.reviewer_b_used() == first


def test_calibration_records_which_models_read_the_winners(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5}')
    v = {"overall": 6.2, "scores": {k: 5.5 for k in gates.VIDEO_RUBRIC}}
    monkeypatch.setattr(F, "video_scores", lambda stem: (v, v))
    monkeypatch.setattr(F, "reviewer_models", lambda: {"a": "pro-2", "b": "flash-b"})
    assert F.calibrate_video()["video"]["models"] == {"a": "pro-2", "b": "flash-b"}


def test_gate_two_reads_the_winners_again_when_other_models_set_the_bar(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    monkeypatch.setattr(gates, "FREE", tmp_path / "f.json")
    monkeypatch.setattr(gates, "SCORES", tmp_path / "s.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5, "video": {"bar": 6.0, "item_min": 5.4, "samples": 3, '
                                       '"models": {"a": "old-a", "b": "flash-b"}}}')
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec["id"] = "ul098_t"
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "reviewer_models", lambda: {"a": "pro-2", "b": "flash-b"})
    done = []
    monkeypatch.setattr(F, "calibrate_video", lambda: done.append(1) or (tmp_path / "cal.json").write_text(
        '{"bar": 8.5, "video": {"bar": 6.2, "item_min": 5.0, "samples": 3, '
        '"models": {"a": "pro-2", "b": "flash-b"}}}'))
    v = {"overall": 6.3, "scores": {k: 5.1 for k in gates.VIDEO_RUBRIC}}
    monkeypatch.setattr(F, "video_scores", lambda stem, made=None: (v, v))
    out = F.video_gate("ul098_t", 8.5, made=(tmp_path, [], {}))
    assert done == [1] and out["video_bar"] == 6.2 and out["video"] is True


def test_gate_two_keeps_the_bar_when_the_same_models_read_it(monkeypatch, tmp_path):
    import gates
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    monkeypatch.setattr(gates, "FREE", tmp_path / "f.json")
    monkeypatch.setattr(gates, "SCORES", tmp_path / "s.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5, "video": {"bar": 6.0, "item_min": 5.4, "samples": 3, '
                                       '"models": {"a": "pro-2", "b": "flash-b"}}}')
    p = tmp_path / "ul098_t.json"
    spec = _spec()
    spec["id"] = "ul098_t"
    p.write_text(F.json.dumps(spec))
    monkeypatch.setattr(F, "script_path", lambda stem: p)
    monkeypatch.setattr(F, "reviewer_models", lambda: {"a": "pro-2", "b": "flash-b"})
    monkeypatch.setattr(F, "calibrate_video", lambda: (_ for _ in ()).throw(AssertionError("no recalibration")))
    v = {"overall": 6.3, "scores": {k: 5.1 for k in gates.VIDEO_RUBRIC}}
    monkeypatch.setattr(F, "video_scores", lambda stem, made=None: (v, v))
    out = F.video_gate("ul098_t", 8.5, made=(tmp_path, [], {}))
    assert out["video_bar"] == 6.0 and out["video"] is False     # 5.1 is under the 5.4 line floor


# ---- Jan 2 (owner: "No videos posted is not acceptable"): one free run works several held scripts side by side;
# ---- one that fails or repeats never stops the others.

def test_a_loop_run_takes_several_scripts_and_one_failure_never_stops_the_rest(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5}')
    seen = []

    def fake_loop(stem, rounds, bar):
        seen.append(stem)
        if stem == "ul002_b":
            raise F.Duplicate("ul002_b repeats ul001")
        return {"id": stem, "bar": bar, "best_low": 8.6, "gates": {"topic": True, "video": stem == "ul003_c"}}
    monkeypatch.setattr(F, "loop", fake_loop)
    a = F.argparse.Namespace(mode="loop", script="ul001_a, ul002_b,ul003_c", rounds=20, bar="winners")
    out = F.run(a)
    assert sorted(seen) == ["ul001_a", "ul002_b", "ul003_c"]
    by = {o["id"]: o for o in out["scripts"]}
    assert by["ul002_b"]["skipped"].startswith("Duplicate") and by["ul003_c"]["video"] is True
    assert out["passed"] == ["ul003_c"]


def test_queue_picks_held_scripts_that_have_not_passed_or_posted(monkeypatch, tmp_path):
    sd = tmp_path / "scripts"
    sd.mkdir()
    (tmp_path / "uploads").mkdir()
    for stem, hold in (("ul001_a", False), ("ul002_b", True), ("ul003_c", True), ("ul004_d", True)):
        d = {"id": stem, "title": stem}
        if hold:
            d["hold"] = "new script"
        (sd / f"{stem}.json").write_text(F.json.dumps(d))
    (tmp_path / "uploads" / "ul004_d.json").write_text('{"video_id": "x"}')
    monkeypatch.setattr(F, "ROOT", tmp_path)
    assert F.queue_scripts(5) == ["ul002_b", "ul003_c"]


def test_a_script_that_misses_gate_one_after_its_rounds_is_parked_and_left_out_of_the_queue(monkeypatch, tmp_path):
    sd = tmp_path / "scripts"
    sd.mkdir()
    (tmp_path / "uploads").mkdir()
    for s in ("ul001_a", "ul002_b"):
        (sd / f"{s}.json").write_text(F.json.dumps({"id": s, "hold": "new"}))
    monkeypatch.setattr(F, "ROOT", tmp_path)
    monkeypatch.setattr(F, "LOG", tmp_path / "fr")
    monkeypatch.setattr(F, "loop", lambda stem, rounds, bar: {"id": stem, "best_low": 7.9, "rounds": [1] * 20})
    r = F._one("ul001_a", 20, 8.5)
    assert r["parked"] and F.queue_scripts() == ["ul002_b"]


def test_topics_in_one_run_are_worked_at_the_same_time_not_one_after_another(monkeypatch, tmp_path):
    """Jan 2: one topic held the only free run for 2 hours while 4 waited. All queued topics start together."""
    import threading
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5}')
    stems = [f"ul00{i}_t" for i in range(1, 5)]
    together = threading.Barrier(len(stems), timeout=5)       # breaks unless all 4 are running at once

    def fake_loop(stem, rounds, bar):
        together.wait()
        return {"id": stem, "best_low": 8.6, "gates": {"topic": True, "video": True}}
    monkeypatch.setattr(F, "loop", fake_loop)
    out = F.run(F.argparse.Namespace(mode="loop", script=",".join(stems), rounds=20, bar="winners"))
    assert sorted(out["passed"]) == stems and F.PARALLEL >= 4


def test_each_topic_is_saved_and_pushed_the_moment_it_finishes(monkeypatch, tmp_path):
    """Jan 2: a pass sat unseen until the slowest topic in the run finished. Save each one as it ends."""
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5}')
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    pushed = []
    monkeypatch.setattr(F, "save_progress", lambda stem: pushed.append(stem))
    monkeypatch.setattr(F, "loop", lambda stem, rounds, bar: {"id": stem, "best_low": 8.6,
                                                                "gates": {"topic": True, "video": True}})
    F.run(F.argparse.Namespace(mode="loop", script="ul001_a,ul002_b", rounds=20, bar="winners"))
    assert sorted(pushed) == ["ul001_a", "ul002_b"]


def test_saving_progress_never_raises(monkeypatch):
    monkeypatch.setattr(F, "_run", lambda *a, **k: (_ for _ in ()).throw(OSError("git missing")))
    F.save_progress("ul001_a")


# ---- Jan 2: five topics at once used up reviewer A's free limit; gate 2 then did not run at all.

def test_a_busy_reviewer_is_waited_out_for_about_twenty_minutes_before_the_video_waits(monkeypatch):
    slept = []
    monkeypatch.setattr(F.time, "sleep", lambda s: slept.append(s))
    tries = iter([RuntimeError("429")] * 4 + [{"overall": 6.5}])

    def fn(prompt, image):
        t = next(tries)
        if isinstance(t, Exception):
            raise t
        return t
    assert F.patient(fn, "x") == {"overall": 6.5}
    assert sum(slept) >= 1200


def test_a_run_starts_each_reviewer_on_the_models_that_set_the_winners_bar(monkeypatch, tmp_path):
    F._STICK.clear()
    monkeypatch.setattr(F, "CAL", tmp_path / "cal.json")
    (tmp_path / "cal.json").write_text('{"bar": 8.5, "video": {"models": {"a": "m-a", "b": "m-b"}}}')
    F.seed_models()
    assert F._STICK == {"a": "m-a", "b": "m-b"}


def test_no_more_than_a_few_model_calls_run_at_once(monkeypatch):
    import threading
    import time as t
    live, peak = [0], [0]
    lock = threading.Lock()

    def slow(*a, **k):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        t.sleep(0.05)
        with lock:
            live[0] -= 1
        return {"candidates": [{"content": {"parts": [{"text": '{"overall": 7}'}]}}]}
    monkeypatch.setattr(F, "_post", slow)
    monkeypatch.setenv("GEMINI_API_KEYS", "k1")
    ths = [threading.Thread(target=F.gemini, args=("x", None, "m")) for _ in range(10)]
    [h.start() for h in ths]
    [h.join() for h in ths]
    assert peak[0] <= F.MAX_CALLS
