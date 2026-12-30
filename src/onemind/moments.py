"""The right word at the right moment: go on where work stopped, keep a lesson, close what is over, keep a recipe.

An AI at work forgets such things, so the hook looks for the moment and tells it. Nothing is saved or changed here: the AI
asks, the user decides.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import re

from . import facts, heard
from .search import STOP_PLAIN
from .store import Home, digest, keep, key

LEFT = "left off"  # how the key of a fact begins that says where work stopped
RECIPES = "recipes"  # the folder of the notes that are called by name
EVERY = 8  # messages between two reminders to write down where the work stands
LONG, LIKE, SAME, KEPT = 10, 0.25, 0.95, 300  # an explanation: its words, how alike two are, sent by a machine, how many are kept

GO_ON = re.compile(r"^(\w+ )?devam$|\b(devam (et|ed)\w*|continue|carry on|go on|keep going)\b")
WHERE = re.compile(r"\b(kaldig\w+ yer\w*|nerede kal(mis|di)\w*|where (were|did) (we|i)\b.*|where (we|i) left off)")
FILL = set("lutfen hadi haydi tamam evet simdi buradan oradan isi ise isine isle ilgili hakkinda please work with this that the "
           "nin nun den dan ten tan nde nda yle yla deki daki teki taki".split())  # says nothing about which work
KIND = re.compile(r"(video|proje|sohbet|konusma|pencere|oturum|project|conversation|session|chat|window)\w{0,6}")  # nor does this, beside a name
LEAVING = re.compile(r"\b(bugunluk (bu kadar|yeter)|(yarin|sonra|aksama?) (devam|bakariz|hallederiz)|mola ver\w*|kapatiyorum|cikiyorum|"
                     r"(that is|that s|thats) (it|all) for (today|now)|(go on|continue) (tomorrow|later)|call it a day)\b")
ENDED = re.compile(r"\b(tesekkur\w*|sag ?ol\w*|eyvallah|eline saglik|bitti|bugunluk (bu kadar|yeter)|(super|harika|guzel) oldu|thanks?( you)?|thx|perfect|all done)\b")
WRONG = re.compile(r"\b([bs]?oyle (yapma|olmaz|degil|istem|deme)\w*|kac (kere|kez|defa) (soyle|de)\w*|sana (demistim|soylemistim|dedim)|(yine|gene) ayni\w* (hata|sey)\w*|"
                   r"yanlis (yap|anla)\w*|not like (that|this)|i (already )?told you|how (many times|often) do i|(that is|that s|thats) not what i|(the )?same mistake)\b")
ALWAYS = re.compile(r"\b(bundan (sonra|boyle)|her zaman|hicbir zaman|asla|bir daha|from now on|always|never|ever again)\b")

ASKS_DAY = re.compile(r"\b(ne(ler)? (var|vardi|yap\w+)|yap(mam|acag|ilacak)\w*|isler?im\w*|planla\w*|bos (mu\w*|gun\w*)|musait\w*|bekliyor|what s (on|up|due|next)|what (is|do|have) (on|due|i)\b.*|to do|am i free|agenda|schedule)\b")
WEEK = "pazartesi|monday sali|tuesday carsamba|wednesday persembe|thursday cuma|friday cumartesi|saturday pazar|sunday".split()
MONTHS = "ocak|january subat|february mart|march nisan|april mayis|may haziran|june temmuz|july agustos|august eylul|september ekim|october kasim|november aralik|december".split()


def stopped(rows: list[dict]) -> list[dict]:
    """Work that somebody can go on with, the newest first."""
    left = [c for c in rows if facts.live(c) and c.get("task") and key(c["key"]).startswith(LEFT) and not c.get("private")]
    return sorted(left, key=facts._order, reverse=True)


def _named(said: str) -> set[str]:
    return {w for w in GO_ON.sub(" ", WHERE.sub(" ", said)).split() if len(w) > 2 and w not in STOP_PLAIN and w not in FILL and not KIND.fullmatch(w)}


def bare(prompt: str) -> bool:
    """'Continue' and no more: that is no name for a conversation."""
    said = " ".join(re.findall(r"\w+", key(prompt)))
    return len(said.split()) <= 12 and bool(GO_ON.search(said) or WHERE.search(said)) and not _named(said)


def go_on(rows: list[dict], said: str, rest: list[str], here, talks=lambda sentences: []) -> str:
    """'Continue' at the beginning of a conversation: with what? In the middle of one it means the work at hand.
    Many people keep a conversation for each job, so this never guesses: one that is named or the only one here, or a question. rest: the other sentences, 'Continue. As Poppy.'"""
    named = _named(said)
    choices = [(here(c, said), f"- {c['subject']} / {c['key'][len(LEFT):].strip(' :')} ({c['recorded_at'][:16].replace('T', ' ')} UTC, {c['source']}): {c['value']}", "note") for c in stopped(rows)]
    choices += [(t["fits"], f"- the conversation \"{t['title']}\" (last used {dt.datetime.fromtimestamp(t['used']):%d %B %H:%M}{', perhaps still open in another window' if t['open'] else ''}; its files: {t['folder']}; id {t['id']})", "talk")
                for t in talks([named, *map(_named, rest)])]
    if not choices:
        return "OneMind knows of no unfinished work. If it is not clear what the user wants to go on with, ask."
    best = max(fits for fits, _, _ in choices)
    unknown = named and best < 2  # they named something, and nothing here has that name
    notes, spoken = ([line for fits, line, kind in choices if (unknown or fits == best) and kind == k] for k in ("note", "talk"))
    lines = "\n".join([*notes[:4], *spoken[:5]])
    get = "call recall with conversation=<its id> and no query to see where it stopped, also when the program's own list does not have it: that shows one account only" if spoken else ""
    if best and len(notes) < 2 and len(spoken) < 2 and not unknown:
        return (f"The user wants to go on with this{f'; first {get}' if get else ''}. Say in one line what it is and where it stopped, look whether that still holds, "
                f"and do the next step, unless they ask for something else:\n{lines}")
    said = ("Nothing on this computer has the name that the user gave. Say so in one line; it may be on another computer or in another program, where they can go on with it. " if unknown else "")
    return (f"The user wants to go on, and it is not certain with what. Do nothing yet and do not choose for them. {said}Ask in one short question which one, in plain words, by name, "
            f"without ids and folders, the most likely first (the same work may stand here twice; name it once).{f' When they have answered, {get}.' if get else ''}\n{lines}")


def days(prompt: str, today: dt.date) -> tuple[dt.date, dt.date] | None:
    """The first and the last day that somebody asks about: 'what is on tomorrow?', 'bu hafta ne var?'"""
    said, day = " ".join(re.findall(r"\w+", key(prompt))), dt.timedelta(days=1)
    if len(said.split()) > 25 or not ASKS_DAY.search(said):
        return None

    def has(words: str) -> re.Match | None:
        return re.search(rf"\b({words})\b", said)
    monday = today - today.weekday() * day
    if has(r"hafta ?sonu\w*|weekend"):
        return max(today, monday + 5 * day), monday + 6 * day
    if has(r"(gelecek|onumuzdeki|next) (hafta\w*|week)|haftaya(?! \w+(si|sali|ba|be|ma|ar)\b)"):
        return monday + 7 * day, monday + 13 * day
    if has(r"(bu|this) (hafta\w*|week)"):
        return today, monday + 6 * day
    if has(r"yarin\w*|tomorrow"):
        return today + day, today + day
    if has(r"bugun\w*|today"):
        return today, today
    for number, names in enumerate(MONTHS, 1):
        if found := re.search(rf"\b(?:(\d{{1,2}}) (?:{names})\w{{0,3}}|(?:{names}) (\d{{1,2}}))\b", said):
            for year in (today.year, today.year + 1):
                with contextlib.suppress(ValueError):  # 31 February
                    if (that := dt.date(year, number, int(found[1] or found[2]))) >= today - 60 * day:  # '5 January' in December is the next one
                        return that, that
            return None
    for number, names in enumerate(WEEK):
        if has(rf"(?:{names})(?:y?[ea]|n?[iu]n?|gun\w*|s)?"):
            that = today + (number - today.weekday()) % 7 * day
            return that, that
    return None


ASKS_USE = re.compile(r"\bone ?mind\w*( (ile|yla|la|le|de|da|den|i|yi|u))? ((ben|biz|simdi|baska|daha) )*(ne(ler)? yapabil|ne(ler)? yapil|ne(ye|lere)? (ise )?yar[ai]|nasil kullan)\w*|"
                      r"\b(ne(ler)? yapabil|nasil kullan)\w* (one ?mind)|\bwhat (can|could|do|should) (i|we|you) (do|use|ask)\b.* one ?mind|\bwhat can one ?mind\b|"
                      r"\bhow (can|do|should) (i|we) use one ?mind")


def uses(prompt: str, rows: list[dict]) -> str:
    """'What can I do with OneMind?': answered with the user's own work, not with a list of features. rows: facts that may be shown."""
    said = " ".join(re.findall(r"\w+", key(prompt)))
    if len(said.split()) > 15 or not ASKS_USE.search(said):
        return ""
    rows = sorted((c for c in rows if facts.live(c) and facts._weight(c) > 1 and not c.get("private")), key=facts._order, reverse=True)
    ways = [("go on with work that was left off, in any program or computer", stopped(rows)),
            ("ask what is on this week", [c for c in rows if c.get("due", "") >= dt.date.today().isoformat()]),
            ("ask what something was before it changed", [c for c in rows if c.get("before")]),
            ("ask what was decided, instead of explaining it again", [c for c in rows if c["kind"] == "decision"])]
    lines, seen = [], set()
    for way, found in ways:  # of another subject each time, so that it shows how much is in there
        if c := next((c for c in found if key(c["subject"]) not in seen), None):
            seen.add(key(c["subject"]))
            lines.append(f"- {way}: {c['subject']} / {c['key'].removeprefix(LEFT).strip(' :')}: {c['value'][:150]}")
    if not lines:
        return ("OneMind has nothing of the user's work yet. Say in two or three plain sentences what it is for: they tell a decision, a price or a date once, and every program "
                "remembers it. Offer to save the first one now, and tell them that `onemind import` in a terminal brings in what Claude Code and Codex have noted so far.")
    return ("Answer with up to three things that they can try right now, each as a sentence that they can say word for word, in their language, made from these lines of theirs "
            "and of nothing else. Plain and short, no list of features, no commands.\n" + "\n".join(lines[:3]))


