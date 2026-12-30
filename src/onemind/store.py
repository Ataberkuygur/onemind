"""Files on disk: where they live, one lock for every process, atomic writes, backups."""
from __future__ import annotations

import contextlib
import datetime as dt
import functools
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
import unicodedata
from pathlib import Path

KEEP_BACKUPS = 14
PRIVATE_NAMES = {"private", "ozel"}  # as a tag or a folder; compared through key()
RETRY = os.name == "nt"


class Conflict(ValueError):
    """The file changed since it was read. Read it again."""


def key(text) -> str:
    """One spelling for comparing names: 'İzmir', 'IZMIR' and 'izmir' are the same."""
    return _key(str(text))


@functools.lru_cache(20000)  # the same names are compared thousands of times for one message
def _key(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("ı", "i").replace("İ", "i")).casefold()
    for mark in filter(unicodedata.combining, set(text)):
        text = text.replace(mark, "")
    return " ".join(text.split())


# Keys by the shape that their makers gave them. A password in plain words has no shape and is not recognised.
KEYS = re.compile(r"""\bsk-(?=[\w-]*\d)[\w-]{20,}|\bgh[pousr]_\w{30,}|\bgithub_pat_\w{40,}|\bglpat-[\w-]{20,}|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bAIza[\w-]{35}|\bxox[abeprs]-[\w-]{10,}"""
                  r"""|\b[rs]k_live_\w{16,}|\bhf_[A-Za-z0-9]{30,}|\bnpm_[A-Za-z0-9]{36}|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"""
                  r"""|-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?s:.*?)-----END [A-Z ]*PRIVATE KEY-----)?""")


def masked(text: str) -> str:
    return KEYS.sub("[key removed]", text)


def no_keys(*texts) -> None:
    if any(KEYS.search(str(text)) for text in texts if text):
        raise ValueError("Not saved: there is a secret key in this text, and every AI that reads the memory would see it. Save where the key is kept, not the key itself")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _state_root() -> Path:
    if override := os.environ.get("ONEMIND_STATE"):
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "onemind"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/onemind"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "onemind"


class Home:
    """The user's folder holds only what is theirs; the lock and the index stay outside, so any sync tool may copy it."""

    def __init__(self, root: str | Path | None = None, new: bool = True):
        """new: whether the folder may be made here. Only setup does; a moved folder must not quietly become an empty memory."""
        self.root = Path(root or os.environ.get("ONEMIND_HOME") or Path.home() / "OneMind").expanduser().resolve()
        self.new = new
        if new:
            self.root.mkdir(parents=True, exist_ok=True)
        elif not self.root.is_dir():
            raise self._gone()
        config = self.settings()
        self.notes = (self.root / Path(config.get("notes", "notes")).expanduser()).resolve()
        self.facts = self.root / "facts"
        self.backups = (self.root / Path(config.get("backups", f"../{self.root.name}-backups")).expanduser()).resolve()
        # By the folder itself, not by how its path was typed: ~/Wiki and ~/wiki are one folder on macOS and Windows.
        self.state = _state_root() / digest(f"{key(self.root.name)} {self.root.stat().st_ino}".encode())[:16]
        self._thread, self._depth = threading.RLock(), 0
        self.read_facts: tuple = None, ([], 0)  # see facts.claims()
        self.listens = ""  # the program this process serves, if its hook shows us what the user types

    def settings(self) -> dict:
        """Read each time: a server runs for days, and must hide notes from the moment the user asks for it."""
        try:
            text = (self.root / "onemind.toml").read_text("utf-8-sig")
        except FileNotFoundError:
            return {}
        import tomllib  # here and below: what a message does not need must not make it wait
        try:
            return tomllib.loads(text)
        except ValueError as error:
            raise ValueError(f"{self.root / 'onemind.toml'} cannot be read: {error}") from error

    @functools.cached_property
    def hides(self) -> bool:
        """The notes lie in a folder called private, so all of them are."""
        inside = self.notes.is_relative_to(self.root)
        parts = (self.root.name, *self.notes.relative_to(self.root).parts) if inside else self.notes.parts
        return any(key(p) in PRIVATE_NAMES for p in (parts[2:] if parts[:2] == ("/", "private") else parts))  # macOS keeps /tmp there

    def _gone(self) -> ValueError:
        return ValueError(f"The memory folder {self.root} is missing or was moved, so nothing was read or saved. Put it back, or run "
                          "`onemind --home /new/place setup` and restart the AI program")

    def used(self, what: str) -> None:
        """Leave a mark that `onemind doctor` can show: a program that never comes here looks connected otherwise."""
        (self.state / f"{what}.used").touch()

    def create(self) -> None:
        if not self.new and not (self.notes.is_dir() and self.facts.is_dir()):
            raise self._gone()
        for folder in (self.root, self.notes, self.facts, self.state) if self.new else (self.state,):
            folder.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            self.state.chmod(0o700)

    @contextlib.contextmanager
    def lock(self, timeout: float = 30):
        """Held by one thread of one process on this computer; entering it twice is fine."""
        with self._thread:
            if self._depth:
                self._depth += 1
                try:
                    yield
                finally:
                    self._depth -= 1
                return
            self.create()
            with (self.state / "lock").open("a+b") as file:
                _acquire(file, timeout)
                self._depth = 1
                try:
                    yield
                finally:
                    self._depth = 0
                    _release(file)

    def machine(self) -> str:
        """A random name for this computer. Each computer appends to its own facts file, so syncing cannot conflict."""
        path = self.state / "machine"
        if not path.exists():
            with self.lock():
                if not path.exists():
                    write(path, os.urandom(4).hex().encode())
        return path.read_text("ascii")

    # Private notes. The model cannot open them: only the person can, from a terminal, for a while.
    def unlock(self, minutes: float) -> None:
        if not (math.isfinite(minutes) and 0 < minutes <= 1440):
            raise ValueError("Choose between 1 and 1440 minutes")
        self.create()
        write(self.state / "unlocked", str(time.time() + minutes * 60).encode())

    def lock_private(self) -> None:
        (self.state / "unlocked").unlink(missing_ok=True)

    def unlocked(self) -> bool:
        try:
            return time.time() < float((self.state / "unlocked").read_text("ascii"))
        except (OSError, ValueError):
            return False


