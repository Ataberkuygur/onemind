import threading

import pytest

from onemind import facts, heard
from onemind.brain import fact_line


def put(home, source, kind="user", value="130 euro", **more):
    result = facts.record(home, "Poppy", "fiyat", value, kind, source, **more)
    return result, next((c for c in facts.listing(home, history=True) if c["id"] == result["id"]), None)


def test_a_quote_is_checked_against_what_the_user_typed(home):
    heard.listen(home, "Tamam, Poppy 130 OLSUN artık. Yarın bakarız.", "claude-code")
    assert "heard" not in put(home, 'sohbet: "poppy 130 olsun"')[1]  # another program: nothing is claimed either way
    home.listens = "claude-code"
    result, claim = put(home, 'sohbet 2026-01-02: "poppy 130 olsun"')
    assert claim["heard"] is True and "check" not in result and "their own words, checked" in fact_line(claim)
    result, claim = put(home, 'sohbet: "poppy 150 olsun"', value="150 euro")
    assert claim["heard"] is False and "counts as a guess" in result["check"] and "CHECK" in fact_line(claim)
    assert claim["status"] == "unconfirmed" and result["current"]["value"] == "130 euro"  # it does not replace the user's word
    assert "heard" not in put(home, "liste.pdf", "observation")[1]
    assert "heard" not in put(home, "browser", typed=True)[1]


@pytest.mark.parametrize("source, value", [('"evet"', "130"), ("kullanıcı söyledi", "130"), ('"poppy 130 olsun"', "500 euro")])
def test_what_cannot_be_told_is_not_held_against_the_user(home, source, value):
    home.listens = "claude-code"
    heard.listen(home, "evet, poppy 130 olsun", "claude-code")
    result, claim = put(home, source, value=value)
    assert "heard" not in claim and claim["status"] == "current"


def test_old_messages_prove_nothing(home, monkeypatch):
    home.listens = "claude-code"
    heard.listen(home, "poppy 130 olsun", "claude-code")
    monkeypatch.setattr(heard, "RECENT", -1)
    assert heard.said(home, '"poppy 130 olsun"') is None


