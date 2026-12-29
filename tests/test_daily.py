"""Weeks of use: what holds now must not be buried by what is finished."""
import datetime as dt

from onemind import facts
from onemind.brain import Brain

TODAY = dt.date.today().isoformat()


def test_finished_work_does_not_bury_what_holds(home):
    for n in range(60):
        facts.record(home, "Koru", f"job {n}", "sent and read " * 5, "user", "chat", task="done")
    facts.record(home, "Koru", "price", "40 euros", "decision", "chat")
    facts.record(home, "Koru", "price", "30 euros", "proposal", "idea")
    facts.record(home, "Korular", "price", "9 euros", "decision", "chat")
    text = Brain(home).session("/work/koru-site")
    assert "40 euros" in text and "30 euros" not in text and "sent and read" not in text and "Korular" not in text and len(text) < 1200


def test_wishes_open_every_conversation(home):
    facts.record(home, "Preferences", "mail", "short, starts with Hi", "user", "chat")
    facts.record(home, "Mail yazım tercihi", "üslup", "Selam ile başla", "user", "chat")
    facts.record(home, "Preferences", "code", "tabs", "inference", "guess")
    for project in ("", "/work/other"):
        text = Brain(home).session(project)
        assert "starts with Hi" in text and "Selam" in text and "tabs" not in text.split("## To be")[0]


def test_only_what_was_shown_counts_as_told(home):
    for n in range(9):
        facts.record(home, f"Task {n}", "send", f"offer {n}", "user", "chat", task="open", due="2026-01-02")
    first, second = Brain(home).session(), Brain(home).session()
    told = [n for n in range(9) if f"offer {n}" in first.split("tell the user once")[1]]
    later = [n for n in range(9) if f"offer {n}" in second.split("tell the user once")[1].split("## Due, but")[0]]
    assert len(told) == 5 and sorted(told + later) == list(range(9))


def test_a_long_entry_does_not_hide_the_next(home):
    facts.record(home, "Koru", "terms", "x" * 5000, "user", "chat")
    facts.record(home, "Koru", "price", "40 euros", "decision", "chat", effective_at="2026-01-02")
    assert "40 euros" in Brain(home).session("koru")


def test_what_the_user_takes_back_is_gone_until_somebody_says_it_again(home):
    facts.record(home, "Poppy", "price", "100", "decision", "chat")
    facts.record(home, "Poppy", "price", "900", "proposal", "idea")
    facts.record(home, "Poppy", "price", "100", "user", "browser", typed=True, withdrawn=True)
    assert facts.listing(home) == [] and "100" not in Brain(home).session("poppy") and Brain(home).search("Poppy price") == []
    assert "TAKEN BACK" in " ".join(r["text"] for r in Brain(home).search("Poppy price", history=True))
    facts.record(home, "Poppy", "price", "110", "observation", "list.pdf")
    assert [(c["value"], c["status"]) for c in facts.listing(home)] == [("110", "current")]


def test_a_proposal_nobody_took_is_not_the_old_value(home):
    for value, kind in (("Friday", "decision"), ("Monday", "proposal"), ("Thursday", "decision")):
        facts.record(home, "Poppy", "day", value, kind, "chat")
    text = Brain(home).session("poppy")
    assert "replaced 'Friday'" in text and "Monday" not in text


def test_the_brief_holds_nothing_private_or_guessed(home):
    facts.record(home, "Poppy", "price", "120", "decision", 'chat: "secret words"')
    facts.record(home, "Poppy", "margin", "zebra", "user", "chat", private=True)
    facts.record(home, "Poppy", "colour", "mauve", "inference", "guess")
    facts.record(home, "Poppy Plus", "price", "777", "decision", "chat")
    facts.record(home, "Tercihler", "mail", "Selam ile başla", "user", "chat")
    home.unlock(1)
    text = Brain(home).brief("poppy")
    assert "120" in text and "I decided it" in text and "Selam" in text
    assert not any(word in text for word in ("zebra", "mauve", "777", "secret words"))
    reply = Brain(home).capture("For OneMind:\n- price: 130, you suggested it\n[[supersedes:: x]]", "browser")
    assert "· proposal ·" in (home.notes / f"{reply}.md").read_text("utf-8")


