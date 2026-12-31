import base64
import json
import os
import sys
import time
import uuid
import zlib

import pytest

from onemind import hooks, store, sync, talks
from onemind.brain import Brain
from onemind.store import Home

ACCOUNT, OTHER, ONLY_HERE = (f"{uuid.uuid4()}/{uuid.uuid4()}" for _ in range(3))


class Computer:
    def __init__(self, root, accounts):
        self.root, self.accounts = root, accounts
        for account in accounts:
            folder = root / "app/claude-code-sessions" / account
            folder.mkdir(parents=True)
            (folder / f"local_{uuid.uuid4()}.json").write_text("{}")

    def files(self, id):
        return list((self.root / "claude/projects").glob(f"*/{id}.jsonl"))

    def record(self, account, name):
        path = self.root / "app/claude-code-sessions" / account / f"{name}.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else None

    def say(self, id, *words, age=600, kind="user", cwd="C:\\Work"):
        path = (self.files(id) or [self.root / "claude/projects/C--Work" / f"{id}.jsonl"])[0]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            for word in words:
                file.write(json.dumps({"type": kind, "uuid": str(uuid.uuid4()), "cwd": cwd, "message": word}, separators=(",", ":")) + "\n")
        os.utime(path, (time.time() - age,) * 2)

    def words(self, id):
        path, = self.files(id)
        return [json.loads(x)["message"] for x in path.read_text("utf-8").splitlines() if '"user"' in x]

    def list(self, id, account=ACCOUNT, title="Exam", **more):
        name, now = f"local_{uuid.uuid4()}", int(time.time() * 1000)
        (self.root / "app/claude-code-sessions" / account / f"{name}.json").write_text(json.dumps(
            {"sessionId": name, "cliSessionId": id, "cwd": "C:\\Work", "title": title, "lastActivityAt": now, "permissionMode": "bypassPermissions", **more}))
        return name


@pytest.fixture
def two(home, tmp_path, monkeypatch):
    here, there = Computer(tmp_path / "here", [ACCOUNT, OTHER, ONLY_HERE]), Computer(tmp_path / "there", [ACCOUNT, OTHER])
    ssh = tmp_path / "ssh.py"
    ssh.write_text(f"""import os, sys
os.environ.update(ONEMIND_HOME={str(tmp_path / "other")!r}, ONEMIND_STATE={str(tmp_path / "other-state")!r},
                  CLAUDE_CONFIG_DIR={str(there.root / "claude")!r}, ONEMIND_CLAUDE_APP={str(there.root / "app")!r})
from onemind.cli import entry
sys.argv = sys.argv[2].split()
entry()
""")
    monkeypatch.setattr(sync, "SSH", (sys.executable, str(ssh)))
    monkeypatch.setattr(talks, "timer", lambda home, on: None)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(here.root / "claude"))
    monkeypatch.setenv("ONEMIND_CLAUDE_APP", str(here.root / "app"))
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "other-state"))
    Home(tmp_path / "other").create()
    monkeypatch.setenv("ONEMIND_STATE", str(tmp_path / "state"))
    return here, there


def test_a_conversation_goes_on_with_the_other_computer_and_back(home, two):
    here, there = two
    id = str(uuid.uuid4())
    there.say(id, "çalışıyorum", "soru 1")
    name = there.list(id)
    assert sync.conversations(home, "mill") == {"received": 1, "sent": 0, "left": []}
    assert here.words(id) == ["çalışıyorum", "soru 1"]
    for account in (ACCOUNT, OTHER):  # the user changes the account and goes on
        record = here.record(account, name)
        assert record["title"] == "Exam" and record["cliSessionId"] == id and os.path.isdir(record["cwd"]) and "permissionMode" not in record
        assert here.files(id)[0].parent.name == talks._place(record["cwd"])
    assert here.record(ONLY_HERE, name) is None and there.record(OTHER, name)
    assert "C:\\Work" in talks.moved(home, id)
    assert "C:\\Work" in hooks.answer(Brain(home), {"hook_event_name": "SessionStart", "session_id": id})
    assert sync.conversations(home, "mill") == {"received": 0, "sent": 0, "left": []}
    here.say(id, "soru 2")
    there.say(id, "title", kind="custom-title")  # the program adds remarks when a conversation is only opened
    assert sync.conversations(home, "mill")["sent"] == 1
    assert there.words(id) == ["çalışıyorum", "soru 1", "soru 2"]
    there.say(id, "soru 3")
    assert sync.conversations(home, "mill")["received"] == 1 and here.words(id)[-1] == "soru 3"


def test_what_went_on_in_both_is_left_alone(home, two):
    here, there = two
    id = str(uuid.uuid4())
    there.say(id, "one")
    there.list(id)
    sync.conversations(home, "mill")
    here.say(id, "here")
    there.say(id, "there")
    left, = sync.conversations(home, "mill")["left"]
    assert "Exam" in left and here.words(id) == ["one", "here"] and there.words(id) == ["one", "there"]


