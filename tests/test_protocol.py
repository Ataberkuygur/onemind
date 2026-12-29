"""What the official client in test_server.py does not send."""
from __future__ import annotations

import io
import json
import sys

import pytest

from onemind.brain import Brain
from onemind.protocol import Server
from onemind.server import build


def ask(server, method, id=1, **params):
    return server.answer({"jsonrpc": "2.0", "id": id, "method": method, "params": params})


def talk(server, monkeypatch, *lines):
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", type("In", (), {"buffer": io.BytesIO(b"\n".join(lines) + b"\n")}))
    monkeypatch.setattr(sys, "stdout", type("Out", (), {"buffer": out}))
    server.run()
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_the_version_of_the_program_is_taken_when_we_know_it(home):
    server = build(Brain(home))
    assert ask(server, "initialize", protocolVersion="2025-03-26")["result"]["protocolVersion"] == "2025-03-26"
    assert ask(server, "initialize", protocolVersion="2031-01-01")["result"]["protocolVersion"] == "2025-11-25"
    assert "OneMind is the user's memory" in ask(server, "initialize")["result"]["instructions"]


def test_noise_does_not_end_the_conversation(home, monkeypatch):
    ping = b'{"jsonrpc":"2.0","id":7,"method":"ping"}'
    out = talk(build(Brain(home)), monkeypatch, b"{oops", b"", b"\xff\xfe", b"3", b"[]", b'{"jsonrpc":"2.0","method":"notifications/initialized"}',
               b'{"jsonrpc":"2.0","id":5,"result":{}}', b'{"jsonrpc":"2.0","id":6,"method":"resources/list"}', b"[" + ping + b"," + ping + b"]", ping)
    codes = [m["error"]["code"] for m in out if isinstance(m, dict) and "error" in m]
    assert codes == [-32700, -32700, -32600, -32600, -32601] and len(out[-2]) == 2 and out[-1] == {"jsonrpc": "2.0", "id": 7, "result": {}}


def test_a_wrong_call_is_explained(home):
    server = build(Brain(home))
    assert ask(server, "tools/call", name="nothing")["error"]["code"] == -32602
    said = server.call("record_fact", {"subject": "Poppy", "key": None})
    assert said["isError"] and said["content"][0]["text"] == "Missing: key, value, kind, source"
    said = server.call("search", {"query": "x", "limit": "many"})
    assert said["isError"] and "limit must be a number" in said["content"][0]["text"]


def test_numbers_and_lists_may_come_as_text(home):
    server = build(Brain(home))
    for n, asked in enumerate(('["pergola", "gazebo"]', "pergola", ["pergola"], None)):
        assert not server.call("add_note", {"title": f"Terrace {n}", "body": "x", "asked": asked, "private": "false"})["isError"]
    found = json.loads(server.call("search", {"query": "pergola", "limit": "2", "new_argument": 1})["content"][0]["text"])
    assert len(found["results"]) == 2


def test_an_unexpected_error_is_an_answer(capsys):
    server = Server("x", "1", "")

    def breaks(a: str = "") -> str:
        """x"""
        raise RuntimeError("no luck")
    server.tool(breaks)
    assert server.call("breaks", {}) == {"content": [{"type": "text", "text": "no luck"}], "isError": True}


@pytest.mark.parametrize("text", ["ğüşıöç İ", "a\u2028b", "🙂"])
def test_every_letter_comes_back(home, monkeypatch, text):
    server = build(Brain(home))
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "add_note", "arguments": {"title": "T", "body": text}}}, ensure_ascii=False)
    look = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_note", "arguments": {"name": "T"}}})
    out = talk(server, monkeypatch, call.encode(), look.encode())
    assert text in json.loads(out[1]["result"]["content"][0]["text"])["body"]


def test_the_hook_asks_the_open_server(home, notes):
    """The same answer as from a process of its own, and an AI does not see this tool."""
    notes.add("Kombi bakımı", "Kombinin su basıncı 1,5 bar olmalı, vana altta.")
    for n in range(12):
        notes.add(f"Konu {n}", f"Bu not {n} numaralı başka bir iş hakkında, toplantı ve plan içerir.")
    home.listens = "claude-code"
    server = build(Brain(home))
    assert "message" not in [t["name"] for t in ask(server, "tools/list")["result"]["tools"]]
    said = server.call("message", {"prompt": "kombinin su basıncı kaç olmalıydı", "session_id": "s"})["content"][0]["text"]
    assert "1,5 bar" in json.loads(said)["hookSpecificOutput"]["additionalContext"]
    assert server.call("message", {"prompt": "kombinin su basıncı kaç olmalıydı", "session_id": "s"})["content"][0]["text"] == ""  # told already
    notes.update("Kombi bakımı", "Kombinin su basıncı artık 2 bar olmalı.")  # by another program
    assert "2 bar" in server.call("message", {"prompt": "kombinin su basıncı kaç olmalıydı", "session_id": "s"})["content"][0]["text"]


def test_the_message_goes_on_when_the_memory_fails(home):
    server = build(Brain(home))
    home.root.rename(home.root.with_name("elsewhere"))
    assert server.call("message", {"prompt": "x", "session_id": "s"}) == {"content": [{"type": "text", "text": ""}], "isError": False}