def _acquire(file, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if os.name == "nt":
                import msvcrt
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.monotonic() > deadline:
                raise TimeoutError("Another OneMind process has been writing for too long; try again") from None
            time.sleep(0.02)


def _release(file) -> None:
    if os.name == "nt":
        import msvcrt
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_UN)


def is_link(path) -> bool:
    return os.path.islink(path) or getattr(os.path, "isjunction", lambda _: False)(path)


def inside(root: Path, path: Path) -> Path:
    """The path, if it stays below root without passing through a link: a link may lead out, or from a public name to a private note."""
    if ".." in path.parts or not path.is_relative_to(root):
        raise ValueError(f"{path.name}: this must be inside {root}")
    if any(is_link(p) for p in (path, *path.parents) if p != root and p.is_relative_to(root)):
        raise ValueError(f"{path.name}: links are not followed inside {root}")
    return path


def markdown(root: Path, strict: bool = False):
    """(path, stat) of every .md file below root. Hidden folders and links are left out.
    A folder that cannot be read is skipped, or with `strict` an error."""
    folders = [str(root)]
    while folders:
        try:
            with os.scandir(folders.pop()) as listing:
                entries = list(listing)
        except FileNotFoundError:
            if strict and not root.exists():
                raise
            continue
        except OSError:
            if strict:
                raise
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
                continue
            if entry.is_dir():
                folders.append(entry.path)
            elif entry.name.lower().endswith(".md"):
                with contextlib.suppress(FileNotFoundError):  # an editor is replacing it; the others still count
                    yield entry.path, entry.stat()


def write(path: Path, data: bytes, expected: bytes | None = None, new: bool = False, safe: bool = True) -> None:
    """Replace a file in one step. With `expected`, refuse if someone else changed it meanwhile; with `new`, if it exists.
    safe: wait until the disk has it. What may be lost when the power fails is not worth that wait."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(f"{path.name} is read-only; nothing was changed")
    temp = path.with_name(f".{os.urandom(16).hex()}.tmp")
    try:
        with open(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600), "wb") as file:
            file.write(data)
            if safe:
                file.flush()
                os.fsync(file.fileno())
        if os.name != "nt" and path.exists():
            temp.chmod(path.stat().st_mode & 0o777)
        for wait in (0.02, 0.05, 0.1, 0.3, 0.6, 1, None):
            if new and os.path.lexists(path):
                raise Conflict(f"{path.name} exists already")
            if expected is not None and (not path.exists() or path.read_bytes() != expected):
                raise Conflict(f"{path.name} changed while it was being edited; read it again")
            try:
                os.replace(temp, path)
                return
            except PermissionError:  # Windows: an editor or virus scanner holds the file for a moment
                if wait is None or not RETRY:
                    raise
                time.sleep(wait)
    finally:
        temp.unlink(missing_ok=True)


def fact_files(home: Home) -> list[Path]:
    """An error if the folder cannot be read; glob() would call it empty."""
    return sorted(p for p in home.facts.iterdir() if p.suffix == ".jsonl" and not is_link(p))


def _backup_files(home: Home) -> dict[str, Path]:
    files = {f"notes/{p.relative_to(home.notes).as_posix()}": p for p in (Path(name) for name, _ in markdown(home.notes, strict=True))}
    files |= {f"facts/{p.name}": p for p in fact_files(home)}
    if (home.root / "onemind.toml").exists():
        files["onemind.toml"] = home.root / "onemind.toml"
    return files


def backup(home: Home) -> Path:
    """A plain ZIP of every note and fact, read back and checked before it counts. Attachments are not included."""
    import zipfile
    with home.lock():
        home.backups.mkdir(parents=True, exist_ok=True)
        final = home.backups / f"onemind-{home.state.name[:8]}-{dt.datetime.now():%Y%m%d-%H%M%S-%f}.zip"
        temp = final.with_suffix(".part")
        try:
            manifest = {}
            with open(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600), "wb") as file, \
                    zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, path in _backup_files(home).items():
                    try:
                        data = path.read_bytes()
                    except FileNotFoundError:
                        continue  # deleted since the listing
                    manifest[name] = digest(data)
                    archive.writestr(name, data)
                archive.writestr("manifest.json", json.dumps(manifest))
                archive.comment = b"private" if home.hides else b""  # the name of the folder is not in the archive
            verify(temp)
            os.replace(temp, final)
        finally:
            temp.unlink(missing_ok=True)
        for old in backups(home)[:-KEEP_BACKUPS]:
            old.unlink()
        return final


def backups(home: Home) -> list[Path]:
    """Of this memory only, oldest first; the rest of that folder, another memory's backups too, is not ours to delete."""
    ours = re.compile(rf"onemind-{home.state.name[:8]}-\d{{8}}-\d{{6}}-\d{{6}}\.zip")
    return sorted(p for p in home.backups.glob("*.zip") if ours.fullmatch(p.name))


