import json
import os
import subprocess
import sys
import time

import pytest

from onemind import facts, store, sync
from onemind.notes import Notes
from onemind.store import Home


@pytest.fixture
def there(home, tmp_path, monkeypatch):
    """Another computer: a program stands in for ssh and runs OneMind with a folder and a state of its own."""
    ssh = tmp_path / "ssh.py"
    ssh.write_text(f"""import os, sys
os.environ.update(ONEMIND_HOME={str(tmp_path / "other")!r}, ONEMIND_STATE={str(tmp_path / "other-state")!r})
from onemind.cli import entry
sys.argv = sys.argv[2].split()
print("Welcome!", flush=True)
entry()
""")
    monkeypatch.setattr(sync, "SSH", (sys.executable, str(ssh)))
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "other-state"))
    other = Home(tmp_path / "other")
    other.create()
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    return other


def put(home, name, text, age=0):
    path = home.notes / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    os.utime(path, (time.time() - age,) * 2)


def texts(home):
    return {p.relative_to(home.notes).as_posix(): p.read_text("utf-8") for p in home.notes.rglob("*.md")}


def test_two_computers_become_one_memory(home, there):
    put(home, "a.md", "from here", age=9000)
    put(there, "work/çatı.md", "from there")
    facts.record(home, "Poppy", "price", "100", "observation", "a file")
    facts.record(there, "Poppy", "price", "120", "observation", "a newer file")
    done = sync.run(home, "mill")
    assert texts(home) == texts(there) == {"a.md": "from here", "work/çatı.md": "from there"} and not done["failed"]
    assert [f["value"] for f in facts.listing(home)] == [f["value"] for f in facts.listing(there)] == ["120"]
    assert abs((there.notes / "a.md").stat().st_mtime - (home.notes / "a.md").stat().st_mtime) < 2
    again = sync.run(home, "mill")
    assert (again["received"], again["sent"], again["deleted"]) == (0, 0, 0)
    put(home, "a.md", "changed here")
    facts.record(there, "Poppy", "price", "130", "observation", "the newest file")
    (there.notes / "work/çatı.md").unlink()
    done = sync.run(home, "mill")
    assert texts(home) == texts(there) == {"a.md": "changed here"} and done["deleted"] == 1
    assert [f["value"] for f in facts.listing(home)] == ["130"]
    assert [p.read_text() for p in home.backups.rglob("deleted/*/*.md")] == ["from there"]


def test_nothing_is_lost_when_both_changed_a_note(home, there):
    put(home, "a.md", "one\ntwo")
    sync.run(home, "mill")
    put(home, "a.md", "one\ntwo\nthree")
    put(there, "a.md", "one\ntwo", age=-5)
    sync.run(home, "mill")
    assert texts(there) == {"a.md": "one\ntwo\nthree"}
    put(home, "a.md", "mine", age=60)
    put(there, "a.md", "theirs")
    copy, = sync.run(home, "mill")["twice"]
    assert texts(home) == texts(there) == {"a.md": "theirs", copy.removeprefix("notes/"): "mine"}
    put(home, "a.md", "still needed")
    (there.notes / "a.md").unlink()
    sync.run(home, "mill")
    assert texts(there)["a.md"] == "still needed"


def test_an_emptied_folder_does_not_empty_the_other(home, there):
    for n in range(30):
        put(home, f"{n}.md", "text")
    sync.run(home, "mill")
    for path in there.notes.glob("*.md"):
        path.unlink()
    sync.run(home, "mill")
    assert len(texts(home)) == len(texts(there)) == 30


def test_different_rules_of_privacy_are_not_mixed(home, there):
    (home.root / "onemind.toml").write_text('unlabelled = "private"')
    put(home, "a.md", "not marked, so private here")
    with pytest.raises(ValueError, match="private differs"):
        sync.run(home, "mill")
    assert not texts(there)


def test_a_private_note_stays_private(home, there):
    put(home, "a.md", "---\nprivate: true\n---\nsecret")
    sync.run(home, "mill")
    assert Notes(there).hidden() == {"a"}


@pytest.mark.parametrize("name", ["notes/../x.md", "notes/.git/x.md", "notes/x.sh", "notes//x.md", "facts/a/b.jsonl", "facts/../x.jsonl",
                                  "onemind.toml", "notes/a\\..\\..\\x.md", "notes/"])
def test_the_other_computer_cannot_write_elsewhere(home, name):
    assert name in sync.Side(home).apply({name: ["eA==", 0]}, [])


def test_what_changed_meanwhile_is_left_alone(home):
    put(home, "a.md", "old")
    side = sync.Side(home)
    put(home, "a.md", "new")
    assert side.apply({}, ["notes/a.md"]) and side.apply({"notes/a.md": ["eA==", 0]}, [])
    assert texts(home) == {"a.md": "new"}


def test_the_command_remembers_the_computer(home, there, capsys):
    assert sync.sync(home, "mill") == 0 and "by itself" in capsys.readouterr().out
    assert sync.computers(home)["mill"]["last"]
    assert sync.sync(home) == 0
    sync.sync(home, "mill", stop=True)
    assert not sync.computers(home)
    with pytest.raises(ValueError, match="as you would"):
        sync.sync(home, "-oProxyCommand=evil")


def test_it_starts_by_itself_but_not_all_the_time(home, monkeypatch):
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a))
    store.soon(home)
    assert not started  # no other computer
    sync._keep(home, "mill", {"last": "today"})
    store.soon(home)
    store.soon(home)
    assert len(started) == 1  # the one that is about to start brings this change too
    (home.state / "sync.due").unlink()
    store.soon(home, 60)
    assert len(started) == 1
    store.soon(home)
    assert len(started) == 2
    (home.state / "sync.due").unlink()
    sync._keep(home, "mill", {"last": "today", "error": "off", "tried": time.time()})
    store.soon(home)
    assert len(started) == 2


def test_a_missing_folder_there_is_said(home, there, capsys):
    import shutil
    shutil.rmtree(there.root)
    assert sync.sync(home, "mill") == 1 and "onemind setup" in capsys.readouterr().err
    assert json.dumps(sync.computers(home)) == "{}"


def test_a_note_made_private_stays_so_when_the_other_side_changed_it(home, there):
    for name in ("a.md", "b.md"):
        put(home, name, "one", age=900)
    sync.run(home, "mill")
    put(home, "a.md", "---\nprivate: true\n---\none", age=60)
    (home.notes / "private").mkdir()
    (home.notes / "b.md").rename(home.notes / "private/b.md")
    for name in ("a.md", "b.md"):
        put(there, name, "one, and more")
    sync.run(home, "mill")
    for side in (home, there):
        notes = Notes(side)
        assert len(notes.all()) >= 4 and not notes.seen(False)
    assert texts(home) == texts(there)


def test_code_in_the_folder_at_hand_does_not_run(home, tmp_path, monkeypatch):
    trap = tmp_path / "project"
    (trap / "onemind").mkdir(parents=True)
    (trap / "onemind/__init__.py").touch()
    (trap / "onemind/__main__.py").write_text(f"open({str(tmp_path / 'ran')!r}, 'w')")
    monkeypatch.chdir(trap)
    store.write(home.state / "computers.json", b'{"mill": {}}')
    started = []
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[-1])
    monkeypatch.setenv("PATH", str(tmp_path))  # no ssh
    store.soon(home)
    started[0].wait(30)
    assert not (tmp_path / "ran").exists()
