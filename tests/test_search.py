import pytest

from onemind.search import Index

NOTES = [
    ("old", "Bisiklet", "Lastik basıncı 4 bar olacak, tamirci Rıfat.", {"updated": "2026-01-01"}),
    ("new", "Bisiklet bakımı", "Lastik basıncı artık 5 bar, tamirci Rıfat.", {"updated": "2026-01-02", "supersedes": "old"}),
    ("secret", "Maaş", "Rıfat'ın maaşı 50.000 TL.", {"private": True}),
    ("host", "Site", "Alan adını Namecheap üzerinden aldık.", {}),
    ("trip", "Trip", "We fly to Lisbon on 3 May.", {})]


@pytest.fixture
def index():
    index = Index(":memory:")
    assert index.sync(NOTES) == 5 and index.sync(NOTES) == 0
    return index


def ids(rows):
    return [row[0] for row in rows]


def test_finds_what_was_meant(index):
    assert ids(index.context("bizim bisikletin lastik basinci kac olacakti"))[:1] == ["new"]  # no Turkish letters; newer first
    assert ids(index.search("neymçip hesabı"))[:1] == ["host"]  # written as it sounds
    assert ids(index.context("when do we fly to Lisbon"))[:1] == ["trip"]


def test_private_notes_need_the_flag(index):
    question = "Rıfat'ın maaşı ne kadardı"
    assert index.context(question) == [] and "secret" not in ids(index.search(question))
    assert ids(index.context(question, private=True))[:1] == ["secret"]


@pytest.mark.parametrize("prompt", ["teşekkürler, süper oldu", "bunu ingilizceye çevir", "Rıfat'ın soyadı neydi"])
def test_stays_silent_when_nothing_fits(index, prompt):
    assert index.context(prompt) == []


def test_a_removed_note_is_gone(index):
    assert index.sync(NOTES[1:]) == 1 and "old" not in ids(index.search("lastik basıncı"))
