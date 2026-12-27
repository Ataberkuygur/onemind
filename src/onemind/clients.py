"""Connect AI programs to this memory. Only our own entries are touched, and each file is copied before its first change."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .store import Home, write

EVENTS = ("SessionStart", "UserPromptSubmit")
OURS = re.compile(r" -m onemind .*\bhook (?:claude-code|codex)\b")  # not a hook of the user that runs `onemind backup`


def command(home: Home, *words: str) -> list[str]:
    """-P: these start in the folder of the project at hand, whose own yaml.py must not be taken for ours."""
    return [sys.executable, "-P", "-m", "onemind", "--home", str(home.root), *words]


def _desktop() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "Claude/claude_desktop_config.json"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
    return Path.home() / ".config/Claude/claude_desktop_config.json"


def _edit(path: Path, change) -> None:
    path = path.resolve()  # settings are often a link into a dotfiles folder; the link stays
    before = path.read_bytes() if path.exists() else None
    data = json.loads(before.decode("utf-8-sig")) if before and before.strip() else {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object; nothing was changed")
    old = json.dumps(data)
    change(data)
    if json.dumps(data) == old:
        return
    copy = path.with_name(path.name + ".before-onemind")
    if before is not None and not copy.exists():
        write(copy, before)
    write(path, json.dumps(data, ensure_ascii=False, indent=2).encode() + b"\n", expected=before)


def _json_server(path: Path, name: str, home: Home, add: bool) -> None:
    def change(data):
        servers = data.setdefault("mcpServers", {})
        old = servers.pop("onemind", None)
        if add:
            first, *rest = command(home, "serve", "--client", name)
            servers["onemind"] = (old if isinstance(old, dict) else {}) | {"command": first, "args": rest}  # env and the like are the user's
        elif not servers:
            del data["mcpServers"]
    if add or path.exists():
        _edit(path, change)


def hook_line(words: list[str], windows: bool = os.name == "nt") -> str:
    """Claude Code gives this to a shell; on Windows that may be Git Bash, which eats backslashes, or cmd."""
    return " ".join(f'"{w}"' if re.search(r"[^\w./:-]", w) else w for w in (w.replace("\\", "/") for w in words)) if windows else shlex.join(words)


def _hooks(path: Path, program: str, home: Home, add: bool) -> None:
    line = hook_line(command(home, "hook", program))

    def others(entry) -> list:
        return [h for h in entry.get("hooks", []) if not OURS.search(str(h.get("command")))]

    def change(data):
        hooks = data.setdefault("hooks", {})
        for event in EVENTS:
            entries = [e | {"hooks": others(e)} if e.get("hooks") else e for e in hooks.get(event, []) if others(e) or not e.get("hooks")]
            if add:
                entries.append({"hooks": [{"type": "command", "command": line, "timeout": 10}]})
            hooks[event] = entries
            if not entries:
                del hooks[event]
        if not hooks:
            del data["hooks"]
    if add or path.exists():
        _edit(path, change)


def _run(*words: str) -> None:
    done = subprocess.run(words, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise ValueError((done.stderr or done.stdout).strip()[-300:])


def _by_program(program: str, name: str, home: Home, add: bool, *scope: str) -> None:
    exe = shutil.which(program)
    if not exe:
        raise ValueError(f"the {program} command was not found" + ("" if add else
                         f"; our hooks are gone, but run `{program} mcp remove onemind` where it works"))
    if not add:
        try:
            _run(exe, "mcp", "remove", *scope, "onemind")
        except ValueError as error:
            if not re.search(r"(?i)\bno\b.*\bserver\b|\bserver\b.*not found", str(error)):  # it was not there
                raise
        return
    adding = [exe, "mcp", "add", *scope, "onemind", "--", *command(home, "serve", "--client", name)]
    try:
        _run(*adding)
    except ValueError as error:
        if "already exists" not in str(error):
            raise
        _run(exe, "mcp", "remove", *scope, "onemind")
        _run(*adding)


def _with_hooks(program: str, name: str, settings: Path, home: Home, add: bool, *scope: str) -> None:
    if not add:
        _hooks(settings, name, home, False)
    _by_program(program, name, home, add, *scope)  # first: a hook without the server would only collect messages
    if add:
        try:
            _hooks(settings, name, home, True)
        except (ValueError, OSError) as error:
            raise ValueError(f"its tools are connected, but not what makes it remember by itself: {settings}: {error}") from error


def _folder(variable: str, usual: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / usual)


CLIENTS = {
    "claude-code": (lambda: shutil.which("claude"), lambda home, add: _with_hooks(
        "claude", "claude-code", _folder("CLAUDE_CONFIG_DIR", ".claude") / "settings.json", home, add, "--scope", "user")),
    "codex": (lambda: shutil.which("codex"), lambda home, add: _with_hooks(
        "codex", "codex", _folder("CODEX_HOME", ".codex") / "hooks.json", home, add)),
    "claude-desktop": (lambda: _desktop().parent.exists(), lambda home, add: _json_server(_desktop(), "claude-desktop", home, add)),
    "cursor": (lambda: (Path.home() / ".cursor").exists(),
               lambda home, add: _json_server(Path.home() / ".cursor/mcp.json", "cursor", home, add)),
}
# What the person still has to do, per program.
NEXT = {
    "claude-code": "restart it",
    "codex": "restart it, type /hooks and trust the two OneMind hooks; until then it must be told to look in OneMind",
    "claude-desktop": "quit it completely and open it again",
    "cursor": "restart it and allow OneMind when it asks",
}


def installed() -> list[str]:
    return [name for name, (present, _) in CLIENTS.items() if present()]


def connected() -> list[str]:
    """Also programs whose command is gone while our hooks still stand in their settings."""
    hooks = {"claude-code": _folder("CLAUDE_CONFIG_DIR", ".claude") / "settings.json", "codex": _folder("CODEX_HOME", ".codex") / "hooks.json"}
    return [name for name in CLIENTS if name in installed() or name in hooks and hooks[name].is_file() and OURS.search(hooks[name].read_text("utf-8-sig"))]


def connect(name: str, home: Home, add: bool = True) -> None:
    if name not in CLIENTS:
        raise ValueError(f"unknown program; choose from {', '.join(CLIENTS)}")
    CLIENTS[name][1](home, add)
