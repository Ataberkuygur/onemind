import json
import os
import time

from onemind import transcript
from onemind.brain import Brain
from onemind.hooks import answer
from onemind.server import build
from onemind.transcript import known, recall, take, turns


def write(path, *rows, end=""):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n" + end, encoding="utf-8")
    return path


def said(role, *blocks, **more):
    return {"type": role, "timestamp": "2026-03-01T10:00:00Z", "message": {"role": role, "content": list(blocks)}, **more}


def words(text):
    return {"type": "text", "text": text}


def claude(path):
    return write(path,
        said("user", words("Zaman aşımı 750 ms olsun, banka 800 ms'de kesiyor")),
        said("assistant", words("Zaman aşımını 900 ms öneririm"), {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "pytest"}}),
        said("user", {"type": "tool_result", "tool_use_id": "a", "is_error": True, "content": [words("E409 çift kayıt")]}),
        said("assistant", {"type": "tool_use", "id": "b", "name": "mcp__onemind__search", "input": {"query": "kasa"}}),
        said("user", {"type": "tool_result", "tool_use_id": "b", "content": "kasa şifresi zebra"}),
        said("user", words("özet: zaman aşımı yanlış"), isCompactSummary=True),
        said("user", words("<system-reminder>zaman aşımı</system-reminder>")),
        {"type": "attachment", "timestamp": "2026-03-01T10:05:00Z", "attachment": {"type": "queued_command", "prompt": "Mor olmasın", "origin": {"kind": "human"}}},
        end='{"type":"user","mess')


def test_who_said_what_and_what_stays_out(tmp_path):
    found = [(t["who"], t["text"]) for t in turns(claude(tmp_path / "c.jsonl"))]
    assert [w for w, _ in found] == ["user", "ai", "action", "error", "user"]
    assert found[3][1] == "E409 çift kayıt" and found[4][1] == "Mor olmasın"
    assert "zebra" not in str(found) and "özet" not in str(found)


def test_codex(tmp_path):
    def item(**p):
        return {"type": "response_item", "timestamp": "2026-03-01T10:00:00Z", "payload": p}
    path = write(tmp_path / "x.jsonl", item(type="message", role="user", content=[{"type": "input_text", "text": "Fiyat 1250"}]),
        item(type="function_call", name="shell", call_id="1", arguments="ls"), item(type="function_call_output", call_id="1", output="odeme.py"),
        item(type="function_call", name="search", namespace="mcp__onemind", call_id="2", arguments="kasa"), item(type="function_call_output", call_id="2", output="zebra"),
        item(type="message", role="developer", content=[{"type": "input_text", "text": "kurallar"}]))
    assert [(t["who"], t["text"]) for t in turns(path)] == [("user", "Fiyat 1250"), ("action", "shell ls"), ("result", "odeme.py")]


def test_codex_that_works_through_scripts(tmp_path):
    """The script answers with what it likes; the step itself has the whole output. What OneMind answered stays out on every way."""
    def item(**p):
        return {"type": "response_item", "timestamp": "2026-03-01T10:00:00Z", "payload": p}

    def step(**i):
        return {"type": "event_msg", "timestamp": "2026-03-01T10:00:00Z", "payload": {"type": "item_completed", "item": i}}
    path = write(tmp_path / "x.jsonl", item(type="custom_tool_call", name="exec", call_id="1", input="text((await tools.exec_command({cmd:'dene'})).exit_code)"),
        step(type="CommandExecution", command=["/bin/zsh", "-lc", "dene"], aggregated_output="deneme no 14871\n", exit_code=0),
        item(type="custom_tool_call_output", call_id="1", output=[{"type": "input_text", "text": "0"}]),
        item(type="custom_tool_call", name="exec", call_id="2", input="await tools.mcp__onemind__search({query:'kasa'})"),
        step(type="McpToolCall", server="onemind", tool="search", arguments={"query": "kasa"}, result={"content": [{"type": "text", "text": "zebra"}]}),
        item(type="custom_tool_call_output", call_id="2", output=[{"type": "input_text", "text": "zebra"}]),
        step(type="CommandExecution", command=["/bin/zsh", "-lc", "cd /x; onemind search kasa"], aggregated_output="zebra", exit_code=0),
        step(type="CommandExecution", command=["/bin/zsh", "-lc", "false"], aggregated_output="E409", exit_code=1))
    found = [(t["who"], t["text"]) for t in turns(path)]
    assert found == [("action", "dene"), ("result", "deneme no 14871"), ("action", "cd /x; onemind search kasa"), ("action", "false"), ("error", "E409")]


