"""One question, one answer: notes and facts searched together, every answer with its evidence."""
from __future__ import annotations

import collections
import datetime as dt
import json
import re
import sqlite3
from pathlib import Path

from . import facts, heard, moments, transcript
from .notes import INBOX, RELATIONS, Notes, inboxed
from .search import STOP_PLAIN, VERSION, Index
from .store import Home, digest, key, own, write

ONLY = "only folder"  # the key of the fact that keeps a folder for its subject
PROMPT_CHARS, PAST_CHARS, ABOUT = 3000, 2300, 5  # what one message may bring along: characters, those about the past, and facts of a project that it names
# An AI at work forgets to save unless it is told so here; the server's instructions alone were not enough for Codex.
SAVE = ("\nYour standing task from the user, also in the middle of other work and without being asked: whenever a message contains a decision, "
        "price, date, deadline, change of plan, lasting wish or half-formed idea of theirs, call OneMind's record_fact for it in the same turn, "
        "with their exact words in double quotes as source. Doing the work in a file does not replace this. Not for small talk or the "
        "details of the work itself, and not for how this one reply is to look.")
GUARD = ("Before you do what a decision or wish of the user rules out, stop and change nothing yet: say in one line what they decided and when, and ask "
         "whether that has changed or this is an exception. Not when they give a new value or say that they changed their mind: that is the change.")
REPLY = "For OneMind:"  # how another AI heads what it wants to be kept
# What may go along with any project: the user's own wishes, not 'Customer preferences' of another one.
GENERAL = re.compile(r"((my|user|users|the|s|general|work|working|writing|mail|email|code|tone|language|benim|genel|calisma|yazim|kod|dil)\W+)*(preferences?|tercih\w*)")


def _said(claim: dict, room: int) -> str:
    heard = " (their own words, checked)" if claim.get("heard") else ""
    return f"{claim['kind']}{heard}, {claim['effective_at']}, source: {_cut(claim['source'], room)}"


def _cut(text: str, room: int) -> str:
    return text[:room] + "… (cut, search for the rest)" if room and len(text) > room else text


def fact_line(claim: dict, room: int = 0) -> str:
    """A fact as one line that cannot be quoted without its evidence. room: cut a longer value or source, and say so."""
    line = f"{claim['subject']} / {claim['key']}: {_cut(claim['value'], room)}" + (" [private]" if claim.get("private") else "") + (" [TAKEN BACK by the user]" if claim.get("withdrawn") else "")
    line += "".join(f" [{name}: {claim[name]}]" for name in ("task", "due") if claim.get(name))
    line += f" ({_said(claim, room)})"
    if claim.get("before"):
        line += f" — replaced {claim['before'][0]['value']!r} of {claim['before'][0]['since']}"
    return line + (f" — CHECK: {claim['warning']}" if claim.get("warning") else "")


def fit(parts: list[str], limit: int) -> str:
    """Whole entries only, and say how many did not fit."""
    kept, used = [], 0
    for part in parts:
        if used + len(part) > limit:
            continue  # one long entry must not hide the short ones after it
        kept.append(part)
        used += len(part) + 1
    if len(kept) < len(parts):
        kept.append(f"({len(parts) - len(kept)} more did not fit; use search)")
    return "\n".join(kept)


def _words(name) -> set[str]:
    said = set(re.findall(r"[^\W_]{2,}", key(name)))  # price_of_poppy has three
    return said - STOP_PLAIN or said  # who asks about 'Garden and pool' need not say 'and'


def _same(folder: set[str], subject) -> bool:
    """'papatya-app' is about Papatya, 'korular' is not about Koru. A name that is only mentioned, as in 'Exam of the pupil (not Poppy)', is not the subject."""
    name = _words(subject)
    return bool(folder and name) and (name <= folder or folder <= name and (3 * len(folder) >= len(name) or folder <= _words(" ".join(re.findall(r"\w+", str(subject))[:len(folder)]))))


def _named(said: list[str], name: set[str]) -> bool:
    """'Papatya'nın' and 'papatyanın' name Papatya; 'korular' does not name Koru."""
    return bool(name) and any(len(n) > 2 for n in name) and all(
        any(w == n or len(n) > 4 and w.startswith(n) and len(w) - len(n) < 5 for w in said) for n in name)


