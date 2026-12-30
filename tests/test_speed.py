"""What is kept from one start to the next saves time and must never show something old."""
import json
import os
import subprocess
import sys

import pytest

from onemind import facts
from onemind.brain import Brain
from onemind.hooks import answer
from onemind.notes import Notes
from onemind.store import Conflict, Home, own


def older(path, seconds=60):
    """As if it had been written a while ago: what is a moment old is not kept."""
    stat = path.stat()
    os.utime(path, (stat.st_atime - seconds, stat.st_mtime - seconds))


def test_the_next_start_does_not_read_the_notes_again(home, notes, monkeypatch):
    path = notes.add("Boiler", "The boiler is serviced in March", source="x").path
    older(path)
    first = Notes(home).all()["Boiler"]
    monkeypatch.setattr("onemind.notes.parse", lambda *a: pytest.fail("read again"))
    again = Notes(home).all()["Boiler"]
    assert (again.title, again.updated, again.revision, again.links) == (first.title, first.updated, first.revision, first.links)
    monkeypatch.undo()
    assert "March" in again.body  # the text comes when it is needed


def test_a_note_made_private_or_changed_is_seen_at_the_next_start(home, notes):
    path = notes.add("Boiler", "The boiler is serviced in March", source="x").path
    older(path)
    Brain(home).index()
    assert Brain(home).search("boiler")
    path.write_text("---\nprivate: true\n---\n# Boiler\n\nserviced in March\n", "utf-8")
    assert not Brain(home).search("boiler") and "Boiler" in Notes(home).hidden()
    older(path)
    Notes(home).all()
    assert "Boiler" in Notes(home).hidden()  # also when it comes from what was kept


def test_text_that_changed_since_the_look_is_not_handed_out(home, notes):
    path = notes.add("Boiler", "The boiler is serviced in March", source="x").path
    older(path)
    Notes(home).all()
    note = Notes(home).all()["Boiler"]
    path.write_text("---\nprivate: true\n---\nsecret now\n", "utf-8")
    with pytest.raises(Conflict):
        print(note.body)


@pytest.mark.parametrize("kept", ["", "[]", '{"notes": 3}', '{"version": 3}'])
def test_a_damaged_file_is_not_used(home, notes, kept):
    path = notes.add("Boiler", "text", source="x", private=True).path
    older(path)
    Notes(home).all()
    next(home.state.glob("notes-*.json")).write_text(kept, "utf-8")
    assert Notes(home).hidden() == {"Boiler"}


def test_two_versions_that_are_open_do_not_undo_each_others_work(home):
    """After an update the programs that are still open go on with the old version for days."""
    old = own(home, "index.sqlite3", 4)
    old.write_bytes(b"x")
    assert own(home, "index.sqlite3", 4) == old and old.exists()
    new = own(home, "index.sqlite3", 5)
    assert new != old and old.exists()  # a program may still have it open
    older(old, 40 * 86400)
    assert own(home, "index.sqlite3", 5) == new and not old.exists()
    new.write_bytes(b"y")
    old.write_bytes(b"x")  # an old program is still there after all
    assert own(home, "index.sqlite3", 5) == new and old.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows does not delete a file that is open")
def test_an_open_program_goes_on_when_its_index_was_deleted(home, notes):
    """An update did this: every conversation that was open could not search any more, until its program was closed."""
    brain = Brain(home)
    notes.add("Boiler", "The boiler is serviced in March", source="x")
    assert brain.search("boiler")
    for again in range(2):
        next(home.state.glob("index-*.sqlite3")).unlink()
        if again:
            Brain(home).index()  # another program has made a new one meanwhile
        notes.add(f"Lamp {again}", f"The lamp comes from Selin {again}", source="x")
        assert len(brain.search("lamp")) == again + 1 and brain.search("boiler")


def test_facts_of_another_process_are_seen_at_once(home):
    brain = Brain(home)
    facts.record(home, "Poppy", "price", "100 euros", "decision", "x")
    assert "100 euros" in answer(brain, {"hook_event_name": "UserPromptSubmit", "session_id": "a", "prompt": "What does Poppy cost?"})
    facts.record(Home(home.root), "Poppy", "price", "120 euros", "decision", "x")
    assert "120 euros" in answer(brain, {"hook_event_name": "UserPromptSubmit", "session_id": "b", "prompt": "What does Poppy cost?"})


def test_the_short_way_of_the_hook_answers_like_the_long_one(home):
    facts.record(home, "Poppy", "price", "100 euros", "decision", "x")

    def run(session, *words):
        event = {"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": "What does Poppy cost?"}
        done = subprocess.run([sys.executable, "-m", "onemind", *words], input=json.dumps(event).encode(), capture_output=True, env=dict(os.environ))
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "100 euros" in run("a", "--home", str(home.root), "hook", "claude-code") == run("b", "hook", "claude-code")
