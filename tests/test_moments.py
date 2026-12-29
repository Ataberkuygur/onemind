import datetime as dt

import pytest

from onemind import facts, heard, moments
from onemind.brain import Brain
from onemind.hooks import answer
from onemind.moments import ENDED, GO_ON, LEAVING, WHERE, WRONG
from onemind.server import build
from onemind.store import key


def say(home, prompt, session="s", folder="/code/poppy"):
    return answer(Brain(home), {"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt, "cwd": folder})


def left(home, project, work, text="Done: a. Next: b", task="open"):
    facts.record(home, project, f"left off: {work}", text, "observation", "written by codex while working", task=task)


def test_continue_with_what(home):
    assert "no unfinished work" in say(home, "devam et")
    left(home, "Poppy", "ödeme sayfası", "Done: form. Next: iyzico testi")
    left(home, "Koru", "logo")
    here = say(home, "devam et", "a")
    assert "Say in one line what it is and where it stopped" in here and "iyzico testi" in here and "Koru" not in here  # the folder tells which
    many = say(home, "kaldığımız yerden devam edelim", "b", "/tmp")
    assert "Ask in one short question which one" in many and "Koru" in many and "Poppy" in many
    named = say(home, "koru'ya devam et", "c", "/tmp")
    assert "Koru" in named and "Poppy" not in named
    say(home, "merhaba", "d")
    assert "unfinished" not in say(home, "devam et", "d")  # in the middle of a conversation it means the work at hand
    left(home, "Poppy", "ödeme sayfası", "Done: all", "done")
    left(home, "Koru", "logo", "Done: all", "done")
    assert "no unfinished work" in say(home, "nerede kalmıştık", "d")


def test_the_opening_shows_only_the_work_of_this_folder(home):
    left(home, "Poppy", "ödeme sayfası")
    left(home, "Koru", "logo")
    text = Brain(home).session("/code/poppy")
    assert "ödeme sayfası" in text and "logo" not in text


def test_a_long_state_of_the_work_is_not_lost_when_it_was_written_before(home):
    tool = build(Brain(home)).tools["leave_off"][0]
    for n in range(3):
        tool("Poppy", "ödeme", "form ve doğrulama " * 55, f"adım {n}")
    tool("Poppy", "logo", "taslak " * 300, "renk")
    text = Brain(home).session("/code/poppy")
    assert "Next: adım 2" in text and "adım 1" not in text and "Next: renk" in text


def test_a_correction_is_asked_about_and_not_saved(home):
    assert "lesson: <topic>" in say(home, "hayır öyle yapma, sana demiştim fiyatı elle yazma")
    assert "lesson" not in say(home, "bundan sonra öyle yapma")  # this is a lasting wish already
    assert facts.claims(home)[0] == []


def test_one_question_a_day_about_old_tasks(home):
    old = (dt.date.today() - dt.timedelta(days=20)).isoformat()
    facts.record(home, "Koru", "logo", "çizilecek", "user", "sohbet", old, task="open")
    facts.record(home, "Poppy", "fatura", "gönderilecek", "user", "sohbet", old, task="open")
    text = say(home, "teşekkürler, süper oldu")
    assert "still open?" in text and "fatura" in text and "logo" not in text  # the project of this folder first
    assert "still open?" not in say(home, "eyvallah", "t")


def test_the_third_explanation_becomes_a_recipe(home):
    one = "Haftalık raporu hazırla: satış tablosundan toplamı al, geçen haftayla karşılaştır, üç madde yaz, sonuna Selin için teşekkür ekle"
    two = "şu haftalık rapor lazım yine, satış tablosundaki toplamı geçen haftayla karşılaştırıp üç madde yaz sonunda Selin'e teşekkür et"
    three = "rapor zamanı: satış tablosuna bak toplamı çıkar, geçen hafta ile karşılaştır, üç madde olsun, Selin'e de teşekkür yaz haftalık işte"
    assert "recipe" not in say(home, one, "1") + say(home, two, "2") + say(home, one, "2")
    assert "third time" in say(home, three, "3")
    assert "third time" not in say(home, three + " lütfen", "4")  # asked once
    for n in range(5):  # a scheduled task sends the same words every day
        assert "third time" not in say(home, "Depoyu aç, testleri çalıştır, sonuçları günlüğe yaz, bozuk olanları düzelt, sonra özetle ve bitir", f"r{n}")
    Brain(home).notes.add("Haftalık rapor", "1. Satış tablosu 2. Üç madde", "user", "sohbet", folder="recipes")
    assert "Üç madde" in say(home, "haftalık raporu yap", "5") and "- Haftalık rapor" in Brain(home).session("")


def test_where_the_work_stands_is_asked_for_every_few_messages(home):
    said = [bool("leave_off" in say(home, f"şunu değiştir {n}")) for n in range(1, 17)]
    assert [n for n, x in enumerate(said, 1) if x] == [8, 16]
    assert "leave_off" in say(home, "bugünlük bu kadar", "x")


@pytest.mark.parametrize("text", ["devam eden işler listesi nerede", "bu kod sonsuza kadar continue diyor mu", "faturayı bitirdim mi", "same day delivery nasıl yazılır",
                                  "mobilde menü taşıyor, düzelt", "bana bir mail yaz"])
def test_ordinary_messages_are_left_alone(home, text):
    left(home, "Koru", "logo")
    say(home, "merhaba")
    assert say(home, text) == ""


def test_the_signs():
    for sign, texts in {GO_ON: ["Devam edelim", "continue", "devam"], WHERE: ["kaldığımız yerden", "Nerede kalmıştık?", "where were we"], LEAVING: ["yarın devam ederiz"],
                        ENDED: ["Teşekkürler!", "eline sağlık"], WRONG: ["Öyle değil ya", "kaç kere söyledim", "not like that", "I already told you"]}.items():
        assert all(sign.search(key(t)) for t in texts), (sign.pattern[:30], texts)


def test_a_general_preference_is_kept_only_when_it_is_to_last(home):
    home.listens = "claude-code"
    record = build(Brain(home)).tools["record_fact"][0]

    def keep(source, subject="Preferences", kind="user"):
        return record(subject=subject, key="answers", value="one word", kind=kind, source=source)
    heard.listen(home, "Reply with the single word: ok", "claude-code")
    for source, kind in (('"Reply with the single word: ok"', "user"), ('"Reply with the" "single word: ok"', "decision"), ("the chat", "observation")):
        with pytest.raises(ValueError, match="shall this hold from now on"):
            keep(source, kind=kind)
    assert not facts.listing(home)
    keep('"Reply with the single word: ok"', subject="Poppy")  # about one project: as before
    heard.listen(home, "evet", "claude-code")
    assert keep('"Reply with the single word: ok" "evet"')["status"] == "current"
    heard.listen(home, "Bundan sonra kısa yaz", "claude-code")
    assert keep('"Bundan sonra kısa yaz"')["status"] == "current"
    home.listens = ""  # a program without hooks
    assert keep('"Kısa yaz" "evet"') and keep('"always short"')


@pytest.mark.parametrize("said, first, last", [
    ("Yarın ne var?", "2026-12-30", "2026-12-30"), ("What do I have to do tomorrow?", "2026-12-30", "2026-12-30"),
    ("Bu hafta neler yapmam lazım", "2026-12-29", "2027-01-03"), ("What's on next week?", "2027-01-04", "2027-01-10"),
    ("Cumartesi boş muyum?", "2027-01-02", "2027-01-02"), ("cumaya ne yapacağım", "2027-01-01", "2027-01-01"), ("hafta sonu işlerim neler", "2027-01-02", "2027-01-03"),
    ("5 Ocak'ta ne var?", "2027-01-05", "2027-01-05"), ("What is due January 5?", "2027-01-05", "2027-01-05"), ("Pazar günü ne var", "2027-01-03", "2027-01-03"),
    ("pazartesi ne yapıyoruz", "2027-01-04", "2027-01-04"), ("Bugün ne var?", "2026-12-29", "2026-12-29")])
def test_the_day_that_somebody_asks_about(said, first, last):
    assert [d.isoformat() for d in moments.days(said, dt.date(2026, 12, 29))] == [first, last]  # a Tuesday


@pytest.mark.parametrize("said", ["Yarın devam ederiz", "Ne var bunda?", "31 Şubat'ta ne var?", "Send it on Friday", "ne yapacağım bilmiyorum"])
def test_no_day_was_asked_about(said):
    assert moments.days(said, dt.date(2026, 12, 29)) is None


def test_what_is_on_that_day_comes_from_every_project(home):
    assert ": none." in Brain(home).for_prompt("What do I have to do tomorrow?")[0]
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    for subject, private in (("Poppy", False), ("Koru", False), ("Doctor", True)):
        facts.record(home, subject, "job", f"call about {subject}", "user", "x", task="open", due=tomorrow, private=private)
    facts.record(home, "Boiler", "service", "in spring", "user", "x", task="open", due="2030-04-01")
    text, _ = Brain(home).for_prompt("Yarın ne var?")
    assert "call about Poppy" in text and "call about Koru" in text and "Doctor" not in text and "Boiler" not in text


NOW = dt.datetime(2026, 12, 29, 17, 30)  # a Tuesday


@pytest.mark.parametrize("prompt, start, end", [
    ("Durumlar ne?", "29 04:05", "29 17:30"), ("Durumlar ne Uyandım en son gece 4 te konuştuk", "29 04:00", "29 17:30"),
    ("Dün akşam 8'e göre ne durumdayız", "28 20:00", "29 17:30"), ("dün ne yaptık", "28 00:00", "29 06:00"), ("dünden beri ne değişti", "28 00:00", "29 17:30"),
    ("geçen hafta ne karar verdik?", "21 00:00", "28 00:00"), ("bu hafta neler yaptık", "28 00:00", "29 17:30"), ("son 3 günde neler oldu", "26 17:30", "29 17:30"),
    ("cumadan beri neler bitti", "25 00:00", "29 17:30"), ("cumartesi ne yaptık", "26 00:00", "27 00:00"), ("15 Aralık'ta ne karar almıştık", "15 00:00", "16 00:00"),
    ("what did we decide last week?", "21 00:00", "28 00:00"), ("where do things stand?", "29 04:05", "29 17:30"), ("what happened last night", "28 22:00", "29 17:30"),
    ("dün gece 11'den beri ne oldu", "28 23:00", "29 17:30"), ("bugün hangi kararları aldık", "29 00:00", "29 17:30")])
def test_the_time_that_is_looked_back_on(prompt, start, end):
    heard_at = [dt.datetime(2026, 12, d, h, m).timestamp() for d, h, m in ((28, 23, 0), (29, 1, 30), (29, 4, 5), (29, 16, 0), (29, 17, 29))]  # they slept after 04:05
    assert [f"{t:%d %H:%M}" for t in moments.past(prompt, NOW, heard_at)] == [start, end]


@pytest.mark.parametrize("prompt", ["yarın ne var?", "bu hafta ne yapmam lazım", "bu durum ne anlama geliyor", "kombi için ne karar vermiştik", "bu fonksiyonda ne değişti",
                                    "özel durumlar için ne yapalım", "hava durumu nasıl", "bugün ne karar vereyim", "what did you change in this file"])
def test_other_questions_do_not_look_back(prompt):
    assert moments.past(prompt, NOW) is None


def test_where_do_we_stand(home, monkeypatch):
    """What other conversations saved in that time, the subjects of this one first; not what is private, older, or was only written down late."""
    facts.record(home, "Koru", "logo", "yeşil yaprak", "decision", "sohbet")
    facts.record(home, "Lale", "davetiye", "42 kişiye gitti", "observation", "sohbet", task="done")
    facts.record(home, "Lale", "gizli", "zebra", "user", "sohbet", private=True)
    facts.record(home, "Ev", "tapu", "2019'da alındı", "user", "sohbet", "2019-05-01")
    text = say(home, "Durumlar ne?")
    assert "yeşil yaprak" in text and "42 kişiye gitti [done]" in text and "zebra" not in text and "2019" not in text
    for n in range(40):
        facts.record(home, f"Konu {n}", "ölçü", f"{n} cm " * 20, "observation", "sohbet")
    text = Brain(home).for_prompt("Durumlar ne?", dealt={"koru"})[0]
    assert text.index("Koru / logo") < text.index("Konu 39 / ") and "The other " in text and 'list_facts with since="' in text and len(text) < 3000
    assert "Koru" in Brain(home).for_prompt("Koru'da son durum ne")[0] and "Konu 3" not in Brain(home).for_prompt("Koru'da son durum ne")[0]
    assert "Nothing was saved" in Brain(home).for_prompt("geçen hafta ne karar verdik?")[0]


def test_the_facts_since_a_day(home):
    facts.record(home, "Lale", "davetiye", "gitti", "observation", "sohbet", task="done")
    facts.record(home, "Ev", "tapu", "alındı", "user", "sohbet", "2019-05-01")
    server = build(Brain(home))
    today = dt.date.today().isoformat()
    text = server.call("list_facts", {"since": today})["content"][0]["text"]
    assert "davetiye" in text and "tapu" not in text
    assert server.call("list_facts", {"since": "last week"})["isError"]
