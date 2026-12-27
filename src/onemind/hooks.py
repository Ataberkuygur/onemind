"""Hooks of Claude Code and Codex, which speak the same language: open every conversation with what matters, and stay silent unless a message needs a note.

A hook must never stand in the way: it always exits with 0, and only the opening of a conversation tells of an error.
"""
from __future__ import annotations

import json
import re
import sys

from . import heard
from .brain import Brain
from .store import Home, digest, write
from .sync import soon

HOOKED = ("claude-code", "codex")
SESSIONS = 20  # conversations remembered, for follow-up questions and to avoid sending a note twice


def answer(brain: Brain, event: dict, program: str = "claude-code") -> str:
    opening, id = event.get("hook_event_name") == "SessionStart", str(event.get("session_id") or "")
    prompt = "" if opening else str(event.get("prompt") or "").strip()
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
    if opening:  # also after the conversation was shortened, when what was sent before is gone
        mine, text = {k: before[k] for k in ("last", "count") if k in before}, brain.session(folder)
        sent = {digest(line.encode())[:12] for line in text.split("\n") if line.startswith("- ")}
    else:
        mine = before
        text, sent = brain.for_prompt(prompt, mine.get("last"), set(mine.get("sent", [])))
        text = "\n\n".join(filter(None, [text, brain.moment(prompt, not mine.get("last"), mine.get("count", 0) + 1, id, folder)]))
    with brain.home.lock():
        sessions = {k: v for k, v in read().items() if k != id}
        sessions[id] = {"last": prompt[:500] or mine.get("last", ""), "count": mine.get("count", 0) + (not opening), "sent": [*mine.get("sent", []), *sorted(sent)][-100:]}
        write(path, json.dumps(dict(list(sessions.items())[-SESSIONS:]), ensure_ascii=False).encode())
    return text


def main(program: str) -> None:
    event = {}
    try:
        event = json.loads(sys.stdin.buffer.read())
        if text := answer(Brain(Home(new=False)), event, program):
            out = {"hookSpecificOutput": {"hookEventName": event["hook_event_name"], "additionalContext": text}}
            sys.stdout.buffer.write(json.dumps(out).encode())
    except Exception as error:  # noqa: BLE001 - see above
        if isinstance(event, dict) and event.get("hook_event_name") == "SessionStart":
            why = f"{error}" if isinstance(error, ValueError) else "Run `onemind doctor`"
            sys.stdout.buffer.write(json.dumps({"systemMessage": f"OneMind does not work now. {why}"}).encode())
        print(f"onemind: {type(error).__name__}", file=sys.stderr)
