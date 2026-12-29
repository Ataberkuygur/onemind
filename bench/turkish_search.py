"""What OneMind adds to a message by itself, measured with invented Turkish notes and questions.

  git clone https://github.com/avenoxai/avenoxbeyin   # the questions and the scoring are theirs (MIT)
  uv run python bench/turkish_search.py avenoxbeyin [open|closed|sealed|last|outdated] [--detail] [--asked FOLDER]

Every question goes through the hook that a real message goes through, and all text that the hook adds is counted. Tune on
`open`, `sealed` and `outdated`. `closed` and `last` are looked at once, at the end.
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("which", nargs="?", default="open")
parser.add_argument("--asked", type=Path)
parser.add_argument("--detail", action="store_true")
parser.add_argument("--out", type=Path)
args = parser.parse_args()

sys.path.insert(0, str(args.folder / "bench"))
import search_eval as theirs  # noqa: E402
import yaml  # noqa: E402

from onemind.brain import Brain  # noqa: E402
from onemind.hooks import answer  # noqa: E402
from onemind.store import Home  # noqa: E402

which = args.which
secret = which in ("closed", "last")
if which == "outdated":
    rows, questions = theirs.lines("outdated_notes.jsonl"), theirs.lines("outdated_questions.jsonl")
elif which in ("sealed", "last"):
    rows, questions = theirs.lines("notes.jsonl") + theirs.lines("sealed_notes.jsonl"), theirs.lines(f"{which}_questions.jsonl")
else:
    rows, questions = theirs.lines("notes.jsonl"), [q for q in theirs.lines("questions.jsonl") if theirs.closed(q) == secret]
private = {r["id"] for r in rows if r.get("visibility") == "private"}
asked = {}
if args.asked:
    for stem in ["outdated_notes"] if which == "outdated" else ["notes", "sealed_notes"] if which in ("sealed", "last") else ["notes"]:
        for line in (args.asked / f"{stem}.jsonl").read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            asked[entry["id"]] = entry["asked"]
NOTE = re.compile(r"""(?m)^- Note (?:'(.*?)'|"(.*?)")(?: › .*)? \(\d{4}-\d\d-\d\d\):\n""")

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    os.environ["ONEMIND_STATE"] = f"{folder}/state"
    brain = Brain(Home(f"{folder}/home"))
    names = {}
    for r in rows:
        name = f"{r['folder']}/{r['file'].removesuffix('.md')}".strip("/")
        names[r["id"]] = f"{name} {r['id']}" if name in names.values() else name  # ten names occur twice
    for r in rows:
        meta = {k: r[k] for k in ("title", "updated", "project", "status", "visibility") if r.get(k)}
        if args.asked:
            meta["asked"] = asked[r["id"]]
        if r.get("supersedes"):
            meta["supersedes"] = names.get(r["supersedes"], r["supersedes"])
        path = brain.home.notes / f"{names[r['id']]}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\n{yaml.safe_dump(meta, allow_unicode=True)}---\n{r['body']}\n", encoding="utf-8")
    ids = {name: id for id, name in names.items()}

    def ask(prompt, session):
        start = time.perf_counter()
        text = answer(brain, {"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt})
        ms, parts = (time.perf_counter() - start) * 1000, NOTE.split(text)
        return [{"id": ids[a or b], "text": body} for a, b, body in zip(parts[1::3], parts[2::3], parts[3::3], strict=True)], len(text), ms

    ask("merhaba", "warm")  # builds the index once
    results = []
    for question in questions:
        earlier = ask(question["previous"], question["id"])[0] if question.get("previous") else []
        records, chars, ms = ask(question["prompt"], question["id"])
        records += [r for r in earlier if r["id"] not in {n["id"] for n in records}]  # still in the conversation
        results.append(theirs.score(question, records, private) | {"chars": chars, "ms": ms})
theirs.report(results, f"OneMind, {which}", args.detail and not secret)
if args.out and not secret:
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