# 'Where do we stand?' needs no time; 'what did we do?' is about the past only when it says which.
ASKS_STATE = re.compile(r"^durumlar\b|\bdurum(lar)? (ne|nedir|nasil)\b(?! (anlam|kadar|demek|ol|zaman|icin|yap))|\bne durumda\w*|\bwhere (do|are) (things|we) (stand|at)\b|"
                        r"\bwhat s (the status|new)\b|\bstatus update\b|\bcatch me up\b")
ASKS_PAST = re.compile(r"\b(ne(ler)?(de)? (yapti|yapmis|yapildi|oldu|degisti|bitti|bitirdi|ilerledi)\w*|(ne|hangi) karar\w* (ver|al)[dm]i\w*|hangi kararlar\w*|"
                       r"what (happened|changed|was (done|decided))|what (did|have) (we|i|you) \w+|which decisions)\b")
HOURS = {"saat": 1, "hour": 1, "gun": 24, "day": 24, "hafta": 168, "week": 168}
PARTS = {"sab": 6, "mor": 6, "ogl": 12, "aks": 18, "eve": 18, "gec": 22, "nig": 22}
PAUSE = 3 * 3600  # seconds without a message: they were away


def past(prompt: str, now: dt.datetime, heard_at: list[float] = ()) -> tuple[dt.datetime, dt.datetime] | None:
    """The time that somebody looks back on: 'where do we stand?', 'dün akşam 8'den beri ne değişti?', 'geçen hafta ne karar verdik?'"""
    said, day = " ".join(re.findall(r"\w+", key(prompt))), dt.timedelta(days=1)
    state = ASKS_STATE.search(said)
    if len(said.split()) > 25 or not (state or ASKS_PAST.search(said)):
        return None

    def has(words: str) -> re.Match | None:
        return re.search(rf"\b(?:{words})\b", said)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    monday, month = today - today.weekday() * day, today.replace(day=1)
    on = state or has("beri|bu yana|gore|since|compared")  # from then until now, and not only that day
    if found := has(rf"(?:son|last|past) (\d{{1,3}}) ({'|'.join(HOURS)})\w*"):
        return now - dt.timedelta(hours=int(found[1]) * HOURS[found[2]]), now
    if has(r"(gecen|last) (hafta\w*|week)"):
        return monday - 7 * day, now if on else monday
    if has(r"(bu|this) (hafta\w*|week)"):
        return monday, now
    if has(r"(gecen|last) (ay\w{0,3}|month)"):
        return (month - day).replace(day=1), now if on else month
    if has(r"(bu|this) (ay\w{0,3}|month)"):
        return month, now
    if found := has(r"(?:(dun\w*|yesterday|last) )?(sabah|ogle|aksam|gece|morning|evening|night)[^\W\d]*(?:(?: saat| at)? (\d{1,2})(?: ([0-5]\d))?[^\W\d]*)?"):
        part, hour = PARTS[found[2][:3]], int(found[3] or 24)
        after = hour < 8 and part == 22  # four at night is already the next day
        hour = part if hour > 23 else hour + 12 * (hour < 12 and part > 6 and not after)
        start = today + dt.timedelta(hours=hour, minutes=int(found[4] or 0)) - day * bool(found[1] and not after)
        return start - day * (start > now), now
    if has(r"dun\w*|yesterday"):
        return today - day, now if on else today + day / 4  # the night belongs to it
    if has(r"bugun\w*|today"):
        return today, now
    for number, names in enumerate(MONTHS, 1):
        if found := has(rf"(\d{{1,2}}) (?:{names})\w{{0,5}}|(?:{names}) (\d{{1,2}})"):
            with contextlib.suppress(ValueError):  # 31 February
                that = today.replace(month=number, day=int(found[1] or found[2]))
                that = that.replace(year=today.year - (that > now))
                return that, now if on else that + day
            return None
    for number, names in enumerate(WEEK):
        if has(rf"(?:{names})(?:[yn]?[aeiu]n?|[dt][ae]n?|s)?"):
            that = today - ((today.weekday() - number) % 7 or 7) * day
            return that, now if on else that + day
    if not state:
        return None
    times = sorted(t for t in heard_at if t <= now.timestamp())
    away = next((a for a, b in zip(times[-2::-1], times[:0:-1], strict=True) if b - a >= PAUSE), 0)  # the last message before they slept
    return max(dt.datetime.fromtimestamp(away) if away else now - day, now - 4 * day), now


