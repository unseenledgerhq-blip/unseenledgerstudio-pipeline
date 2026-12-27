"""Growth rules (2026-12-27): first-second hook, 20-25 s length, loop line, keyword-first title, weekly theme drop."""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "ledger"
sys.path.insert(0, str(ROOT))
import growth  # noqa: E402
import quality  # noqa: E402
import rank  # noqa: E402
import refill  # noqa: E402
import tighten  # noqa: E402

FOLLOW = refill.FOLLOW_LINE


def test_hook_number_or_twist_first():
    assert growth.hook_problems("$8.2 billion. Amex paid Delta that.") == []
    assert growth.hook_problems("Never. Costco has never raised this price.") == []
    assert growth.hook_problems("Visa doesn't lend you a cent.") == []
    assert growth.hook_problems("American Express paid Delta $8.2 billion last year.")      # number too late
    assert growth.hook_problems("Did you know 92% of profit is fees?")                     # warm-up
    assert growth.hook_problems("$5 hot dog " + "word " * 10)                              # too long


def test_loop_repeats_hook_after_follow():
    first = "$8.2 billion. Amex paid Delta that."
    assert growth.loop_problems(first, "So why would anyone pay $8.2 billion?", FOLLOW) == []
    assert growth.loop_problems(first, "So why does Amex keep paying Delta?", FOLLOW) == []
    assert growth.loop_problems(first, FOLLOW, FOLLOW)                                      # no loop line
    assert growth.loop_problems(first, "The planes fill the seats.", FOLLOW)               # no link back


def test_title_topic_keyword_first_and_short():
    tags = ["costco", "costco hot dog", "hot dog", "business", "loss leader", "money", "shorts"]
    assert growth.title_problems("Hot Dog Prices: Why Costco Never Raises Them #costco #business", tags) == []
    assert growth.title_problems("Loss Leader: The $1.50 Costco Hot Dog #costco #business", tags) == []
    assert growth.title_problems("Costco Loses Money on Every Hot Dog #costco #business", tags)        # brand first
    assert growth.title_problems("Why This Store Never Raises a Price #costco #business", tags)        # no keyword
    assert growth.title_problems("Hot Dogs Cost $1.50 and Costco Loses Money on Every Single One #costco #business", tags)  # long
    assert growth.title_problems("Hot Dog Prices")                                                    # no hashtags


def good_script():
    s = json.loads((ROOT / "scripts" / "ul003_delta_amex.json").read_text())
    s["title"] = "Credit Cards: Amex Paid Delta $8.2 Billion #delta #business"
    s["scenes"][0]["lines"] = ["$8.2 billion. Amex paid Delta that."] + s["scenes"][0]["lines"][1:]
    s["scenes"][-1]["lines"] = s["scenes"][-1]["lines"][:-1] + [FOLLOW, "So why would anyone pay $8.2 billion?"]
    return s


def test_house_rules_use_growth_rules():
    s = good_script()
    probs = refill.house_problems(s)
    assert not [p for p in probs if p.startswith(("hook:", "loop:", "title:", "last scene"))], probs
    old = json.loads((ROOT / "scripts" / "ul003_delta_amex.json").read_text())
    old_probs = refill.house_problems(old)
    assert any(p.startswith("loop:") for p in old_probs)
    assert growth.WORDS == refill.WORDS == (52, 70)


def test_tighten_picks_up_old_scripts_once_per_version():
    old = json.loads((ROOT / "scripts" / "ul003_delta_amex.json").read_text())
    old["tightened"] = {"on": "2026-12-25", "words": 80}                 # v1: about 30 s
    assert tighten.version(old) == 1 and tighten.needs(old)
    old[tighten.TRIES] = tighten.MAX_TRIES
    assert not tighten.needs(old)
    done = good_script()
    done["tightened"] = {"on": "2026-12-28", "v": tighten.VERSION}
    assert not tighten.needs(done)


def test_quality_rewards_first_second_hook_and_short_length():
    s = good_script()
    g = quality.grade(s, taken=[])
    assert g["parts"]["hook"] == 25
    old = json.loads((ROOT / "scripts" / "ul003_delta_amex.json").read_text())
    assert quality.grade(old, taken=[])["parts"]["hook"] < 25


def _types(scores):
    t = {k: {"n": 0, "score": None, "status": "untested", "weight": 1} for k in rank.TYPES}
    for k, (n, sc) in scores.items():
        t[k].update(n=n, score=sc, status="testing")
    return t


def test_weekly_drop_worst_theme_once_a_week():
    today = dt.date(2026, 12, 27)
    types = _types({"margin shock": (4, 0.9), "sheer scale": (3, 0.7), "pricing psychology": (5, 1.1)})
    d = rank.weekly_drop(types, {}, today)
    assert list(d) == ["sheer scale"] and types["sheer scale"]["weight"] == 0
    types = _types({"margin shock": (4, 0.8), "pricing psychology": (5, 1.1)})
    d2 = rank.weekly_drop(types, d, today + dt.timedelta(days=3))          # too soon for another
    assert list(d2) == ["sheer scale"] and types["margin shock"]["weight"] == 1
    d3 = rank.weekly_drop(types, d2, today + dt.timedelta(days=7))
    assert set(d3) == {"sheer scale", "margin shock"}


def test_weekly_drop_keeps_three_types():
    few = {t: {"n": 3, "score": 1.0 + i / 10, "status": "testing", "weight": 1} for i, t in enumerate(rank.TYPES)}
    for t in rank.TYPES[3:]:
        few[t]["weight"] = 0
    assert rank.weekly_drop(few, {}, dt.date(2026, 12, 27)) == {}
