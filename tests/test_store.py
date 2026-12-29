import subprocess
import sys
import zipfile

import pytest

from onemind import facts, store


def test_backup_restores_the_same_bytes_and_notices_damage(home, notes, tmp_path):
    notes.add("Çığ", "metin")
    facts.record(home, "A", "k", "v", "user", "chat")
    path = store.backup(home)
    store.restore(path, tmp_path / "again")
    for file in [*home.notes.rglob("*.md")]:
        assert (tmp_path / "again/notes" / file.name).read_bytes() == file.read_bytes()
    with pytest.raises(ValueError):
        store.restore(path, tmp_path / "again")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(bad, "w") as new:
        for name in old.namelist():
            new.writestr(name, old.read(name) + (b"x" if name.endswith(".jsonl") else b""))
    with pytest.raises(ValueError):
        store.verify(bad)


def test_old_backups_are_removed(home, notes, monkeypatch):
    monkeypatch.setattr(store, "KEEP_BACKUPS", 2)
    made = [store.backup(home) for _ in range(4)]
    assert sorted(home.backups.glob("*")) == sorted(set(made))[-2:]  # two within one tick of the clock are one


def test_many_processes_lose_nothing(home):
    code = ("import sys; from onemind import facts, notes, store; h = store.Home(); n = notes.Notes(h)\n"
            "for i in range(15):\n    n.update('Ortak', f'{sys.argv[1]}-{i}.'); facts.record(h, sys.argv[1], str(i), 'v', 'user', 's')")
    from onemind.notes import Notes
    Notes(home).add("Ortak", "x")
    runs = [subprocess.Popen([sys.executable, "-c", code, f"p{n}"]) for n in range(6)]
    assert [run.wait(60) for run in runs] == [0] * 6
    body = Notes(home).find("Ortak").body
    assert all(f"p{n}-{i}." in body for n in range(6) for i in range(15))
    assert len(facts.listing(home)) == 90


def test_the_lock_on_private_notes_opens_for_a_while_only(home):
    assert not home.unlocked()
    home.unlock(1)
    assert home.unlocked()
    home.lock_private()
    assert not home.unlocked()
