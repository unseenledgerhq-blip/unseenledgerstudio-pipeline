"""Calibrate the script scorer, shared with Gus Asks Why (topics/calibrate.py there; owner 2026-12-28: "How can
we build a better scorer ... before we generate the actual video?"). Free to run, no Claude: the scores come from
review sessions that score BLIND (reviewers never see views).

  ledger/calibration.json          the set: our posted Shorts with real views + top Shorts of the niche (anchors)
  ledger/calibration_scores.json   {"<reviewer>": {"<id>": overall, ...}} written by a blind review session
  python ledger/calibrate.py       prints and saves ledger/calibration_result.json
  python ledger/calibrate.py --refresh-set   rebuilds calibration.json from uploads/_stats.json (free)

Measures (averaged over reviewers):
  auc      chance a Short that got views (>= WIN) scores above a flop (< FLOP); 0.5 = coin flip, 1.0 = perfect
  anchors  share of the niche's top Shorts scored above our average winner
TRUSTED when auc >= AUC_MIN and anchors >= 0.8. Until then a script score is a guide, not a promise.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SET = ROOT / "calibration.json"
SCORES = ROOT / "calibration_scores.json"
RESULT = ROOT / "calibration_result.json"
STATS = ROOT / "uploads" / "_stats.json"
WIN, FLOP, AUC_MIN = 100, 20, 0.75          # our channel's scale today: 100+ views is a winner, under 20 a flop
ANCHORS = [                                  # docs/V2_STUDY.md (views read Dec 29, 2026)
    {"id": "zack_walmart_navigate", "title": "Why Walmart is hard to navigate (Zack D. Films)", "views": 37000000},
    {"id": "zack_no_windows", "title": "Why stores have no windows (Zack D. Films)", "views": 26000000},
    {"id": "zack_spend_more", "title": "How stores make you spend more (Zack D. Films)", "views": 10000000},
    {"id": "zack_self_checkout", "title": "Why self-checkout exists (Zack D. Films)", "views": 7200000},
    {"id": "tilbury_costco", "title": "How Costco makes money (Mark Tilbury)", "views": 4100000},
]


def auc(win: list[float], flop: list[float]) -> float:
    pairs = [(w > f) + 0.5 * (w == f) for w in win for f in flop]
    return sum(pairs) / len(pairs) if pairs else 0.5


def refresh_set() -> dict:
    stats = json.loads(STATS.read_text()) if STATS.exists() else {"videos": {}}
    ours = [{"id": vid, "script": v.get("script", ""), "title": v.get("title", ""), "views": int(v.get("views", 0)),
             "published": v.get("published", "")}
            for vid, v in sorted(stats.get("videos", {}).items()) if v.get("privacy") == "public"]
    cal = {"note": "Reviewers score these blind (no views shown). Views from uploads/_stats.json "
                   f"({stats.get('checked', '?')}); anchors from docs/V2_STUDY.md.", "ours": ours, "anchors": ANCHORS}
    SET.write_text(json.dumps(cal, indent=1, ensure_ascii=False) + "\n")
    return cal


def measure(cal: dict, scores: dict) -> dict:
    ours, anchors = cal["ours"], cal["anchors"]
    out = {"reviewers": {}}
    for name, s in scores.items():
        win = [s[c["id"]] for c in ours if c["views"] >= WIN and c["id"] in s]
        flop = [s[c["id"]] for c in ours if c["views"] < FLOP and c["id"] in s]
        a = [s[x["id"]] for x in anchors if x["id"] in s]
        avg_win = sum(win) / max(len(win), 1)
        out["reviewers"][name] = {"auc": round(auc(win, flop), 3), "winners": len(win), "flops": len(flop),
                                  "anchors_above_avg_winner": round(sum(v > avg_win for v in a) / max(len(a), 1), 2)}
    r = list(out["reviewers"].values())
    out["auc"] = round(sum(x["auc"] for x in r) / max(len(r), 1), 3)
    out["anchors"] = round(sum(x["anchors_above_avg_winner"] for x in r) / max(len(r), 1), 2)
    out["trusted"] = bool(r) and out["auc"] >= AUC_MIN and out["anchors"] >= 0.8
    return out


def main(argv: list[str]) -> int:
    cal = refresh_set() if "--refresh-set" in argv or not SET.exists() else json.loads(SET.read_text())
    scores = json.loads(SCORES.read_text()) if SCORES.exists() else {}
    res = measure(cal, scores)
    if not scores:
        res["note"] = "no blind scores yet: a review session must score calibration.json first"
    RESULT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    return 0 if res["trusted"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