def lasting(source: str) -> bool:
    """The user's own words say that it is to last."""
    return any(ALWAYS.search(" ".join(re.findall(r"\w+", key(quote)))) for quote in heard.quotes(source))


def lesson(said: str) -> str:
    if not WRONG.search(said) or ALWAYS.search(said):  # who says 'never again' has already said that it is to last
        return ""
    return ("If the user is correcting the way you work: put it right first. Then end your reply with one short question: shall this hold from now on, "
            "here or everywhere? Only after a yes call record_fact, subject = the project or \"Preferences\", key = \"lesson: <topic>\", value = what to do "
            "instead and why, kind = user, source = their words now and their yes, each in double quotes.")


def tidy(home: Home, rows: list[dict], said: str, here) -> str:
    """Once a day, when something has just ended: is this old task still open?"""
    if len(said.split()) > 12 or not ENDED.search(said):
        return ""
    today = dt.date.today()
    old = [c for c in rows if facts.live(c) and c.get("task") and facts._weight(c) > 1 and not c.get("private")
           and str(c.get("warning", "")).startswith(("open for", "overdue"))]

    def choose(asked):
        asked = {k: v for k, v in (asked or {}).items() if v > (today - dt.timedelta(days=30)).isoformat()}
        wait = [c for c in old if c["id"] not in asked]
        if not wait or today.isoformat() in asked.values():
            return asked, []
        wait.sort(key=lambda c: (-here(c, said), facts._order(c)))
        some = [c for c in wait if key(c["subject"]) == key(wait[0]["subject"])][:3]
        return asked | {c["id"]: today.isoformat() for c in some}, some
    some = keep(home, "tidied.json", choose)
    if not some:
        return ""
    lines = "\n".join(f"- {c['subject']} / {c['key']}: {c['value'][:200]} [task: {c['task']}] ({c['effective_at']})" for c in some)
    return ("If a piece of work has just ended, close your reply with one short question: is this still open? Not if they are in the middle of something. "
            "When they answer, call record_fact with the same subject and key and their words as source: task done or cancelled, or the same again if it is "
            f"still open. No answer: leave it, do not ask again.\n{lines}")


