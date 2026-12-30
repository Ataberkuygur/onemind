"""One memory on several computers. The files go straight from one computer to the other over SSH; no cloud, no account, no service.

One of the two does the work for both: it compares their folders with what both had the last time. Changed on one side: copied.
Deleted on one side: moved to the backups folder of the other. Changed on both: facts are joined line by line, of a note both
versions stay. The other computer only runs `onemind peer`, for as long as that takes.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

from . import __version__, talks
from .notes import parse, with_meta
from .store import (
    PRIVATE_NAMES,
    Conflict,
    Home,
    _acquire,
    _backup_files,
    _release,
    backup,
    computers,
    digest,
    inside,
    key,
    write,
)

PROTOCOL = 1
SSH = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3")
PLACES = ("onemind", ".local/bin/onemind", r".local\bin\onemind")  # SSH often does not know the folder where uv puts programs
WAIT = 3  # seconds: collect a few changes before a sync by itself


class Side:
    """The notes and facts of one computer, by the name they have on every computer."""

    def __init__(self, home: Home):
        self.home, self.paths, self.files = home, {}, {}
        for name, path in _backup_files(home).items():
            if name != "onemind.toml":  # settings are about this computer
                name = unicodedata.normalize("NFC", name)
                self.paths[name], self.files[name] = path, digest(path.read_bytes())

    def _path(self, name: str) -> Path:
        """Names come from another computer: only a note or a file of facts, and only where these belong."""
        kind, _, rest = name.partition("/")
        parts = rest.split("/")
        bad = any(not p or p.startswith(".") for p in parts) or re.search(r"[\\\x00-\x1f]", rest)
        if os.name == "nt":
            bad = bad or re.search(r'[<>:"|?*]', rest) or any(p[-1] in " ." for p in parts)
        if bad or not (kind == "notes" and rest.lower().endswith(".md") or kind == "facts" and len(parts) == 1 and rest.endswith(".jsonl")):
            raise ValueError("this computer cannot store a file with this name")
        folder = self.home.notes if kind == "notes" else self.home.facts
        return inside(folder, self.paths.get(name) or folder / rest)

    def read(self, names) -> dict:
        return {n: [base64.b64encode(self.paths[n].read_bytes()).decode(), self.paths[n].stat().st_mtime] for n in names}

    def apply(self, put: dict, delete: list) -> dict:
        """Only over the version that was compared; {name: why not}. What was changed since then waits for the next time."""
        failed = {}
        with self.home.lock():
            for name in [*put, *delete]:
                try:
                    path, known = self._path(name), self.files.get(name)
                    now = path.read_bytes() if os.path.lexists(path) else None
                    if (digest(now) if now is not None else None) != known:
                        raise Conflict("it was changed meanwhile, or exists in other letters")
                    if name in put:
                        write(path, base64.b64decode(put[name][0]), expected=now, new=now is None)
                        os.utime(path, (put[name][1],) * 2)  # a note without a date counts as written when its file was
                    else:
                        grave = self.home.backups / "deleted" / dt.date.today().isoformat() / f"{digest(now)[:6]} {path.name}"
                        grave.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(path, grave)
                except (OSError, ValueError) as error:
                    failed[name] = str(error)
        return failed


def _rules(home: Home) -> list[bool]:
    return [key(home.settings().get("unlabelled")) == "private", home.hides]


def _say(stream, message: dict) -> None:
    stream.write(json.dumps(message).encode() + b"\n")
    stream.flush()


def peer(home: Home) -> None:
    """The other end, started over SSH: says what is here, then reads and writes what it is told."""
    side = Side(home)
    _say(sys.stdout.buffer, {"onemind": __version__, "protocol": PROTOCOL, "machine": home.machine(), "rules": _rules(home), "files": side.files})
    desk = None
    for line in sys.stdin.buffer:
        order = json.loads(line)
        if "talk" in order:
            desk = desk or talks.Desk(home)
            try:
                _say(sys.stdout.buffer, {"talk": talks.answer(desk, order["talk"])})
            except (OSError, ValueError, KeyError) as error:
                _say(sys.stdout.buffer, {"error": str(error)})
            continue
        if order.get("backup"):
            backup(home)
        _say(sys.stdout.buffer, {"files": side.read(order.get("get", [])), "failed": side.apply(order.get("put", {}), order.get("delete", []))})


def _lines(data: bytes) -> list[str]:
    return [x for x in data.decode("utf-8", errors="surrogateescape").replace("\r\n", "\n").split("\n")]


def _join(ours: bytes, theirs: bytes) -> bytes:
    """Facts are lines that never change, so both sets of lines are the truth."""
    lines = dict.fromkeys(x for x in _lines(ours) + _lines(theirs) if x.strip())
    return ("\n".join(lines) + "\n").encode("utf-8", errors="surrogateescape")


def _within(small: bytes, big: bytes) -> bool:
    """Whether the big one only adds lines to the small one."""
    rest = iter([x for x in _lines(big) if not x.startswith("updated:")])
    return all(x in rest for x in _lines(small) if x.strip() and not x.startswith("updated:"))


def _secret(name: str, data: bytes) -> bool:
    return parse("", Path(name), data).marked


def _shut(name: str, entry: list) -> list:
    """The note, marked as private."""
    data = base64.b64decode(entry[0])
    return entry if _secret(name, data) else [base64.b64encode(with_meta(parse(name, Path(name), data), private=True).encode()).decode(), entry[1]]


def _call(host: str):
    """`onemind peer` on the other computer, and its first words."""
    for place in PLACES:
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen([*SSH, host, f"{place} peer"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
            for line in process.stdout:  # some shells greet first
                if line.startswith(b'{"onemind"'):
                    return process, json.loads(line)
            process.stdin.close()
            code = process.wait()
            errors.seek(0)
            why = " ".join(errors.read().decode(errors="replace").split())[-300:]
        if code == 255:  # ssh itself
            raise ValueError(f"{host} cannot be reached: {why}. `ssh {host}` must work without asking for a password")
        if "invalid choice" in why:
            raise ValueError(f"OneMind on {host} is too old for this; update it there")
        if "memory folder" in why:
            break
    raise ValueError(f"OneMind did not answer on {host}. Install it there and run `onemind setup` once. ({why})")


def _end(process) -> None:
    process.stdin.close()
    process.stdout.close()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()


def conversations(home: Home, host: str) -> dict:
    """After the memory, over a connection of its own: the first time may take long, and the memory does not wait for it."""
    with (home.state / "talks.lock").open("a+b") as only:
        try:
            _acquire(only, 0)
        except TimeoutError:
            return {"received": 0, "sent": 0, "left": []}
        process, hello = _call(host)
        try:
            def ask(*order):
                _say(process.stdin, {"talk": order})
                if not (line := process.stdout.readline()):
                    raise ValueError(f"the connection to {host} broke off; nothing is lost, the next sync goes on")
                found = json.loads(line)
                if "talk" not in found:
                    raise ValueError(found.get("error") or f"OneMind {hello['onemind']} on {host} is too old for conversations; update it there")
                return found["talk"]
            return talks.run(home, ask)
        finally:
            _end(process)
            _release(only)


def run(home: Home, host: str) -> dict:
    """Make the memory here and on host the same. Returns how many files went where."""
    process, hello = _call(host)
    try:
        if hello["protocol"] != PROTOCOL:
            raise ValueError(f"OneMind {hello['onemind']} on {host} and {__version__} here do not fit together; update both")
        if hello["machine"] == home.machine():
            raise ValueError(f"{host} is this computer")
        if hello["rules"] != _rules(home):
            raise ValueError(f"what counts as private differs: make `unlabelled` in onemind.toml, and the kind of folder, the same here and on {host}")

        def ask(**order) -> dict:
            _say(process.stdin, order)
            if not (line := process.stdout.readline()):
                raise ValueError(f"the connection to {host} broke off; nothing is lost, the next sync goes on")
            return json.loads(line)
        path = home.state / "sync" / f"{digest(hello['machine'].encode())[:16]}.json"
        try:
            base = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            base = {}
            backup(home)  # the first time two memories meet
            ask(backup=True)
        side, theirs = Side(home), hello["files"]
        ours = side.files
        send, fetch, both, gone_here, gone_there = [], [], [], [], []
        for name in sorted({*ours, *theirs}):
            a, b, o = ours.get(name), theirs.get(name), base.get(name)
            if a == b:
                continue
            if a and b and (name.startswith("facts/") or a != o != b):
                both.append(name)
            elif a and b:
                (fetch if a == o else send).append(name)
            elif a:
                (gone_there if a == o and name.startswith("notes/") else send).append(name)
            else:
                (gone_here if b == o and name.startswith("notes/") else fetch).append(name)
        if len(gone_here) + len(gone_there) > max(20, len(base) // 10):  # a folder that was emptied by accident must not empty the others
            fetch, send, gone_here, gone_there = fetch + gone_here, send + gone_there, [], []
        put_here = ask(get=fetch + both)["files"]
        put_there, final, twice = side.read(send), {n: h for n, h in ours.items() if theirs.get(n) == h}, []
        for name in [*fetch, *send]:  # changed there, and here moved to a private folder meanwhile, or the other way round
            had = ours if name not in ours else theirs
            if name in base and name not in had and any(n.rpartition("/")[2] == name.rpartition("/")[2] and n not in base
                                                        and any(key(p) in PRIVATE_NAMES for p in n.split("/")) for n in had):
                put_here[name] = put_there[name] = _shut(name, put_here.get(name) or put_there.get(name))
        for name in both:
            mine, other = side.read([name])[name], put_here.pop(name)
            a, b = base64.b64decode(mine[0]), base64.b64decode(other[0])
            if name.startswith("facts/"):
                put_here[name] = put_there[name] = [base64.b64encode(_join(a, b)).decode(), max(mine[1], other[1])]
            elif _within(a, b):
                put_here[name] = other
            elif _within(b, a):
                put_there[name] = mine
            else:
                if _secret(name, a) or _secret(name, b):  # made private on one side: neither version may stay open
                    mine, other = _shut(name, mine), _shut(name, other)
                newer, older = sorted((mine, other), key=lambda v: (v[1], v[0]), reverse=True)
                copy = f"{name[:-3]} (other version {digest(base64.b64decode(older[0]))[:6]}).md"
                put_there[name] = put_here[name] = newer
                put_here[copy] = put_there[copy] = older
                twice.append(copy)
        failed = side.apply(put_here, gone_there) | ask(put=put_there, delete=gone_here)["failed"]
        final |= {n: digest(base64.b64decode(v[0])) for n, v in {**put_here, **put_there}.items()}
        for name in failed:
            final.pop(name, None)
            if name in base:
                final[name] = base[name]
        write(path, json.dumps(final).encode())
        return {"received": len(put_here), "sent": len(put_there), "deleted": len(gone_here) + len(gone_there), "twice": twice, "failed": failed}
    finally:
        _end(process)


def _keep(home: Home, host: str, entry: dict | None) -> None:
    with home.lock():
        known = {h: e for h, e in computers(home).items() if h != host}
        write(home.state / "computers.json", json.dumps(known | ({host: entry} if entry is not None else {})).encode())


def sync(home: Home, host: str = "", stop: bool = False, quiet: bool = False, talk: bool = False) -> int:
    """`onemind sync`: with a host, connect it and remember it; without, go through all that are connected."""
    if host and not re.fullmatch(r"\w[\w.@:-]*", host):
        raise ValueError("give the computer as you would to ssh, such as anna@192.168.1.20 or a name from your SSH settings")
    if stop:
        for name in [host] if host else computers(home):
            _keep(home, name, None)
        if not any(e.get("talks") for e in computers(home).values()):
            talks.timer(home, False)
        print("Disconnected. Each computer keeps what it has.")
        return 0
    if quiet:
        time.sleep(WAIT)
        (home.state / "sync.due").unlink(missing_ok=True)  # what is saved from now on needs a sync of its own
    hosts, bad, going = [host] if host else list(computers(home)), 0, {}
    if not hosts:
        raise ValueError("no other computer is connected; run `onemind sync HOST`, with the name or address that you use for ssh")
    home.create()
    with (home.state / "sync.lock").open("a+b") as only:
        _acquire(only, 60)
        try:
            for name in hosts:
                entry = computers(home).get(name, {})
                try:
                    done = run(home, name)
                except (ValueError, OSError) as error:
                    bad += 1
                    if entry:
                        _keep(home, name, entry | {"error": str(error), "tried": time.time()})
                    print(f"{name}: {error}", file=sys.stderr)
                    continue
                notes = [f"{n.partition('/')[2]}: {why}" for n, why in done["failed"].items()]
                _keep(home, name, {"last": f"{dt.datetime.now():%Y-%m-%d %H:%M}", "left": notes[:5]} | ({"talks": True} if talk or entry.get("talks") else {}))
                if talk or entry.get("talks"):
                    going[name] = notes
                if not quiet:
                    print(f"{name}: {done['received']} files came here, {done['sent']} went there, {done['deleted']} deleted")
                    print("".join(f"  both versions kept: {n.partition('/')[2]}\n" for n in done["twice"])
                          + "".join(f"  not copied: {n}\n" for n in notes), end="")
        finally:
            _release(only)
    for name, notes in going.items():
        try:
            done = conversations(home, name)
        except (ValueError, OSError) as error:
            bad += 1
            done = {"received": 0, "sent": 0, "left": [f"conversations: {error}"]}
        _keep(home, name, computers(home).get(name, {}) | {"left": (notes + done["left"])[:5]})
        if not quiet:
            print(f"{name}: {done['received']} conversations came here, {done['sent']} went there" + "".join(f"\n  {n}" for n in done["left"]))
    if talk and not bad:
        talks.timer(home, True)
    if host and not bad:
        print("From now on this happens by itself: this computer syncs when you write to your AI and when it saves something.")
    return bad
