## Universal rules (every channel, every Short and long video; from the channel factory)
Read `rules/UNIVERSAL_RULES.md` before planning, scripting, storyboarding, rendering or reviewing any video. The
gate code in `rules/` (gates.py, flow.py, steady.py, frames.py, voice.py, calibrate.py, scorer_check.py) is shared by every
channel: change it in the channel factory and re-run `install_rules.py`, so all channels stay in step. A fix found
on one channel goes to all of them. Nothing posts unless the script gate, the frame pass (section 7) and the video
gate all pass (`rules/gate_scores.json`) or the owner says so.
