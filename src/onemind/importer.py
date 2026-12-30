"""What other programs know. Conversations exported from ChatGPT or Claude become history: found only when history is asked for.
What Claude Code and Codex wrote down for themselves becomes notes that every program finds."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import zipfile
from pathlib import Path

import yaml

from .notes import Notes, parse
from .store import Home, digest, inside, markdown, masked, write


def _time(value) -> dt.datetime:
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _chatgpt(item: dict) -> list[tuple[str, str]]:
    """The branch the user ended on; edited and regenerated messages beside it are left out."""
    nodes, at, turns, seen = item["mapping"], item.get("current_node"), [], set()
    while at in nodes and at not in seen:
        seen.add(at)
        message = nodes[at].get("message") or {}
        role = (message.get("author") or {}).get("role")
        text = "\n".join(p for p in (message.get("content") or {}).get("parts") or [] if isinstance(p, str)).strip()
        if role in {"user", "assistant"} and text:
            turns.append(("User" if role == "user" else "ChatGPT", text))
        at = nodes[at].get("parent")
    return turns[::-1]


def _claude(item: dict) -> list[tuple[str, str]]:
    def text(message):
        blocks = [b.get("text") or "" for b in message.get("content") or [] if isinstance(b, dict) and b.get("type") == "text"]
        return ("\n".join(blocks) or message.get("text") or "").strip()
    return [("User" if m.get("sender") == "human" else "Claude", text(m)) for m in item["chat_messages"] if text(m)]


def _load(path: Path) -> list:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if re.fullmatch(r"(.*/)?conversations(-\d+)?\.json", n)]
            if not names:
                raise ValueError("There is no conversations.json in this archive")
            return [item for name in sorted(names) for item in json.loads(archive.read(name))]
    return json.loads(path.read_text("utf-8"))


def run(home: Home, path: Path) -> str:
    items, new, known, grown, failed = _load(path), 0, 0, 0, 0
    if not isinstance(items, list):
        raise ValueError("This is not an export of conversations from ChatGPT or Claude")
    home.create()
    notes = Notes(home).all().values()
    if len(notes) < len(list(markdown(home.notes, strict=True))):  # it may be a conversation that was made private
        raise ValueError("Some notes cannot be read, so it is unknown which conversations are there already; nothing was imported")
    # From the text, not the settings: also where the user moved it, or wrote something above it.
    there = {id.decode(): note.raw.replace(b"\r\n", b"\n") for note in notes for id in re.findall(rb"(?m)^conversation: *'?(\w+)", note.raw)}
    for item in items:
        try:
            service, turns = ("ChatGPT", _chatgpt(item)) if "mapping" in item else ("Claude", _claude(item))
            when = _time(item.get("create_time") or item.get("created_at"))
            title = " ".join(str(item.get("title") or item.get("name") or "Conversation").split())
            id = re.sub(r"\W", "", str(item.get("conversation_id") or item.get("id") or item.get("uuid")))
        except (KeyError, TypeError, ValueError, AttributeError):
            failed += 1
            continue
        if not turns:
            continue
        stem = " ".join(re.sub(r"[^\w\s-]", " ", title).split())[:60].strip()
        id = id if id != "None" else digest(json.dumps(item, sort_keys=True).encode(errors="replace"))
        file = inside(home.notes, home.notes / "imported" / service / f"{when:%Y-%m-%d} {stem} {id[:12]}.md")
        if id in there or file.exists():
            known += 1
            grown += turns[-1][1].encode(errors="replace") not in there.get(id, b"")
            continue
        meta = {"title": title, "created": f"{when:%Y-%m-%d}", "status": "historical", "source": f"{service} export", "conversation": id}
        body = masked("\n\n".join(f"## {who}\n\n{text}" for who, text in turns))
        write(file, f"---\n{yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)}---\n{body}\n".encode(errors="replace"), new=True)
        there[id] = body.encode(errors="replace")
        new += 1
    return (f"{new} conversations saved in {home.notes / 'imported'}, {known} were there already, {failed} could not be read.\n"
            + (f"{grown} of those that were there have changed since; their notes were left as they are. Delete such a note to get it anew.\n" if grown else "") +
            "The AI sees them when it searches with history. Move private ones into a folder called private.")


def _own() -> tuple[list[tuple[str, str, str, str, str]], int]:
    """(program, name, title, text, day) of what Claude Code and Codex keep about the user on this computer, and how many files lie only in a cloud."""
    found, away = [], 0
    claude, codex = (Path(os.environ.get(name) or Path.home() / usual) for name, usual in (("CLAUDE_CONFIG_DIR", ".claude"), ("CODEX_HOME", ".codex")))
    for path in [*sorted(claude.glob("projects/*/memory/*.md")), codex / "memories/MEMORY.md"]:
        try:
            stat = path.stat()
            if getattr(stat, "st_flags", 0) & 0x40000000:  # macOS: reading it would wait for the download
                away += 1
                continue
            raw, day = path.read_bytes(), dt.date.fromtimestamp(stat.st_mtime).isoformat()
        except OSError:
            continue
        if path.parent.parent == codex:
            for part in re.split(r"(?m)^(?=# )", raw.decode("utf-8", "replace").replace("\r\n", "\n")):
                title, _, text = part.partition("\n")
                if title.startswith("# ") and text.strip():
                    found.append(("Codex", title[2:].strip(), title[2:].removeprefix("Task Group:").strip(), text.strip(), day))
        elif path.name != "MEMORY.md":  # that is only their list
            note = parse("", path, raw)
            if note.body.strip() and not note.marked:  # what is private or cannot be read stays where it is
                title = str(note.meta.get("name") or path.stem).replace("-", " ").replace("_", " ")
                about = str(note.meta.get("description") or "").strip()
                found.append(("Claude Code", f"{path.parent.parent.name}/{path.stem}", title, f"{about}\n\n{note.body.strip()}".strip(), day))
    return found, away


def programs(home: Home, agree=input) -> str:
    """A memory that is not empty on its first day."""
    home.create()
    notes = Notes(home).all().values()
    if len(notes) < len(list(markdown(home.notes, strict=True))):
        raise ValueError("Some notes cannot be read, so it is unknown what is there already; nothing was imported")

    def plain(text: str) -> str:
        return " ".join(text.split())
    there = "\n".join(plain(note.raw.decode("utf-8", "replace")) for note in notes)
    found, away = _own()
    new = []
    for program, name, title, text, day in found:
        id, text = digest(f"{program} {name}".encode())[:16], masked(text)
        if f"memory: {id}" not in there and plain(text.split("\n\n", 1)[-1])[:2000] not in there:  # also one that was copied here by hand
            new.append((program, id, title, text, day))
    left = f" {away} files lie only in a cloud and were left out." if away else ""
    if not new:
        return f"Nothing new: {len(found)} memories of Claude Code and Codex are here already.{left}"
    count = ", ".join(f"{n} of {program}" for program in ("Claude Code", "Codex") if (n := sum(row[0] == program for row in new)))
    if agree(f"Bring in what your programs wrote down for themselves ({count})? Every AI that you connected can read it then. Private things are not recognised. "
             "[y/N] ").strip().lower()[:1] not in ("y", "e"):  # yes, evet
        return "Nothing was changed."
    for program, id, title, text, day in new:
        stem = " ".join(re.sub(r"[^\w\s-]", " ", title).split())[:60].strip()
        meta = {"title": title, "created": day, "updated": day, "memory": id}
        write(inside(home.notes, home.notes / "imported" / program / f"{stem} {id[:8]}.md"),
              f"---\n{yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)}---\n# {title}\n\n{text}\n\n*{day} · inference · {program}'s own memory*\n".encode(errors="replace"), new=True)
    return f"{len(new)} notes saved in {home.notes / 'imported'}. They count as what an AI wrote, not as your word. Delete the folder to undo it.{left}"
