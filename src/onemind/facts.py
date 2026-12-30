"""Facts with a source: who said it, when, and what replaced it.

Every claim is one line in facts/<computer>.jsonl and is never edited. What is true now is worked out from the lines, so
the answer does not depend on the order they were written in or on which computer wrote them.
"""
from __future__ import annotations

import datetime as dt
import json
import os

from . import heard
from .store import Home, fact_files, is_link, key, no_keys

# How much a claim weighs. A guess of the model never replaces something the user said.
TRUST = {"user": 3, "decision": 3, "observation": 2, "inference": 1, "proposal": 1, "legacy": 1}
TASKS = {"open", "waiting", "done", "cancelled"}
STALE_DAYS = 14


def _weight(claim: dict) -> int:
    """Words put in the user's mouth count as a guess."""
    return 1 if claim.get("heard") is False else TRUST[claim["kind"]]


def _day(value: str, name: str) -> dt.date:
    try:
        day = dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        day = None
    if day is None or day.isoformat() != value:
        raise ValueError(f"{name} must be a date like 2026-01-31")
    return day


def check(subject, name, value, kind, source, effective_at, task=None, due=None, asked=None) -> list[str]:
    from .search import asked_words

    for label, text in (("subject", subject), ("key", name), ("value", value)):
        if not str(text or "").strip():
            raise ValueError(f"{label} is empty")
    if kind not in TRUST:
        raise ValueError(f"kind must be one of {', '.join(TRUST)}")
    if not str(source or "").strip():
        raise ValueError("source is empty: say where this comes from (a quote and its date, a file, a URL)")
    if _day(effective_at, "effective_at") > dt.date.today() + dt.timedelta(days=1):
        raise ValueError("effective_at is when this became true, not a deadline; use due for that")
    if task is not None and task not in TASKS:
        raise ValueError(f"task must be one of {', '.join(sorted(TASKS))}")
    if due is not None:
        _day(due, "due")
        if task not in {"open", "waiting"}:
            raise ValueError("due needs an open or waiting task")
    if task == "done" and TRUST[kind] == 1:
        raise ValueError("A guess cannot close a task; record who said or saw that it is done")
    return asked_words(asked)


def claims(home: Home) -> tuple[list[dict], int]:
    """Every claim ever written, and how many lines could not be read. Kept until a file changes; do not change what comes out."""
    if (now := state(home)) == home.read_facts[0]:
        return home.read_facts[1]
    found, bad = {}, 0
    for path in fact_files(home):
        for line in path.read_bytes().decode("utf-8", errors="replace").split("\n"):  # splitlines() also cuts at U+2028
            if not line.strip():
                continue
            try:
                claim = json.loads(line)
                "".join(claim[name] for name in ("id", "recorded_at", "subject", "key", "value", "source"))
                TRUST[claim["kind"]], _day(claim["effective_at"], "effective_at"), claim.get("due") and _day(claim["due"], "due")
                found[claim["id"]] = claim
            except (ValueError, KeyError, TypeError):
                bad += 1
    home.read_facts = now, (list(found.values()), bad)
    return home.read_facts[1]


def state(home: Home) -> list:
    """Different after every change of the facts."""
    return [(path.name, (stat := path.stat()).st_mtime_ns, stat.st_size) for path in fact_files(home)]


def since(home: Home, marks: dict[str, int]) -> tuple[dict[str, int], set[str]]:
    """How long every file of facts is now, and the claims added since it was as long as in marks. A file only ever grows at its end."""
    now, added = {}, set()
    for path in fact_files(home):
        data = path.read_bytes()
        now[path.name] = data.rfind(b"\n") + 1
        for line in data[marks.get(path.name, 0):now[path.name]].split(b"\n"):
            try:
                added.add(json.loads(line)["id"])
            except (ValueError, KeyError, TypeError):
                pass  # claims() counts these
    return now, added


def _order(claim: dict) -> tuple:
    return claim["effective_at"], claim["recorded_at"], claim["id"]


def _group(claim: dict) -> tuple:
    # Private and public claims are kept apart: neither may silently replace the other.
    return key(claim["subject"]), key(claim["key"]), bool(claim.get("private"))


