"""Conversations of Claude Code on several computers: begun on one, continued on the other.

What was said is a file of lines that only grows; the desktop app has a small record beside it, one per account, for its list. The side
that is behind gets what it does not have. Went on in both: both stay as they are. The app reads its list when it starts and when the
account changes, so a conversation that arrives while it is open shows up then; `claude --resume` finds it at once.
"""
from __future__ import annotations

import base64
import json
import mmap
import os
import re
import shutil
import sys
import time
import zlib
from pathlib import Path, PurePosixPath, PureWindowsPath

from .store import Home, write
from .transcript import _projects

DAYS = 3
CHUNK = 4_000_000
BUSY = 60  # seconds: somebody is just writing in it
SPARE = 5_000_000_000  # bytes that stay free on the disk
ID = r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
KEEP = {"title": str, "titleSource": str, "model": str, "effort": str, "createdAt": int, "lastActivityAt": int, "completedTurns": int}  # no permissions


def _app() -> Path:
    base = {"darwin": Path.home() / "Library/Application Support", "win32": Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")}
    return Path(os.environ.get("ONEMIND_CLAUDE_APP") or base.get(sys.platform, Path.home() / ".config") / "Claude") / "claude-code-sessions"


def _load(path) -> dict:
    try:
        found = json.loads(Path(path).read_text("utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _place(folder: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", folder)


def _last(path: Path) -> tuple[str, int]:
    """The id of the last message, and the length up to the last whole line."""
    size, back = path.stat().st_size, 1 << 20
    with path.open("rb") as file:
        while True:
            file.seek(max(0, size - back))
            data = file.read(min(back, size))
            end = data.rfind(b"\n") + 1
            for line in reversed(data[:end].split(b"\n")[back < size:]):  # the first one may be cut
                if b'"uuid"' in line:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("type") in {"user", "assistant"} and not row.get("isSidechain") and re.fullmatch(ID, str(row.get("uuid"))):
                        return row["uuid"], size - len(data) + end
            if back >= size:
                return "", size - len(data) + end
            back *= 8


class Desk:
    """The conversations of one computer."""

    def __init__(self, home: Home):
        self.home, self.records, self.accounts = home, {}, []
        self.files = {p.stem: p for p in _projects().glob("*/*.jsonl") if re.fullmatch(ID, p.stem)}
        for folder in _app().glob("*/*"):
            if re.fullmatch(f"{ID}/{ID}", f"{folder.parent.name}/{folder.name}") and any(folder.glob("local_*.json")):
                self.accounts.append(f"{folder.parent.name}/{folder.name}")

    def list(self) -> dict:
        """What was used lately and is not archived."""
        since, found = time.time() - DAYS * 86400, {}
        for account in self.accounts:
            for entry in os.scandir(_app() / account):
                if not re.fullmatch(rf"local_{ID}\.json", entry.name) or entry.stat().st_mtime < since:
                    continue
                record = _load(entry.path)
                id, at = record.get("cliSessionId"), record.get("lastActivityAt")
                if id in self.files and not record.get("isArchived") and isinstance(at, int) and at / 1000 > since \
                        and at > found.get(id, {}).get("lastActivityAt", 0):
                    found[id] = {k: record[k] for k, kind in KEEP.items() if isinstance(record.get(k), kind)} | {
                        "sessionId": entry.name[:-5], "cwd": str(record.get("cwd") or "")}
        for id, path in self.files.items():  # the terminal keeps no record
            if id not in found and path.stat().st_mtime > since:
                with path.open("rb") as file:
                    head = file.read(200_000)
                if b'"entrypoint":"cli"' in head:
                    cwd = re.search(rb'"cwd":("(?:[^"\\]|\\.)*")', head)
                    found[id] = {"cwd": json.loads(cwd[1]) if cwd else ""}
        self.records = found
        for id, talk in found.items():
            talk["last"], talk["size"] = _last(self.files[id])
            talk["mtime"] = self.files[id].stat().st_mtime
            talk["below"] = self._below(talk["cwd"])
        return {"talks": found, "accounts": self.accounts, "machine": self.home.machine()}

    @staticmethod
    def _below(folder: str) -> str:
        try:
            return Path(folder).relative_to(Path.home()).as_posix()
        except ValueError:
            return ""

    def look(self, id: str) -> dict:
        """For one that is not in the list here, because it is older or archived."""
        path = self.files.get(id)
        if not path:
            return {}
        last, size = _last(path)
        return {"last": last, "size": size, "mtime": path.stat().st_mtime}

    def has(self, id: str, message: str) -> bool:
        with self.files[id].open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return data.find(message.encode()) >= 0

    def check(self, id: str, size: int) -> str:
        with self.files[id].open("rb") as file:
            sum = 0
            while size > 0 and (data := file.read(min(CHUNK, size))):
                sum, size = zlib.crc32(data, sum), size - len(data)
        return f"{sum}/{size}"

    def read(self, id: str, start: int, end: int) -> str:
        with self.files[id].open("rb") as file:
            file.seek(start)
            return base64.b64encode(zlib.compress(file.read(min(CHUNK, end - start)), 1)).decode()

    def _part(self, id: str) -> Path:
        if not re.fullmatch(ID, id):  # names come from another computer
            raise ValueError("this is not a conversation")
        return self.home.state / "sync" / f"{id}.part"

    def take(self, id: str, data: str, first: bool) -> bool:
        part = self._part(id)
        part.parent.mkdir(parents=True, exist_ok=True)
        with open(os.open(part, os.O_CREAT | os.O_WRONLY | (os.O_TRUNC if first else os.O_APPEND) | getattr(os, "O_BINARY", 0), 0o600), "wb") as file:
            file.write(zlib.decompress(base64.b64decode(data)))
        return True

    def room(self, size: int) -> bool:
        self.home.state.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(self.home.state).free > 2 * size + SPARE

    def _folder(self, talk: dict) -> Path:
        """Where it goes on here: in the same folder below the user's own one if there is one, else in that one."""
        for record in self._of(talk):
            if os.path.isdir(cwd := str(_load(record).get("cwd"))):
                return Path(cwd)
        below, home = str(talk.get("below") or ""), Path.home()
        parts = PurePosixPath(below).parts
        if below and ".." not in parts and not PureWindowsPath(below).drive and not below.startswith(("/", "\\")) and len(str(home / below)) < 200 and (home / below).is_dir():
            return home / below
        return home

    def _of(self, talk: dict) -> list[Path]:
        id = str(talk.get("sessionId") or "")
        return [p for a in self.accounts if (p := _app() / a / f"{id}.json").exists()] if re.fullmatch(f"local_{ID}", id) else []

    def put(self, id: str, start: int, was: int, talk: dict, machine: str) -> bool:
        """The parts are all here. False: somebody wrote in it meanwhile."""
        part, path = self._part(id), self.files.get(id)
        try:
            if path is None:
                path = _projects() / _place(str(self._folder(talk))) / f"{id}.jsonl"
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    return False
                shutil.move(part, path)
            elif path.stat().st_size != was:
                return False
            elif start and start == was:
                with part.open("rb") as new, path.open("ab") as file:
                    shutil.copyfileobj(new, file)
            else:  # only remarks of the program differ, no message
                beside = path.with_suffix(".onemind")
                shutil.move(part, beside)
                os.replace(beside, path)
        finally:
            part.unlink(missing_ok=True)
        self.files[id] = path
        os.utime(path, (float(talk["mtime"]),) * 2)
        write(self.home.state / "moved" / f"{id}.json", json.dumps({"machine": str(machine)[:80], "folder": str(talk.get("cwd") or "")[:300]}).encode(), safe=False)
        return True

    def show(self, id: str, talk: dict, accounts: list) -> int:
        """In the list of the desktop app, for each account that both computers know. What was deleted or archived here stays so."""
        name, new = str(talk.get("sessionId") or ""), 0
        if not re.fullmatch(f"local_{ID}", name) or id not in self.files:
            return 0
        known = {p: _load(p) for p in self._of(talk)}
        if any(r.get("isArchived") for r in known.values()):
            return 0
        fresh = {k: talk[k] for k, kind in KEEP.items() if isinstance(talk.get(k), kind)}
        for path, record in known.items():
            if record and record.get("lastActivityAt", 0) < fresh.get("lastActivityAt", 0):
                write(path, json.dumps(record | {"cliSessionId": id, "lastActivityAt": fresh["lastActivityAt"]}, ensure_ascii=False).encode(), safe=False)
        for account in set(accounts) & set(self.accounts):
            folder = _app() / account
            if folder / f"{name}.json" in known or (folder / f"deleted_{name[6:]}").exists():
                continue
            cwd = str(self._folder(talk))
            write(folder / f"{name}.json", json.dumps({"recordKind": "ccd", "sessionId": name, "cliSessionId": id, "cwd": cwd, "originCwd": cwd,
                                                       "isArchived": False, **fresh}, ensure_ascii=False).encode(), safe=False)
            new += 1
        return new


CALLS = ("list", "look", "has", "check", "read", "take", "room", "put", "show")


def answer(desk: Desk, order: list):
    if order[0] not in CALLS:
        raise ValueError("unknown order")
    return getattr(desk, order[0])(*order[1:])


def run(home: Home, ask) -> dict:
    """ask(name, *arguments) does the same on the other computer as Desk here."""
    here = Desk(home)

    def me(*order):
        return answer(here, order)
    a, b = me("list"), ask("list")
    done = {"received": 0, "sent": 0, "left": []}
    shared = sorted({*a["accounts"]} & {*b["accounts"]})
    for id in sorted({*a["talks"], *b["talks"]}, key=lambda i: max(x["talks"].get(i, {}).get("size", 0) for x in (a, b))):
        ours, theirs = a["talks"].get(id), b["talks"].get(id)
        talk = max(filter(None, (ours, theirs)), key=lambda t: t.get("lastActivityAt", 0))
        mine, other = ours or me("look", id), theirs or ask("look", id)
        name = talk.get("title") or id
        try:
            if mine.get("last") != other.get("last"):
                if not other or mine.get("last") and other.get("last") and me("has", id, other["last"]):
                    source, target, behind, count, machine = me, ask, other, "sent", a["machine"]
                    full = mine
                elif not mine or mine.get("last") and other.get("last") and ask("has", id, mine["last"]):
                    source, target, behind, count, machine = ask, me, mine, "received", b["machine"]
                    full = other
                else:
                    done["left"].append(f"{name}: it went on in both computers, so each keeps its own")
                    continue
                if behind and time.time() - behind["mtime"] < BUSY:
                    continue
                was, end = behind.get("size", 0), full["size"]
                start = was if 0 < was <= end and source("check", id, was) == target("check", id, was) else 0
                if not target("room", end - start):
                    done["left"].append(f"{name}: not enough space on the disk")
                    continue
                at, first = start, True
                while at < end:
                    data = source("read", id, at, end)
                    target("take", id, data, first)
                    at, first = at + CHUNK, False
                if not target("put", id, start, was, talk | {"mtime": full["mtime"]}, machine):
                    continue
                done[count] += 1
            if shared:
                me("show", id, talk, shared)
                ask("show", id, talk, shared)
        except (OSError, ValueError, KeyError) as error:
            done["left"].append(f"{name}: {error}")
    return done


def moved(home: Home, id: str) -> str:
    """For the AI, when a conversation opens that came from another computer."""
    note = _load(home.state / "moved" / f"{id}.json") if re.fullmatch(ID, id) else {}
    if not note:
        return ""
    return (f"This conversation came here from another computer of the user, {note['machine']}, where its folder was {note['folder']}. "
            "All that was said is here. Files that were named in it are on that computer and may be missing here: look before you use a path, "
            "and say so if you need one of them. Go on where it stopped; do not make the user explain anything again.")


def _plist() -> Path:
    return Path.home() / "Library/LaunchAgents/onemind.sync.plist"


def timer(home: Home, on: bool) -> None:
    """Without it a conversation arrives only after the next message to an AI here. shortcut: only on a Mac, add others when somebody asks."""
    if sys.platform != "darwin":
        return
    import plistlib
    import subprocess
    path, domain = _plist(), f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/onemind.sync"], capture_output=True)
    if not on:
        path.unlink(missing_ok=True)
        return
    write(path, plistlib.dumps({"Label": "onemind.sync", "StartInterval": 120, "RunAtLoad": True, "ProcessType": "Background",
                                "ProgramArguments": [sys.executable, "-m", "onemind", "--home", str(home.root), "sync", "--quiet"]}))
    subprocess.run(["launchctl", "bootstrap", domain, str(path)], capture_output=True, check=True)
