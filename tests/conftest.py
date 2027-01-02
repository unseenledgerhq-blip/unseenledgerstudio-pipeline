import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ledger"))


@pytest.fixture(autouse=True)
def _no_channel_feed(monkeypatch):
    """Tests never reach YouTube: the channel feed reads as empty unless a test sets it."""
    import concepts
    monkeypatch.setattr(concepts, "feed_videos", lambda *a, **k: [])
