import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ledger"))


@pytest.fixture(autouse=True)
def _no_channel_feed(monkeypatch):
    """Tests never reach YouTube: the channel feed reads as empty unless a test sets it."""
    import concepts
    monkeypatch.setattr(concepts, "feed_videos", lambda *a, **k: [])


@pytest.fixture(autouse=True)
def _no_render_or_network(monkeypatch):
    """Free review tests never render or call a model unless a test sets that up itself."""
    import free_review
    free_review._real_layout_check = free_review.__dict__.get("_real_layout_check", free_review.layout_check)
    free_review._real_post = free_review.__dict__.get("_real_post", free_review._post)
    free_review._STICK.clear()
    free_review._B_USED[0] = ""
    monkeypatch.setattr(free_review, "layout_check", lambda path: (True, "layout check passed", 30.0))

    def no_network(*a, **k):
        raise RuntimeError("no network in tests")
    monkeypatch.setattr(free_review, "_post", no_network)
    monkeypatch.setattr(free_review, "_get", no_network)
