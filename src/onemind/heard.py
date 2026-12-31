"""Did the user really say it? The hook of Claude Code and Codex sees what the person typed; a quote can be looked up there.
What they answer in a window with questions stands only in the conversation that Claude Code keeps.

Other programs have no such hook, so only the servers that these two start make this check.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata

from .store import Home, key, write

KEPT, RECENT = 100, 3600  # messages, seconds


SIGN = r"[$€£₺¥₽₹%]"
PICTURE = "[\u2190-\u2bff\U0001f000-\U0001faff]"  # ✅ is not ❌
# Full stops, commas and quotation marks are not compared. 15k is one word, 15 is another one; C++ is not C.
WORD = re.compile(rf"\d+(?:[.,:/]\d+)*(?:[kKmM]\b)?|[^\W\d]\w*(?:\+\+|#)|\w+|{SIGN}|{PICTURE}|!=|[-+<>=#&@^|/*~]")
NUMBER = re.compile(rf"(?:- (?:{SIGN} )?)?\d[\d.:/]*(?:[kKmM]\b)?")
SINGLE = re.compile(r"(?<!\w)['‘]((?:[^'‘’]|['’](?=\w))+)['’](?!\w)")
# A date in a value is left out of the comparison: 'on Friday' is rightly stored as a day.
DATE = re.compile(r"""(?i)\d{4}-\d\d-\d\d|\d{1,2}\.? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|oca|[sş]ub|nis|haz|tem|a[gğ]u|eyl|eki|kas|ara)\w* \d{4}""")


def quotes(source: str) -> list[str]:
    """What stands in quotation marks, the outermost ones: a quote within a quote belongs to it."""
    found, depth, start, german = [], 0, 0, False
    for mark in re.finditer('["“”„«»]', source):
        sign, before, after = mark[0], source[:mark.start()][-1:], source[mark.end():][:1]
        opens = sign in "„«" or sign == "“" and not (german and depth) or sign == '"' and bool(after.strip()) and (not before or before in " \t\n([{:=-–—/>")
        if opens:
            if not depth:
                start, german = mark.end(), sign == "„"
                found.append("")
            depth += 1
        elif found:  # one too many: what seemed to end before went on until here
            depth = max(0, depth - 1)
        if found:
            found[-1] = source[start:] if depth else source[start:mark.start()]
    return found or SINGLE.findall(source)


def _plain(text: str) -> str:
    """Words, numbers and the signs that change their meaning. Accents stay, 'on' is not 'ön'; 1,250 and 1 250 are 1250, not 1."""
    text = re.sub("[−–—]", "-", unicodedata.normalize("NFC", text))
    text = re.sub(r"(?<=\w)-(?=\w)", " ", text)  # e-mail, 3-5: no minus
    text = re.sub(r"(?i)(?<=n)['’](?=t\b)", "", text)  # can't is one word, not 'can' and something
    text = re.sub(r"(?<![\d.,])[1-9]\d{0,2}(?:[ \u00a0\u202f]\d{3})+(?!\d)", lambda m: re.sub(r"\s", "", m[0]), text)
    words = (w if w.startswith("0") else re.sub(r"[.,](?=\d{3}(?!\d))", "", w) for w in WORD.findall(text))
    return " ".join(w.replace(",", ".") for w in words)


def _numbers(plain: str) -> set[str]:
    return {re.sub(rf" |{SIGN}", "", n) for n in NUMBER.findall(plain)}


def _holds(text: str, quote: str) -> bool:
    """In capitals or not, by English and by Turkish rules (I is i or ı). Who types without accents may be quoted with them."""
    for capital, small in (("Iİ", "ii"), ("Iİ", "ıi")):
        a, b = (s.translate(str.maketrans(capital, small)).casefold().split() for s in (text, quote))
        bare = [key(w) for w in b]
        if any(all(w in (q, k) for w, q, k in zip(a[i:i + len(b)], b, bare, strict=True)) for i in range(len(a) - len(b) + 1)):
            return True
    return False


def _read(home: Home) -> list:
    try:
        return [row for row in json.loads((home.state / "heard.json").read_text("utf-8")) if isinstance(row, list) and len(row) == 3]
    except (OSError, ValueError, TypeError):
        return []


def listen(home: Home, prompt: str, program: str) -> None:
    with home.lock():  # several conversations may be going on
        rows = [*_read(home), [time.time(), _plain(prompt)[:50000], program]][-KEPT:]
        write(home.state / "heard.json", json.dumps(rows, ensure_ascii=False).encode(), safe=False)


def times(home: Home) -> list[float]:
    """When the user wrote, in any program on this computer."""
    return [when for when, _, _ in _read(home)]


def _answered(home: Home) -> list[tuple[float, str, str]]:
    """What the user answered in a window with questions: when, the question, the answer."""
    from . import transcript

    return [(when, _plain(question), _plain(answer)) for when, question, answer in transcript.answered(home, RECENT)] if home.listens else []


def said(home: Home, source: str, value: str = "") -> bool | None:
    """True: the quoted words are in a message of the user. False: they are not. None: it cannot be told."""
    rows = _read(home) if home.listens else []
    said = [plain for quote in quotes(source) if (plain := _plain(quote))]
    last = max((when for when, _, program in rows if program == home.listens), default=0)  # its hook may be switched off
    if time.time() - last > RECENT or not said:
        return None
    answers = _answered(home)
    # "Which day?" -> "On Friday": the question was not typed by the user, and need not be
    said = [q for q in said if not any(_holds(q, question) and any(_holds(answer, other) for other in said if other != q) for _, question, answer in answers)]
    where = [text for text in [*(text for _, text, _ in rows), *(answer for *_, answer in answers)] if any(_holds(text, q) for q in said)]
    if not all(any(_holds(text, q) for text in where) for q in said):
        return False
    if all(len(q.split()) < 2 for q in said):
        return None  # 'yes' proves nothing
    ours, theirs = _plain(DATE.sub("", value)), " ".join(where)
    signs = set(re.findall(SIGN, theirs))
    if signs and set(re.findall(SIGN, ours)) - signs:  # dollars for euros
        return None
    return True if _numbers(ours) <= _numbers(theirs) else None  # a real quote under another number proves nothing


def agreed(home: Home, source: str) -> bool:
    """The source quotes a wish and, from a later message of the user, the answer to 'shall this hold from now on?'."""
    said = [plain for quote in quotes(source) if (plain := _plain(quote))]
    rows = [(when, text) for when, text, program in _read(home) if program == home.listens] if home.listens else []
    rows = [text for _, text in sorted(rows + [(when, answer) for when, _, answer in _answered(home)])] if rows else []
    if len(said) < 2 or not rows:
        return len(said) > 1  # nobody listens in this program: the AI's word for it
    first = next((n for n, text in enumerate(rows) if _holds(text, said[0])), len(rows))
    return any(_holds(text, said[-1]) for text in rows[first + 1:])
