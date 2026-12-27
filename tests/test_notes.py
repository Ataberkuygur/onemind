import pytest

from onemind import notes as N
from onemind.store import Conflict


def put(home, name, text):
    path = home.notes / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def test_an_existing_vault_is_read_without_changing_a_byte(home, notes):
    texts = {"plain.md": "just text", "deep/er/x.md": "# Başlık\r\nmetin\r\n", "bad.md": "---\na: [\n---\nsecret",
             "tag.md": "---\ntags: [Özel]\n---\nx", "Özel/y.md": "y", ".obsidian/z.md": "z"}
    paths = {put(home, n, t): t.encode() for n, t in texts.items()}
    found = notes.all()
    assert set(found) == {"plain", "deep/er/x", "bad", "tag", "Özel/y"}
    assert found["deep/er/x"].title == "Başlık"
    assert {i for i, n in found.items() if notes.private(n)} == {"bad", "tag", "Özel/y"}
    assert all(p.read_bytes() == t for p, t in paths.items())


def test_every_append_is_kept(notes):
    note = notes.add("Durum", "ilk")
    for word in ("open", "closed", "open"):
        notes.update(note.id, word)
    assert [line for line in notes.find("durum").body.splitlines() if line in ("open", "closed")] == ["open", "closed", "open"]


def test_the_users_front_matter_survives_an_edit(home, notes):
    put(home, "a.md", "---\n# my comment\ntitle: A\nupdated: 2020-01-01\naliases:\n- bir\n- iki\nmood: {x: 1}\n---\nbody\n")
    text = notes.update("bir", "more").raw.decode()
    assert "# my comment\ntitle: A\naliases:\n- bir\n- iki\nmood: {x: 1}\n" in text and "2020" not in text


def test_replace_needs_the_revision_that_was_read(notes):
    note = notes.add("A", "one")
    notes.update("A", "two")
    with pytest.raises(Conflict):
        notes.update("A", "three", "replace", expected_revision=note.revision)
    with pytest.raises(ValueError):
        notes.update("A", "three", "replace")


def test_an_edit_in_another_program_is_not_overwritten(home, notes, monkeypatch):
    note = notes.add("A", "one")
    real = N.with_meta

    def slow(*args, **changes):
        note.path.write_text("typed in Obsidian")
        return real(*args, **changes)
    monkeypatch.setattr(N, "with_meta", slow)
    with pytest.raises(Conflict):
        notes.update("A", "two")
    assert note.path.read_text() == "typed in Obsidian"


def test_a_claim_of_the_user_needs_a_source(notes):
    with pytest.raises(ValueError):
        notes.add("A", "x", kind="user")


@pytest.mark.parametrize("folder", ["..", "/tmp", ".hidden", "a/../../b"])
def test_notes_stay_in_the_folder(notes, folder):
    with pytest.raises(ValueError):
        notes.add("A", "x", folder=folder)


def test_titles_become_safe_file_names_and_never_overwrite(notes):
    assert notes.add('a/b: "c"?', "x").path.name == "a b c.md"
    assert notes.add("con", "x").path.name == "con note.md"
    notes.add("IŞIK", "x")
    with pytest.raises(Conflict):
        notes.add("ışık", "y")


def test_links_work_both_ways_and_supersede(notes):
    for title in ("Eski", "Yeni"):
        notes.add(title, "x")
    notes.link("yeni", "eski", "supersedes")
    notes.link("yeni", "eski", "supersedes")
    assert notes.graph() == [("Yeni", "supersedes", "Eski")]
    assert notes.retired() == {"Eski": "superseded by Yeni"}
    notes.archive("Yeni")
    assert set(notes.retired()) == {"Yeni"}
