## Universal rules (every channel, every Short and long video; from the channel factory)
Read `rules/UNIVERSAL_RULES.md` before planning, scripting, storyboarding, rendering or reviewing any video. The
gate code in `rules/` (gates.py, flow.py, steady.py, frames.py, voice.py, calibrate.py, scorer_check.py) is shared by every
channel: change it in the channel factory and re-run `install_rules.py`, so all channels stay in step. A fix found
on one channel goes to all of them. Nothing posts unless the script gate, the frame pass (section 7) and the video
gate all pass (`rules/gate_scores.json`) or the owner says so.

### In code, not only in words (v3, owner 2027-01-02)
"It should be part of any code logic inside that project ... hard coded in the code itself ... so it never gets
missed." Every channel's code calls `rules/pipeline_guard.py`: `before_review` first (a repeat concept never gets
a round, a debate or a render), `pass_bar` (the calibrated bar; uncalibrated means nothing passes), `may_post`
right before an upload, and `never_red` around each job's main. Review rounds run on free models
(`rules/free_models.py`); Claude makes only the final check. `tests/test_universal_rules.py` fails the build when a
step named in `rules/wiring.json` skips its guard. Test-driven: the failing test first, then the code.
