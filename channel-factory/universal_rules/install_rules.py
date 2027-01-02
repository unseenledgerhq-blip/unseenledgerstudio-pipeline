"""Copy the universal video rules and gates into a channel repo (called by onboard_channel.py for every new
channel, and safe to run again on an existing one).

  python universal_rules/install_rules.py <channel_repo_path>

It copies UNIVERSAL_RULES.md and the shared code (gates, flow, steady, frames, voice, calibrate, scorer_check) into
<repo>/rules/, creates an empty rules/gate_scores.json, and adds the universal rules section to <repo>/AGENTS.md
once per version (v1, v2, v3; it never removes text). v3 adds the rules in code: pipeline_guard.py,
free_models.py, rules/wiring.json and tests/test_universal_rules.py, which fails the build if a step skips a guard. Safe to run again, before or after the v1 pack."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("UNIVERSAL_RULES.md", "gates.py", "flow.py", "steady.py", "frames.py", "voice.py", "calibrate.py", "scorer_check.py", "dupes.py", "concepts.py",
         "pipeline_guard.py", "free_models.py", "learn.py", "ANALYTICS.md")
MARK = "<!-- universal-rules v3 -->"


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
