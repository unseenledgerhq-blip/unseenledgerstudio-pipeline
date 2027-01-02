"""Concept-level duplicate check is plain code (owner 2027-01-02)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ledger"))
import concepts as C  # noqa: E402


def _v(title, tags=(), desc=""):
    return {"title": title, "tags": list(tags), "description": desc}


def test_same_idea_told_with_a_new_brand_is_a_duplicate():
    rolex = _v("Why Rolex Makes Fewer Watches on Purpose #rolex #business", ["rolex", "scarcity"])
    ferrari = _v("Why Ferrari Sells Fewer Cars Than It Could #ferrari", ["ferrari"], "Ferrari limits production.")
    assert "scarcity" in C.same_concept(rolex, ferrari)


def test_same_company_new_idea_is_not_a_duplicate():
    hot_dog = _v("Why Is Costco's Hot Dog Still $1.50?", ["costco"], "The hot dog is a loss leader.")
    few = _v("Why Does Costco Sell So Few Products?", ["costco"], "About 4,000 items against 30,000.")
    assert C.same_concept(hot_dog, few) == ""


def test_reworded_title_of_a_posted_video_is_a_duplicate():
    a = _v("Closed Sundays, Still Beats McDonald's? #chickfila #business", ["chickfila"])
    b = _v("Chick-fil-A Is Closed on Sundays and Still Wins", ["chickfila"])
    assert C.same_concept(a, b)


def test_a_new_idea_with_no_brand_is_new():
    nine = _v("Why Do Prices End in 9?", ["shopping", "pricing"], "A $49 price outsold $44 and $54.")
    for old in [_v("Why Is IKEA Built Like a Maze?", ["ikea"]), _v("How Is Planet Fitness So Cheap?", ["planetfitness"]),
                _v("Why Printer Ink Costs More Than Champagne #hp", ["hp"])]:
        assert C.same_concept(nine, old) == ""


def test_a_declared_concept_wins_over_the_phrase_list():
    a = {"title": "Why Is This Cheap?", "concept": {"company": "acme", "mechanism": "loss_leader"}}
    b = _v("Why Is Costco's Hot Dog Still $1.50?", ["costco"])
    assert "loss_leader" in C.same_concept(a, b)


def test_channel_videos_count_even_without_a_script(monkeypatch, tmp_path):
    vids = tmp_path / "_channel_videos.json"
    vids.write_text(json.dumps({"videos": [{"id": "old1", "title": "Why Movie Popcorn Costs So Much #movies"}]}))
    monkeypatch.setattr(C.dupes, "CHANNEL", vids)
    monkeypatch.setattr(C, "feed_videos", lambda *a, **k: [])
    hit = C.duplicate(_v("Why Cinema Snacks Cost So Much", ["amc"], "Popcorn is where theaters earn."),
                      C.taken(online=False))
    assert hit and "concession_markup" in hit["why"]


def test_the_feed_being_down_never_raises(monkeypatch):
    def boom(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(C.urllib.request, "urlopen", boom)
    assert C.feed_videos() == []


def test_every_queued_held_script_is_checked_against_the_repo():
    # the live repo: the held prices-ending-in-9 script is a new concept
    hit = C.check_script(C.ROOT / "scripts" / "ul036_price_ends_in_9.json", online=False)
    assert hit is None, hit


def test_render_and_upload_checks_ignore_other_waiting_scripts(monkeypatch):
    """Two waiting scripts don't block each other at render time (the queue order decides); posted ones do."""
    rows = [{"where": "queued script", "id": "q1", "stem": "q1", "title": "Why Ferrari Builds Fewer Cars",
             "tags": ["ferrari"]},
            {"where": "posted", "id": "p1", "stem": "p1", "title": "Why Rolex Makes Fewer Watches", "tags": ["rolex"]}]
    monkeypatch.setattr(C, "taken", lambda exclude_stem="", online=True: rows)
    hit = C.posted_duplicate({"title": "Why Lamborghini Limits Production on Purpose", "tags": ["lamborghini"]})
    assert hit and hit["id"] == "p1"
    rows.pop()
    assert C.posted_duplicate({"title": "Why Lamborghini Limits Production", "tags": ["lamborghini"]}) is None


def test_every_pipeline_step_runs_the_concept_check():
    root = C.ROOT.parent
    for f in ("ledger/next_script.py", "ledger/refill.py", "shorts/upload_short.py", "ledger/free_review.py"):
        assert "concepts." in (root / f).read_text(), f"{f} must call ledger/concepts.py"


def test_the_topic_writer_prompt_lists_told_concepts():
    src = (C.ROOT / "refill.py").read_text()
    assert "taken_list_for_prompt" in src


def test_channel_factory_pack_ships_the_concept_check_without_this_channels_id():
    root = C.ROOT.parent
    for d in ("channel-factory/universal_rules", "rules"):
        src = (root / d / "concepts.py").read_text()
        assert "UCsJYxGl5d6YRER1oVWX4DCg" not in src and (root / d / "dupes.py").exists()
    assert '"concepts.py"' in (root / "channel-factory/universal_rules/install_rules.py").read_text()
    assert "No duplicate concepts" in (root / "channel-factory/universal_rules/UNIVERSAL_RULES.md").read_text()


def test_the_channel_factory_scaffold_tests_pass():
    import subprocess
    root = C.ROOT.parent
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        str(root / "channel-factory/universal_rules/test_pack.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-1500:]