def resolve(all_claims: list[dict]) -> list[dict]:
    """Give every claim a status: current, unconfirmed (newer but weaker than the current one) or replaced."""
    groups: dict[tuple, list[dict]] = {}
    for claim in sorted(all_claims, key=_order):
        groups.setdefault(_group(claim), []).append(dict(claim))
    result = []
    for group in groups.values():
        live: list[dict] = []
        for claim in group:
            for other in live:
                if _weight(other) <= _weight(claim):
                    other["replaced_by"] = claim["id"]
                    proven = other["value"] if other.get("heard") or other.get("typed") else other.get("proven")
                    if proven and not (claim.get("heard") or claim.get("typed")):
                        claim["proven"] = proven
            # Taken back by the user: nothing holds until somebody says something new.
            live = [] if claim.get("withdrawn") else [other for other in live if "replaced_by" not in other] + [claim]
            if live:
                max(live, key=_weight)["held"] = True  # it was the value once; one that was never confirmed was not
        best = max(live, key=_weight, default=None)
        same = best and (key(best["value"]), best.get("task"))
        for claim in group:
            if "replaced_by" in claim or claim.get("withdrawn"):
                claim["status"] = "replaced"
            elif claim is best:
                claim["status"] = "current"
            elif (key(claim["value"]), claim.get("task")) == same and claim.get("due") in (None, best.get("due")):  # a weaker source agrees: nothing to argue about
                claim["status"], claim["replaced_by"] = "replaced", best["id"]
                if _weight(claim) > 1:
                    best["confirmed_at"] = claim["effective_at"]
            else:
                claim["status"] = "unconfirmed"
                best["challenged_by"] = claim["id"]
        result += group
    return result


def live(claim: dict) -> bool:
    """Worth showing without being asked: finished work and outvoted guesses only bury what holds now."""
    return claim["status"] == "current" and claim.get("task") not in {"done", "cancelled"}


def learned(claim: dict) -> dt.datetime:
    """When this became news, in local time: what was true long before it was written down is none."""
    wrote, true = dt.datetime.fromisoformat(claim["recorded_at"]).astimezone().replace(tzinfo=None), dt.datetime.fromisoformat(claim["effective_at"])
    return wrote if true.date() >= wrote.date() - dt.timedelta(days=1) else true


def warning(claim: dict, today: dt.date | None = None) -> str | None:
    """Why this should be checked before anyone acts on it."""
    today = today or dt.date.today()
    if claim.get("heard") is False:
        return "the quoted words are not in what the user typed"
    if claim["status"] == "unconfirmed":
        return "newer than the current value but from a weaker source"
    if key(claim.get("proven", "")) not in ("", key(claim["value"])):
        return f"it replaced {claim['proven']!r}, which the user is known to have said; nobody could check this one. Ask the user"
    if claim.get("task") in {"open", "waiting"}:
        if claim.get("due") and dt.date.fromisoformat(claim["due"]) < today:
            return f"overdue since {claim['due']}"
        age = (today - dt.date.fromisoformat(claim.get("confirmed_at", claim["effective_at"]))).days
        if age > STALE_DAYS and not claim.get("due"):
            return f"open for {age} days without news"
    return "a newer, weaker source disagrees" if claim.get("challenged_by") else None


def listing(home: Home, subject: str = "", history: bool = False, private: bool = False) -> list[dict]:
    wanted = key(subject)
    rows = [c for c in resolve(claims(home)[0])
            if (private or not c.get("private")) and (history or c["status"] != "replaced")
            and (not wanted or wanted in key(c["subject"]))]
    for row in rows:
        if note := warning(row):
            row["warning"] = note
    return sorted(rows, key=lambda c: (key(c["subject"]), key(c["key"]), _order(c)))


def agenda(home: Home, private: bool = False, today: dt.date | None = None) -> list[dict]:
    """Open tasks due today or earlier, oldest first."""
    limit = (today or dt.date.today()).isoformat()
    rows = [c for c in listing(home, private=private)
            if c["status"] == "current" and _weight(c) > 1 and c.get("task") in {"open", "waiting"} and c.get("due") and c["due"] <= limit]
    return sorted(rows, key=lambda c: c["due"])


