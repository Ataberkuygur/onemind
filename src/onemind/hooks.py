"""Hooks of Claude Code and Codex, which speak the same language: open every conversation with what matters, and stay silent unless a message needs a note.

A hook must never stand in the way: it always exits with 0, and only the opening of a conversation tells of an error.
"""
from __future__ import annotations

import json
import re
import sys

from . import facts, heard, moments, talks, transcript
from .brain import Brain
from .store import Home, digest, masked, soon, write

HOOKED = ("claude-code", "codex")
NEWS = ("Changed in OneMind by another conversation, program or computer while this one was open. What you knew before is out of date: go by the new "
        "value (one marked CHECK: tell the user, they decide), and if something that you made here still has the old one, say so in one line. If you recorded it yourself, ignore this.\n")
SESSIONS = 200  # conversations remembered, for follow-up questions and to avoid sending a note twice


def answer(brain: Brain, event: dict, program: str = "claude-code") -> str:
    opening, id = event.get("hook_event_name") == "SessionStart", str(event.get("session_id") or "")
    prompt = "" if opening else masked(str(event.get("prompt") or "")).strip()
    brain.home.used(f"{program}.hook")
    soon(brain.home, 60)  # what another computer saved is here before the next message
    if not opening:
        if not prompt or re.match(r"<[a-z]+([-_][a-z]+)+[\s>]", prompt):  # a message written by the program
            return ""
        heard.listen(brain.home, prompt, program)
        if prompt.startswith(("/", "!")):
            return ""
    path = brain.home.state / "sessions.json"

    def read() -> dict:
        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
    folder, before = event.get("cwd") or "", read().get(id, {})
    brain.at(folder)
    marks, added = facts.since(brain.home, before.get("marks", {}))
    news = brain.news(added if "marks" in before else set(), before.get("last", ""), set(before.get("about", [])), folder)
    if opening:  # also after the conversation was shortened, when what was sent before is gone
        mine, text = {k: before[k] for k in ("first", "last", "count", "about", "path", "title") if k in before}, brain.session(folder)
        sent = {digest(line.encode())[:12] for line in text.split("\n") if line.startswith("- ")}
    else:
        mine = before
        told = {digest(line.encode())[:12] for line in news}
        text, sent = brain.for_prompt(prompt, mine.get("last"), {*mine.get("sent", []), *told}, set(mine.get("about", [])))
        sent |= told
        text = "\n\n".join(filter(None, [text, brain.moment(prompt, not mine.get("last"), mine.get("count", 0) + 1, id, folder, program)]))
    text = "\n\n".join(filter(None, [news and NEWS + "\n".join(news), text]))
    if event.get("source") == "compact":
        text += (f"\n\nThis conversation has just been shortened to a summary. Its original is still here: call OneMind's recall with conversation=\"{id}\" "
                 "before you guess, say that you do not know, run something again, or act on a number, a name, a wish or a ban that is not exact in the summary.")
    elif opening and set(transcript.known(brain.home, folder, "", program)) - {id}:
        text += ("\n\nEarlier conversations in this folder are kept on this computer, with all that was said, done and shown in them. Before you say that you do not know, "
                 "did not do or did not see something of this work, call OneMind's recall.")
    where = str(event.get("transcript_path") or mine.get("path", ""))
    read_anew = opening and event.get("source") != "compact"  # otherwise the program goes on with what it has in memory
    if (read_anew or where) and (came := talks.moved(brain.home, id, "" if read_anew else where)):
        text = f"{text}\n\n{came}".strip()
    about = brain.dealt(f"{prompt}\n{text}")
    with brain.home.lock():
        sessions = {k: v for k, v in read().items() if k != id}
        sessions[id] = {"first": mine.get("first") or ("" if moments.bare(prompt) else prompt[:200]), "last": prompt[:500] or mine.get("last", ""), "count": mine.get("count", 0) + (not opening), "sent": [*mine.get("sent", []), *sorted(sent)][-100:],
                        "path": where, "title": transcript.title(where) or mine.get("title", ""), "folder": folder, "program": program, "marks": marks, "about": sorted({*mine.get("about", []), *about})[-50:]}
        write(path, json.dumps(dict(list(sessions.items())[-SESSIONS:]), ensure_ascii=False).encode(), safe=False)
    return text


def reply(brain: Brain, event: dict, program: str) -> str:
    with brain.notes.still():  # one look at the disk is enough for one message
        text = answer(brain, event, program)
    return json.dumps({"hookSpecificOutput": {"hookEventName": event["hook_event_name"], "additionalContext": text}}) if text else ""


def main(program: str) -> None:
    event = {}
    try:
        event = json.loads(sys.stdin.buffer.read())
        sys.stdout.buffer.write(reply(Brain(Home(new=False)), event, program).encode())
    except Exception as error:  # noqa: BLE001 - see above
        if isinstance(event, dict) and event.get("hook_event_name") == "SessionStart":
            why = f"{error}" if isinstance(error, ValueError) else "Run `onemind doctor`"
            sys.stdout.buffer.write(json.dumps({"systemMessage": f"OneMind does not work now. {why}"}).encode())
        print(f"onemind: {type(error).__name__}", file=sys.stderr)
