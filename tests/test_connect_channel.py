"""Sign-in check for shorts/connect_channel.py: by channel id when known, so a rename never refuses the key."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shorts"))
import connect_channel as cc  # noqa: E402

ID = "UC" + "a" * 22
POL = {"channel": "Unseen Ledger"}


def test_rename_accepted_by_id():
    assert cc.same_channel(ID, "Unseen Ledger Studio", ID, "Unseen Ledger")


def test_other_channel_refused_by_id():
    assert not cc.same_channel("UC" + "b" * 22, "Unseen Ledger", ID, "Unseen Ledger")


def test_rename_accepted_by_name_without_id():
    assert cc.same_channel("", "Unseen Ledger Studio", "", "Unseen Ledger")
    assert not cc.same_channel("", "Gus Asks Why", "", "Unseen Ledger")
    assert not cc.same_channel("", "My Unseen Ledger", "", "Unseen Ledger")


def test_secret_name_stays_the_pipelines():
    assert cc.pipeline_name("Unseen Ledger Studio", POL) == "Unseen Ledger"
    assert cc.pipeline_name("Unseen Ledger", POL) == "Unseen Ledger"
    assert cc.pipeline_name("Gus Asks Why", POL) == "Gus Asks Why"


def test_id_from_arg_or_policy(monkeypatch):
    monkeypatch.setattr(cc, "read_json", lambda rel, repo: {"channel_id": ID})
    assert cc.known_channel_id("", POL, "r") == ID
    assert cc.known_channel_id("", {"channel_id": "bad"}, "r") == ID
    other = "UC" + "c" * 22
    assert cc.known_channel_id(other, POL, "r") == other
