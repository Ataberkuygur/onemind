"""onemind: the commands a person runs."""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, facts, store
from .store import computers, soon

SOURCE = "git+https://github.com/Ataberkuygur/onemind"


def setup(home, args) -> int:
    from . import clients
    from .brain import Brain
    if "archive-v" in sys.executable:  # uvx: the programs would be sent to a copy that uv may delete any day
        raise ValueError(f"install it first: uv tool install {SOURCE}, then onemind setup")
    home.create()
    brain = Brain(home)
    brain.index()
    everything = brain.notes.all().values()
    print(f"Your folder: {home.root}\nNotes: {len(everything)} in {home.notes}, {len(brain.notes.hidden())} of them locked for the AI")
    chosen, failed = args.client or clients.installed(), 0
    for name in chosen:
        try:
            clients.connect(name, home)
            print(f"  connected      {name}: {clients.NEXT[name]}")
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            failed += 1
            print(f"  NOT connected  {name}: {error}")
    if not chosen:
        print("  No AI program found, so nothing is connected yet. Any MCP client can run:\n  ", clients.hook_line(clients.command(home, "serve")))
        return 1
    if any(e.get("talks") for e in computers(home).values()):
        from . import talks
        talks.timer(home, True)
    if failed < len(chosen):
        print("Then tell one program something you decided, and ask another one about it. `onemind doctor` shows who really came here.")
        print("`onemind import` brings in what Claude Code and Codex already remember about you, so that you do not begin with an empty memory.")
    return failed


def remove(home, args) -> int:
    from . import clients
    failed = 0
    for name in args.client or clients.connected():
        try:
            clients.connect(name, home, add=False)
            print(f"  disconnected      {name}")
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            failed += 1
            print(f"  NOT disconnected  {name}: {error}")
    if not args.client:
        from . import talks
        talks.timer(home, False)
    print(f"Your notes stay in {home.root}\nThe index and lock are in {home.state} and may be deleted.")
    return failed


def doctor(home, args) -> int:
    from . import clients
    from .brain import Brain
    from .hooks import HOOKED
    brain, problems = Brain(home), []
    everything, (claims, bad) = brain.notes.all(), facts.claims(home)
    hidden = set() if home.unlocked() else brain.notes.hidden()

    def called(note) -> str:  # an AI may be the one who asks
        return "a private note" if note.id in hidden and not note.broken else note.id
    problems += [f"{n.id}: not UTF-8, or the lines at the top cannot be read; hidden from the AI until fixed"
                 for n in everything.values() if n.broken]
    try:
        list(store.markdown(home.notes, strict=True))
    except OSError as error:
        problems.append(f"a folder of notes cannot be read, so its notes are missing here and no backup is made: {error}")
    if bad:
        problems.append(f"{bad} lines in {home.facts} cannot be read and are ignored")
    names = brain.notes._names()
    problems += [f"{called(n)}: the link to {target!r} fits several notes" if n.id not in hidden else "a link in a private note fits several notes" for n in everything.values() for target, _ in n.links
                 if target not in everything and len(names.get(store.key(target), [])) > 1]
    brain.index()
    newest = max(store.backups(home), default=None)
    def came(what: str) -> str:
        path = home.state / f"{what}.used"
        return f"{dt.datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H:%M}" if path.exists() else "never"
    programs = []
    for name in clients.CLIENTS:
        if (tools := came(f"{name}.server")) != "never" or name in clients.installed():
            programs.append(f"  {name:<15}started OneMind: {tools}" + (f", hook ran: {came(f'{name}.hook')}" if name in HOOKED else ""))
            if tools != "never" and name in HOOKED and came(f"{name}.hook") == "never":
                problems.append(f"{name} does not remember by itself yet: {clients.NEXT[name]}")
    others = []
    for host, entry in computers(home).items():
        others.append(f"  {host:<15}same memory since {entry.get('last', 'never')}")
        problems += [f"{host}: {entry['error']}"] if entry.get("error") else []
        problems += [f"{host}, not copied: {note}" for note in entry.get("left", [])]
    print(f"onemind {__version__}\nfolder   {home.root}\nnotes    {len(everything)} "
          f"({len(brain.notes.hidden())} private)\nfacts    {len(claims)}"
          f"\nbackup   {newest.name + f' ({store.verify(newest)} files checked)' if newest else 'none yet'}"
          f"\nprivate  {'OPEN to the AI' if home.unlocked() else 'locked'}\nprograms, last time each")
    print("\n".join(programs) or "  none found")
    if others:
        print("other computers", *others, sep="\n")
    print("\n".join(f"  ! {p}" for p in problems[:20]) or "No problems found.")
    if len(problems) > 20:
        print(f"  ! and {len(problems) - 20} more")
    if slow := clients.slow():
        print(f"Tip: {' and '.join(slow)} can ask OneMind much faster now. Close it, run `onemind setup`, and open it again.")
    return bool(problems)


def update(source: str) -> None:
    """In place. `uv tool install --force` deletes the folder first, and Windows stops that halfway while an AI program has OneMind open."""
    if not (Path(sys.prefix) / "uv-receipt.toml").exists():
        raise ValueError("this copy was not installed with `uv tool install`; update it the way you installed it")
    if not (uv := shutil.which("uv")):
        raise ValueError("the uv command was not found")
    # cwd: a project in the current folder may have uv settings of its own
    if subprocess.run([uv, "pip", "install", "--python", sys.executable, "--reinstall-package", "onemind", source], cwd=sys.prefix).returncode:
        raise ValueError("the update did not work; the reason is above")
    subprocess.run([sys.executable, "-P", "-m", "onemind", "--version"])
    # a new version may have to index every note again; that is too long for the first message to wait for
    subprocess.run([sys.executable, "-P", "-m", "onemind", "search", "onemind"], stdout=subprocess.DEVNULL)
    print("Updated. An AI program that is open now uses the new version after its next start.")


