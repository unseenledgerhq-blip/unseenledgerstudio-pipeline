"""The ready reserve (owner 2027-01-02: "Any day 2 shorts gets posted ... no exceptions"; "Make it 4 in reserve")."""
import datetime as dt
import json

import pytest

import reserve as R

UTC = dt.timezone.utc
NOW = dt.datetime(2027, 1, 2, 14, 0, tzinfo=UTC)          # 9 AM ET


@pytest.fixture
def root(tmp_path, monkeypatch):
    for d in ("scripts", "uploads", "failed"):
        (tmp_path / d).mkdir()
    monkeypatch.setattr(R, "passed", lambda spec: bool(spec.get("ok")))
    import concepts
    monkeypatch.setattr(concepts, "posted_duplicate", lambda spec, exclude_stem="": None)
    return tmp_path


def script(root, stem, ok=True, **kw):
    d = {"id": stem, "title": stem, "ok": ok, "hold": "new script: held until it passes both gates", **kw}
    (root / "scripts" / f"{stem}.json").write_text(json.dumps(d))


def upload(root, stem, publish_at, privacy="private", vid=None):
    (root / "uploads" / f"{stem}.json").write_text(json.dumps(
        {"id": stem, "video_id": vid or stem, "privacy": privacy, "publish_at": publish_at}))


def test_two_slots_every_day_at_noon_and_half_past_six_eastern():
    got = [R._iso(t) for t in R.slots(NOW, 48)]
    assert got == ["2027-01-02T17:00:00Z", "2027-01-02T23:30:00Z", "2027-01-03T17:00:00Z", "2027-01-03T23:30:00Z"]
    assert R.RESERVE == 4 and R.SLOTS_ET == ("12:00", "18:30")


def test_the_first_free_slot_is_at_least_three_hours_ahead_and_not_taken(root):
    assert R.free_slot(NOW, root) == "2027-01-02T17:00:00Z"            # noon is 3 h away
    late = NOW + dt.timedelta(hours=1)
    assert R.free_slot(late, root) == "2027-01-02T23:30:00Z"           # noon is now under 3 h away
    upload(root, "ul001", "2027-01-02T23:30:00Z")
    assert R.free_slot(late, root) == "2027-01-03T17:00:00Z"


def test_plan_fills_the_reserve_to_four_with_passed_scripts_and_releases_their_hold(root):
    for i in range(1, 7):
        script(root, f"ul00{i}", ok=i != 2)
    got = []
    for _ in range(6):
        p = R.plan(NOW, root)
        if not p:
            break
        got.append(p)
        upload(root, p["id"], p["slot"])                               # the run uploads it with that slot
    assert [p["id"] for p in got] == ["ul001", "ul003", "ul004", "ul005"]      # ul002 failed a gate
    assert [p["slot"] for p in got] == ["2027-01-02T17:00:00Z", "2027-01-02T23:30:00Z",
                                        "2027-01-03T17:00:00Z", "2027-01-03T23:30:00Z"]
    s = json.loads((root / "scripts" / "ul001.json").read_text())
    assert "hold" not in s and s["slot"] == "2027-01-02T17:00:00Z"
    assert R.plan(NOW, root) == {}                                    # full at 4: ul006 waits


def test_a_script_being_uploaded_holds_its_slot(root):
    script(root, "ul001")
    script(root, "ul002")
    a = R.plan(NOW, root)                                             # not uploaded yet (run still rendering)
    b = R.plan(NOW, root)
    assert a["id"] == b["id"] == "ul001" and a["slot"] == b["slot"]   # same pick, no second slot taken


def test_publish_now_skips_the_slot(root):
    script(root, "ul001")
    script(root, "ul002", publish="now")
    assert R.plan(NOW, root) == {"id": "ul002", "slot": "now"}


