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


def test_a_newer_note_about_the_same_thing_comes_along(tmp_path):
    index = Index(":memory:")
    index.sync([("before", "Papatya kursu", "Papatya kursu için buluşma yeri iskelenin önü. Herkes saat onda iskelede olsun.", {"updated": "2026-06-01"}),
                ("after", "telefon", "Papatya'da artık barınağın yanında toplanıyoruz, eski yer kazılmış.", {"updated": "2026-08-01"}),
                ("else", "Kombi", "Kombi basıncı 1,5 bar.", {"updated": "2026-09-01"}), *((f"n{i}", f"Not {i}", f"başka konu {i}", {}) for i in range(20))])
    found = ids(index.context("papatya kursu buluşma yeri neresiydi"))
    assert "before" in found and "after" in found and "else" not in found


def test_general_questions_and_commands_need_no_note():
    index = Index(":memory:")
    index.sync([("server", "Sunucu", "Sunucu kararı: Hetzner seçtik, çünkü ucuz. Son yapılan yedek pazar günü.", {}), ("sky", "Gökyüzü", "Gökyüzü fotoğrafları için filtre aldık.", {}),
                *((f"n{i}", f"Not {i}", f"başka konu {i}", {}) for i in range(20))])
    assert index.context("son yaptığını geri al") == [] and index.context("gökyüzü neden mavi") == []
    assert ids(index.context("sunucu için neden Hetzner seçmiştik"))[:1] == ["server"]


def test_one_digit_tells_notes_apart_but_a_choice_or_an_amount_brings_none():
    index = Index(":memory:")
    index.sync([*((f"lab{i}", f"Lab {i}", f"Titrasyon yaptık, sonuç {i * 13} ml.", {}) for i in range(1, 8)), *((f"week{i}", f"Hafta {i}", f"Türev, sayfa {i * 13}.", {}) for i in range(1, 8)),
                *((f"n{i}", f"Not {i}", f"başka konu {i}", {}) for i in range(20))])
    assert ids(index.context("lab 4 sonucu neydi"))[:1] == ["lab4"] and ids(index.context("lab 6'nın sonucu kaçtı"))[:1] == ["lab6"]
    assert ids(index.context("5. haftada hangi sayfa vardı"))[:1] == ["week5"]
    for prompt in ("tamam 2", "2. seçenek", "madde 4'ü uygula", "4 hafta sürdü"):
        assert index.context(prompt) == []
