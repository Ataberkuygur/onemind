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
import platform
import re
import shutil
import sys
import time
import zlib
from pathlib import Path, PurePosixPath, PureWindowsPath

from .store import Home, keep, write
from .transcript import _projects, _short, turns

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
        self.home, self.accounts = home, []
        self.files = {p.stem: p for p in _projects().glob("*/*.jsonl") if re.fullmatch(ID, p.stem)}
        for folder in _app().glob("*/*"):
            if re.fullmatch(f"{ID}/{ID}", f"{folder.parent.name}/{folder.name}") and any(folder.glob("local_*.json")):
                self.accounts.append(f"{folder.parent.name}/{folder.name}")
        for old in (home.state / "sync").glob("*.part"):  # from a sync that broke off
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)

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
        for id, talk in found.items():
            talk["last"], talk["size"] = _last(self.files[id])
            talk["mtime"] = self.files[id].stat().st_mtime
            talk["below"] = self._below(talk["cwd"])
        return {"talks": found, "accounts": self.accounts, "machine": platform.node()}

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
            return data.find(b'"uuid":"%s"' % message.encode()) >= 0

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
        return self.home.state / "sync" / f"{id}.{os.getpid()}.part"  # two computers may both start a sync

    def take(self, id: str, data: str, first: bool) -> bool:
        part = self._part(id)
        part.parent.mkdir(parents=True, exist_ok=True)
        unpack = zlib.decompressobj()
        plain = unpack.decompress(base64.b64decode(data), CHUNK)
        if unpack.unconsumed_tail:
            raise ValueError("a part is too big")
        with open(os.open(part, os.O_CREAT | os.O_WRONLY | (os.O_TRUNC if first else os.O_APPEND) | getattr(os, "O_BINARY", 0), 0o600), "wb") as file:
            file.write(plain)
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
        at, size = min(max(0.0, float(talk["mtime"])), time.time()), int(talk["size"])
        with self.home.lock():
            try:
                if part.stat().st_size != size - start:
                    raise ValueError("it did not arrive whole; the next sync tries again")
                last = _last(path)[0] if path else ""
                if not self._place_part(id, part, path, start, was, talk):
                    return False
            finally:
                part.unlink(missing_ok=True)
            os.utime(self.files[id], (at, at))
            # last: all that a window which stayed open here knows; it does not look into the file again
            keep(self.home, f"moved/{id}.json", lambda old: ({"machine": str(machine)[:80], "folder": str(talk.get("cwd") or "")[:300],
                                                              "last": (old or {}).get("last") or last}, None))
        return True

    def _place_part(self, id: str, part: Path, path: Path | None, start: int, was: int, talk: dict) -> bool:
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
        else:  # only remarks of the program may differ; the other computer says so, and this one looks for itself
            if self._messages(path) - self._messages(part):
                raise ValueError("it has messages here that the other version lacks, so each computer keeps its own")
            beside = path.with_suffix(".onemind")
            shutil.move(part, beside)
            os.replace(beside, path)
        self.files[id] = path
        return True

    @staticmethod
    def _messages(path: Path) -> set[bytes]:
        with path.open("rb") as file:
            return {found[1] for line in file if (found := re.search(rb'"uuid":"([0-9a-f-]{36})"', line)) and re.search(rb'"type":"(user|assistant)"', line)}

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
                if not target("put", id, start, was, talk | {"mtime": full["mtime"], "size": end}, machine):
                    continue
                done[count] += 1
            if shared:
                me("show", id, talk, shared)
                ask("show", id, talk, shared)
        except (OSError, ValueError, KeyError) as error:
            done["left"].append(f"{name}: {error}")
    return done


def moved(home: Home, id: str, path: str = "") -> str:
    """For the AI, when a conversation opens that came from another computer. path: its file, when it was open here all the time."""
    note = _load(home.state / "moved" / f"{id}.json") if re.fullmatch(ID, id) else {}
    if not note or path and not note.get("last"):
        return ""
    missed = _missed(path, note["last"]) if path else []
    if note.get("last"):
        keep(home, f"moved/{id}.json", lambda old: ((old or {}) | {"last": ""}, None))
    if path and not missed:
        return ""
    machine, folder = ('"' + " ".join(str(note.get(k)).replace('"', "").split()) + '"' for k in ("machine", "folder"))
    if path:
        return (f"While this window stayed open, the user went on with this conversation on another computer, {machine}, where its folder is {folder}. You have not seen "
                "that part, and this window does not show it: say so in one line. It is later than all that you know, and what the user says in it is their word here "
                f"too. Files that were changed there may be older or missing here. This is the end of it; for more call OneMind's recall with conversation=\"{id}\" and a query.\n"
                + "\n".join(f"[{t['at']}] {'User' if t['who'] == 'user' else 'You'}: {_short(t['text'], 300 if t['who'] == 'user' else 900)}" for t in missed))
    return (f"This conversation came here from another computer of the user, {machine}, where its folder was {folder}. "
            "All that was said is here. Files that were named in it are on that computer and may be missing here: look before you use a path, "
            "and say so if you need one of them. Go on where it stopped; do not make the user explain anything again.")


def _missed(path: str, last: str) -> list[dict]:
    """The user's last messages and the AI's last words after the message with this id."""
    try:
        with open(path, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            start = data.find(b"\n", data.find(b'"uuid":"%s"' % last.encode())) + 1
        said = turns(Path(path), start)
    except (OSError, ValueError):
        return []
    user, ai = ([t for t in said if t["who"] == who] for who in ("user", "ai"))
    return sorted(user[-8:] + ai[-2:], key=lambda t: t["n"])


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
                                "ProgramArguments": [sys.executable, "-P", "-m", "onemind", "--home", str(home.root), "sync", "--quiet"]}))
    subprocess.run(["launchctl", "bootstrap", domain, str(path)], capture_output=True, check=True)