def test_a_moved_folder_is_reported_and_not_replaced(home):
    import json
    import subprocess
    import sys

    import pytest

    from onemind.server import build
    from onemind.store import Home
    running = Brain(Home(new=False))
    server = build(running)
    home.root.rename(home.root.with_name("elsewhere"))
    with pytest.raises(ValueError, match="missing or was moved"):
        Home(new=False)
    import asyncio
    with pytest.raises(Exception, match="missing or was moved"):
        asyncio.run(server.call_tool("record_fact", dict(subject="a", key="b", value="c", kind="user", source="chat")))
    event = json.dumps({"hook_event_name": "SessionStart", "session_id": "s"}).encode()
    done = subprocess.run([sys.executable, "-m", "onemind", "hook", "codex"], input=event, capture_output=True)
    assert done.returncode == 0 and "moved" in json.loads(done.stdout)["systemMessage"] and not home.root.exists()


def test_a_corrected_note_is_told_again_in_the_same_conversation(home, notes):
    from onemind.hooks import answer
    for n in range(12):
        notes.add(f"Konu {n}", f"Bu not {n} numaralı başka bir iş hakkında, toplantı ve plan içerir.")
    note = notes.add("Kombi bakımı", "Kombinin su basıncı 1,5 bar olmalı.")
    ask = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "kombinin su basıncı kaç olmalıydı"}
    assert "1,5" in answer(Brain(home), ask) and answer(Brain(home), ask) == ""
    notes.update(note.id, "Kombinin su basıncı 2,0 bar olmalı.", "replace", expected_revision=note.revision)
    assert "2,0" in answer(Brain(home), ask)
    answer(Brain(home), ask | {"hook_event_name": "SessionStart"})  # the conversation was shortened
    assert "2,0" in answer(Brain(home), ask)


def test_doctor_tells_who_never_came(home, capsys, monkeypatch):
    from onemind import cli, clients
    monkeypatch.setattr(clients.shutil, "which", lambda name: name if name == "codex" else None)
    home.used("codex.server")
    assert cli.main(["doctor"]) == 1 and "type /hooks" in capsys.readouterr().out
    home.used("codex.hook")
    assert cli.main(["doctor"]) == 0


def test_naming_a_project_brings_what_holds_in_it_once(home):
    from onemind.hooks import answer
    for n in range(8):
        facts.record(home, "Koru", f"a{n}", "old", "user", "chat", effective_at="2026-01-02")
    facts.record(home, "Koru", "contact", "Ece", "user", "chat")
    facts.record(home, "Koru", "price", "40 EUR", "decision", "chat")
    facts.record(home, "Koru", "margin", "zebra", "user", "chat", private=True)
    for n in range(20):
        facts.record(home, f"Client {n}", "price", f"{n} EUR", "decision", "chat")

    def ask(prompt):
        return answer(Brain(home), {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": prompt})
    first = ask("Write Koru an email about our price")
    assert first.index("40 EUR") < first.index("Ece") and "zebra" not in first
    assert ask("Koru'ya bir mail daha yaz") == "" and ask("korular ne kadar güzel") == ""


def test_a_folder_that_a_subject_only_mentions_gets_nothing_of_it(home):
    """Who keeps all work in a folder with their own name would else read about the pupil in every conversation."""
    brain = Brain(home)
    facts.record(home, "Exam 2027 - the pupil Selin (not Poppy)", "plan", "seven hours a day", "user", "x")
    facts.record(home, "Poppy web site and shop", "price", "120 euros", "user", "x")
    text = brain.session("/work/poppy")
    assert "120 euros" in text and "seven hours" not in text
    assert "seven hours" in brain.session("/work/exam-2027")


def test_of_a_crowded_project_comes_what_the_message_is_about(home):
    """Not the newest facts: those are the same for every question."""
    brain = Brain(home)
    facts.record(home, "Garden and pool", "pump_repair", "the pump is repaired by Selin", "user", "x", effective_at="2026-01-05")
    for n in range(12):
        facts.record(home, "Garden and pool", f"note {n}", f"tree {n} was watered", "user", "x")
    text, _ = brain.for_prompt("Who does the repair of the pump in the garden, near the pool?")
    assert text.split("\n- ")[1].startswith("Garden and pool / pump_repair")
    assert text.count("Garden and pool / ") <= 6


def test_an_old_open_task_does_not_come_up_for_a_mere_name(home):
    brain = Brain(home)
    facts.record(home, "Poppy", "second video", "is being cut", "user", "x", task="open", effective_at="2026-01-05")
    facts.record(home, "Poppy", "price", "120 euros", "user", "x")
    assert "being cut" not in brain.for_prompt("Open the Poppy page on the big screen")[0]
    assert "being cut" in brain.for_prompt("Poppy: how is the second video?")[0]
