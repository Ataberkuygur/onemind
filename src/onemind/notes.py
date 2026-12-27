"""Markdown notes. Any folder of .md files works, an Obsidian vault too; reading never changes a file."""
from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import heard
from .store import PRIVATE_NAMES, Conflict, Home, digest, inside, key, markdown, write

RELATIONS = {"related": "related", "part_of": "has_part", "depends_on": "needed_by", "supersedes": "superseded_by",
             "contradicts": "contradicts", "caused_by": "led_to"}
INBOX = "inbox"
PRIVATE_SCOPES = {"private", "personal", "restricted", "unclassified"}
RETIRED = {"archived", "historical", "superseded", "redirect", "retired"}
KINDS = {"user", "decision", "observation", "inference", "proposal"}
HEAD = re.compile(r"\A\ufeff?\s*---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)", re.S | re.M)
LINK = re.compile(r"\[\[([^\[\]|#\n]+)(?:#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]")
TAG = re.compile(r"(?<![\w/&])(?<!\]\()#([\w/-]+)")
# A first line --- that is never closed: settings if a field comes first, or if any line looks like a mark of privacy.
UNCLOSED = re.compile(r"""\A\ufeff?\s*---[ \t]*\r?\n(?:(?:[ \t]*(?:\#.*)?\r?\n)*[ \t]*["']?[\w-]+["']?[ \t]*:"""
                      r"""|(?s:.*?)^[ \t]*["']?(?i:private|sensitive|özel|ozel|gizli|scope|visibility|tags?|etiket(?:ler)?)["']?[ \t]*:)""", re.M)
# The same marks written without the --- lines, or twice: among the "word: value" lines at the top, before the text begins.
MARKED = re.compile(r"""(?i)\A(?:[ \t]*(?:---|\#.*|-[ \t].*|["']?[\w-]+["']?[ \t]*:.*)?\n)*?[ \t]*["']?(?:(?:private|sensitive|[oö]zel|gizli)["']?[ \t]*:"""
                    r"""(?:[^\S\n]|["'])*(?:true|yes|on|1|evet)\b|(?:scope|visibility)["']?[ \t]*:(?:[^\S\n]|["'])*(?:private|personal|restricted|unclassified)\b"""
                    r"""|(?:tags?|etiket(?:ler)?)["']?[ \t]*:.*(?<![\w/-])(?:private|[oö]zel)(?![\w-]))""")
Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


@dataclass
class Note:
    id: str  # the path below the notes folder, without .md
    path: Path
    raw: bytes
    meta: dict
    body: str
    broken: bool = False
    links: list[tuple[str, str]] = field(default_factory=list)  # (target as written, relation)
    head: str = ""  # the lines between ---, where YAML takes "tags: #private" for a comment

    @property
    def title(self) -> str:
        first = re.search(r"^#\s+(.+)$", self.body, re.M)
        return str(self.meta.get("title") or (first and first[1].strip()) or self.path.stem)

    @property
    def updated(self) -> str:
        for name in ("updated", "date", "created"):
            if found := re.match(r"\d{4}-\d\d-\d\d", str(self.meta.get(name) or "")):
                return found[0]
        return dt.date.fromtimestamp(self.path.stat().st_mtime).isoformat()

    @property
    def revision(self) -> str:
        return digest(self.raw)[:16]


def inboxed(id: str) -> bool:
    folder, below, _ = id.partition("/")
    return bool(below) and key(folder) == INBOX  # 'Inbox' too: macOS and Windows take it for the same folder


def _list(value) -> list:
    return value if isinstance(value, list) else [] if value in (None, "") else [value]


