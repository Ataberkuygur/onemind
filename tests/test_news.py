import json

from onemind import facts
from onemind.brain import Brain
from onemind.hooks import answer


def event(home, session, prompt=None, folder="/code/poppy", program="claude-code"):
    kind = {"hook_event_name": "SessionStart"} if prompt is None else {"hook_event_name": "UserPromptSubmit", "prompt": prompt}
    return answer(Brain(home), {**kind, "session_id": session, "cwd": folder}, program)


def price(home, value, source="chat", **more):
    return facts.record(home, "Poppy", "fiyat", value, "decision", source, **more)


def test_an_open_conversation_hears_of_a_change_once(home):
    price(home, "120 euro")
    event(home, "a")
    event(home, "b", program="codex")
    event(home, "a", "teklifi hazırla")
    price(home, "150 euro")
    text = event(home, "a", "şimdi ingilizceye çevir")
    assert "while this one was open" in text and "150 euro" in text and "'120 euro'" in text and text.count("150 euro") == 1
    assert "150 euro" not in event(home, "a", "bir de kısalt")
    assert "150 euro" in event(home, "b", "başlığı ortala")
    event(home, "c")
    assert "while this one was open" not in event(home, "c", "başlığı ortala")  # its opening had the new price


def test_a_conversation_that_is_taken_up_again_hears_of_it_too(home):
    price(home, "120 euro")
    event(home, "a", folder="/tmp/desk")
    event(home, "a", "poppy teklifini hazırla", "/tmp/desk")
    price(home, "150 euro")
    text = event(home, "a", folder="/tmp/desk")
    assert "while this one was open" in text and "150 euro" in text
    assert "150 euro" not in event(home, "a", "başlığı ortala", "/tmp/desk")


def test_what_was_said_here_is_no_news(home):
    price(home, "120 euro")
    event(home, "a")
    event(home, "a", "fiyatı 130 euro yapalım, kutu pahalı")
    price(home, "130 euro", '"fiyatı 130 euro yapalım"')
    assert "130 euro" not in event(home, "a", "tamam şimdi sayfayı düzelt")


def test_only_what_this_conversation_is_about(home):
    for subject in ("Poppy", "Koru"):
        facts.record(home, subject, "renk", "mavi", "decision", "chat")
    event(home, "a")
    event(home, "d", folder="/tmp/desk")
    event(home, "d", "koru için bir logo düşün", "/tmp/desk")
    facts.record(home, "Koru", "renk", "yeşil", "decision", "chat")
    assert event(home, "a", "başlığı ortala") == ""
    assert "yeşil" in event(home, "d", "başlığı ortala", "/tmp/desk")


def test_guesses_first_values_private_ones_and_work_states_are_no_news(home):
    price(home, "120 euro")
    facts.record(home, "Poppy", "left off: form", "Done: a. Next: b", "observation", "x", task="open")
    event(home, "a")
    facts.record(home, "Poppy", "fiyat", "99 euro", "proposal", "idea")
    facts.record(home, "Poppy", "kargo", "Kargonik", "decision", "chat")
    facts.record(home, "Poppy", "fiyat", "77 euro", "decision", "chat", private=True)
    facts.record(home, "Poppy", "left off: form", "Done: b. Next: c", "observation", "x", task="open")
    assert "while this one was open" not in event(home, "a", "başlığı ortala")


def test_done_elsewhere_taken_back_and_new_lessons_are_news(home):
    facts.record(home, "Poppy", "fatura", "Selin'e gönderilecek", "user", "chat", task="open")
    price(home, "120 euro")
    event(home, "a")
    facts.record(home, "Poppy", "fatura", "Selin'e gönderilecek", "user", "chat", task="done")
    price(home, "120 euro", withdrawn=True)
    facts.record(home, "Preferences", "lesson: colours", "names, no hex", "user", "chat")
    text = event(home, "a", "başlığı ortala")
    assert "[task: done]" in text and "TAKEN BACK" in text and "names, no hex" in text


def test_work_that_an_ai_finished_elsewhere_is_told_but_not_settled(home):
    facts.record(home, "Poppy", "SSS", "yazılacak", "user", "chat", task="open")
    event(home, "a")
    facts.record(home, "Poppy", "SSS", "yazıldı", "observation", "sss.html", task="done")
    text = event(home, "a", "sırada ne kaldı")
    assert "yazıldı [task: done]" in text and "CHECK" in text


def test_facts_that_arrive_from_another_computer_are_news(home):
    """They were recorded before this conversation began, and come in later."""
    price(home, "120 euro", effective_at="2026-01-01")
    event(home, "a")
    line = json.loads(next(home.facts.glob("*.jsonl")).read_text("utf-8")) | {
        "id": "f" * 32, "value": "150 euro", "effective_at": "2026-01-02", "recorded_at": "2026-01-02T10:00:00+00:00"}
    (home.facts / "windows.jsonl").write_text(json.dumps(line) + "\n", "utf-8")
    assert "150 euro" in event(home, "a", "başlığı ortala")


def test_a_conversation_from_before_the_update_is_left_alone(home):
    price(home, "120 euro")
    event(home, "a")
    path = home.state / "sessions.json"
    path.write_text(json.dumps({"a": {"last": "x", "sent": []}}))
    price(home, "150 euro")
    assert "while this one was open" not in event(home, "a", "başlığı ortala")