def test_parallel_conversations_lose_nothing(home):
    from onemind.store import Home
    threads = [threading.Thread(target=lambda n=n: [heard.listen(Home(), f"mesaj {n} {i}", "claude-code") for i in range(5)]) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(heard._read(home)) == 20


def test_the_reason_may_come_from_the_rest_of_the_message(home):
    home.listens = "claude-code"
    heard.listen(home, "Fiyatı 120 euro yaptık, son karar bu. 100 euro masrafı karşılamıyordu, cuma çıkıyoruz.", "claude-code")
    source = '"Fiyatı 120 euro yaptık, son karar bu"'
    assert heard.said(home, source, "120 euro (100 euro masrafı karşılamıyordu)") is True
    assert heard.said(home, '"cuma çıkıyoruz"', "Cuma, 1 Ocak 2027 (2027-01-01)") is True
    assert heard.said(home, source, "500 euro") is None


def test_one_program_without_its_hook_is_not_judged_by_the_messages_of_another(home):
    heard.listen(home, "poppy 130 olsun", "claude-code")
    home.listens = "codex"  # its hook waits for the user's approval, so what was typed there is unknown
    assert heard.said(home, '"poppy 150 olsun"') is None
    heard.listen(home, "merhaba", "codex")
    assert heard.said(home, '"poppy 150 olsun"') is False
    assert heard.said(home, '"poppy 130 olsun"') is True  # said to the other program is said


@pytest.mark.parametrize("typed, quote, value, answer", [
    ("Ön ödeme yap", "On ödeme yap", "", False), ("on odeme yap", "Ön ödeme yap", "", True), ("KAPI RENGİ mavi", "kapı rengi mavi", "", True),
    ("I approve -500", "I approve +500", "+500", False), ("I approve -500", "I approve -500", "-500", True), ("I approve -500", "I approve -500", "500", None),
    ("I approve -500", "900", "900", False), ("hello", 'yes" "launch Monday', "Monday", False), ("pages 3-5 please", "pages 3-5", "3-5", True),
    ("I approve −500", "I approve +500", "+500", False), ("Balance is -$500", "Balance is $500", "$500", False), ("Pay 1,250 now", "Pay 1", "1", False),
    ("Pay 1,250 now", "Pay 1.250 now", "1250", True), ("Bir dış kapı aldım", "Bir diş kapı aldım", "", False), ("Işık açık kalsın", "ışık açık kalsın", "", True),
    ("Bring 10 apples today", "Bring 10 apples", "10 for 3000", None),
    ("Poppy costs €120", "Poppy costs $120", "$120", False), ("Set the fee to 5%", "Set the fee to $5", "$5", False), ("Poppy costs €120", "Poppy costs €120", "$120", None),
    ("Poppy costs €120", "Poppy costs €120", "120 euros", True), ("Pay − 500 now", "Pay 500 now", "500", False), ("Pay 1 250 now", "Pay 1", "1", False),
    ("Pay 1 250 now", "Pay 1250 now", "1250", True), ("I said “no” today", "I said “yes” today", "yes", False), ("fiyatı yuz lira", "fiyatı yüz lira", "", True),
    ("Net change: - 500 EUR", "Net change: +500 EUR", "+500 EUR", False), ("Net change: - 500 EUR", "500 EUR", "500 EUR", None), ("dose 0.125 g daily", "dose 0125 g", "0125 g", False),
    ('The "send invoice" task is still open.', 'The "send invoice" task is done.', "done", False), ('The "send invoice" task is done.', 'The "send invoice" task is done.', "done", True),
    ("keep x < 5 always", "keep x > 5 always", "x > 5", False), ("we use C++ here", "we use C# here", "C#", False), ("we use C++", "we use C", "C", False),
    ("onay ❌", "onay ✅", "onay", False), ("budget is $15k", "budget is $15", "$15", False), ("budget is $15k", "budget is $15k", "$15", None), ("fiyat 120tl olsun", "fiyat 120 TL olsun", "120 TL", True),
    ("for the weekend, I can’t", "for the weekend, I can", "yes", False), ("I can’t come", "I can't come", "no", True), ("I cant come", "I can't come", "no", True),
    ("where status != 'draft'", "where status = 'draft'", "draft", False), ("branch release/next", "branch release-next", "release-next", False), ('a 5" screen, please', 'a 5" screen, please', "5 inch", True),
    ("Fiyat: 1.250 TL oldu", "Fiyat: 1.250 TL", "1250 TL", True), ("e-posta kısa olsun", "e-posta kısa olsun", "kısa", True)])
def test_other_words_are_not_taken_for_the_same(home, typed, quote, value, answer):
    home.listens = "codex"
    heard.listen(home, typed, "codex")
    assert heard.said(home, f'"{quote}"', value) is answer


def test_a_made_up_quote_cannot_close_a_task(home):
    home.listens = "codex"
    heard.listen(home, "hello", "codex")
    with pytest.raises(ValueError, match="did not type"):
        put(home, '"I paid it"', task="done")


def test_a_damaged_list_of_messages_stops_nothing(home):
    home.listens = "codex"
    (home.state / "heard.json").write_text('[["x", 1], 5]')
    assert heard.said(home, '"I paid it"') is None


def test_single_quotes_are_looked_up_too(home):
    home.listens = "codex"
    heard.listen(home, "Papatya'nın lansmanı cuma", "codex")
    assert heard.said(home, "‘Launch Monday’") is False
    assert heard.said(home, "chat: 'Papatya'nın lansmanı cuma'") is True
    assert heard.said(home, "the user's own note") is None


def test_a_quote_within_a_quote_belongs_to_it(home):
    home.listens = "codex"
    heard.listen(home, "I said no today", "codex")
    assert heard.said(home, '"I said "yes" today"') is False
    assert heard.said(home, "“I said “yes” today”") is False
    assert heard.said(home, '"I said no" and "no today"') is True


def test_a_note_does_not_put_words_in_the_users_mouth(home, notes):
    home.listens = "codex"
    heard.listen(home, "book a room", "codex")
    assert "· inference ·" in notes.add("Workshop", "Rent a hall", "decision", '"Rent a hall"').body
    assert "· decision ·" in notes.add("Room", "Book a room", "decision", '"book a room"').body


def test_only_a_source_makes_an_old_task_news(home):
    facts.record(home, "Poppy", "call", "call Selin", "user", "chat", "2026-01-01", task="open")
    facts.record(home, "Poppy", "call", "call Selin", "proposal", "AI", task="open")
    assert "without news" in facts.listing(home)[0]["warning"]


@pytest.mark.parametrize("source, found", [
    ('chat: "a b"', ["a b"]), ('"a b" and "c d"', ["a b", "c d"]), ('"a "b" c"', ['a "b" c']), ("„a b“ und „c“", ["a b", "c"]), ("«a “b” c»", ["a “b” c"]),
    ("“a b” 2026-01-02", ["a b"]), ('"never closed', ["never closed"]), ("the user's own", []), ("", []), ('she said it" once', [])])
def test_the_outermost_quotes_are_found(source, found):
    assert heard.quotes(source) == found


QUESTION = {"question": "What does Poppy cost?", "multiSelect": False, "options": [{"label": "120 euros a month"}, {"label": "150 euros a month"}]}


def window(home, tmp_path, answer, tool="AskUserQuestion", folder="/w"):
    """Claude Code asks with choices; the hook hears nothing of what the user picks."""
    import datetime as dt
    import json

    from onemind.brain import Brain
    from onemind.hooks import answer as hook
    home.listens, path = "claude-code", tmp_path / "abcdefgh-1.jsonl"
    hook(Brain(home), {"hook_event_name": "UserPromptSubmit", "session_id": "abcdefgh-1", "cwd": folder, "transcript_path": str(path), "prompt": "Ask me what you need to know"})
    at = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    rows = [{"type": "assistant", "timestamp": at, "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "q", "name": tool, "input": {"questions": [QUESTION]}}]}},
            {"type": "user", "timestamp": at, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "q", "content": "The user answered: …"}]},
             "toolUseResult": {"questions": [QUESTION], "answers": {QUESTION["question"]: answer}}}]
    path.write_text("\n".join(json.dumps(r) for r in rows) + '\n{"type":"user","AskUserQuestion', encoding="utf-8")
    return path