def parse(id: str, path: Path, raw: bytes) -> Note:
    text = unicodedata.normalize("NFC", raw.decode("utf-8", errors="replace"))  # one spelling: "ö" may come as "o" and two dots
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    head, meta, broken = HEAD.match(text), {}, "\0" in text or "\ufffd" in text  # another encoding: we may miss what it says
    if not head and UNCLOSED.match(text):
        broken = True
    if head:
        try:
            meta = yaml.load(head[1], Loader) or {}
        except (yaml.YAMLError, ValueError):
            meta = None
        if not isinstance(meta, dict):
            meta, broken = {}, True  # we cannot tell whether it was marked private, so it is treated as private
    note = Note(id, path, raw, meta, (text[head.end():] if head else text.removeprefix("\ufeff")), broken,
                head=head[1] if head else "")
    for item in _list(meta.get("links")):
        if isinstance(item, dict) and item.get("to"):
            note.links.append((str(item["to"]), item["relation"] if str(item.get("relation")) in RELATIONS else "related"))
        elif isinstance(item, str):
            note.links.append((item.strip("[] "), "related"))
    note.links += [(str(target).strip("[] "), "supersedes") for target in _list(meta.get("supersedes"))]
    for target, alias in LINK.findall(note.body):
        note.links.append((target.strip(), alias if alias in RELATIONS else "related"))
    return note


def with_meta(note: Note, **changes) -> str:
    """The note's text with some front matter fields replaced; every other line stays as the user wrote it."""
    if note.broken:
        raise ValueError(f"{note.id}: the front matter between the --- lines is not valid YAML; fix it by hand first")
    text = note.raw.decode("utf-8").removeprefix("\ufeff")
    head = HEAD.match(text)
    lines, kept, skipping = (head[1].splitlines() if head else []), [], False
    for line in lines:
        if line[:1] not in (" ", "\t", "-", "") or not skipping:
            skipping = line.partition(":")[0].strip() in changes and line[:1] not in (" ", "\t", "#")
        if not skipping:
            kept.append(line)
    for name, value in changes.items():
        kept += yaml.safe_dump({name: value}, allow_unicode=True, sort_keys=False).splitlines()
    text = "---\n" + "\n".join(kept) + "\n---\n" + (text[head.end():] if head else text)
    after = parse(note.id, note.path, text.encode())
    if after.broken or {k: v for k, v in after.meta.items() if k not in changes} != {k: v for k, v in note.meta.items() if k not in changes}:
        raise ValueError(f"{note.id}: the lines between --- are too intricate to change safely; edit this note by hand")
    return text