def test_what_the_command_onemind_answered_stays_out_of_claude_too(tmp_path):
    path = write(tmp_path / "c.jsonl", said("assistant", {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "onemind search kasa"}}),
                 said("user", {"type": "tool_result", "tool_use_id": "a", "content": "zebra"}))
    assert [t["who"] for t in turns(path)] == ["action"]


def test_recall_after_the_conversation_was_shortened(home, tmp_path):
    path, brain = claude(tmp_path / "c.jsonl"), Brain(home)
    home.listens = "claude-code"
    event = {"session_id": "abcdefgh-1", "cwd": str(tmp_path), "transcript_path": str(path)}
    assert "recall" not in answer(brain, event | {"hook_event_name": "SessionStart", "source": "startup"})
    assert 'conversation="abcdefgh-1"' in answer(brain, event | {"hook_event_name": "SessionStart", "source": "compact"})
    assert list(known(home, str(tmp_path))) == list(known(home, "/elsewhere", "abcdefgh-1")) == ["abcdefgh-1"] and not known(home, "/elsewhere")
    found = recall(known(home, str(tmp_path)), "zaman aşımı kaç olsun")
    assert [t["who"] for t in found][:2] == ["user", "ai"] and "750" in found[0]["passage"] and found[0]["conversation"] == "abcdefgh-1"
    home.listens = "codex"  # another company's program does not read along
    assert not known(home, str(tmp_path)) and not known(home, "", "abcdefgh-1")


def work(brain, tmp_path, id, title, folder, *messages, ago=3600):
    """A conversation as the hook sees it, and the file that the program keeps of it."""
    path = write(tmp_path / f"{id}.jsonl", *[said("user", words(m)) for m in messages], said("assistant", words(f"{title}: kapak kaldı")),
                 {"type": "custom-title", "customTitle": title, "sessionId": id})
    for m in messages:
        answer(brain, {"hook_event_name": "UserPromptSubmit", "session_id": id, "cwd": folder, "transcript_path": str(path), "prompt": m})
    os.utime(path, (time.time() - ago,) * 2)
    return path


def ask(brain, prompt, folder="/tmp/yeni", id="new"):
    return answer(brain, {"hook_event_name": "UserPromptSubmit", "session_id": id, "cwd": folder, "prompt": prompt})


def test_go_on_never_guesses_between_several_jobs(home, tmp_path):
    brain = Brain(home)
    work(brain, tmp_path, "aaaaaaaa-1", "Poppy tanıtım videosu", "/w/1", "Kesimi yap", "Altyazı ekle")
    work(brain, tmp_path, "bbbbbbbb-1", "Koru hız işi", "/w/2", "Testi koş", "Raporu yaz", ago=60)
    work(brain, tmp_path, "cccccccc-1", "Hava nasıl", "/w/3", "Hava nasıl?")
    text = ask(brain, "devam et")
    assert "Do nothing yet" in text and "Poppy tanıtım" in text and "Koru hız işi" in text and "Hava" not in text
    assert "still open in another window" in text.split("Koru")[1] and "still open" not in text.split("Poppy")[1].split("\n")[0].split("Koru")[0]
    text = ask(brain, "Poppy'nin videosuna devam et", id="new2")
    assert "do the next step" in text and "its files: /w/1" in text and "aaaaaaaa" in text and "Koru" not in text
    assert "Do nothing yet" in ask(brain, "Doruk işine devam et", id="new3")  # none of them
    assert "Poppy" not in ask(brain, "devam et", id="new")  # in the middle of a conversation it means the work at hand