@pytest.mark.parametrize("answer, source, value, told", [
    ("120 euros a month", '"120 euros a month"', "120 euros", True),
    ("120 euros a month", '"What does Poppy cost?" -> "120 euros a month"', "120 euros", True),
    ("120 euros a month", '"120 euros a month"', "150 euros", None),
    ("120 euros a month", '"150 euros a month"', "150 euros", False),  # offered, not chosen
    ("120 euros a month", '"What does Poppy cost?"', "150 euros", False),  # the AI's own words
    ("90, but only for the first year", '"only for the first year"', "90 euros", True),  # typed instead of a choice
    (["blue door", "red roof"], '"red roof"', "red", True),
    ("[User dismissed the question]", '"User dismissed the question"', "", False)])
def test_an_answer_to_a_question_is_the_word_of_the_user(home, tmp_path, answer, source, value, told):
    window(home, tmp_path, answer)
    assert heard.said(home, source, value) is told


def test_an_answer_replaces_what_the_user_said_before(home, tmp_path):
    heard.listen(home, "Poppy costs 100 euros", "claude-code")
    home.listens = "claude-code"
    put(home, '"Poppy costs 100 euros"', value="100 euros")
    window(home, tmp_path, "120 euros a month")
    result, claim = put(home, '"120 euros a month"', "decision", "120 euros")
    assert claim["heard"] is True and result["status"] == "current" and result["replaced"] == ["100 euros"]


def test_only_the_tool_that_asks_the_user_is_believed(home, tmp_path):
    window(home, tmp_path, "120 euros a month", tool="mcp__shop__form")
    assert heard.said(home, '"120 euros a month"') is False


def test_the_yes_to_a_lasting_wish_may_come_from_a_window(home, tmp_path):
    source = '"Ask me what you need to know" and "Yes, everywhere"'
    window(home, tmp_path, "No, only here")
    assert not heard.agreed(home, source)
    window(home, tmp_path, "Yes, everywhere")
    assert heard.agreed(home, source)


def test_recall_knows_who_answered(home, tmp_path):
    from onemind.transcript import turns
    found = turns(window(home, tmp_path, "120 euros a month"))
    assert [t["who"] for t in found] == ["action", "user"] and found[1]["text"] == "(asked: What does Poppy cost?) 120 euros a month"