def show(rows) -> None:
    from .brain import fact_line
    for row in rows:
        if row.get("type", "fact") == "fact":
            print("•" if row.get("status") != "replaced" else "  (replaced)", row.get("text") or fact_line(row))
        else:
            print(f"• {row['name']}{' › ' + row['heading'] if row['heading'] else ''} ({row['updated']})")
            print("   ", " ".join(row["text"].split())[:220])
    if not rows:
        print("Nothing found.")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="onemind", description="Tell one AI, they all know.")
    parser.add_argument("--home", help="your folder (default: ONEMIND_HOME or ~/OneMind)")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="job", required=True)

    def add(name, help, *arguments):
        command = sub.add_parser(name, help=help)
        for flags, options in arguments:
            command.add_argument(*flags, **options)
    client = (("client",), dict(nargs="*", help="claude-code, codex, claude-desktop, cursor (default: all found)"))
    add("setup", "create the folder and connect your AI programs", client)
    add("remove", "disconnect your AI programs; notes stay", client)
    add("add", "save a thought or link to the inbox", (("text",), dict(nargs="+")))
    add("search", "search notes and facts", (("query",), dict(nargs="+")), (("--history",), dict(action="store_true")))
    add("facts", "show facts and their sources", (("subject",), dict(nargs="*")), (("--history",), dict(action="store_true")))
    add("brief", "one project as text to paste into an AI that is not connected, such as a phone app", (("subject",), dict(nargs="+")))
    add("due", "show open tasks due today or earlier")
    add("web", "see your facts, tasks and notes in the browser")
    add("import", "bring in what Claude Code and Codex remember by themselves, or conversations exported from ChatGPT or Claude",
        (("file",), dict(type=Path, nargs="?", help="the exported file; without it, the memories of the programs on this computer")))
    add("enrich", "let Claude or Codex add search words to older notes, so that they are found in other words too",
        (("program",), dict(nargs="?", default="", choices=["", "claude", "codex"])))
    add("unlock", "let the AI read private notes for a while", (("minutes",), dict(nargs="?", type=float, default=15)))
    add("lock", "close private notes again")
    add("backup", "make a checked backup now")
    add("restore", "unpack a backup into an empty folder", (("file",), dict(type=Path)), (("target",), dict(type=Path)))
    add("sync", "one memory on several computers: connect another one over SSH, or bring all that are connected up to date",
        (("host",), dict(nargs="?", default="", help="as you would give it to ssh, such as anna@192.168.1.20")),
        (("--conversations",), dict(action="store_true", help="also those with Claude Code, so that you go on with them on the other computer")),
        (("--stop",), dict(action="store_true", help="disconnect; every computer keeps what it has")),
        (("--quiet",), dict(action="store_true", help=argparse.SUPPRESS)))
    add("peer", "started by `onemind sync` on another computer")
    add("update", "install the newest version; your AI programs may stay open",
        (("source",), dict(nargs="?", default=SOURCE, help=argparse.SUPPRESS)))
    add("doctor", "check that everything is in order")
    add("serve", "MCP server (started by your AI program)", (("--client",), dict(default="", help="the program that starts it")))
    add("hook", "started by Claude Code and Codex", (("program",), dict()))
    args = parser.parse_args(argv)
    if args.home:
        os.environ["ONEMIND_HOME"] = args.home
    if args.job == "hook":
        from . import hooks
        hooks.main(args.program)
        return 0
    if args.job == "update":
        update(args.source)
        return 0
    if args.job == "restore":
        print(f"{store.restore(args.file, args.target)} files restored to {args.target}")
        return 0
    home = store.Home(new=args.job in {"setup", "remove"})
    if job := {"setup": setup, "remove": remove, "doctor": doctor}.get(args.job):
        return int(job(home, args) or 0)
    if args.job in {"sync", "peer"}:
        from . import sync
        home.state.mkdir(parents=True, exist_ok=True)
        os.chdir(home.state)  # Windows would take an ssh.exe from the folder at hand
        return sync.peer(home) or 0 if args.job == "peer" else sync.sync(home, args.host, args.stop, args.quiet, args.conversations)
    if args.job == "serve":
        from .server import serve
        serve(home, args.client)
    elif args.job == "web":
        from .web import run
        run(home)
    elif args.job == "backup":
        print(f"{(path := store.backup(home))} ({store.verify(path)} files checked)")
    elif args.job == "unlock":
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError("unlock works only when a person types it in a terminal")
        home.unlock(args.minutes)
        print(f"Private notes are open to the AI until {dt.datetime.now() + dt.timedelta(minutes=args.minutes):%H:%M}.")
    elif args.job == "lock":
        home.lock_private()
        print("Private notes are locked.")
    elif args.job == "import":
        from .importer import programs, run
        print(run(home, args.file) if args.file else programs(home))
        soon(home)
    elif args.job == "enrich":
        from .enrich import run
        print(run(home, args.program))
        soon(home)
    else:
        from .brain import Brain
        brain = Brain(home)
        if args.job == "add":
            print("Saved:", brain.capture(" ".join(args.text), f"command line, {dt.date.today()}"))
            soon(home)
        elif args.job == "search":
            show(brain.search(" ".join(args.query), history=args.history))
        elif args.job == "facts":
            show(facts.listing(home, " ".join(args.subject), args.history, home.unlocked()))
        elif args.job == "brief":
            print(brain.brief(" ".join(args.subject)))
        elif args.job == "due":
            show(facts.agenda(home, home.unlocked()))
    return 0


def entry() -> None:
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError) as error:
        sys.exit(f"onemind: {error}")
