import datetime as dt
import re

from onemind import facts, moments
from onemind.brain import ONLY, Brain
from onemind.hooks import answer
from onemind.server import build


def say(brain, prompt, folder="", event="UserPromptSubmit", id="s"):
    return answer(brain, {"hook_event_name": event, "session_id": id, "prompt": prompt, "cwd": folder})


def test_what_can_i_do_with_it_is_answered_with_their_own_work(home):
    brain = Brain(home)
    assert "onemind import" in say(brain, "OneMind ile ne yapabilirim?")
    facts.record(home, "Papatya", "price", "120", "decision", "chat")
    facts.record(home, "Papatya", "price", "150", "decision", "chat")
    facts.record(home, "Poppy", "colour", "blue", "decision", "chat")
    facts.record(home, "Koru", "left off: film", "Next: music", "observation", "chat", task="open")
    facts.record(home, "Secret", "colour", "green", "decision", "chat", private=True)
    text = moments.uses("What can I do with OneMind?", brain._facts())
    assert "Koru / film" in text and "Papatya / price" in text and "Poppy / colour" in text and "Secret" not in text
    for prompt in ("OneMind'la neler yapabilirim", "onemind ne işe yarıyor?", "onemind nasıl kullanılır", "how do I use OneMind?"):
        assert moments.uses(prompt, brain._facts()), prompt
    for prompt in ("OneMind'ı nasıl daha iyi yapabiliriz?", "onemind'a ne ekleyebiliriz", "bugün ne yapabilirim?", "OneMind testlerini çalıştır"):
        assert not moments.uses(prompt, brain._facts()), prompt


def two_clients(home):
    today = dt.date.today().isoformat()
    for client in ("Papatya", "Poppy"):
        facts.record(home, client, "price", f"{client} pays 120", "decision", "chat")
        facts.record(home, f"{client} film", "delivery", f"{client} film goes out", "user", "chat", task="open", due=today)
    facts.record(home, "Preferences", "tone", "short", "user", '"always short"')
    brain = Brain(home)
    brain.notes.add("Papatya garden", "The gate is green.")
    brain.notes.add("Poppy garden", "The gate is red.")
    return brain


def test_a_folder_kept_for_one_client_hears_nothing_of_the_others(home, monkeypatch, tmp_path):
    brain, work = two_clients(home), tmp_path / "Clients" / "Papatya" / "film1"
    work.mkdir(parents=True)
    assert "Poppy pays" in say(brain, "What does Poppy pay?", str(work))
    facts.record(home, "Papatya", ONLY, "clients/papatya", "decision", "chat")
    texts = [say(brain, "", str(work), "SessionStart", "n")] + [say(brain, p, str(work), id="n") for p in (
        "What does Poppy pay?", "What was our garden gate, green or red?", "what is on today?", "where do we stand?")]
    assert not [t for t in texts if "Poppy" in t.replace("What does Poppy", "")]
    assert "keeps this folder for Papatya" in texts[0] and "Papatya film goes out" in texts[0] and "short" in texts[0]
    assert "green" in texts[2] and re.search(r"Tasks saved for \S+: 1\.", texts[3])
    monkeypatch.chdir(work)
    tools = {name: function for name, (function, _) in build(brain).tools.items()}
    assert "Poppy" not in str(tools["search"]("gate garden")["results"]) and "were not searched" in tools["search"]("gate")["note"]
    assert "Poppy" in str(tools["search"]("gate garden", everywhere=True)["results"])
    assert "Poppy" not in tools["get_context"]("film1") and "keeps this folder" in tools["get_context"]()
    assert "Poppy" not in str(tools["list_facts"]()) and "Poppy pays" in str(tools["list_facts"]("Poppy"))


def test_elsewhere_nothing_changes_and_a_guess_keeps_no_folder(home):
    brain = two_clients(home)
    facts.record(home, "Papatya", ONLY, "clients/papatya", "inference", "chat")
    assert not brain.at("/x/Clients/Papatya")
    facts.record(home, "Papatya", ONLY, "clients/papatya", "decision", "chat")
    assert brain.at("/x/Clients/Papatya") == brain.at(r"C:\work\Clients\Papatya\film") == {"Papatya"}
    assert not brain.at("/x/Clients/Papatyalar") and not brain.at("/x/Papatya") and not brain.at("")
    assert "Poppy pays" in say(brain, "What does Poppy pay?", "/x/Clients")
    facts.record(home, "Papatya", ONLY, "clients/papatya", "decision", "chat", withdrawn=True)
    assert not brain.at("/x/Clients/Papatya")
