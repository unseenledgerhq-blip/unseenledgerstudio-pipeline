"""Owner 2027-01-02: "There is no time limit. The only thing is you have to win. You have to get maximum views and
keep the audience hooked." No length or word cap in the gates; only YouTube's own Shorts limit stays."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ledger"))
import format2  # noqa: E402
import free_review as F  # noqa: E402


def test_no_word_cap_only_a_floor():
    assert format2.WORDS[1] is None
    spec = json.loads((ROOT / "ledger/scripts/ul036_price_ends_in_9.json").read_text())
    spec["scenes"][-1]["lines"] = [spec["scenes"][-1]["lines"][0] + " " + " ".join(["more"] * 60)]
    assert not any("spoken words" in p for p in format2.check(spec))


def test_the_only_length_limit_is_youtubes_own_for_a_short():
    assert format2.MAX_S == format2.SHORTS_LIMIT_S == 180.0
    assert F.max_s() == 180.0


def test_the_render_gate_has_no_32_or_35_or_60_second_cap():
    src = (ROOT / "ledger/gate.py").read_text()
    assert "under_60s" not in src and "format2.MAX_S" in src


def test_the_rewrite_prompt_sets_no_word_ceiling():
    assert "85 words" not in F.REWRITE and "45 to 85" not in F.REWRITE
    assert "hold" in F.REWRITE.lower()


def test_channel_factory_rule_says_no_length_limit():
    txt = (ROOT / "channel-factory/universal_rules/UNIVERSAL_RULES.md").read_text()
    assert "There is no time limit" in txt