def test_one_other_job_elsewhere_is_asked_about_and_the_one_of_this_folder_is_not(home, tmp_path):
    brain = Brain(home)
    work(brain, tmp_path, "aaaaaaaa-1", "Poppy tanıtım videosu", "/w/1", "Kesimi yap", "Altyazı ekle")
    assert "Do nothing yet" in ask(brain, "devam", id="n1")
    assert "do the next step" in ask(brain, "devam", "/w/1", "n2")


def test_what_was_taken_over_is_not_offered_again(home, tmp_path):
    brain = Brain(home)
    home.listens = "claude-code"
    path = work(brain, tmp_path, "aaaaaaaa-1", "Poppy tanıtım videosu", "/w/1", "Kesimi yap", "Altyazı ekle")
    tool = build(brain)._tool_manager._tools["recall"].fn
    got = tool(conversation="aaaaaaaa-1")["passages"]
    assert [p["who"] for p in got] == ["user", "user", "ai"] and "kapak kaldı" in got[-1]["text"]
    assert "Poppy" not in ask(brain, "devam", "/w/1", "n2")
    os.utime(path, (time.time() + 5,) * 2)  # somebody went on in the old window after all
    assert "Poppy" in ask(brain, "devam", "/w/1", "n3")


def test_work_that_was_cut_off_shows_its_very_last_step(home, tmp_path):
    path = write(tmp_path / "c.jsonl", said("user", words("Üç videoyu sırayla dışa aktar")), said("assistant", words("Başlıyorum")),
                 said("assistant", {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "export video2"}}))
    got = take(home, "abcdefgh", path)
    assert got[-1]["who"] == "action" and "video2" in got[-1]["passage"]  # begun, and no result: nobody knows whether it ended


def test_a_word_that_was_only_said_there_does_not_choose_the_conversation(home, tmp_path):
    brain = Brain(home)
    work(brain, tmp_path, "aaaaaaaa-1", "Ada - Planlar", "/w/1", "Haftayı planla", "Koru işini yarına koy")
    work(brain, tmp_path, "bbbbbbbb-1", "Ada - Sağlık", "/w/2", "Uykumu yaz", "Suyu da yaz")
    text = ask(brain, "ada koru devam et", id="n1")
    assert "Do nothing yet" in text and "Nothing on this computer has the name" in text and text.index("Planlar") < text.index("Sağlık")
    assert "do the next step" in (text := ask(brain, "sağlığa devam et", id="n2")) and "Planlar" not in text
    assert "do the next step" in ask(brain, "planlar konuşmasına devam et", id="n3")


def test_continue_is_no_name(home, tmp_path):
    brain = Brain(home)
    path = write(tmp_path / "c.jsonl", said("user", words("x")))
    for prompt in ("devam et", "Kapağı yeşil yap"):
        answer(brain, {"hook_event_name": "UserPromptSubmit", "session_id": "aaaaaaaa-1", "cwd": "/w/1", "transcript_path": str(path), "prompt": prompt})
    assert '"Kapağı yeşil yap"' in ask(brain, "devam et", id="n1")


def test_go_on_in_a_longer_message(home, tmp_path):
    brain = Brain(home)
    work(brain, tmp_path, "aaaaaaaa-1", "Ada - Planlar", "/w/1", "Haftayı planla", "Koru işini yarına koy")
    work(brain, tmp_path, "bbbbbbbb-1", "Ada - Sağlık", "/w/2", "Uykumu yaz", "Suyu da yaz")
    text = ask(brain, "ada planlar'a devam et. Hiçbir şey yapma, yalnız nerede kaldığını üç kısa cümleyle söyle.", id="n1")
    assert "do the next step, unless" in text and "Planlar" in text and "Sağlık" not in text
    assert "wants to go on" not in ask(brain, "Bu metni özetle. " + "Çok uzun bir yazı burada durur. " * 12 + "Sonra devam et.", id="n2")
    home.listens = "claude-code"
    assert [t["name"] for t in transcript.like(home, "planlar nerede kaldı")] == ["Ada - Planlar"]


