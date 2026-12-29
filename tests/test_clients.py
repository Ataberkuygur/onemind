import json
import os
import subprocess

import pytest

from onemind import clients


@pytest.fixture
def user(tmp_path, monkeypatch):
    monkeypatch.setattr(clients.Path, "home", lambda: tmp_path)
    return tmp_path


def test_hooks_and_servers_come_and_go_without_touching_the_rest(home, user):
    settings = user / ".claude/settings.json"
    settings.parent.mkdir()
    theirs = {"model": "x", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}
    settings.write_text(json.dumps(theirs))
    clients._hooks(settings, "claude-code", home, True)
    clients._hooks(settings, "claude-code", home, True)
    now = json.loads(settings.read_text())
    assert len(now["hooks"]["SessionStart"]) == 2 and len(now["hooks"]["UserPromptSubmit"]) == 1
    clients._hooks(settings, "claude-code", home, False)
    assert json.loads(settings.read_text()) == theirs
    (user / ".cursor").mkdir()
    config = user / ".cursor/mcp.json"
    config.write_text('{"mcpServers": {"other": {"command": "y"}}}')
    clients.connect("cursor", home)
    assert set(json.loads(config.read_text())["mcpServers"]) == {"other", "onemind"}
    clients.connect("cursor", home, add=False)
    assert json.loads(config.read_text()) == {"mcpServers": {"other": {"command": "y"}}}


def test_a_damaged_settings_file_is_left_alone(home, user):
    (user / ".cursor").mkdir()
    config = user / ".cursor/mcp.json"
    config.write_text("{ broken")
    with pytest.raises(ValueError):
        clients.connect("cursor", home)
    assert config.read_text() == "{ broken"


def shells():
    if os.name != "nt":
        return [["sh", "-c"]]
    bash = r"C:\Program Files\Git\bin\bash.exe"
    return [["cmd", "/c"], *([[bash, "-c"]] if os.path.exists(bash) else [])]


@pytest.mark.parametrize("shell", shells(), ids=lambda s: os.path.basename(s[0]))
def test_the_hook_line_runs_in_a_shell(home, shell):
    line = clients.hook_line(clients.command(home, "hook", "codex"))
    command = f'cmd /c "{line}"' if shell[0] == "cmd" else [*shell, line]
    done = subprocess.run(command, input=b'{"hook_event_name": "SessionStart", "cwd": "/x"}', capture_output=True)
    assert done.returncode == 0 and b"additionalContext" in done.stdout, done.stderr


def test_codex_gets_the_same_hooks_and_loses_only_ours(home, user, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(user / "cx"))
    calls = []
    monkeypatch.setattr(clients.shutil, "which", lambda name: name)
    monkeypatch.setattr(clients, "_run", lambda *words: calls.append(words))
    clients.connect("codex", home)
    path = user / "cx/hooks.json"
    now = json.loads(path.read_text())["hooks"]
    assert set(now) == set(clients.EVENTS) and "hook codex" in now["SessionStart"][0]["hooks"][0]["command"]
    assert calls[0][-2:] == ("--client", "codex")
    clients.connect("codex", home, add=False)
    assert json.loads(path.read_text()) == {}


def test_a_refused_registration_leaves_no_hook_behind(home, user, monkeypatch, capsys):
    from onemind import cli

    def refuse(*words):
        raise ValueError("disabled by policy")
    monkeypatch.setattr(clients.shutil, "which", lambda name: name)
    monkeypatch.setattr(clients, "_run", refuse)
    assert cli.main(["setup", "claude-code"]) == 1
    assert not (user / ".claude/settings.json").exists() and "NOT connected" in capsys.readouterr().out


def test_a_project_cannot_put_its_own_modules_in_our_place(home, tmp_path):
    (tmp_path / "onemind.py").write_text("raise SystemExit(9)")
    (tmp_path / "yaml.py").write_text("raise SystemExit(9)")
    assert subprocess.run(clients.command(home, "due"), cwd=tmp_path, capture_output=True).returncode == 0


def test_an_update_replaces_only_onemind_and_only_in_its_own_place(home, tmp_path, monkeypatch, capsys):
    from onemind import cli
    calls = []
    monkeypatch.setattr(cli.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(cli.shutil, "which", lambda name: name)
    monkeypatch.setattr(cli.subprocess, "run", lambda words, **_: calls.append(words) or subprocess.CompletedProcess(words, len(calls) == 4))
    with pytest.raises(ValueError, match="not installed with"):  # a development copy, or one of uvx
        cli.main(["update"])
    assert not calls
    (tmp_path / "uv-receipt.toml").touch()
    assert cli.main(["update"]) == 0 and "Updated" in capsys.readouterr().out
    assert calls[0] == ["uv", "pip", "install", "--python", cli.sys.executable, "--reinstall-package", "onemind", cli.SOURCE]
    assert "search" in calls[2]  # the index is ready before the first message comes
    with pytest.raises(ValueError, match="did not work"):
        cli.main(["update"])
    assert "Updated" not in capsys.readouterr().out


@pytest.mark.parametrize("answer, new", [("2.1.354 (Claude Code)", True), ("2.1.328 (Claude Code)", True), ("2.1.99 (Claude Code)", False), ("what?", False)])
def test_only_a_program_that_can_asks_the_open_server(home, user, monkeypatch, answer, new):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(user / "c"))
    monkeypatch.setattr(clients.shutil, "which", lambda name: name)
    monkeypatch.setattr(clients, "_run", lambda *words: None)
    monkeypatch.setattr(clients.subprocess, "run", lambda words, **options: subprocess.CompletedProcess(words, 0, "nothing", ""))
    clients.connect("claude-code", home)  # as an older version did it
    monkeypatch.setattr(clients.subprocess, "run", lambda words, **options: subprocess.CompletedProcess(words, 0, answer, ""))
    assert clients.slow() == ["claude-code"] * new
    clients.connect("claude-code", home)
    hooks = json.loads((user / "c/settings.json").read_text())["hooks"]
    ask = hooks["UserPromptSubmit"][0]["hooks"]
    assert len(ask) == 1 and ask[0]["type"] == ("mcp_tool" if new else "command") and hooks["SessionStart"][0]["hooks"][0]["type"] == "command"
    assert not new or ask[0]["onFailure"] == "continue" and ask[0]["input"]["prompt"] == "${prompt}"
    assert clients.slow() == []
    clients.connect("claude-code", home, add=False)
    assert json.loads((user / "c/settings.json").read_text()) == {}
