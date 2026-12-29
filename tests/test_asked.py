import contextlib

from onemind import facts
from onemind.brain import Brain
from onemind.search import Index


def test_old_notes_and_updates(home):
    brain = Brain(home)
    note = brain.notes.add("Papatya", "Giriş bahçeden.")
    assert note.asked == [] and "asked" not in note.meta
    assert brain.search("turnstile") == []
    note = brain.notes.update(note.id, "Açılış dokuzda.", asked=[" turnstile ", "", "Turnstile"])
    assert note.asked == ["turnstile"]
    assert brain.search("turnstile")[0]["name"] == note.id
    changed = brain.notes.update(note.id, "Saat on.", "replace", expected_revision=note.revision, asked=["turnstile", "kapı"])
    assert changed.asked == ["turnstile", "kapı"]
    assert "turnstile" not in brain.search("turnstile")[0]["text"]
    brain.notes.archive(note.id)
    assert not brain.search("turnstile") and brain.search("turnstile", history=True)


def test_a_word_that_does_not_fit_never_costs_the_note(home, notes):
    note = notes.add("Papatya", "Terrace", asked=["x" * 61, "", "sun\nroof", *"abcdefghijklmnop", "A"])
    assert note.asked == ["sun roof", *"abcdefghijk"]
    assert notes.update(note.id, "Balcony", asked=["garden"]).asked == ["garden", "sun roof", *"abcdefghij"]  # the newest stay
    assert notes.update(note.id, "Roof").asked[0] == "garden"
    facts.record(home, "Poppy", "place", "Terrace", "user", "chat", asked=[42, "gazebo"])
    assert facts.claims(home)[0][0]["asked"] == ["gazebo"]


def test_replacements_borrow_hints_only_in_search(home):
    brain = Brain(home)
    facts.record(home, "Poppy", "place", "balcony", "user", "chat", asked=["pergola", " pergola "])
    assert brain.search("pergola")[0]["value"] == "balcony"
    facts.record(home, "Poppy", "place", "terrace", "user", "chat", asked=["gazebo"])
    facts.record(home, "Poppy", "place", "garden", "user", "chat")
    rows, bad = facts.claims(home)
    assert not bad and [r.get("asked") for r in rows] == [["pergola"], ["gazebo"], None]
    for query in ("pergola", "gazebo"):
        assert [r["value"] for r in brain.search(query)] == ["garden"]


def test_private_hints_stay_private(home):
    brain = Brain(home)
    brain.notes.add("Papatya", "Balcony", private=True, asked=["xylophone"])
    facts.record(home, "Poppy", "place", "terrace", "user", "chat", private=True, asked=["xylophone"])
    facts.record(home, "Poppy", "place", "garden", "user", "chat")
    assert len(brain.index().search("xylophone", private=True)) == 2
    assert brain.search("xylophone", history=True) == []
    assert brain.for_prompt("Where was my xylophone?") == ("", set())


def test_hook_can_find_a_note_by_hints_alone():
    index = Index(":memory:")
    index.sync([("Poppy", "Poppy", "Under the stairs.", {"asked": ["winter shelter"]})])
    assert index.context("Where was the winter shelter?")[0][3] == "Under the stairs."
    assert not index.context("Thanks!")


def test_hints_do_not_lengthen_a_passage_or_outrank_literal_words():
    index = Index(":memory:")
    index.sync([("hint", "Poppy", "green", {"asked": ["winter shelter"], "updated": "2026-08-01"}),
                ("real", "Papatya", "winter shelter " + "outside " * 20, {"updated": "2026-01-01"})])
    assert [row[0] for row in index.search("winter shelter")] == ["real", "hint"]
    assert index.db.execute("SELECT size FROM part ORDER BY p").fetchall() == [(1,), (22,)]


def test_words_of_the_notes_come_before_added_ones_in_the_hook():
    """What was found before `asked` existed is found all the same."""
    index = Index(":memory:")
    index.sync([("hint", "Poppy", "green", {"asked": ["winter shelter key"], "updated": "2026-08-01"}),
                ("real", "Papatya", "The key of the winter shelter is under the stairs.", {"updated": "2026-01-01"})])
    assert index.context("Where was the key of the winter shelter?")[0][0] == "real"


def test_an_index_that_was_cut_off_goes_on(tmp_path):
    rows = [(f"n{n}", f"Note {n}", f"word{n} text", {}) for n in range(500)]
    index = Index(tmp_path / "x.sqlite3")

    def until_killed():
        yield from rows[:450]
        raise KeyboardInterrupt
    with contextlib.suppress(KeyboardInterrupt):
        index.sync(until_killed())
    index.db.close()
    index = Index(tmp_path / "x.sqlite3")
    assert index.sync(rows) == 100  # 400 were kept
    assert index.search("word7")[0][0] == "n7" and index.search("word499")[0][0] == "n499"