def test_a_very_long_conversation_is_searched_in_part(monkeypatch, tmp_path):
    path = write(tmp_path / "c.jsonl", *(said("assistant", words(f"boş söz {n}")) for n in range(300)), said("user", words("Kapağın rengi ŞEFTALİ olsun")))
    monkeypatch.setattr(transcript, "MOST", 500)
    assert "ŞEFTALİ" in transcript.recall({"c": path}, "seftali kapak")[-1]["text"]
    assert transcript.recall({"c": path}, "zürafa") == []


def test_the_name_may_stand_in_the_next_sentence(home, tmp_path):
    brain = Brain(home)
    work(brain, tmp_path, "aaaaaaaa-1", "Ada - Planlar", "/w/1", "Haftayı planla", "Pazartesi boş")
    work(brain, tmp_path, "bbbbbbbb-1", "Ada - Sağlık", "/w/2", "Uykumu yaz", "Suyu da yaz")
    work(brain, tmp_path, "cccccccc-1", "Ada", "/w/3", "Merhaba", "Selam")
    for n, prompt in enumerate(("Devam et. Ada Planlar olarak", "Ada planlar lideri olarak devam et", "ada planlar\ndevam et")):
        text = ask(brain, prompt, id=f"n{n}")
        assert "do the next step" in text and "Planlar" in text and "Sağlık" not in text, prompt
    text = ask(brain, "Devam et. Hiçbir şey yapma, yalnız nerede kaldığını söyle", id="n9")
    assert "Do nothing yet" in text and "Nothing on this computer" not in text


def test_conversations_from_before_onemind_or_of_another_account(home, tmp_path):
    folder = transcript._projects() / "p"
    folder.mkdir(parents=True)
    write(folder / "dddddddd-1.jsonl", said("user", words("Kapağı yeşil yap"), cwd="/w/9"), {"type": "custom-title", "customTitle": "Ada - Kapak"})
    write(folder / "eeeeeeee-1.jsonl", said("user", words("adsız")))
    text = ask(Brain(home), "ada kapak'a devam et", id="n1")
    assert "do the next step" in text and "its files: /w/9" in text and "dddddddd-1" in text
    home.listens = "claude-code"
    assert list(known(home, "/w/1", "dddddddd-1")) == ["dddddddd-1"]
    assert not known(home, "/w/1", "../p/dddddddd-1") and not known(home, "/w/1")
    assert not transcript.earlier(home, "codex", "", "", [{"kapak"}])


def test_a_folder_that_windows_does_not_open(home, tmp_path, monkeypatch):
    brain = Brain(home)
    work(brain, tmp_path, "aaaaaaaa-1", "Ada - Kapak", "/w/1", "Kapağı çiz", "Mavi yap")

    def refuse(path, **_):
        raise OSError(448, "untrusted mount point")
    monkeypatch.setattr(transcript.os.path, "realpath", refuse)
    assert "do the next step" in ask(brain, "ada kapak'a devam et", id="n1")


def test_opened_again_after_onemind_came(home, tmp_path):
    brain = Brain(home)
    for id, title in (("aaaaaaaa-1", "Ada - İspanyolca"), ("bbbbbbbb-1", "Adım Testi")):
        path = write(tmp_path / f"{id}.jsonl", said("user", words("Merhaba")), {"type": "custom-title", "customTitle": title})
        answer(brain, {"hook_event_name": "SessionStart", "session_id": id, "cwd": "/w/1", "transcript_path": str(path)})
    text = ask(brain, "ispanyolcaya devam et", id="n1")
    assert "do the next step" in text and "İspanyolca" in text and "Adım" not in text