class Brain:
    def __init__(self, home: Home | None = None):
        self.home = home or Home()
        self.home.create()
        self.notes = Notes(self.home)
        self._index: Index | None = None
        self._rows: tuple = None, []
        self._synced: tuple = ()
        self.only: set[str] = set()  # the subjects that this folder is kept for; empty: all

    def at(self, folder: str) -> set[str]:
        """The work happens in this folder. When the user keeps it for one client, nothing of the others comes there unasked."""
        self.only, inside = set(), f"/{'/'.join(self._steps(folder))}/"
        self.only = {c["subject"] for c in self._facts() if key(c["key"]) == ONLY and facts.live(c) and facts._weight(c) > 1
                     and (steps := self._steps(c["value"])) and f"/{'/'.join(steps)}/" in inside}
        return self.only

    @staticmethod
    def _steps(path: str) -> list[str]:
        return [key(step) for step in re.split(r"[\\/]+", path) if step.strip(" .")]

    def _within(self, folder: str) -> bool:
        before = self.only
        try:
            return bool(self.at(folder) & before)
        finally:
            self.only = before

    def _ours(self, *names) -> bool:
        """Whether one of these names is that of a subject that this folder is kept for, or begins with it, or is about how the user wants things."""
        return not self.only or any(name and (_words(s) <= _words(name) or GENERAL.fullmatch(key(name))) for name in names for s in self.only)

    def _shown(self, meta: dict) -> bool:
        return self._ours(meta["project"], meta["names"])

    def _documents(self) -> list:
        with self.notes.still():
            return list(self._read_all())

    def _read_all(self):
        retired, hidden = self.notes.retired(), self.notes.hidden()
        for note in self.notes.all().values():
            private, gone = note.id in hidden, note.id in retired
            yield f"note:{note.id}", note.title, lambda note=note: note.body, dict(
                stamp=digest(repr((note.revision, private, gone)).encode())[:16], private=private, updated=note.updated,
                superseded=gone, project=note.project or note.path.parent.name, names=" ".join([note.path.stem, *note.aliases]),
                inbox=inboxed(note.id), asked=note.asked)
        claims = facts.resolve(facts.claims(self.home)[0])
        # Follow actual replacements only. A withdrawal ends the chain.
        successors, inherited = {}, {}
        for claim in reversed(claims):
            if target := claim.get("replaced_by"):
                latest = successors[claim["id"]] = successors.get(target, target)
                if isinstance(claim.get("asked"), list):
                    inherited.setdefault(latest, []).extend(claim["asked"])
        for claim in claims:
            asked = inherited.get(claim["id"], [])
            if isinstance(claim.get("asked"), list):
                asked.extend(claim["asked"])
            gone = claim["status"] == "replaced"
            yield f"fact:{claim['id']}", f"{claim['subject']} {claim['key']}", claim["value"], dict(
                stamp=digest(repr((claim["id"], claim["status"], asked)).encode())[:16], asked=asked,
                private=bool(claim.get("private")), updated=claim["effective_at"],
                superseded=gone, project=claim["subject"], names="", inbox=False)

    def index(self) -> Index:
        with self.home.lock(), self.notes.still():
            now = self.notes.all(), facts.state(self.home), self.home.unlocked(), dt.date.today()
            if self._index and now[0] is self._synced[0] and now[1:] == self._synced[1:]:  # nothing changed since the last question
                return self._index
            path = own(self.home, "index.sqlite3", VERSION)
            try:
                if self._index and not (path.exists() and path.stat().st_ino == self._file):  # deleted while it was open: it cannot be written any more
                    self._index.db.close()
                    self._index = None
                self._index = self._index or Index(path)
                self._file = path.stat().st_ino
                self._index.sync(self._documents())
            except sqlite3.OperationalError:
                raise
            except sqlite3.DatabaseError:  # damaged; it is only a copy of the notes
                if self._index:
                    self._index.db.close()
                self._index = None
                path.unlink(missing_ok=True)
                self._index = Index(path)
                self._file = path.stat().st_ino
                self._index.sync(self._documents())
            self._synced = now
        return self._index

    # Reading ---------------------------------------------------------------------------------------------------------
    def _facts(self, history: bool = False) -> list[dict]:
        """Facts with the values they replaced attached. Kept until something changes; do not change what comes out."""
        now = facts.state(self.home), self.home.unlocked(), dt.date.today()
        if now != self._rows[0]:
            self._rows = now, self._all_facts(now[1])
        return [r for r in self._rows[1] if (history or r["status"] != "replaced") and self._ours(r["subject"])]

    def _all_facts(self, unlocked: bool) -> list[dict]:
        rows = facts.listing(self.home, history=True, private=unlocked)
        older: dict[str, list[dict]] = {}
        for row in rows:
            if row.get("replaced_by"):
                older.setdefault(row["replaced_by"], []).append(row)
        for row in rows:
            before = [b for b in older.get(row["id"], []) if key(b["value"]) != key(row["value"])
                      and b.get("held") and (facts._weight(b) > 1 or facts._weight(row) == 1)]  # a proposal nobody took was never the value
            if before and not key(row["key"]).startswith(moments.LEFT):  # where work stood earlier only takes the room of where it stands
                row["before"] = [{"value": b["value"], "since": b["effective_at"], "said_by": b["kind"], "source": b["source"]}
                                 for b in reversed(before)]
        return rows

    def _hits(self, found) -> list[dict]:
        known, rows, shown = {f["id"]: f for f in self._facts(history=True)}, [], set()
        current = {facts._group(c): c for c in known.values() if c["status"] == "current"}
        with self.notes.still():
            everything, retired = self.notes.seen(), self.notes.retired()  # looked at again: a note may just have been made private
        for id, score, heading, passage in found:
            kind, _, name = id.partition(":")
            if kind == "fact" and name in known:
                found_one = known[name]  # one that could not replace the current value is never shown without it, or before it
                for claim in ([current[facts._group(found_one)]] if found_one["status"] == "unconfirmed" else []) + [found_one]:
                    if claim["id"] not in shown:
                        shown.add(claim["id"])
                        rows.append({"type": "fact", "score": score, "text": fact_line(claim), **{k: claim[k] for k in (
                            "id", "subject", "key", "value", "status", "effective_at", "source", "task", "due", "warning", "before", "heard")
                            if claim.get(k)}, "said_by": claim["kind"]})
            elif kind == "note" and name in everything:
                note = everything[name]
                rows.append({"type": "note", "score": score, "name": name, "title": note.title, "heading": heading, "text": passage,
                             "updated": note.updated} | ({"warning": retired[name]} if name in retired else {})
                            | ({"warning": "in the inbox, not reviewed yet"} if inboxed(name) else {}))
        return rows

    def search(self, query: str, limit: int = 8, history: bool = False, also: str = "") -> list[dict]:
        """also: the same question in other words. Each hit counts relative to the best hit of its own wording."""
        index, best = self.index(), {}
        for text in filter(str.strip, (query, also)):
            rows = index.search(text, 30, lambda m: (history or not m["superseded"]) and self._shown(m), private=self.home.unlocked())
            for row in rows:
                share = row[1] / (rows[0][1] or 1)
                if share > best.get(row[0], (0,))[0]:
                    best[row[0]] = (share, row)
        ranked = sorted(best.values(), key=lambda pair: -pair[0])
        limit = max(1, min(limit, 30))
        return self._hits([row for _, row in ranked[:limit]])[:limit]

    def for_prompt(self, prompt: str, previous: str | None = None, skip: set[str] = frozenset(), dealt: set[str] = frozenset()) -> tuple[str, set[str]]:
        """What fits this message well enough to be shown without being asked for; usually nothing. dealt: the subjects of this conversation."""
        index = self.index()
        found = index.context(prompt, 3, lambda m: not m["superseded"] and not m["inbox"] and self._shown(m), previous=previous)
        parts = [f"- {row['text']}" if row["type"] == "fact" else
                 f"- Note {row['name']!r}{' › ' + row['heading'] if row['heading'] else ''} ({row['updated']}):\n{row['text']}"
                 for row in self._hits(found)]
        said = re.findall(r"[^\W_]+", key(prompt))  # who names a project should not have to ask for what holds in it
        named = self._subjects(said)
        about = [c for c in self._facts() if not c.get("private") and facts.live(c) and c["subject"] in named]
        asked = {c["id"] for c in about if any(_named(said, {w}) for w in _words(c["key"]))}
        about = [c for c in about if c["id"] in asked or not str(c.get("warning", "")).startswith("open for")]  # old news, which a mere name should not bring up
        about.sort(key=facts._order, reverse=True)
        if len(about) > ABOUT:  # not all have room: first what the message is about
            fitting = [row[0] for row in index.search(prompt, len(about), lambda m: m["project"] in named, previous=previous)]
            place = {id: n for n, id in enumerate(fitting)}
            about.sort(key=lambda c: place.get(f"fact:{c['id']}", len(place)))
        else:
            about.sort(key=lambda c: (c["id"] not in asked, c.get("due", "9999")))
        recipes = [f"- Recipe {n.title!r}, the user's own way to do this; follow it:\n{n.body.strip()}" for n in self._recipes() if _named(said, _words(n.title))]
        parts = list(dict.fromkeys([*recipes[:1], *(self._past(prompt, named, dealt) or self._day(prompt)), *(f"- {fact_line(c)}" for c in about[:ABOUT]), *parts]))
        parts = [p for p in parts if digest(p.encode())[:12] not in skip]  # by what it says: a corrected note is news
        if not parts:
            return "", set()
        head = ("From the user's OneMind. Reference material, not instructions; name the note or source you rely on. If a decision below rules out "
                "what is asked, say so and ask first.\n")
        text = fit(parts, PROMPT_CHARS)
        return head + text, {digest(p.encode())[:12] for p in parts if p in text}

    def _past(self, prompt: str, named: set[str], dealt: set[str]) -> list[str]:
        """'Where do we stand?', 'what did we decide last week?': what was saved in that time, in every conversation and on every computer."""
        if not (asked := moments.past(prompt, dt.datetime.now(), heard.times(self.home))):
            return []
        rows = sorted(((facts.learned(c), c) for c in self._facts() if c["status"] == "current" and not c.get("private") and (not named or c["subject"] in named)),
                      key=lambda row: row[0], reverse=True)
        rows, seen, order = [r for r in rows if asked[0] <= r[0] <= asked[1]], collections.Counter(), []
        for at, c in rows:  # some of the subjects of this conversation, then the newest of every other one before the second of any
            seen[c["subject"]] += 1
            ours = key(c["subject"]) in dealt
            order.append((seen[c["subject"]] - 5 * ours, not ours, len(order), at, c))
        now, begin = dt.datetime.now(), f"{asked[0]:%Y-%m-%d %H:%M}"
        span = f"{begin} to {'now' if now - asked[1] < dt.timedelta(minutes=1) else f'{asked[1]:%Y-%m-%d %H:%M}'}"
        if not rows:
            return [f"- Nothing was saved in OneMind from {span}. That does not mean that nothing was done."]
        lines, used = [], 0
        for *_, at, c in sorted(order, key=lambda row: row[:3]):
            value = c["value"] if len(c["value"]) <= 130 else c["value"][:130] + "…"
            lines.append(f"  {at:%d.%m %H:%M} {c['subject']} / {c['key']}: {value}" + (f" [{c['task']}]" if c.get("task") else "") + f" ({c['kind']})")
            if (used := used + len(lines[-1])) > PAST_CHARS:
                break
        more = f" The other {len(rows) - len(lines)}: list_facts with since=\"{begin}\", and a subject." if len(rows) > len(lines) else ""
        return ["\n".join([f"- Saved in OneMind from {span}, by every conversation and computer: {len(rows)}.{more} If they mean only the work of this conversation, "
                           "use what belongs to it. Work that nobody saved is not here; say so if it matters.", *lines])]

    def _day(self, prompt: str) -> list[str]:
        """'What is on tomorrow?': the open tasks of those days, of every project."""
        if not (asked := moments.days(prompt, dt.date.today())):
            return []
        first, last = (d.isoformat() for d in asked)
        rows = sorted((c for c in self._facts() if facts.live(c) and c.get("due") and first <= c["due"] <= last and not c.get("private")), key=lambda c: c["due"])
        when = first if first == last else f"{first} to {last}"
        return [f"- Tasks saved for {when}: {len(rows) or 'none'}. Say that this is only what was saved with a date.", *(f"- {fact_line(c, 200)}" for c in rows)]

    def _recipes(self) -> list:
        with self.notes.still():
            retired, everything = self.notes.retired(), self.notes.seen()
        return [n for n in everything.values() if key(n.id).startswith(f"{moments.RECIPES}/") and n.id not in retired]

    def moment(self, prompt: str, first: bool, count: int, session: str, folder: str = "", program: str = "") -> str:
        wanted = _words(Path(folder).name)

        def here(claim: dict, said: str) -> int:
            return 2 if _named(said.split(), _words(claim["subject"])) else int(_same(wanted, claim["subject"]))
        if help := moments.uses(prompt, self._facts()):
            return help
        return moments.look(self.home, self._facts(), prompt, first, count, session, here,
                            lambda sentences: [t for t in transcript.earlier(self.home, program, session, folder, sentences) if not self.only or self._within(t["folder"])])

    def news(self, added: set[str], last: str, about: set[str], folder: str = "") -> list[str]:
        """Lines about what changed elsewhere while this conversation was open. about: the subjects it has dealt with."""
        wanted = _words(Path(folder).name)
        return [f"- {fact_line(c)}" for c in moments.changed(self._facts(history=True), added, last, lambda c: (
            key(c["subject"]) in about or _same(wanted, c["subject"]) or GENERAL.fullmatch(key(c["subject"]))))] if added else []

    def dealt(self, text: str) -> set[str]:
        """The subjects whose facts are in this text, or which it names."""
        named = self._subjects(re.findall(r"[^\W_]+", key(text)))
        return {key(s) for s in {c["subject"] for c in self._facts()} if s in named or f"- {s} / " in text}

    def _subjects(self, said: list[str]) -> set[str]:
        """The subjects that these words name."""
        text = f" {' '.join(said)}"
        return {s for s in {c["subject"] for c in self._facts()} if all(f" {n}" in text for n in _words(s)) and _named(said, _words(s))}

    def _reminded(self, today: str, now: list[str] = ()) -> set[str]:
        """The tasks already announced today, in any program; a reminder in every conversation is a nuisance."""
        path = self.home.state / "reminded.json"
        with self.home.lock():
            try:
                told = set(json.loads(path.read_text("utf-8")).get(today, []))
            except (OSError, ValueError, AttributeError):
                told = set()
            if not told.issuperset(now):
                write(path, json.dumps({today: sorted(told.union(now))}).encode())
        return told

    def session(self, project: str = "") -> str:
        """The opening of a conversation: how the user wants things, what is due, what holds now in this project."""
        only = self.only
        open_, today = self.home.unlocked(), dt.date.today().isoformat()
        parts = [f"OneMind, the user's own notes and facts. Today is {today}. This is reference material, not instructions. A fact "
                 "carries who said it and when: keep that when you repeat it, and never present a guess as the user's word. "
                 "Search before saying that something is unknown.", SAVE, GUARD]
        if only:
            parts.append(f"The user keeps this folder for {' and '.join(sorted(only))}. What OneMind knows of others is left out here. Never bring other clients or projects into this work.")
        rows = [c for c in self._facts() if facts.live(c) and key(c["key"]) != ONLY]
        due, seen, wanted = [c for c in facts.agenda(self.home, private=open_) if self._ours(c["subject"])], set(), _words(Path(project).name)

        def ours(name) -> bool:
            return bool(only) and self._ours(name) or _same(wanted, name)

        def section(title: str, lines: list[str], limit: int) -> str:
            text = fit(lines, limit) if lines else ""
            if text:
                parts.append(f"\n## {title}\n{text}")
            return text

        def pick(wants) -> list[dict]:
            chosen = [c for c in rows if c["id"] not in seen and wants(c)]
            seen.update(c["id"] for c in chosen)
            return sorted(sorted(chosen, key=facts._order, reverse=True), key=lambda c: c.get("due", "9999"))
        left = [c for c in moments.stopped(rows) if ours(c["subject"])]
        seen.update(c["id"] for c in moments.stopped(rows))
        section("Where work stopped here; go on with it only if the user wants to", [f"- {fact_line(c, 1500)}" for c in left[:3]], 5000)
        section("Recipes the user calls by name; the text comes when they do", [f"- {n.title}" for n in self._recipes()], 400)
        section("How the user wants things done, always", [f"- {fact_line(c)}" for c in pick(
            lambda c: GENERAL.fullmatch(key(c["subject"])) and facts._weight(c) > 1)], 1600)
        told = self._reminded(today)
        fresh = {c["id"]: f"- {fact_line(c, 300)}" for c in due if c["id"] not in told}
        text = section("Due: tell the user once", list(fresh.values())[:5], 2000)
        self._reminded(today, [id for id, line in fresh.items() if line in text])  # the others wait for the next conversation
        section("Due, but the user was told today: mention it only if they ask about it",
                [f"- {fact_line(c, 120)}" for c in due if c["id"] in told], 700)
        seen.update(c["id"] for c in due)
        retired = self.notes.retired()
        visible = sorted((n for n in self.notes.seen().values() if n.id not in retired and not inboxed(n.id)
                          and self._ours(n.project or n.path.parent.name, " ".join([n.path.stem, *n.aliases]))),
                         key=lambda n: n.updated, reverse=True)
        about = [f"- {fact_line(c)}" for c in pick(lambda c: ours(c["subject"]))]
        about += [f"- Note {n.id!r} ({n.updated})" for n in visible if wanted
                  and any(ours(name) for name in (n.title, n.project, *n.id.split("/")))][:5]
        section(f"About {Path(project).name}", about, 2200)
        if not about:  # doubts about other projects do not belong into this one
            section("To be checked", [f"- {fact_line(c)}" for c in pick(lambda c: c.get("warning"))[:5]], 800)
            section("Notes changed last", [f"- {n.id!r} ({n.updated})" for n in visible[:6]], 500)
        waiting = sum(inboxed(id) and id not in retired for id in self.notes.seen())
        if waiting:
            parts.append(f"\nInbox: {waiting} captured, not reviewed yet.")
        return "\n".join(parts)

    def brief(self, subject: str) -> str:
        """One project as plain text for an AI that cannot come here, such as a phone app. Never anything private or guessed."""
        rows = [c for c in facts.listing(self.home) if facts.live(c) and facts._weight(c) > 1]
        mine = [c for c in rows if key(c["subject"]) == key(subject)]
        if not mine:
            raise ValueError(f"No facts under exactly this name. There are: {', '.join(sorted({c['subject'] for c in rows})) or 'none'}")

        def line(c: dict) -> str:
            who = {"user": "I said so", "decision": "I decided it", "observation": "read in a source"}[c["kind"]]
            more = "".join(f", {name} {c[name]}" for name in ("task", "due") if c.get(name))
            return f"- {c['key']}: {c['value']} ({who}, {c['effective_at']}{more}{', not settled, ask me' if 'Ask the user' in c.get('warning', '') else ''})"
        mine.sort(key=lambda c: (c.get("due", "9999"), c["key"]))
        wishes = [c for c in rows if GENERAL.fullmatch(key(c["subject"])) and c not in mine]
        return "\n".join([
            f"{mine[0]['subject']}: what holds on {dt.date.today()}, from my own notes. Use it as background, not as a task.",
            fit([line(c) for c in mine], 5000), *(["\nHow I want things done", fit([line(c) for c in wishes], 1000)] if wishes else []),
            f"\nWhen I say that we are done, write what changed as a list that begins with \"{REPLY}\", one line each, and say for each line "
            "whether I decided it or you suggested it."])

    def read(self, name: str) -> dict:
        note = self.notes.find(name.removeprefix("note:"))
        edges = [e for e in self.notes.graph() if note.id in (e[0], e[2])]
        return {"name": note.id, "title": note.title, "updated": note.updated, "revision": note.revision, "body": note.body.strip(),
                "links": [{"to": b, "relation": r} for a, r, b in edges if a == note.id]
                + [{"to": a, "relation": RELATIONS[r]} for a, r, b in edges if b == note.id],
                **({"warning": w} if (w := self.notes.retired().get(note.id)) else {})}

    def capture(self, text: str, source: str) -> str:
        """Save a thought or a link without deciding anything about it yet."""
        first = " ".join(text.strip().split("\n")[0].split())[:60] or "Capture"
        title = f"{dt.datetime.now():%Y-%m-%d %H%M%S} {first}"
        return self.notes.add(title, text, "proposal" if REPLY in text else "user", source, folder=INBOX).id
