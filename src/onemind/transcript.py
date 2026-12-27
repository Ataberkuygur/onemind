"""The original conversation, as Claude Code and Codex keep it on this computer anyway: read when a detail is needed, never copied."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .search import Index
from .store import Home, keep, key

DAYS = 14  # how long a conversation is offered to go on with
CUT = 12000  # characters kept of the output of a tool: its beginning and its end
OURS = re.compile(r"onemind", re.I)  # what our own tools answered may be private and locked by now
TYPED = re.compile(r"(^|[;&|(\n]|\s-l?c\s['\"]?)\s*(\S*/)?onemind\s+[a-z-]", re.I)  # and so may what the command `onemind search …` answered
PROGRAM = re.compile(r"\s*(<[a-z]+([-_][a-z]+)+[\s>]|# AGENTS\.md|<INSTRUCTIONS>|\[Request interrupted|Caveat: )")  # written by the program, not by the user


def _text(content) -> str:
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict))
    return content if isinstance(content, str) else ""


def _short(text: str, cut: int = CUT) -> str:
    return text if len(text) <= cut else f"{text[:cut // 2]}\n[…]\n{text[-cut // 2:]}"


def turns(path: Path) -> list[dict]:
    """Who said or did what, in order. who: user, ai, action, result, error."""
    found, ours = [], set()

    def add(who, text, at):
        if text.strip() and not (found and found[-1]["text"] == text):
            found.append({"n": len(found) + 1, "who": who, "text": text.strip(), "at": str(at or "")[:16].replace("T", " ")})
    with open(path, encoding="utf-8", errors="replace") as file:
        for line in file:
            if not line.startswith('{"') or '"type"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue  # the last line may be half written
            item = (e.get("payload") or {}).get("item") if e.get("type") == "event_msg" else None
            if isinstance(item, dict):  # Codex: each step with all of its output
                if item.get("type") == "CommandExecution":
                    command = item.get("command")
                    command = str(command[-1] if isinstance(command, list) and command else command)
                    add("action", _short(command), e.get("timestamp"))
                    if not TYPED.search(command):
                        add("error" if item.get("exit_code") else "result", _short(str(item.get("aggregated_output") or "")), e.get("timestamp"))
                elif item.get("type") == "FileChange":
                    add("action", _short(f"changed files: {json.dumps(item.get('changes'), ensure_ascii=False)}"), e.get("timestamp"))
                elif item.get("type") == "McpToolCall" and not OURS.search(str(item.get("server"))):
                    add("action", f"{item.get('tool')} {_short(json.dumps(item.get('arguments'), ensure_ascii=False))}", e.get("timestamp"))
                    add("result", _short(_text((item.get("result") or {}).get("content"))), e.get("timestamp"))
                continue
            queued = e.get("attachment") if e.get("type") == "attachment" else None
            if isinstance(queued, dict) and queued.get("type") == "queued_command" and (queued.get("origin") or {}).get("kind") == "human":
                add("user", _text(queued.get("prompt")), e.get("timestamp"))  # written while the AI was at work
                continue
            at, body = e.get("timestamp"), e.get("payload") if e.get("type") == "response_item" else e.get("message")
            if e.get("type") not in ("user", "assistant", "response_item") or not isinstance(body, dict) or e.get("isMeta") or e.get("isCompactSummary") or e.get("isSidechain"):
                continue
            kind, role = body.get("type"), body.get("role")
            if kind in ("function_call", "custom_tool_call", "local_shell_call"):  # Codex
                if body.get("name") in ("exec", "wait") or OURS.search(str(body.get("name")) + str(body.get("namespace"))):  # exec: a script around the steps, see above
                    ours.add(body.get("call_id"))
                else:
                    add("action", f"{body.get('name')} {_short(str(body.get('arguments') or body.get('input') or body.get('action')))}", at)
            elif kind in ("function_call_output", "custom_tool_call_output") and body.get("call_id") not in ours:
                out = body.get("output")
                add("result", _short(out if isinstance(out, str) else _text(out)), at)
            elif role in ("user", "assistant"):
                content = body.get("content")
                for block in content if isinstance(content, list) else [{"type": "text", "text": content}]:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use":
                        mine = OURS.search(str(block.get("name")))
                        if mine or TYPED.search(str((block.get("input") or {}).get("command", ""))):
                            ours.add(block.get("id"))
                        if not mine:
                            add("action", f"{block.get('name')} {_short(json.dumps(block.get('input'), ensure_ascii=False))}", at)
                    elif block.get("type") == "tool_result" and block.get("tool_use_id") not in ours:
                        add("error" if block.get("is_error") else "result", _short(_text(block.get("content"))), at)
                    elif isinstance(block.get("text"), str) and not (role == "user" and PROGRAM.match(block["text"])):
                        add("user" if role == "user" else "ai", block["text"], at)
    return found


def _seen(home: Home, program: str) -> dict[str, dict]:
    """The conversations of this same program that the hook has seen and that are still on this computer, the last ones first.
    What was said to one company's AI does not go to another's."""
    try:
        rows = json.loads((home.state / "sessions.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {id: row for id, row in reversed(rows.items()) if row.get("path") and row.get("program") == program and Path(row["path"]).is_file()}


def _same(a: str, b: str) -> bool:
    return bool(a and b) and os.path.realpath(a) == os.path.realpath(b)


def known(home: Home, folder: str, conversation: str = "", program: str = "") -> dict[str, Path]:
    """The conversation that is named, or the last ones of this folder."""
    wanted = {id: row for id, row in _seen(home, program or home.listens).items()
              if (id == conversation if conversation else _same(row.get("folder", ""), folder))}
    return {id: Path(row["path"]) for id, row in list(wanted.items())[:4]}


def title(path: str) -> str:
    """What the user or the program calls this conversation."""
    try:
        with open(path, "rb") as file:
            file.seek(max(0, os.fstat(file.fileno()).st_size - 200_000))  # the program writes the name again and again
            end = file.read().decode("utf-8", "replace")
    except OSError:  # a new conversation has no file yet
        return ""
    for kind, name in (("custom-title", "customTitle"), ("ai-title", "aiTitle")):
        for line in reversed(end.split("\n")):
            if f'"{kind}"' in line[:200]:
                try:
                    return str(json.loads(line)[name])[:80]
                except (ValueError, KeyError, TypeError):
                    continue
    return ""


def earlier(home: Home, program: str, session: str, folder: str, said: set[str]) -> list[dict]:
    """The conversations that the user may want to go on with, the last ones first. fits: 2 it is named, 1 it was in this folder, 0 neither."""
    try:
        taken = json.loads((home.state / "taken.json").read_text("utf-8"))
    except (OSError, ValueError):
        taken = {}
    found = []
    for id, row in _seen(home, program).items():
        path, now = Path(row["path"]), time.time()
        used = path.stat().st_mtime
        # one message is a question or an errand, not work to go on with; and what another conversation has taken over goes on there
        if id == session or row.get("count", 0) < 2 or now - used > DAYS * 86400 or used <= taken.get(id, 0):
            continue
        name = row.get("title") or " ".join(row.get("first", "").split())[:80]
        words = set(re.findall(r"\w+", key(f"{name} {row.get('first', '')} {row.get('last', '')} {Path(row.get('folder', '')).name}")))
        hits = sum(any(w == x or min(len(w), len(x)) > 3 and (w.startswith(x) or x.startswith(w)) for x in words) for w in said)  # Poppy, Poppy'nin
        found.append({"hits": hits, "id": id, "title": name, "folder": row.get("folder", ""), "used": used, "open": now - used < 600, "fits": int(_same(row.get("folder", ""), folder))})
    most = max((t["hits"] for t in found), default=0)
    return sorted((t | {"fits": 2} if most and t["hits"] == most else t for t in found), key=lambda t: -t["used"])


def take(home: Home, conversation: str, path: Path) -> list[dict]:
    """Where a conversation stopped: how it began, the user's last messages, what the AI said last and the very last steps,
    also when it was cut off in the middle of one. From now on it goes on here."""
    def change(taken):
        return {**dict(list((taken or {}).items())[-200:]), conversation: time.time()}, None
    keep(home, "taken.json", change)
    all_ = turns(path)
    user, ai = [t for t in all_ if t["who"] == "user"], [t for t in all_ if t["who"] == "ai"]
    chosen = {t["n"]: t for t in [*user[:1], *user[-8:], *ai[-2:], *all_[-8:]]}
    return [t | {"conversation": conversation, "passage": _short(t["text"], 1500 if t["who"] in ("user", "ai") else 500)} for _, t in sorted(chosen.items())]


def recall(paths: dict[str, Path], query: str, also: str = "", limit: int = 5) -> list[dict]:
    """The passages of these conversations that fit best, in the order they were said: a later one may correct an earlier one."""
    index, all_ = Index(":memory:"), {}
    for k, path in paths.items():
        for t in turns(path):
            all_[f"{k}:{t['n']}"] = t | {"conversation": k}
    index.sync((id, "", t["text"], dict(stamp=id, private=False, updated=t["at"][:10], superseded=False, project="", names="", inbox=False)) for id, t in all_.items())
    best: dict[str, tuple] = {}
    for text in filter(str.strip, (query, also)):
        rows = index.search(text, 30, lambda m: True, private=False)
        for id, score, _, passage in rows:
            weight = score / (rows[0][1] or 1) * (1.3 if all_[id]["who"] == "user" else 1)
            if weight > best.get(id, (0,))[0]:
                best[id] = (weight, passage)
    top = sorted(best, key=lambda id: -best[id][0])[:limit]
    return [all_[id] | {"passage": best[id][1]} for id in sorted(top, key=lambda id: (all_[id]["at"], all_[id]["n"]))]
