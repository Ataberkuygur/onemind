import pytest

from onemind.notes import Notes
from onemind.store import Home


@pytest.fixture(autouse=True)
def nobody(tmp_path_factory, monkeypatch):
    """No test may reach the settings of the AI programs of whoever runs it."""
    user = tmp_path_factory.mktemp("user")
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(user))
    for name in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_STATE_HOME"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("ONEMIND_HOME", str(tmp_path / "wiki"))
    home = Home()
    home.create()
    return home


@pytest.fixture
def notes(home):
    return Notes(home)