def verify(path: Path) -> int:
    import zipfile
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for name, expected in manifest.items():
            if digest(archive.read(name)) != expected:
                raise ValueError(f"Damaged backup: {name}")
        return len(manifest)


def restore(path: Path, target: Path) -> int:
    """Into an empty folder only: a restore never overwrites notes."""
    import tomllib
    import zipfile
    count, target = verify(path), target.expanduser().resolve()
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"{target} is not empty")
    with zipfile.ZipFile(path) as archive:
        names = json.loads(archive.read("manifest.json"))
        config = archive.read("onemind.toml").decode("utf-8-sig") if "onemind.toml" in names else ""
        if odd := [n for n in names if n != "onemind.toml" and not re.fullmatch(r"notes/.+\.md|facts/[^/]+\.jsonl", n, re.I)]:
            raise ValueError(f"this is not a backup of OneMind: {odd[0]!r} does not belong into one")
        settings = tomllib.loads(config)
        notes = Path(str(settings.get("notes", "notes")))
        hides = archive.comment == b"private"
        if hides or notes.is_absolute() or notes.drive or ".." in notes.parts or str(notes).startswith("~"):  # it was kept elsewhere
            notes = Path("private" if hides else "notes")
            config = f'notes = "{notes}"\n' + "".join(f"{k} = {json.dumps(settings[k], ensure_ascii=False)}\n" for k in ("unlabelled", "backups") if k in settings)
        for folder in (target / notes, target / "facts"):
            folder.mkdir(parents=True, exist_ok=True)
        if config and "onemind.toml" not in names:
            write(target / "onemind.toml", config.encode(), new=True)
        for name in sorted(names, key=lambda n: n != "onemind.toml"):  # first: until it is there, notes that it hides are open
            data = config.encode() if name == "onemind.toml" else archive.read(name)
            file = target / notes / name.removeprefix("notes/") if name.startswith("notes/") else target / name
            write(inside(target, file), data, new=True)
    return count


def own(home: Home, name: str, version) -> Path:
    """A file of the state folder that only this version uses. After an update, programs that are still open go on with theirs;
    sharing one, each would throw away what the other has made. What nobody has written to for a month goes."""
    path = home.state / name.replace(".", f"-{version}.", 1)
    if not path.exists():
        for old in home.state.glob(name.replace(".", "*.", 1)):
            with contextlib.suppress(OSError):
                if time.time() - old.stat().st_mtime > 30 * 86400:  # Windows keeps a file that is open, macOS and Linux do not
                    old.unlink()
    return path


def daily_backup(home: Home) -> None:
    def due() -> bool:
        return not (made := backups(home)) or time.time() - made[-1].stat().st_mtime > 86400
    if due():
        with home.lock():
            if due():  # several programs start at once; one backup is enough
                backup(home)


def keep(home: Home, name: str, change):
    """Read a small file of the state folder, and keep what change() makes of it."""
    path = home.state / name
    with home.lock():
        try:
            old = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            old = None
        new, result = change(old)
        if new != old:
            write(path, json.dumps(new).encode(), safe=False)
    return result


REST = 300  # seconds: leave a computer that is off alone


def computers(home: Home) -> dict[str, dict]:
    """{host: {"last": when it worked, "error": why it did not since}}"""
    try:
        return json.loads((home.state / "computers.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def soon(home: Home, every: float = 0) -> None:
    """Start a sync in the background, unless one is about to start, one ran in the last `every` seconds, or nobody answers."""
    known, now = computers(home), time.time()
    if not known or all(now - e.get("tried", 0) < REST for e in known.values()):
        return
    due, ran = home.state / "sync.due", home.state / "sync.lock"
    if any(age and p.exists() and now - p.stat().st_mtime < age for p, age in ((due, 60), (ran, every))):  # a file may be dated a little ahead of our clock
        return
    due.touch()
    ran.touch()
    import subprocess
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    # this starts in the folder of the project at hand: neither its onemind.py nor, on Windows, its ssh.exe may be taken for ours
    subprocess.Popen([sys.executable, "-P", "-m", "onemind", "--home", str(home.root), "sync", "--quiet"], cwd=home.state, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
