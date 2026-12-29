"""Attempts to break it: lost data, an open private note, an untrue answer."""
import json
import os
import stat
import zipfile

import pytest

from onemind import clients, facts, heard, importer, store
from onemind.brain import Brain
from onemind.notes import Notes
from onemind.store import Conflict, Home

posix = pytest.mark.skipif(os.name == "nt", reason="needs links or modes that Windows gives to administrators only")


def put(home, name, text):
    path = home.notes / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


@posix
def test_links_are_neither_read_nor_written_through(home, notes, tmp_path):
    secret = put(home, "private/Target.md", "zebra")
    outside = tmp_path / "outside"
    outside.mkdir()
    (home.notes / "Alias.md").symlink_to(secret)
    (home.notes / "imported").symlink_to(outside)
    with pytest.raises(ValueError):
        notes.add("Alias", "x")
    with pytest.raises(ValueError):
        notes.add("New", "x", folder="imported")
    export = tmp_path / "e.json"
    export.write_text(json.dumps([{"uuid": "1", "name": "N", "created_at": "2026-01-02T10:00:00Z", "chat_messages": [{"sender": "human", "text": "a"}]}]))
    with pytest.raises(ValueError):
        importer.run(home, export)
    assert secret.read_text() == "zebra" and not list(outside.iterdir())
    assert Brain(home).search("zebra") == [] and "Alias" not in notes.all()
    assert "notes/Alias.md" not in zipfile.ZipFile(store.backup(home)).namelist()


def test_a_locked_private_fact_answers_nothing(home):
    say = lambda value, kind="user", private=True: facts.record(home, "Health", "note", value, kind, "chat", private=private)  # noqa: E731
    home.unlock(5)
    say("zebra")
    home.lock_private()
    for answer in (say("x", "proposal"), say("zebra"), say("other"), say("public", private=False)):
        assert "zebra" not in json.dumps(answer) and not {"current", "replaced", "status"} & (set(answer) if "Saved as private" in str(answer) else set())
    assert "other privacy" not in str(say("public 2", private=False))


def test_a_note_made_private_is_not_served_from_the_index(home):
    put(home, "A.md", "zebra passage")
    brain = Brain(home)
    index = brain.index()
    found = index.search("zebra")
    put(home, "A.md", "---\nprivate: true\n---\nzebra passage")
    assert brain._hits(found) == []


def test_one_folder_has_one_lock_however_it_is_typed(tmp_path, monkeypatch):
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    first = Home(tmp_path / "Wiki")
    if not (tmp_path / "wiki").exists():
        pytest.skip("this disk tells upper and lower case apart")
    assert first.state == Home(tmp_path / "wiki").state


def test_an_imported_conversation_may_be_moved(home, tmp_path):
    export = tmp_path / "e.json"
    export.write_text(json.dumps([{"uuid": "u-1", "name": "Plan", "created_at": "2026-01-02T10:00:00Z",
                                   "chat_messages": [{"sender": "human", "text": "zebra"}]}]))
    importer.run(home, export)
    file = next(home.notes.rglob("*.md"))
    (home.notes / "private").mkdir()
    file.rename(home.notes / "private" / file.name)
    assert importer.run(home, export).startswith("0 conversations saved")
    assert Brain(home).search("zebra", history=True) == []


@pytest.mark.parametrize("text", ["zebra #private", "zebra\n\n#özel/sağlık", "---\nprivate: true\nzebra", "---\ntags: health, private\n---\nzebra"])
def test_every_way_of_saying_private(home, text):
    put(home, "A.md", text)
    brain = Brain(home)
    assert brain.search("zebra") == [] and "zebra" not in brain.for_prompt("zebra neydi")[0]


def test_names_and_warnings_do_not_give_a_private_note_away(home):
    put(home, "Plan.md", "---\naliases: [x]\n---\nopen")
    put(home, "Diary.md", "---\nprivate: true\naliases: [x]\nsupersedes: Plan\n---\nsecret")
    brain = Brain(home)
    assert brain.read("x")["name"] == "Plan"
    assert "Diary" not in json.dumps([brain.read("Plan"), brain.search("open", history=True)]) + brain.session("plan")
    with pytest.raises(KeyError) as hidden:
        brain.read("Diary")
    with pytest.raises(KeyError) as missing:
        brain.read("Other")
    assert str(hidden.value).replace("Diary", "") == str(missing.value).replace("Other", "")


