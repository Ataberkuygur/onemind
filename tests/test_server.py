"""Through a real MCP client and a real server process, as an AI program does it."""
import asyncio
import json
import os
import subprocess
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from onemind import store
from onemind.brain import Brain
from onemind.server import build


def talk(calls):
    async def go():
        server = StdioServerParameters(command=sys.executable, args=["-m", "onemind", "serve"], env=dict(os.environ))
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = [t.name for t in (await session.list_tools()).tools]
            return tools, [await session.call_tool(name, args) for name, args in calls]
    return asyncio.run(go())


def text(result):
    return "\n".join(c.text for c in result.content)


def test_a_conversation(home):
    fact = dict(subject="Poppy", key="fiyat", kind="user", source="sohbet 2026-01-03")
    tools, out = talk([
        ("record_fact", fact | {"value": "100 euro"}), ("record_fact", fact | {"value": "120 euro"}),
        ("add_note", {"title": "Kombi", "body": "Basıncı 1,5 bar olmalı.", "kind": "observation", "source": "kılavuz.pdf"}),
        ("add_note", {"title": "Teşhis", "body": "gizli kelime zebra", "private": True}),
        ("search", {"query": "Poppy projesinin fiyatı neydi"}), ("search", {"query": "zebra"}), ("get_note", {"name": "Teşhis"}),
        ("update_note", {"name": "Teşhis", "body": "x"}), ("get_context", {"project": "/code/poppy"}),
        ("search", {"query": "kombinin basinci kac"})])
    assert len(tools) == 10
    assert not any(r.isError for i, r in enumerate(out) if i not in (6, 7))
    assert json.loads(text(out[1]))["replaced"] == ["100 euro"]
    assert "120 euro" in text(out[4]) and "sohbet 2026-01-03" in text(out[4]) and "replaced '100 euro'" in text(out[4])
    assert json.loads(text(out[5]))["results"] == []
    assert out[6].isError and "private" in text(out[6]) and out[7].isError
    assert "120 euro" in text(out[8]) and "zebra" not in text(out[8])
    assert "1,5 bar" in text(out[9])


def hook(event):
    done = subprocess.run([sys.executable, "-m", "onemind", "hook", "codex"], input=json.dumps(event).encode(), capture_output=True)
    assert done.returncode == 0
    return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"] if done.stdout else ""


def test_hooks_speak_when_needed_and_never_fail(home, notes):
    notes.add("Kombi bakımı", "Kombinin su basıncı 1,5 bar olmalı, vana altta.")
    for n in range(12):
        notes.add(f"Konu {n}", f"Bu not {n} numaralı başka bir iş hakkında, toplantı ve plan içerir.")
    ask = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "kombinin su basıncı kaç olmalıydı"}
    assert "1,5 bar" in hook(ask)
    assert hook(ask) == ""  # already in this conversation
    assert hook(ask | {"prompt": "eyvallah süper oldu"}) == ""
    assert "Kombi bakımı" in hook({"hook_event_name": "SessionStart", "cwd": "/x/kombi"})
    (home.root / "onemind.toml").write_text("not = [toml")
    assert hook(ask) == ""


def test_private_notes_open_only_with_the_users_key(home, notes):
    notes.add("Gizli plan", "zebra", private=True)
    brain = Brain(home)
    assert brain.search("zebra") == [] and "Gizli" not in brain.session("gizli plan")
    home.unlock(1)
    assert brain.search("zebra")[0]["name"] == "Gizli plan"
    home.lock_private()
    assert brain.search("zebra") == []


def test_the_inbox_is_marked_and_not_pushed(home):
    brain = Brain(home)
    name = brain.capture("https://example.com seramik fırını fikri", "test")
    assert "not reviewed" in brain.search("seramik fırını")[0]["warning"]
    assert brain.for_prompt("seramik fırını fikri neydi")[0] == ""
    assert "Inbox: 1 captured" in brain.session() and name.startswith("inbox/")


def test_search_phrases_through_mcp(home):
    _, out = talk([
        ("add_note", {"title": "Papatya", "body": "Balcony", "asked": ["pergola"]}),
        ("update_note", {"name": "Papatya", "body": "Terrace", "asked": ["gazebo"]}),
        ("record_fact", dict(subject="Poppy", key="place", value="Garden", kind="user", source="chat", asked=["orchard"])),
        ("search", {"query": "pergola"}), ("search", {"query": "gazebo"}), ("search", {"query": "orchard"})])
    assert not any(r.isError for r in out)
    assert all("Terrace" in text(r) for r in out[3:5]) and "Garden" in text(out[5])


def test_a_second_wording_finds_what_the_first_misses(home, notes):
    notes.add("Araç", "Triger kayışı 90 binde değişecek.")
    brain = Brain(home)
    assert brain.search("motorun o parçası ne zaman yenilenmeli") == []
    assert brain.search("motorun o parçası ne zaman yenilenmeli", also="triger kayışı değişimi")[0]["name"] == "Araç"


def test_a_program_that_stays_open_makes_its_backup_too(home):
    tool = build(Brain(home))._tool_manager.get_tool("add_note")
    tool.fn(title="A", body="x")
    old = store.backups(home)[0]
    os.utime(old, (0, 0))
    tool.fn(title="B", body="x")
    assert len(store.backups(home)) == 2
