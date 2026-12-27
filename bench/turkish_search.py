"""What each project adds to a message by itself, on the public question set of AvenoxBeyin (MIT): 700 invented Turkish notes and 400 questions.

  git clone https://github.com/avenoxai/avenoxbeyin
  uv run python bench/turkish_search.py avenoxbeyin [open|closed]

Notes, questions and scoring are theirs and are read from the clone. Both sides go through the hook that a real message goes
through, and all text that the hook adds is counted. Their side comes from their own script, measured at VERSION 3.39.0:
  python3 bench/search_eval.py build --repo . --work DIR
  python3 bench/search_eval.py run --work DIR --set [open|closed] --way hook
"""
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]) / "bench"))
import search_eval as theirs  # noqa: E402
import yaml  # noqa: E402

from onemind.brain import Brain  # noqa: E402
from onemind.hooks import answer  # noqa: E402
from onemind.store import Home  # noqa: E402

closed = "closed" in sys.argv[2:]
rows = theirs.lines("notes.jsonl")
private = {r["id"] for r in rows if r.get("visibility") == "private"}
NOTE = re.compile(r"""(?m)^- Note (?:'(.*?)'|"(.*?)")(?: › .*)? \(\d{4}-\d\d-\d\d\):\n""")

with tempfile.TemporaryDirectory() as folder:
    os.environ["ONEMIND_STATE"] = f"{folder}/state"
    brain = Brain(Home(f"{folder}/home"))
    names = {}
    for r in rows:
        name = f"{r['folder']}/{r['file'].removesuffix('.md')}".strip("/")
        names[r["id"]] = f"{name} {r['id']}" if name in names.values() else name  # ten names occur twice
    for r in rows:
        meta = {k: r[k] for k in ("title", "updated", "project", "status", "visibility") if r.get(k)}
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
    for question in theirs.lines("questions.jsonl"):
        if theirs.closed(question) != closed:
            continue
        earlier = ask(question["previous"], question["id"])[0] if question.get("previous") else []
        records, chars, ms = ask(question["prompt"], question["id"])
        records += [r for r in earlier if r["id"] not in {n["id"] for n in records}]  # still in the conversation
        results.append(theirs.score(question, records, private) | {"chars": chars, "ms": ms})
theirs.report(results, f"OneMind, {'closed' if closed else 'open'}", not closed)