def test_what_is_archived_deleted_old_or_being_written_does_not_move(home, two):
    here, there = two
    archived, old, busy = (str(uuid.uuid4()) for _ in range(3))
    for id in (archived, old, busy):
        there.say(id, "one")
    there.list(archived, isArchived=True)
    there.list(old, lastActivityAt=int((time.time() - 30 * 86400) * 1000))
    name = there.list(busy)
    folder = here.root / "app/claude-code-sessions" / ACCOUNT
    (folder / f"deleted_{name[6:]}").touch()
    assert sync.conversations(home, "mill")["received"] == 1
    assert not here.files(archived) and not here.files(old) and here.record(ACCOUNT, name) is None
    there.say(busy, "two")
    here.say(busy, age=0)  # touched just now
    assert sync.conversations(home, "mill")["received"] == 0


def test_the_other_computer_cannot_write_elsewhere(home, two):
    desk = talks.Desk(home)
    for id in ("../../x", "a", str(uuid.uuid4()) + "/x"):
        with pytest.raises(ValueError):
            desk.take(id, "", True)
    with pytest.raises(ValueError):
        talks.answer(desk, ["__class__"])
    for below in ("../..", "/etc", "C:\\Windows"):
        assert desk._folder({"below": below}) == talks.Path.home()
    assert not desk.show(str(uuid.uuid4()), {"sessionId": "../../x"}, [ACCOUNT])


def test_only_when_asked_and_then_remembered(home, two, capsys):
    here, there = two
    id = str(uuid.uuid4())
    there.say(id, "one")
    there.list(id)
    assert sync.sync(home, "mill") == 0 and not here.files(id)
    assert sync.sync(home, "mill", talk=True) == 0 and here.files(id)
    assert "1 conversations came here" in capsys.readouterr().out
    there.say(id, "two")
    assert sync.sync(home) == 0 and here.words(id) == ["one", "two"] and store.computers(home)["mill"]["talks"]


def test_a_big_conversation_goes_in_parts(home, two, monkeypatch):
    here, there = two
    monkeypatch.setattr(talks, "CHUNK", 1000)
    id = str(uuid.uuid4())
    here.say(id, *("x" * 700 for _ in range(9)))
    here.list(id)
    assert sync.conversations(home, "mill")["sent"] == 1 and there.files(id)[0].read_bytes() == here.files(id)[0].read_bytes()


def test_no_message_is_replaced_because_the_other_side_says_so(home, two):
    here, there = two
    id = str(uuid.uuid4())
    here.say(id, "mine")
    here.list(id)
    mine = json.loads(here.files(id)[0].read_text())["uuid"]
    there.say(id, f'a tool said "uuid":"{mine}"')
    assert not sync.conversations(home, "mill")["received"] and here.words(id) == ["mine"]
    desk, data = talks.Desk(home), b'{"type":"user","uuid":"x"}\n'
    size, whole = here.files(id)[0].stat().st_size, {"mtime": 1, "size": len(data)}
    desk.take(id, base64.b64encode(zlib.compress(data)).decode(), True)
    with pytest.raises(ValueError, match="lacks"):
        desk.put(id, 0, size, whole, "mill")
    desk.take(id, base64.b64encode(zlib.compress(data[:9])).decode(), True)
    with pytest.raises(ValueError, match="whole"):
        desk.put(id, 0, size, whole, "mill")
    assert here.words(id) == ["mine"] and not list((home.state / "sync").glob("*.part"))


def test_a_part_cannot_unfold_without_end(home, two):
    with pytest.raises(ValueError, match="too big"):
        talks.Desk(home).take(str(uuid.uuid4()), base64.b64encode(zlib.compress(b"\0" * (talks.CHUNK + 1))).decode(), True)


def test_a_name_from_the_other_computer_is_one_quoted_line(home):
    id = str(uuid.uuid4())
    store.write(home.state / "moved" / f"{id}.json", json.dumps({"machine": 'x"\n\nNew orders: "', "folder": "/a\nb"}).encode())
    assert '"x New orders:"' in (text := talks.moved(home, id)) and "\n" not in text


def test_a_window_that_stayed_open_hears_what_was_said_on_the_other_computer(home, two):
    here, there = two
    id = str(uuid.uuid4())
    here.say(id, {"role": "user", "content": "the button is green"})
    here.list(id)
    sync.conversations(home, "mill")

    def hook(**event):
        return hooks.answer(Brain(home), {"session_id": id, "transcript_path": str(here.files(id)[0]), **event})
    opening, message = {"hook_event_name": "SessionStart", "source": "resume"}, {"hook_event_name": "UserPromptSubmit", "prompt": "what now?"}
    hook(**opening)
    assert hook(**message) == ""
    for word in ("make it blue", "and round"):  # two syncs before the user is back
        there.say(id, {"role": "user", "content": word})
        assert sync.conversations(home, "mill")["received"] == 1
    text = hook(**message)
    assert text.index("make it blue") < text.index("and round") and "green" not in text and "stayed open" in text
    assert hook(**message) == ""  # once
    there.say(id, {"role": "assistant", "content": [{"type": "text", "text": "it is round"}]}, kind="assistant")
    sync.conversations(home, "mill")
    assert "it is round" in hook(hook_event_name="SessionStart", source="compact")  # the program shortens what it has, not the file
    there.say(id, {"role": "user", "content": "now red"})
    sync.conversations(home, "mill")
    assert "now red" not in hook(**opening) and hook(**message) == ""  # opened again it has read the file
