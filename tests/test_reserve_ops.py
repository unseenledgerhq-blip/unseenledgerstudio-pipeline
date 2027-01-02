"""Every failure step of the reserve run, made to happen (owner 2027-01-02: "handle every failure in each step")."""
import datetime as dt
import json

import reserve_ops as O


class Api:
    def __init__(self, runs=None, issues=None, arts=None, fail=()):
        self.calls, self.runs, self.issues, self.arts, self.fail = [], runs or {}, issues or [], arts or [], fail

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        if any(f in path for f in self.fail):
            raise RuntimeError("HTTP 500")
        if method == "GET" and "/runs" in path:
            wf = path.split("/workflows/")[1].split("/")[0]
            return {"workflow_runs": self.runs.get(wf, [])}
        if method == "GET" and "/issues" in path:
            return self.issues
        if method == "GET" and "/artifacts" in path:
            return {"artifacts": self.arts}
        return {}


def test_a_render_crash_is_tried_again_once(tmp_path):
    (tmp_path / "scripts").mkdir()
    tries = iter([RuntimeError("timeout"), True])

    def run(stem):
        t = next(tries)
        if isinstance(t, Exception):
            raise t
        return t
    assert O.render_with_retry("ul001", run, tmp_path) is True
    assert not (tmp_path / "failed").exists()


def test_two_failed_renders_park_the_script_and_free_its_slot(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "ul001.json").write_text(json.dumps({"id": "ul001", "slot": "2027-01-02T17:00:00Z"}))
    assert O.render_with_retry("ul001", lambda s: False, tmp_path) is False
    assert (tmp_path / "failed" / "ul001.json").exists()
    assert "slot" not in json.loads((tmp_path / "scripts" / "ul001.json").read_text())


def test_a_short_reserve_starts_one_free_run_and_never_a_second():
    api = Api()
    assert "started" in O.start_topics(2, api)
    assert api.calls[-1][0] == "POST" and api.calls[-1][2]["inputs"]["script"] == "queue"
    busy = Api(runs={"free_review.yml": [{"status": "in_progress"}]})
    assert "already" in O.start_topics(2, busy) and not [c for c in busy.calls if c[0] == "POST"]
    assert O.start_topics(0, Api()) == "reserve full"


def test_a_run_stuck_at_action_required_opens_one_issue_and_closes_it_when_cleared():
    api = Api(runs={"unseen_ledger.yml": [{"conclusion": "action_required"}]})
    assert O.watchdog(api) == [f"opened: {O.STUCK}"]
    again = Api(runs={"unseen_ledger.yml": [{"conclusion": "action_required"}]},
                issues=[{"title": O.STUCK, "number": 7}])
    assert O.watchdog(again) == []                                     # never a second issue
    cleared = Api(runs={"unseen_ledger.yml": [{"conclusion": "success"}]}, issues=[{"title": O.STUCK, "number": 7}])
    assert O.watchdog(cleared) == [f"closed: {O.STUCK}"]


def test_an_expired_youtube_token_opens_one_issue():
    api = Api()
    assert O.watchdog(api, token_ok=False) == [f"opened: {O.REAUTH}"]


def test_a_missing_workflow_is_not_a_fault():
    api = Api(fail=("learn.yml",))
    assert O.watchdog(api) == []


def test_old_artifacts_are_deleted_and_a_failed_delete_does_not_stop_the_rest():
    now = dt.datetime(2027, 1, 20, tzinfo=dt.timezone.utc)
    arts = [{"id": 1, "created_at": "2027-01-01T00:00:00Z"}, {"id": 2, "created_at": "2027-01-19T00:00:00Z"},
            {"id": 3, "created_at": "2027-01-02T00:00:00Z"}]
    api = Api(arts=arts, fail=("/artifacts/1",))
    assert O.clean_artifacts(api, now) == 1
    assert [c[1].rsplit("/", 1)[1] for c in api.calls if c[0] == "DELETE"] == ["1", "3"]


def test_the_command_line_never_ends_red(monkeypatch):
    monkeypatch.setattr(O, "github_api", lambda *a: (_ for _ in ()).throw(RuntimeError("no network")))
    monkeypatch.setattr(O.sys, "argv", ["reserve_ops.py", "clean"])
    assert O.main() == 0