def test_odd_line_separators_do_not_lose_a_fact(home):
    facts.record(home, "Poppy", "day", "Monday", "inference", "guess")
    facts.record(home, "Poppy", "day", "Friday", "user", "chat\u2028next\u0085line")
    assert facts.claims(home)[1] == 0 and facts.listing(home)[0]["value"] == "Friday"


def test_a_change_during_a_retry_is_not_overwritten(tmp_path, monkeypatch):
    path, real, calls = tmp_path / "a.md", os.replace, []

    def busy(source, target):
        calls.append(1)
        if len(calls) == 1:
            path.write_bytes(b"theirs")
            raise PermissionError
        real(source, target)
    path.write_bytes(b"old")
    monkeypatch.setattr(store.os, "replace", busy)
    monkeypatch.setattr(store, "RETRY", True)
    with pytest.raises(Conflict):
        store.write(path, b"ours", expected=b"old")
    assert path.read_bytes() == b"theirs"


@posix
def test_files_stay_as_closed_as_they_were(home, notes, tmp_path, monkeypatch):
    path = put(home, "A.md", "x")
    path.chmod(0o600)
    notes.update("A", "more")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    monkeypatch.setattr(clients.Path, "home", lambda: tmp_path)
    config = tmp_path / ".cursor/mcp.json"
    config.parent.mkdir()
    config.write_text("{}")
    config.chmod(0o600)
    clients.connect("cursor", home)
    assert {stat.S_IMODE(p.stat().st_mode) for p in config.parent.iterdir()} == {0o600}


@pytest.mark.parametrize("place", ["vault", ".", "../elsewhere"])
def test_a_restored_memory_shows_its_notes(tmp_path, monkeypatch, place):
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    root = tmp_path / "wiki"
    root.mkdir()
    (root / "onemind.toml").write_text(f'notes = "{place}"\nunlabelled = "open"\n')
    home = Home(root)
    home.create()
    Notes(home).add("Hello", "x")
    store.restore(store.backup(home), tmp_path / "back")
    again = Home(tmp_path / "back")
    assert list(Notes(again).all()) == ["Hello"] and again.settings()["unlabelled"] == "open"


def test_backups_delete_only_backups(home, notes, monkeypatch):
    notes.add("A", "x")
    home.backups.mkdir()
    theirs = home.backups / "onemind-0000.zip"
    theirs.write_bytes(b"not ours")
    monkeypatch.setattr(store, "KEEP_BACKUPS", 2)
    for _ in range(4):
        store.backup(home)
    assert theirs.exists() and len(store.backups(home)) == 2


def test_front_matter_that_cannot_be_changed_safely_is_left_alone(home, notes):
    path = put(home, "A.md", "---\nupdated: &d 2025-01-01\ncreated: *d\n---\nx\n")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        notes.update("A", "more")
    assert path.read_bytes() == before


@pytest.mark.parametrize("minutes", [float("inf"), float("nan"), 0, -5, 100000])
def test_the_lock_opens_only_for_a_while(home, minutes):
    with pytest.raises(ValueError):
        home.unlock(minutes)
    assert not home.unlocked()


def test_a_proposed_deadline_is_not_a_confirmation(home):
    facts.record(home, "Poppy", "contract", "send", "user", "chat", "2026-01-01", task="open", due="2026-02-01")
    answer = facts.record(home, "Poppy", "contract", "send", "proposal", "idea", "2026-01-02", task="open", due="2026-03-01")
    assert answer["status"] == "unconfirmed" and answer["current"]["value"] == "send"


