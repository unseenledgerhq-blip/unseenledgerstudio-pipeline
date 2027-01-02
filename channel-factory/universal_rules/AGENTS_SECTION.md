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

### Ready reserve (v4, owner 2027-01-02)
"Any day 2 shorts gets posted for all channels no exceptions"; "Make it 4 in reserve. All queues fill up at 4."
`rules/reserve.py` keeps 4 Shorts that passed every check uploaded private with YouTube's publishAt set to their
slot (12:00 and 18:30 ET), at least 3 hours ahead, so YouTube publishes each on time by itself. The reserve
workflow (`workflow_templates/reserve.yml`, every 15 minutes, free Actions) makes a late slot public, hands a slot
that fails for 2 hours to the next reserve Short, checks the next 48 hours, starts free review runs when the reserve
is short, retries a failed render once then parks it, and opens one repo issue only for a step the owner must clear.

### PC steps go to Antigravity, never to the owner (v4, owner 2027-01-02)
"Never hand the owner an Antigravity paste or ask him to fetch its answer"; "You can post it antigravity directly."
A step only his PC or account can do (a workflow file commit, a local install) is written with `rules/agent_bridge.py`
into `agent_inbox/` of the repo Antigravity watches (blobbyworldllc-lab/gus-asks-why-pipeline, AGENT_BRIDGE.md),
pushed to main, then read back from `agent_inbox/<id>.result.json`: only "done" or "failed" is its answer. Only an
approval he must give himself goes to him.
