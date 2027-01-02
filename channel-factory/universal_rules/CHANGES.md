# Universal rules pack

- v1 (Dec 30, 2026, channel-factory/universal-rules.patch): video rules, the story map, script and video gates,
  steady camera, and install_rules.py.
- v2 (Dec 30, 2026, this folder): adds the frame pass (UNIVERSAL_RULES.md 7, frames.py), the first-time-viewer
  reviewer, the storyboard-first loop, calibrate.py and scorer_check.py, and the rule that one channel's fix goes
  to all channels (section 8).
- v2.1 (Dec 30, 2026): voice.py and the natural-pace rule (section 5); install_rules.py copies voice.py.

To apply v2 whether or not v1 was applied: copy every file in this folder over <channel-factory>/universal_rules/,
then run `python universal_rules/install_rules.py <repo>` on every channel repo. It overwrites rules/ with the new
files and adds the v2 AGENTS.md section once.

## 2027-01-02
- Added concepts.py and dupes.py (concept-level duplicate check, plain code, runs first) and section 0 of UNIVERSAL_RULES.md (no duplicate concepts, test-first and never red, least Claude tokens, published video is the outcome).
- v3: pipeline_guard.py (before_review, pass_bar, may_post, never_red), free_models.py (free reviewers with key rotation, current model names, fallbacks), wiring.json and tests/test_universal_rules.py installed into every channel; test_pack.py proves a new channel fails its build until each step calls its guard.
- v3: analytics growth loop (learn.py, test_learn.py, learn.yml template, ANALYTICS.md) from Unseen Ledger PR #32; every channel must call learn.prompt_block in its review step and learn.queue_order in its pick step.
- free_models.py regenerated from Unseen Ledger: each reviewer keeps its first model in a run (reviewer_models()), reviewer B passes a busy model to another flash; record the models with a calibrated bar and read it again when they differ.
- v4: ready reserve for every channel: reserve.py (2 slots a day, 4 uploaded private ahead, late-slot repair, 48-hour self-check), reserve_ops.py (render retry then park, topic starts, one-issue watchdog, artifact cleanup), workflow_templates/reserve.yml; the build fails if the pick step skips reserve.plan.
- v4: agent_bridge.py: PC steps are sent to Antigravity through agent_inbox/ and its own done/failed answer is read back; never handed to the owner.
