"""Markdown notes. Any folder of .md files works, an Obsidian vault too; reading never changes a file."""
from __future__ import annotations

import contextlib
import datetime as dt
import functools
import json
import os
import re
import time
import unicodedata
from pathlib import Path

from . import __version__, heard
from .search import asked_words
from .store import (
    PRIVATE_NAMES,
    Conflict,
    Home,
    digest,
    inside,
    key,
    markdown,
    no_keys,
    own,
    write,
)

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
TEXT = ("raw", "meta", "body", "head")
KNOWN = ("broken", "links", "revision", "title", "updated", "aliases", "asked", "project", "scoped", "state", "marked")  # asked of every note for every message


class Note:
    """What is known of a note. One that has not changed since an earlier start comes without its text, which is read when somebody needs it.

    id: the path below the notes folder, without .md. links: (target as written, relation).
    head: the lines between ---, where YAML takes "tags: #private" for a comment."""

    def __init__(self, id: str, path: Path, **known):
        self.id, self.path = id, path
        self.__dict__.update(known)

    def __getattr__(self, name: str):
        if name not in TEXT:
            raise AttributeError(name)
        now = parse(self.id, self.path, self.path.read_bytes())
        if now.revision != self.revision:  # it may just have been made private
            raise Conflict(f"{self.id} changed while it was being read; try again")
        self.__dict__.update({part: getattr(now, part) for part in TEXT})
        return self.__dict__[name]

    @functools.cached_property
    def asked(self) -> list[str]:
        value = self.meta.get("asked")
        return [w for w in value if isinstance(w, str)] if isinstance(value, list) else []

    @functools.cached_property
    def title(self) -> str:
        first = re.search(r"^#\s+(.+)$", self.body, re.M)
        return str(self.meta.get("title") or (first and first[1].strip()) or self.path.stem)

    @functools.cached_property
    def updated(self) -> str:
        for name in ("updated", "date", "created"):
            if found := re.match(r"\d{4}-\d\d-\d\d", str(self.meta.get(name) or "")):
                return found[0]
        return dt.date.fromtimestamp(self.path.stat().st_mtime).isoformat()

    @functools.cached_property
    def revision(self) -> str:
        return digest(self.raw)[:16]

    @functools.cached_property
    def aliases(self) -> list[str]:
        return [str(a) for a in _list(self.meta.get("aliases"))]

    @functools.cached_property
    def project(self) -> str:
        return str(self.meta.get("project") or "")

    @functools.cached_property
    def scoped(self) -> bool:
        return bool(self.meta.get("scope"))

    @functools.cached_property
    def state(self) -> str:
        """Why it no longer holds, if it says so itself."""
        return next((str(s) for s in (self.meta.get("lifecycle"), self.meta.get("status")) if str(s).lower() in RETIRED), "")

    @functools.cached_property
    def marked(self) -> bool:
        """Private by what stands in it or by its folder."""
        meta = {str(name).lower(): value for name, value in self.meta.items()}
        marked = (self.broken or MARKED.match(self.head) or MARKED.match(self.body) or str(meta.get("scope")).lower() in PRIVATE_SCOPES
                  or str(meta.get("visibility")).lower() == "private"
                  or any(str(meta.get(name)).lower() in {"true", "yes", "1", "evet"} for name in ("private", "sensitive", "özel", "ozel", "gizli")))
        tags = [tag for name in ("tags", "tag", "etiketler", "etiket") for item in _list(meta.get(name)) for tag in re.split(r"[,\s]+", str(item))]
        names = [*self.id.split("/")[:-1], *(tag.lstrip("#").split("/")[0] for tag in (*tags, *TAG.findall(self.head), *TAG.findall(self.body)))]
        return bool(marked or any(key(name) in PRIVATE_NAMES for name in names))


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
        import yaml
        try:
            if head[1].count("*") > 20 and sum(isinstance(e, yaml.AliasEvent) for e in yaml.parse(head[1], yaml.SafeLoader)) > 20:
                raise ValueError  # a few lines that point at each other can unfold into gigabytes
            meta = yaml.load(head[1], getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
        except (yaml.YAMLError, ValueError):
            meta = None
        if not isinstance(meta, dict):
            meta, broken = {}, True  # we cannot tell whether it was marked private, so it is treated as private
    note = Note(id, path, raw=raw, meta=meta, body=text[head.end():] if head else text.removeprefix("\ufeff"), broken=broken, links=[],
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
    import yaml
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
        kept = self._kept() if self._all is None else {}
        for name, stat in markdown(self.home.notes):
            stamp, known, id = [stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size], self._cache.get(name), name[start:-3].replace(os.sep, "/")
            if not known and id in kept:
                known = kept[id][0], Note(id, Path(name), **kept[id][1])
            try:
                fresh[name] = known if known and known[0] == stamp else (stamp, parse(id, Path(name), Path(name).read_bytes()))
            except OSError:
                continue
        if self._all is None or rules != self._rules or len(fresh) != len(self._cache) or any(self._cache.get(n) is not v for n, v in fresh.items()):
            self._cache, self._rules = fresh, rules
            self._all = {note.id: note for _, note in sorted(fresh.values(), key=lambda v: v[1].id)}
            self._derived: dict = {}
            self._keep({note.id: [stamp, {name: getattr(note, name) for name in KNOWN}] for stamp, note in fresh.values()
                        if time.time() - stamp[2] / 1e9 > 2}, kept)  # a file may change twice within one tick of its clock
        return self._all

    def _kept(self) -> dict:
        """What an earlier start knew of the notes, so that not every message has to read them all."""
        try:
            return dict(json.loads(own(self.home, "notes.json", __version__).read_text("utf-8"))["notes"])  # another version may see marks of privacy that this one does not
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _keep(self, notes: dict, kept: dict) -> None:
        if notes != kept:
            with contextlib.suppress(OSError):  # a help, nothing that may fail
                write(own(self.home, "notes.json", __version__), json.dumps({"notes": notes}, ensure_ascii=False).encode(), safe=False)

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
        return note.marked or key(self._rules) == "private" and not note.scoped or self.home.hides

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
            for name in {key(note.id), key(note.path.stem), key(note.title), *map(key, note.aliases)}:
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
        names, edges, everything = self._view("names", self._make_names, unlocked), [], self.seen(unlocked)
        for note in everything.values():
            for target, relation in note.links:
                exact = next((t for t in (target, target.removesuffix(".md")) if t in everything), None)
                found = [exact] if exact else names.get(key(target.removesuffix(".md")), [])
                if len(found) == 1 and found[0] != note.id:
                    edges.append((note.id, relation, found[0]))
        return sorted(set(edges))

    def retired(self) -> dict[str, str]:
        """Notes that no longer hold, and why. They are kept, and found only when history is asked for."""
        return self._view("retired", self._make_retired)

    def _make_retired(self, unlocked: bool) -> dict[str, str]:
        gone = {note.id: note.state for note in self.seen().values() if note.state}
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
            tags: list[str] | None = None, folder: str = "", asked: list[str] | None = None) -> Note:
        no_keys(title, body, source, folder, *(asked or []), *(tags or []))
        evidence, title = self._evidence(kind, source), " ".join(title.split())
        private = private or parse("", self.home.notes, body.strip().encode(errors="replace")).marked  # pasted with its own marks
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
        meta |= {k: v for k, v in (("private", private), ("tags", tags), ("asked", asked_words(asked))) if v}
        import yaml
        text = f"---\n{yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)}---\n# {title}\n\n{body.strip()}\n\n{evidence}\n"
        with self.home.lock():
            if path.parent.exists() and any(key(p.stem) == key(stem) for p in path.parent.iterdir() if p.suffix.lower() == ".md"):
                raise Conflict(f"A note called {stem!r} exists already; read it and update it, or choose another title")
            write(path, text.encode(), new=True)
        return self.all()[path.relative_to(self.home.notes).with_suffix("").as_posix()]

    def update(self, name: str, body: str, mode: str = "append", kind: str = "inference", source: str | None = None,
               expected_revision: str | None = None, asked: list[str] | None = None) -> Note:
        if mode not in {"append", "replace"}:
            raise ValueError("mode must be append or replace")
        if mode == "replace" and not expected_revision:
            raise ValueError("Replacing needs expected_revision; read the note first")
        if not body.strip():
            raise ValueError("body is empty; nothing was changed")
        no_keys(body, source, *(asked or []))
        evidence = self._evidence(kind, source)
        with self.home.lock():
            note = self.find(name)
            if expected_revision and expected_revision != note.revision:
                raise Conflict(f"{note.id} changed since you read it; read it again")
            words = asked_words([*(asked or []), *note.asked])  # when there are too many, the new ones know better
            text = with_meta(note, updated=dt.date.today().isoformat(), **({"asked": words} if words != note.asked else {}))
            if mode == "replace":
                text = text[:HEAD.match(text).end()] + f"{body.strip()}\n\n{evidence}\n"
            else:
                text = f"{text.rstrip()}\n\n{body.strip()}\n\n{evidence}\n"
            self._save(note, text)
        return self.all()[note.id]

    def _save(self, note: Note, text: str) -> None:
        after = parse("", note.path, text.encode())  # without its folder, which it may leave one day
        if parse("", note.path, note.raw).marked and not after.marked:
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