def test_ready_leaves_out_uploaded_set_aside_failing_and_repeated_scripts(root, monkeypatch):
    for s in ("ul001", "ul002", "ul003", "ul004", "ul005"):
        script(root, s, ok=s != "ul003")
    upload(root, "ul001", "2027-01-01T17:00:00Z", "public")
    (root / "failed" / "ul002.json").write_text("{}")
    import concepts
    monkeypatch.setattr(concepts, "posted_duplicate",
                        lambda spec, exclude_stem="": {"id": "x"} if spec["id"] == "ul004" else None)
    assert R.ready(root) == ["ul005"]


def test_self_check_names_empty_slots_and_how_many_topics_to_start(root):
    upload(root, "ul001", "2027-01-02T17:00:00Z")
    script(root, "ul002")
    c = R.self_check(NOW, root)
    assert c["reserve"] == 1 and c["ready"] == ["ul002"]
    assert c["missing"] == ["2027-01-02T23:30:00Z", "2027-01-03T17:00:00Z", "2027-01-03T23:30:00Z"]
    assert c["start_topics"] == 2                                     # 4 - 1 reserved - 1 ready


def test_a_late_slot_is_made_public(root):
    upload(root, "ul001", "2027-01-02T13:30:00Z")                     # 30 min past
    calls = []
    state = {"ul001": "private"}
    R.fix_late(NOW, lambda v: state[v], lambda v: calls.append(v) or state.update({v: "public"}), root)
    assert calls == ["ul001"] and json.loads((root / "uploads" / "ul001.json").read_text())["privacy"] == "public"


def test_a_slot_that_will_not_publish_for_two_hours_hands_its_place_to_the_next_reserve_short(root):
    upload(root, "ul001", "2027-01-02T11:30:00Z")                     # 2.5 h past, still failing
    upload(root, "ul002", "2027-01-02T23:30:00Z")
    state = {"ul001": "private", "ul002": "private"}

    def publish(v):
        if v == "ul001":
            raise RuntimeError("HTTP 500")
        state[v] = "public"
    notes = R.fix_late(NOW, lambda v: state[v], publish, root)
    a = json.loads((root / "uploads" / "ul001.json").read_text())
    b = json.loads((root / "uploads" / "ul002.json").read_text())
    assert a["publish_failed"] and b["privacy"] == "public" and b["publish_at"] == "2027-01-02T11:30:00Z"
    assert "took its slot" in notes[0]


def test_a_youtube_error_is_retried_next_run_and_never_raises(root):
    upload(root, "ul001", "2027-01-02T13:40:00Z")
    notes = R.fix_late(NOW, lambda v: (_ for _ in ()).throw(RuntimeError("quota")), lambda v: None, root)
    assert "retrying" in notes[0] and "publish_failed" not in json.loads((root / "uploads" / "ul001.json").read_text())


def test_upload_uses_the_slot_written_by_the_reserve(tmp_path):
    import sys
    import types
    from pathlib import Path
    for m in ["google", "google.oauth2", "google.oauth2.credentials", "google.auth", "google.auth.transport",
              "google.auth.transport.requests", "googleapiclient", "googleapiclient.discovery",
              "googleapiclient.errors", "googleapiclient.http"]:
        sys.modules.setdefault(m, types.ModuleType(m))
    sys.modules["google.oauth2.credentials"].Credentials = object
    sys.modules["google.auth.transport.requests"].Request = object
    sys.modules["googleapiclient.discovery"].build = None
    sys.modules["googleapiclient.errors"].HttpError = Exception
    sys.modules["googleapiclient.http"].MediaFileUpload = object
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from shorts.upload_short import publish_time
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "ul001.json").write_text(json.dumps({"id": "ul001", "slot": "2027-01-02T23:30:00Z"}))
    assert publish_time(str(tmp_path), "Unseen Ledger", NOW, script_id="ul001") == "2027-01-02T23:30:00Z"
    soon = dt.datetime(2027, 1, 2, 23, 20, tzinfo=UTC)
    assert publish_time(str(tmp_path), "Unseen Ledger", soon, script_id="ul001") is None    # public at once
