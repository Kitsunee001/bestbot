import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_metals_download(monkeypatch, request):
    """The daily summary's gold/silver paper line downloads from Yahoo; tests stay offline."""
    if request.module.__name__ != "test_metals_paper":
        from bestbot_core import metals_paper
        monkeypatch.setattr(metals_paper, "compute", lambda frames=None: {"sessions": 0})
