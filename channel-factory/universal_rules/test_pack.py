"""Scaffold test for the channel factory: a new channel gets every universal rule in its code.
Run: python -m pytest universal_rules/test_pack.py"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import install_rules  # noqa: E402

STUBS = {
    "review_loop.py": "import learn\nimport pipeline_guard\n\ndef main(p):\n    pipeline_guard.before_review(p)\n"
                      "    return learn.prompt_block({})\n\n"
                      "pipeline_guard.never_red(lambda: None, 'status.json')\n",
    "next_script.py": "import learn\nimport pipeline_guard\nimport reserve\n\ndef pick(p, rest, now):\n"
                      "    pipeline_guard.before_review(p)\n    return reserve.plan(now) or learn.queue_order(rest)\n",
    "upload.py": "import pipeline_guard\n\ndef up(p, low):\n    pipeline_guard.may_post(p, low, 'cal.json')\n",
    "gate.py": "import pipeline_guard\n\ndef bar():\n    return pipeline_guard.pass_bar('cal.json')\n",
}


def _channel(tmp, wired: bool) -> Path:
    repo = tmp / ("wired" if wired else "bare")
    repo.mkdir()
    for d in ("scripts", "uploads"):
        (repo / "rules" / d).mkdir(parents=True)
    if wired:
        for name, src in STUBS.items():
            (repo / name).write_text(src)
    install_rules.install(repo)
    return repo


def _tests(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           str(repo / "tests" / "test_universal_rules.py")], capture_output=True, text=True, cwd=repo)


def test_install_puts_the_guards_the_wiring_and_the_build_test_in_a_new_channel(tmp_path):
    repo = _channel(tmp_path, wired=True)
    for f in ("rules/pipeline_guard.py", "rules/free_models.py", "rules/concepts.py", "rules/dupes.py",
              "rules/wiring.json", "rules/learn.py", "workflow_templates/learn.yml", "tests/test_universal_rules.py",
              "rules/reserve.py", "rules/reserve_ops.py", "workflow_templates/reserve.yml"):
        assert (repo / f).exists(), f
    assert "<!-- universal-rules v4 -->" in (repo / "AGENTS.md").read_text()


def test_a_channel_whose_steps_call_the_guards_passes_its_build(tmp_path):
    r = _tests(_channel(tmp_path, wired=True))
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-1000:]


def test_a_channel_that_skips_a_guard_fails_its_build(tmp_path):
    r = _tests(_channel(tmp_path, wired=False))
    out = r.stdout + r.stderr
    assert r.returncode != 0 and ("must call" in out or "is missing" in out), out[-1500:]


def test_a_channel_whose_pick_step_skips_the_reserve_fails_its_build(tmp_path):
    repo = _channel(tmp_path, wired=True)
    (repo / "next_script.py").write_text(STUBS["next_script.py"].replace("reserve.plan(now) or ", ""))
    r = _tests(repo)
    assert r.returncode != 0 and "reserve.plan" in r.stdout + r.stderr