@posix
def test_a_failed_setup_keeps_the_old_connection(home, tmp_path, monkeypatch):
    log = tmp_path / "log"
    tool = tmp_path / "codex"
    tool.write_text(f"#!/bin/sh\nprintf '%s ' \"$2\" >> '{log}'\nexit 1\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    with pytest.raises(ValueError):
        clients.connect("codex", home)
    assert log.read_text() == "add "



def test_the_folder_is_not_read_again_for_every_note(home, monkeypatch):
    for n in range(60):
        put(home, f"n{n}.md", f"kombi {n}")
    put(home, "gizli.md", "x #private")
    calls, real = [], store.markdown
    monkeypatch.setattr("onemind.notes.markdown", lambda *a, **k: calls.append(1) or real(*a, **k))
    Brain(home).for_prompt("kombi basıncı neydi")
    assert len(calls) < 40


@pytest.mark.parametrize("data", [
    b"---\ntags: #private\n---\nzebra", b"---\ntags:\n  - #private\n---\nzebra", b"---\nPrivate: true\n---\nzebra", b"---\ntag: private\n---\nzebra",
    b"---\nprivate: evet\n---\nzebra", "---\nprivate: true\n---\nzebra".encode("utf-16"), "---\nözel: true\n---\nzebra".encode("cp1254")])
def test_more_ways_of_saying_private(home, data):
    (home.notes / "A.md").write_bytes(data)
    assert Notes(home).seen() == {}


def test_replacing_a_private_note_keeps_it_private(home, notes):
    put(home, "A.md", "#private zebra")
    home.unlock(5)
    notes.update("A", "all new", mode="replace", expected_revision=notes.find("A").revision)
    home.lock_private()
    assert notes.seen() == {} and "all new" in notes.all()["A"].body


def test_one_vanishing_file_does_not_hide_the_others(home, monkeypatch):
    for n in range(9):
        put(home, f"n{n}.md", "x")
    real = store.os.scandir

    class Gone:
        def __init__(self, entry):
            self.entry = entry

        def __getattr__(self, name):
            return getattr(self.entry, name)

        def stat(self):
            raise FileNotFoundError

    class Listing(list):
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *_: None  # noqa: E731
    monkeypatch.setattr(store.os, "scandir", lambda p: Listing(Gone(e) if e.name == "n4.md" else e for e in real(p)))
    assert len(list(store.markdown(home.notes))) == 8


@posix
def test_no_backup_is_better_than_an_empty_one(home, notes):
    notes.add("A", "x")
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    home.notes.chmod(0)
    try:
        with pytest.raises(OSError):
            store.backup(home)
    finally:
        home.notes.chmod(0o700)
    assert store.backups(home) == []
    assert stat.S_IMODE(store.backup(home).stat().st_mode) == 0o600


def test_the_lock_needs_a_person(home, capsys):
    from onemind import cli
    with pytest.raises(ValueError):
        cli.main(["unlock"])  # there is no terminal here
    assert not home.unlocked()


def test_a_folder_is_found_whatever_its_capitals(home, notes):
    put(home, "projeler/a.md", "x")
    assert notes.add("B", "x", folder="Projeler").id == "projeler/B"


def test_a_date_typed_by_hand_is_reported_not_fatal(home):
    facts.record(home, "Poppy", "contract", "send", "user", "chat", task="open", due="2026-01-02")
    path = next(home.facts.glob("*.jsonl"))
    path.write_bytes(path.read_bytes().replace(b"2026-01-02", b"02.01.2026"))
    assert facts.claims(home)[1] == 1 and "Today is" in Brain(home).session()


def test_a_damaged_index_is_made_again(home, notes):
    notes.add("Kombi", "1,5 bar")
    Brain(home).index().db.close()
    next(home.state.glob("index-*.sqlite3")).write_bytes(b"not a database, but long enough to look like one" * 50)
    assert Brain(home).search("kombi")


def test_a_half_emoji_does_not_stop_an_import(home, tmp_path):
    export = tmp_path / "e.json"
    export.write_text('[{"uuid": "1", "name": "N", "created_at": "2026-01-02T10:00:00Z", "chat_messages": [{"sender": "human", "text": "a \\ud83d b"}]}]')
    assert importer.run(home, export).startswith("1 conversations saved")


def test_the_hook_command_survives_a_windows_shell():
    line = clients.hook_line([r"C:\Users\Ada B\uv\python.exe", "-m", "onemind", "--home", r"C:\Users\Ada B\OneMind", "hook"], windows=True)
    assert line == '"C:/Users/Ada B/uv/python.exe" -m onemind --home "C:/Users/Ada B/OneMind" hook'



def test_a_reminder_is_given_once_a_day(home):
    facts.record(home, "Contract", "send", "to Selin", "user", "chat", task="open", due="2026-01-02")
    assert "tell the user once" in Brain(home).session()
    again = Brain(home).session()
    assert "tell the user once" not in again and "only if they ask" in again and "to Selin" in again


def test_a_proposal_is_never_shown_without_the_decision(home):
    facts.record(home, "Poppy", "day", "Friday", "decision", "chat", "2026-01-02")
    facts.record(home, "Poppy", "day", "Monday", "proposal", "idea", "2026-01-04")
    assert [row["value"] for row in Brain(home).search("Poppy Monday")] == ["Friday", "Monday"]
    assert [row["value"] for row in Brain(home).search("Poppy Monday", limit=1)] == ["Friday"]


def test_replacing_checked_words_with_unchecked_ones_is_not_silent(home):
    from onemind import heard
    heard.listen(home, "Poppy is 120 euros, decided", "claude-code")
    home.listens = "claude-code"
    facts.record(home, "Poppy", "price", "120 euros", "decision", '"Poppy is 120 euros"', "2026-01-02")
    home.listens = False
    say = lambda value, day, **more: facts.record(home, "Poppy", "price", value, "decision", "chat", day, **more)  # noqa: E731
    now = lambda: next(c for c in facts.listing(home) if c["status"] == "current")  # noqa: E731
    say("120 euros", "2026-01-03")
    assert "warning" not in now()
    say("500 euros", "2026-01-04")
    say("600 euros", "2026-01-05")
    assert now()["value"] == "600 euros" and "'120 euros'" in now()["warning"]
    say("600 euros", "2026-01-06", typed=True)
    assert "warning" not in now()


def test_a_second_name_for_the_same_thing_is_pointed_out(home):
    facts.record(home, "Poppy", "price", "100", "decision", "chat")
    facts.record(home, "Poppy", "diagnosis", "x", "user", "chat", private=True)
    answer = facts.record(home, "Poppy", "cost", "120", "decision", "chat")
    assert answer["other_keys"] == ["price"]
    assert "other_keys" not in facts.record(home, "Poppy", "price", "120", "decision", "chat")


def test_doubts_about_one_project_stay_out_of_another(home):
    for project in ("Poppy", "Beta"):
        facts.record(home, project, "day", "Friday", "decision", "chat", "2026-01-02")
        facts.record(home, project, "day", "Monday", "proposal", "idea", "2026-01-04")
    text = Brain(home).session("/work/beta")
    assert "Beta" in text and "Poppy" not in text


@pytest.mark.parametrize("text", ["(#private) zebra", "zebra #o\u0308zel", "---\n# draft\nprivate: true\nzebra", "---\n\n- a\nTags: private\nzebra"])
def test_a_mark_of_privacy_counts_however_it_is_written(home, notes, text):
    put(home, "A.md", text)
    assert notes.hidden() == {"A"} and Brain(home).search("zebra") == []


@pytest.mark.parametrize("text", ["---\n\nzebra. Note: x", "[zebra](#private)", "https://example.com/#private zebra"])
def test_what_only_looks_like_a_mark_hides_nothing(home, notes, text):
    put(home, "A.md", text)
    assert notes.hidden() == set()


def test_an_inbox_by_another_spelling_retires_nothing(home, notes):
    put(home, "Plan.md", "zebra")
    put(home, "Inbox/x.md", "[[Plan|supersedes]]")
    assert notes.retired() == {} and "Inbox: 1" in Brain(home).session()
    notes.archive("Inbox/x")
    assert "Inbox:" not in Brain(home).session()


@posix
def test_a_fact_is_not_written_through_a_link(home, tmp_path):
    other = tmp_path / "other.txt"
    other.write_text("theirs\n")
    (home.facts / f"{home.machine()}.jsonl").symlink_to(other)
    with pytest.raises(ValueError, match="link"):
        facts.record(home, "A", "k", "v", "user", "chat")
    assert other.read_text() == "theirs\n"


def test_a_fact_without_a_source_is_counted_as_unreadable(home):
    (home.facts / "x.jsonl").write_text(json.dumps(dict(id="1", subject="A", key="k", value="v", kind="user", effective_at="2026-01-01", recorded_at="2026")))
    assert facts.claims(home) == ([], 1)


@posix
@pytest.mark.skipif(os.name == "posix" and os.geteuid() == 0, reason="root reads everything")
def test_a_facts_folder_that_cannot_be_read_stops_the_backup(home):
    facts.record(home, "A", "k", "v", "user", "chat")
    home.facts.chmod(0)
    try:
        with pytest.raises(OSError):
            store.backup(home)
    finally:
        home.facts.chmod(0o700)
    assert store.backups(home) == []


def test_two_memories_keep_their_own_backups(home, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "KEEP_BACKUPS", 1)
    other = Home(tmp_path / "other")
    other.create()
    other.backups = home.backups
    mine = store.backup(home)
    for _ in range(3):
        store.backup(other)
    assert store.backups(home) == [mine] and len(store.backups(other)) == 1


@pytest.mark.parametrize("line", ['"notes" = "../old"', "notes = '../old'", '"no\\u0074es" = "../old"'])
def test_a_restored_memory_never_writes_into_the_old_one(tmp_path, line):
    root = tmp_path / "wiki"
    root.mkdir()
    (root / "onemind.toml").write_text(line + "\n")
    home = Home(root)
    home.create()
    Notes(home).add("A", "x")
    store.restore(store.backup(home), tmp_path / "back")
    again = Home(tmp_path / "back", new=False)
    again.create()  # the facts folder is there although there was no fact
    assert again.notes == again.root / "notes" and list(Notes(again).all()) == ["A"]


def test_only_our_line_leaves_a_shared_hook_group(home, tmp_path):
    settings = tmp_path / "settings.json"
    clients._hooks(settings, "claude-code", home, True)
    now = json.loads(settings.read_text())
    now["hooks"]["SessionStart"][0]["hooks"].append({"type": "command", "command": "echo hi"})
    settings.write_text(json.dumps(now))
    clients._hooks(settings, "claude-code", home, True)
    clients._hooks(settings, "claude-code", home, False)
    assert json.loads(settings.read_text()) == {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}


def test_a_failed_removal_is_not_called_a_success(home, monkeypatch, capsys):
    from onemind import cli

    def refuse(*words):
        raise ValueError(answer)
    monkeypatch.setattr(clients.shutil, "which", lambda name: name if name == "codex" else None)
    monkeypatch.setattr(clients, "_run", refuse)
    answer = "Permission denied"
    assert cli.main(["remove"]) == 1 and "NOT disconnected  codex" in capsys.readouterr().out
    answer = "No MCP server named 'onemind' found."
    assert cli.main(["remove"]) == 0


def test_hooks_go_even_when_the_program_is_not_found(home, monkeypatch, capsys):
    from onemind import cli
    settings = clients.Path.home() / ".codex/hooks.json"
    settings.parent.mkdir()
    clients._hooks(settings, "codex", home, True)
    monkeypatch.setattr(clients.shutil, "which", lambda name: None)
    assert cli.main(["remove"]) == 1 and "codex mcp remove onemind" in capsys.readouterr().out
    assert json.loads(settings.read_text()) == {}


def test_an_old_page_cannot_undo_what_came_after_it(home):
    from onemind import web
    old = facts.record(home, "Poppy", "price", "100", "user", "chat")["id"]
    facts.record(home, "Poppy", "price", "200", "user", "chat")
    page = dict(subject="Poppy", key="price", value="100", withdrawn=True)
    with pytest.raises(Conflict):
        web._post(Brain(home), "/api/fact", page | {"id": old})
    assert facts.listing(home)[0]["value"] == "200"


def test_what_holds_from_tomorrow_can_be_taken_back_today(home):
    import datetime as dt
    facts.record(home, "Poppy", "price", "100", "user", "chat", (dt.date.today() + dt.timedelta(days=1)).isoformat())
    facts.record(home, "Poppy", "price", "100", "user", "browser", typed=True, withdrawn=True)
    assert facts.listing(home) == []


def test_every_due_task_is_told_even_a_long_one(home):
    for n in range(3):
        facts.record(home, f"T{n}", "send", "x" * 900, "user", "chat", task="open", due="2026-01-02")
    text = Brain(home).session()
    assert all(f"- T{n} / send" in text for n in range(3)) and "(cut, search" in text


def test_the_brief_leaves_out_the_wishes_of_another_customer(home):
    facts.record(home, "Alpha", "day", "Friday", "decision", "chat")
    facts.record(home, "Beta customer preferences", "tone", "zebra", "user", "chat")
    facts.record(home, "My work preferences", "mail", "short", "user", "chat")
    text = Brain(home).brief("Alpha")
    assert "zebra" not in text and "short" in text


def test_a_changed_fact_is_shown_once(home):
    facts.record(home, "Alpha", "day", "Friday", "decision", "chat")
    facts.record(home, "Alpha", "day", "Monday", "decision", "chat")
    assert Brain(home).for_prompt("Alpha day")[0].count("Monday") == 1


@pytest.mark.parametrize("text", [
    "private: true\nzebra", "\n---\nprivate: true\n---\nzebra", " ---\nprivate: true\n ---\nzebra", "---\rprivate: true\r---\rzebra",
    "---\nprivate: true\nprivate: false\n---\nzebra", "---\ntags: [private]\ntags: [work]\n---\nzebra", "---\nprivate: 'true '\n---\nzebra",
    "---\nPRİVATE: true\n---\nzebra", "# Diary\n\nözel: evet\nzebra", "Tags: work, özel\n\nzebra", "---\na: 1\n---\n\n---\nscope: personal\n---\nzebra"])
def test_a_mark_at_the_top_hides_however_it_is_written(home, text):
    put(home, "Diary.md", text)
    brain = Brain(home)
    assert brain.search("zebra", history=True) == [] and brain.notes.seen() == {}
    pasted = brain.notes.add("Pasted", text)
    assert brain.notes.private(pasted)


def test_a_note_that_only_talks_about_marks_stays_open(home):
    put(home, "Package.md", 'Our settings:\n\n```\n{\n  "private": true\n}\n```\nvisibility: private is what GitHub calls it')
    assert Brain(home).search("package")


@pytest.mark.parametrize("change", ["archive", "link"])
def test_no_change_takes_the_mark_away(home, notes, change):
    put(home, "Peer.md", "x")
    put(home, "Diary.md", "---\nstatus: current #private\nlinks: []\n---\nzebra" if change == "archive" else "---\nlinks: [] #private\n---\nzebra")
    home.unlock(1)
    notes.archive("Diary") if change == "archive" else notes.link("Diary", "Peer")
    home.lock_private()
    assert "Diary" in notes.hidden() and Brain(home).search("zebra", history=True) == []


def test_hiding_unlabelled_notes_works_in_a_program_that_is_running(home):
    put(home, "Diary.md", "zebra")
    brain = Brain(home)
    assert brain.search("zebra")
    (home.root / "onemind.toml").write_text('unlabelled = "Private"')
    assert brain.search("zebra") == [] and brain.notes.seen() == {}
    (home.root / "onemind.toml").write_text("unlabelled = [")
    with pytest.raises(ValueError, match="onemind.toml"):
        brain.search("zebra")


@pytest.mark.parametrize("folder", [".", "private", "private/notes"])
def test_a_private_folder_is_private_as_a_whole(tmp_path, monkeypatch, folder):
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    root = tmp_path / ("private" if folder == "." else "wiki")
    root.mkdir()
    (root / "onemind.toml").write_text(f'notes = "{folder}"')
    home = Home(root)
    put(home, "Diary.md", "zebra")
    assert Brain(home).search("zebra") == []


def test_a_note_made_private_between_two_looks_is_not_shown(home, notes):
    path, look = put(home, "Diary.md", "draft"), notes._without

    def save_first(hidden):
        path.write_text("zebra #private")
        return look(hidden)
    notes._without = save_first
    assert "zebra" not in str([n.body for n in notes.seen().values()])
    assert notes.seen() == {}


@posix
def test_an_unreadable_folder_is_no_empty_folder(home, tmp_path, capsys):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    from onemind import cli
    export = tmp_path / "e.json"
    export.write_text(json.dumps([{"uuid": "1", "name": "N", "created_at": "2026-01-02T10:00:00Z", "chat_messages": [{"sender": "human", "text": "a"}]}]))
    folder = put(home, "private/A.md", "x").parent
    folder.chmod(0)
    try:
        with pytest.raises(OSError):
            importer.run(home, export)
        assert cli.main(["doctor"]) == 1 and "cannot be read" in capsys.readouterr().out
    finally:
        folder.chmod(0o700)


@posix
def test_a_read_only_note_is_not_changed(home, notes):
    if os.geteuid() == 0:
        pytest.skip("root writes everything")
    put(home, "A.md", "x").chmod(0o444)
    with pytest.raises(OSError, match="read-only"):
        notes.update("A", "more")


def test_a_replacement_without_text_is_refused(home, notes):
    notes.add("A", "long work")
    with pytest.raises(ValueError, match="empty"):
        notes.update("A", "", "replace", expected_revision=notes.find("A").revision)


def test_capital_endings_are_notes_too(home):
    put(home, "A.MD", "zebra")
    assert Brain(home).search("zebra") and store.verify(store.backup(home)) == 1


def test_an_exact_path_wins_over_a_name_that_fits_twice(home, notes):
    put(home, "Plan.md", "x")
    put(home, "old/Plan.md", "x")
    put(home, "New.md", "---\nlinks: [{to: Plan, relation: supersedes}, {to: old/Plan, relation: invented}]\n---\nx")
    assert notes.graph() == [("New", "related", "old/Plan"), ("New", "supersedes", "Plan")] and Brain(home).read("old/Plan")


@pytest.mark.parametrize("new", [True, False])
def test_a_hook_of_the_user_that_runs_onemind_stays(home, tmp_path, monkeypatch, new):
    monkeypatch.setattr(clients, "_asks_server", lambda program: False)
    path = tmp_path / "settings.json"
    mine = {"hooks": [{"type": "command", "command": "python -m onemind backup"}]}
    path.write_text(json.dumps({"hooks": {"SessionStart": [mine]}}))
    clients._hooks(path, "claude-code", home, True)
    monkeypatch.setattr(clients, "_asks_server", lambda program: new)  # an old hook gives way to the one that asks the open server
    clients._hooks(path, "claude-code", home, True)
    clients._hooks(path, "claude-code", home, True)
    assert json.loads(path.read_text())["hooks"]["SessionStart"][0] == mine
    assert (path.read_text().count("hook claude-code"), path.read_text().count('"mcp_tool"')) == ((1, 1) if new else (2, 0))
    clients._hooks(path, "claude-code", home, False)
    assert json.loads(path.read_text())["hooks"] == {"SessionStart": [mine]}


def test_a_line_without_a_time_does_not_stop_the_others(home):
    facts.record(home, "Poppy", "price", "100", "user", "chat")
    with next(home.facts.glob("*.jsonl")).open("a") as file:
        file.write(json.dumps({"id": "x", "subject": "a", "key": "b", "value": "c", "source": "d", "kind": "user", "effective_at": "2026-01-01", "recorded_at": None}) + "\n")
    assert len(facts.listing(home)) == 1 and facts.claims(home)[1] == 1


def test_the_value_before_is_one_that_held(home):
    for value, kind, day in (("100", "user", "01"), ("120", "observation", "02"), ("130", "user", "03")):
        facts.record(home, "Poppy", "price", value, kind, "chat", f"2026-01-{day}")
    assert [b["value"] for b in Brain(home)._facts()[0]["before"]] == ["100"]


def test_the_wishes_of_a_customer_are_not_the_users(home):
    facts.record(home, "Beta customer preferences", "payment", "Net 60", "user", "chat")
    facts.record(home, "Preferences", "mail", "short", "user", "chat")
    assert "Net 60" not in Brain(home).session("Alpha") and "short" in Brain(home).session("Alpha")


def test_long_sources_do_not_hold_up_a_reminder(home):
    for n in range(6):
        facts.record(home, "Poppy", f"task {n}", "call", "user", "x" * 3000, task="open", due=f"2026-01-0{n + 1}")
    brain = Brain(home)
    assert "task 0" in brain.session() and "task 5" in brain.session()


@pytest.mark.parametrize("folder", ["../private", "../private/Journal", "private", "{}/private/x"])
def test_a_private_folder_stays_private_in_its_backup(tmp_path, monkeypatch, folder):
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    root = tmp_path / "wiki"
    root.mkdir()
    (root / "onemind.toml").write_text(f"notes = '{folder.format(tmp_path)}'")
    home = Home(root)
    home.create()
    put(home, "Diary.md", "zebra")
    assert Brain(home).search("zebra") == []
    store.restore(store.backup(home), tmp_path / "back")
    again = Brain(Home(tmp_path / "back"))
    assert again.search("zebra") == [] and len(again.notes.all()) == 1


@pytest.mark.parametrize("above", ["private: true\n\n", "", "broken"])
def test_a_conversation_made_private_is_not_imported_again(home, tmp_path, above):
    export = tmp_path / "e.json"
    export.write_text(json.dumps([{"uuid": "11-22", "name": "Diary", "created_at": "2026-01-02T10:00:00Z", "chat_messages": [{"sender": "human", "text": "zebra"}]}]))
    importer.run(home, export)
    path = next(home.notes.rglob("*.md"))
    text = path.read_text()
    put(home, "private/Mine.md", text.replace("title: Diary", "title: Diary: x") if above == "broken" else above + text)
    path.unlink()
    assert importer.run(home, export).startswith("0 conversations") and Brain(home).search("zebra", history=True) == []


def test_words_that_only_begin_like_a_mark_hide_nothing(home, notes):
    put(home, "A.md", "---\ntags: [private-equity, work/private]\n---\nzebra")
    put(home, "B.md", "private:\u00a0true\nzebra")
    assert notes.hidden() == {"B"}


def test_a_mark_outlives_the_text_even_in_a_private_folder(home, notes):
    put(home, "private/A.md", "private: true\nold")
    home.unlock(1)
    notes.update("private/A", "new", "replace", expected_revision=notes.find("private/A").revision)
    (home.notes / "private/A.md").rename(home.notes / "A.md")
    assert notes.hidden() == {"A"}


def test_a_name_that_ends_in_md_is_not_the_one_without(home, notes):
    for name in ("Draft", "Draft.md", "Final"):
        notes.add(name, "x")
    notes.link("Final", "Draft.md", "supersedes")
    assert set(notes.retired()) == {"Draft.md"}


def test_what_the_user_added_to_our_server_entry_stays(home, tmp_path):
    path = tmp_path / "mcp.json"
    clients._json_server(path, "cursor", home, True)
    data = json.loads(path.read_text())
    data["mcpServers"]["onemind"]["env"] = {"LANG": "C"}
    path.write_text(json.dumps(data))
    clients._json_server(path, "cursor", home, True)
    assert json.loads(path.read_text())["mcpServers"]["onemind"]["env"] == {"LANG": "C"}


def test_a_task_the_ai_only_proposed_is_no_reminder(home):
    facts.record(home, "Studio", "venue", "book the hall", "proposal", "AI", task="open", due="2026-01-01")
    home.listens = "codex"
    heard.listen(home, "hello there my friend", "codex")
    facts.record(home, "Invoice", "payment", "pay today", "user", '"please pay today"', task="open", due="2026-01-01")
    assert facts.agenda(home) == [] and "## Due" not in Brain(home).session()


def test_new_messages_in_an_imported_conversation_are_mentioned(home, tmp_path):
    export, chat = tmp_path / "e.json", {"uuid": "1", "name": "N", "created_at": "2026-01-02T10:00:00Z", "chat_messages": [{"sender": "human", "text": "a"}]}
    export.write_text(json.dumps([chat]))
    importer.run(home, export)
    assert "changed since" not in importer.run(home, export)
    chat["chat_messages"].append({"sender": "human", "text": "cinnamon"})
    export.write_text(json.dumps([chat]))
    assert "1 of those that were there have changed since" in importer.run(home, export)