class Notes:
    def __init__(self, home: Home):
        self.home, self._cache, self._all, self._rules, self._still = home, {}, None, None, False

    def all(self) -> dict[str, Note]:
        """Every note, reading only the files that changed since the last call. The same object while nothing changes."""
        if self._still:
            return self._all
        fresh, start, rules = {}, len(str(self.home.notes)) + 1, self.home.settings().get("unlabelled")
        for name, stat in markdown(self.home.notes):
            stamp, known = (stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size), self._cache.get(name)
            try:
                fresh[name] = known if known and known[0] == stamp else (
                    stamp, parse(name[start:-3].replace(os.sep, "/"), Path(name), Path(name).read_bytes()))
            except OSError:
                continue
        if self._all is None or rules != self._rules or len(fresh) != len(self._cache) or any(self._cache.get(n) is not v for n, v in fresh.items()):
            self._cache, self._rules = fresh, rules
            self._all = {note.id: note for _, note in sorted(fresh.values(), key=lambda v: v[1].id)}
            self._derived: dict = {}
        return self._all

    @contextlib.contextmanager
    def still(self):
        """All from one look at the disk: a note saved in between must not be sorted by what it said before."""
        self.all()
        before, self._still = self._still, True
        try:
            yield
        finally:
            self._still = before

    def _once(self, name: str, make):
        """A view of all notes, kept until a note changes."""
        with self.still():
            if name not in self._derived:
                self._derived[name] = make()
            return self._derived[name]

    def private(self, note: Note) -> bool:
        self.all()
        unlabelled = key(self._rules) == "private" and not note.meta.get("scope")
        return self.marked(note) or unlabelled or self.home.hides

    @staticmethod
    def marked(note: Note) -> bool:
        meta = {str(name).lower(): value for name, value in note.meta.items()}
        marked = (note.broken or MARKED.match(note.head) or MARKED.match(note.body) or str(meta.get("scope")).lower() in PRIVATE_SCOPES
                  or str(meta.get("visibility")).lower() == "private"
                  or any(str(meta.get(name)).lower() in {"true", "yes", "1", "evet"} for name in ("private", "sensitive", "özel", "ozel", "gizli")))
        tags = [tag for name in ("tags", "tag", "etiketler", "etiket") for item in _list(meta.get(name)) for tag in re.split(r"[,\s]+", str(item))]
        names = [*note.id.split("/")[:-1], *(tag.lstrip("#").split("/")[0] for tag in (*tags, *TAG.findall(note.head), *TAG.findall(note.body)))]
        return bool(marked or any(key(name) in PRIVATE_NAMES for name in names))

    def hidden(self) -> set[str]:
        """Private notes, whether or not the lock is open."""
        return self._once("hidden", lambda: {id for id, note in self.all().items() if self.private(note)})

    def _without(self, hidden: set[str]) -> dict[str, Note]:
        return {id: note for id, note in self.all().items() if id not in hidden}

    def seen(self, unlocked: bool | None = None) -> dict[str, Note]:
        """What the AI may know of right now. Names, links and warnings are made from these only."""
        if self.home.unlocked() if unlocked is None else unlocked:
            return self.all()
        return self._once("seen", lambda: self._without(self.hidden()))

    def _view(self, name: str, make, unlocked: bool | None = None):
        """Kept apart for locked and unlocked. The lock is looked at once, so it cannot change halfway."""
        unlocked = self.home.unlocked() if unlocked is None else unlocked
        return self._once(f"{name} {unlocked}", lambda: make(unlocked))

    def _names(self) -> dict[str, list[str]]:
        return self._view("names", self._make_names)

    def _make_names(self, unlocked: bool) -> dict[str, list[str]]:
        names: dict[str, list[str]] = {}
        for note in self.seen().values():
            for name in {key(note.id), key(note.path.stem), key(note.title), *(key(a) for a in _list(note.meta.get("aliases")))}:
                names.setdefault(name, []).append(note.id)
        return names

    def find(self, name: str) -> Note:
        """By path, file name, title or alias."""
        everything = self.seen()
        if name in everything:
            return everything[name]
        found = self._names().get(key(name.removesuffix(".md")), [])
        if len(found) == 1:
            return everything[found[0]]
        raise KeyError(f"Several notes are called {name!r}: {', '.join(found)}" if found else f"No note called {name!r} is open to you. "
                       "If it is private, only the user can open it, by running `onemind unlock` in a terminal")

    def graph(self) -> list[tuple[str, str, str]]:
        """(from, relation, to) between notes that exist."""
        return self._view("graph", self._make_graph)

    def _make_graph(self, unlocked: bool) -> list[tuple[str, str, str]]:
        names, edges = self._view("names", self._make_names, unlocked), []
        for note in self.seen().values():
            for target, relation in note.links:
                exact = next((t for t in (target, target.removesuffix(".md")) if t in self.seen()), None)
                found = [exact] if exact else names.get(key(target.removesuffix(".md")), [])
                if len(found) == 1 and found[0] != note.id:
                    edges.append((note.id, relation, found[0]))
        return sorted(set(edges))

    def retired(self) -> dict[str, str]:
        """Notes that no longer hold, and why. They are kept, and found only when history is asked for."""
        return self._view("retired", self._make_retired)

    def _make_retired(self, unlocked: bool) -> dict[str, str]:
        gone = {note.id: str(state) for note in self.seen().values()
                for state in (note.meta.get("status"), note.meta.get("lifecycle")) if str(state).lower() in RETIRED}
        if not any(relation == "supersedes" for note in self.seen().values() for _, relation in note.links):
            return gone  # spares resolving every link, which most people never need here
        edges = {(a, b) for a, relation, b in self._view("graph", self._make_graph, unlocked)
                 if relation == "supersedes" and not inboxed(a)}  # what nobody reviewed retires nothing
        return gone | {b: f"superseded by {a}" for a, b in edges if (b, a) not in edges and a not in gone}

    # Writing ---------------------------------------------------------------------------------------------------------
    def _evidence(self, kind: str, source: str | None) -> str:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(sorted(KINDS))}")
        if kind in {"user", "decision", "observation"} and not (source or "").strip():
            raise ValueError("Say where this comes from in source (a quote and its date, a file, a URL), "
                             "or use kind=inference if it is your own conclusion")
        if kind in {"user", "decision"} and heard.said(self.home, source) is False:
            kind, source = "inference", f"{source} (the user did not type these words)"
        return f"*{dt.date.today()} · {kind}" + (f" · {' '.join(source.split())}*" if source else "*")

    def add(self, title: str, body: str, kind: str = "inference", source: str | None = None, private: bool = False,
            tags: list[str] | None = None, folder: str = "") -> Note:
        evidence, title = self._evidence(kind, source), " ".join(title.split())
        private = private or self.marked(parse("", self.home.notes, body.strip().encode(errors="replace")))  # pasted with its own marks
        stem = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f#^\[\]]+', " ", title).split()).strip(" .")[:100].strip()
        if not stem:
            raise ValueError("The title has no usable characters")
        if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", stem):  # names Windows keeps for itself
            stem += " note"
        if any(p.startswith(".") for p in Path(folder).parts):
            raise ValueError("The folder must be inside the notes folder")
        path = inside(self.home.notes, self.home.notes / folder / f"{stem}.md")
        place = self.home.notes
        for part in Path(folder).parts:  # 'Projects' goes into 'projects' if that is what is there
            there = [p for p in place.iterdir() if p.is_dir() and key(p.name) == key(part)] if place.exists() else []
            place = next((p for p in there if p.name == part), there[0] if there else place / part)
        path = inside(self.home.notes, place / f"{stem}.md")
        today = dt.date.today().isoformat()
        meta = {"title": title, "created": today, "updated": today}
        meta |= {k: v for k, v in (("private", private), ("tags", tags)) if v}
        text = f"---\n{yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)}---\n# {title}\n\n{body.strip()}\n\n{evidence}\n"
        with self.home.lock():
            if path.parent.exists() and any(key(p.stem) == key(stem) for p in path.parent.iterdir() if p.suffix.lower() == ".md"):
                raise Conflict(f"A note called {stem!r} exists already; read it and update it, or choose another title")
            write(path, text.encode(), new=True)
        return self.all()[path.relative_to(self.home.notes).with_suffix("").as_posix()]

    def update(self, name: str, body: str, mode: str = "append", kind: str = "inference", source: str | None = None,
               expected_revision: str | None = None) -> Note:
        if mode not in {"append", "replace"}:
            raise ValueError("mode must be append or replace")
        if mode == "replace" and not expected_revision:
            raise ValueError("Replacing needs expected_revision; read the note first")
        if not body.strip():
            raise ValueError("body is empty; nothing was changed")
        evidence = self._evidence(kind, source)
        with self.home.lock():
            note = self.find(name)
            if expected_revision and expected_revision != note.revision:
                raise Conflict(f"{note.id} changed since you read it; read it again")
            text = with_meta(note, updated=dt.date.today().isoformat())
            if mode == "replace":
                text = text[:HEAD.match(text).end()] + f"{body.strip()}\n\n{evidence}\n"
            else:
                text = f"{text.rstrip()}\n\n{body.strip()}\n\n{evidence}\n"
            self._save(note, text)
        return self.all()[note.id]

    def _save(self, note: Note, text: str) -> None:
        after = parse("", note.path, text.encode())  # without its folder, which it may leave one day
        if self.marked(parse("", note.path, note.raw)) and not self.marked(after):
            text = with_meta(after, private=True)  # the mark that hid it was in the part that is gone
        write(note.path, text.encode(), expected=note.raw)

    def link(self, name: str, target: str, relation: str = "related") -> Note:
        """Written in one note only; the way back is worked out when reading."""
        if relation not in RELATIONS:
            raise ValueError(f"relation must be one of {', '.join(RELATIONS)}")
        with self.home.lock():
            note, other = self.find(name), self.find(target)
            if note.id == other.id:
                raise ValueError("A note cannot link to itself")
            if (note.id, relation, other.id) not in self.graph():
                links = [*_list(note.meta.get("links")), {"to": other.id, "relation": relation}]
                self._save(note, with_meta(note, links=links))
        return self.all()[note.id]

    def archive(self, name: str) -> Note:
        with self.home.lock():
            note = self.find(name)
            self._save(note, with_meta(note, status="archived"))
        return self.all()[note.id]