def changed(rows: list[dict], added: set[str], last: str, concerns) -> list[dict]:
    """What another conversation, program or computer has changed since this conversation last looked. rows: with history."""
    def own(claim: dict) -> bool:  # the user said it here, one message ago
        said = [heard._plain(q) for q in heard.quotes(claim["source"])]
        return bool(said) and all(q and heard._holds(heard._plain(last), q) for q in said)

    def differs(claim: dict) -> bool:
        return any(r.get("replaced_by") == claim["id"] and r.get("held") and (key(r["value"]), r.get("task")) != (key(claim["value"]), claim.get("task"))
                   for r in rows)
    return [c for c in rows if c["id"] in added and not c.get("private") and facts._weight(c) > 1 and not key(c["key"]).startswith(LEFT)
            and (c["status"] == "current" and (differs(c) or key(c["key"]).startswith("lesson")) or c.get("withdrawn") and "replaced_by" not in c
                 or c["status"] == "unconfirmed")  # an AI saw that the user's task is done: that cannot settle it, but one should know
            and concerns(c) and not own(c)][:5]


def recipe(home: Home, said: str, session: str) -> str:
    """The same thing explained for the third time, in other words and in another conversation."""
    mine = sorted({digest(w[:5].encode())[:8] for w in re.findall(r"[^\W\d_]{3,}", said) if w not in STOP_PLAIN})
    if len(mine) < LONG:
        return ""

    def look(told):
        like = [(t, share) for t in told or [] if (share := len(set(t[1]) & set(mine)) / len(set(t[1]) | set(mine))) >= LIKE]
        third = len({t[0] for t, share in like if share < SAME} - {session}) >= 2 and not any(t[2] for t, _ in like)
        return [*(told or []), [session, mine, third]][-KEPT:], third
    if not keep(home, "explained.json", look):
        return ""
    return ("The user seems to explain the same kind of work for the third time. Do it, then ask in one short question whether you should keep it as a recipe, "
            f"and propose a name of two or three words. Only after a yes: add_note with folder \"{RECIPES}\", the name as title, kind user, and as body the steps, "
            "their wishes and what to ask for each time. Say that the name is enough from now on.")


def stand(said: str, count: int) -> str:
    if not LEAVING.search(said) and count % EVERY:
        return ""
    return ("If there is work in this conversation that is not finished, call OneMind's leave_off now, so that any AI can go on with it. "
            "Not for a mere talk. Do not mention it to the user.")


def look(home: Home, rows: list[dict], prompt: str, first: bool, count: int, session: str, here, talks=lambda sentences: []) -> str:
    """At most one question to the user for one message; what they said now comes before what is old."""
    said = " ".join(re.findall(r"\w+", key(prompt)))
    # 'Go on with Poppy. Change nothing, only tell me …': the sentence that says it, in a message that is no long text
    parts = [" ".join(re.findall(r"\w+", key(p))) for p in re.split(r"[.!?;\n]+", prompt)] if len(said.split()) <= 60 else []
    asks = next((s for s in parts if len(s.split()) <= 12 and (WHERE.search(s) or first and GO_ON.search(s))), "")
    known = recipe(home, said, session)  # looks at every message, also when something else is said about it
    return "\n".join(filter(None, [(asks and go_on(rows, asks, [p for p in parts if p != asks], here, talks)) or lesson(said) or known or tidy(home, rows, said, here), stand(said, count)]))
