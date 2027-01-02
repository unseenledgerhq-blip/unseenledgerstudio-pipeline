"""Copy the universal video rules and gates into a channel repo (called by onboard_channel.py for every new
channel, and safe to run again on an existing one).

  python universal_rules/install_rules.py <channel_repo_path>

It copies UNIVERSAL_RULES.md and the shared code (gates, flow, steady, frames, voice, calibrate, scorer_check) into
<repo>/rules/, creates an empty rules/gate_scores.json, and adds the universal rules section to <repo>/AGENTS.md
once per version (v1 to v4; it never removes text). v3 adds the rules in code: pipeline_guard.py,
free_models.py, rules/wiring.json and tests/test_universal_rules.py, which fails the build if a step skips a guard. v4 adds the ready reserve: reserve.py, reserve_ops.py and workflow_templates/reserve.yml (2 Shorts a day, 4 in reserve). Safe to run again, before or after the v1 pack."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("UNIVERSAL_RULES.md", "gates.py", "flow.py", "steady.py", "frames.py", "voice.py", "calibrate.py", "scorer_check.py", "dupes.py", "concepts.py",
         "pipeline_guard.py", "free_models.py", "learn.py", "ANALYTICS.md", "reserve.py", "reserve_ops.py", "agent_bridge.py")
MARK = "<!-- universal-rules v4 -->"


def install(repo: str | Path) -> list[str]:
    repo = Path(repo)
    dst = repo / "rules"
    dst.mkdir(parents=True, exist_ok=True)
    done = []
    for name in FILES:
        shutil.copy2(HERE / name, dst / name)
        done.append(f"rules/{name}")
    if not (dst / "wiring.json").exists():          # the channel may point steps at its own files
        shutil.copy2(HERE / "wiring.json", dst / "wiring.json")
        done.append("rules/wiring.json")
    tpl = repo / "workflow_templates"                 # the owner account copies these into .github/workflows
    tpl.mkdir(exist_ok=True)
    shutil.copy2(HERE / "learn.yml", tpl / "learn.yml")
    done.append("workflow_templates/learn.yml (analytics loop; owner commits it)")
    shutil.copy2(HERE / "reserve.yml", tpl / "reserve.yml")
    done.append("workflow_templates/reserve.yml (2 a day, 4 in reserve; owner commits it)")
    w = json.loads((dst / "wiring.json").read_text())       # v4: an older channel's wiring gains the reserve step
    if "reserve" not in w:
        w["reserve"] = json.loads((HERE / "wiring.json").read_text())["reserve"]
        (dst / "wiring.json").write_text(json.dumps(w, indent=1) + "\n")
        done.append("rules/wiring.json (reserve step added)")
    (repo / "tests").mkdir(exist_ok=True)
    shutil.copy2(HERE / "test_universal_rules.py", repo / "tests" / "test_universal_rules.py")
    done.append("tests/test_universal_rules.py (fails the build if a rule is missing from the code)")
    scores = dst / "gate_scores.json"
    if not scores.exists():
        scores.write_text('{"topic": {}, "video": {}}\n')
        done.append("rules/gate_scores.json")
    agents = repo / "AGENTS.md"
    text = agents.read_text() if agents.exists() else "# Rules for any AI or person working in this repo\n"
    if MARK not in text:
        text = text.rstrip("\n") + "\n\n" + MARK + "\n" + (HERE / "AGENTS_SECTION.md").read_text()
        agents.write_text(text)
        done.append("AGENTS.md (universal section v3 added)")
    return done


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python universal_rules/install_rules.py <channel_repo_path>")
    for line in install(sys.argv[1]):
        print("installed", line)