def record(home: Home, subject: str, name: str, value: str, kind: str, source: str, effective_at: str | None = None,
           task: str | None = None, due: str | None = None, private: bool = False, typed: bool = False, withdrawn: bool = False,
           asked: list[str] | None = None) -> dict:
    """typed: the user entered this directly, without an AI in between. withdrawn: the user says that this does not hold (any more)."""
    no_keys(subject, name, value, source, *(asked if isinstance(asked, list) else []))
    now = not effective_at
    effective_at = effective_at or dt.date.today().isoformat()
    asked = check(subject, name, value, kind, source, effective_at, task, due, asked)
    claim = {"id": os.urandom(16).hex(), "subject": subject.strip(), "key": name.strip(), "value": value.strip(), "kind": kind,
             "source": source.strip(), "effective_at": effective_at}
    claim |= {k: v for k, v in (("task", task), ("due", due), ("private", private), ("asked", asked)) if v}
    if TRUST[kind] == 3 and (said := heard.said(home, source, value)) is not None and not typed:
        claim["heard"] = said
        if task in {"done", "cancelled"} and not said:
            raise ValueError("The user did not type the quoted words, so this cannot close a task")
    if typed:
        claim["typed"] = True
    if withdrawn:
        claim["withdrawn"] = True
    # While locked, a private fact goes in but nothing about older private facts comes out, not even whether there are any.
    written = {"saved": True, "note": "Saved as private: you cannot read it back"} if private and not home.unlocked() else None
    with home.lock():
        everything = claims(home)[0]
        before = [c for c in everything if _group(c) == _group(claim)]
        last = max(before, key=_order, default=None)
        if last and typed and now:  # what the user corrects by hand may be dated tomorrow
            claim["effective_at"] = max(effective_at, last["effective_at"])
        if last and {k: v for k, v in last.items() if k not in {"id", "recorded_at"}} == {k: v for k, v in claim.items() if k != "id"}:
            return written or {"saved": True, "id": last["id"], "status": "already recorded"}  # a retry; the last word is the same
        claim["recorded_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")
        path = home.facts / f"{home.machine()}.jsonl"
        if is_link(path):
            raise ValueError(f"{path} is a link; nothing was saved, because links are not followed here")
        with open(os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600), "ab+") as file:
            torn = file.tell() and (file.seek(-1, os.SEEK_END), file.read(1))[1] != b"\n"  # the computer died mid-line
            file.write((b"\n" if torn else b"") + json.dumps(claim, ensure_ascii=False).encode() + b"\n")
            file.flush()
            os.fsync(file.fileno())
        after = {c["id"]: c for c in resolve(before + [claim])}
    if written:
        return written
    mine = after[claim["id"]]
    result = {"saved": True, "id": claim["id"], "status": mine["status"],
              "replaced": [c["value"] for c in after.values() if c.get("replaced_by") == claim["id"]]}
    others = sorted({c["key"] for c in everything if _group(c)[0] == _group(claim)[0] and not c.get("private")} - {claim["key"]})
    if others and not before:
        result["other_keys"] = others[:20]
        result["hint"] = "New key. If one of other_keys means the same, record the value there instead, so that the old value is replaced"
    if mine["status"] == "unconfirmed":
        current = next(c for c in after.values() if c["status"] == "current")
        result["current"] = {k: current[k] for k in ("value", "kind", "source", "effective_at")}
    if (private or home.unlocked()) and any(_group(c)[:2] == _group(claim)[:2] and bool(c.get("private")) != private for c in claims(home)[0]):
        result["note"] = "The same fact also exists with the other privacy setting; that one is unchanged"
    if home.listens and TRUST[kind] == 3 and not typed and not heard.quotes(source) and not claim.get("heard"):
        result["check"] = "Next time quote the user's exact words in double quotes in source, so that they can be checked"
    if claim.get("heard") is False:
        result["check"] = ("The user did not type the quoted words, so this counts as a guess. Record it again with their exact "
                           "words, or leave it as it is if it is your own conclusion")
    return result
