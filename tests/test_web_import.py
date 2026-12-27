import http.client
import json
import threading
import zipfile

import pytest

from onemind import facts, importer, web
from onemind.brain import Brain


@pytest.fixture
def site(home):
    server, address = web.start(home)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port, token = server.server_address[1], address.partition("#")[2]

    def ask(path, body=None, key=token, host=None):
        link = http.client.HTTPConnection("127.0.0.1", port)
        link.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None,
                     {"X-Key": key, "Host": host or f"127.0.0.1:{port}"})
        answer = link.getresponse()
        return answer.status, answer.read()
    yield ask
    server.shutdown()


def test_nothing_without_the_key_or_from_another_host(site, notes):
    notes.add("Gizli", "zebra", private=True)
    assert site("/api/overview", key="x")[0] == 401 and site("/api/fact", {}, key="")[0] == 401
    assert site("/", host="evil.example")[0] == 403
    status, page = site("/")
    assert status == 200 and b"zebra" not in page
    status, body = site("/api/overview")
    assert status == 200 and "Gizli".encode() not in body and json.loads(body)["hidden"] == 1
    assert site("/api/note?name=Gizli")[0] == 400


def test_capture_and_finish_a_task(site, home):
    assert site("/api/capture", {"text": "fikir"})[0] == 200
    facts.record(home, "İş", "teklif", "gönder", "user", "chat", task="open", due="2026-01-01")
    assert len(json.loads(site("/api/overview")[1])["due"]) == 1
    assert site("/api/fact", {"subject": "İş", "key": "teklif", "value": "gönder", "task": "done"})[0] == 200
    assert json.loads(site("/api/overview")[1])["due"] == []


def test_import_both_services_once(home, tmp_path):
    def node(role, text, parent):
        return {"parent": parent, "message": {"author": {"role": role}, "content": {"parts": [text]}}}
    chat = {"title": "Kombi: ne yapmalı?", "create_time": 1767225600, "id": "abc-1", "current_node": "c", "mapping": {
        "a": node("user", "soru zurafa", None), "b": node("assistant", "eski cevap", "a"), "c": node("assistant", "son cevap", "a")}}
    claude = {"uuid": "u-1", "name": "Plan", "created_at": "2026-01-02T10:00:00Z",
              "chat_messages": [{"sender": "human", "text": "merhaba"}, {"sender": "assistant", "content": [{"type": "text", "text": "selam"}]}]}
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("x/conversations.json", json.dumps([chat, claude, {"broken": 1}]))
    assert importer.run(home, path).startswith("2 conversations saved") and "1 could not be read" in importer.run(home, path)
    brain = Brain(home)
    assert len(brain.notes.all()) == 2 and brain.search("zurafa") == []
    found = brain.search("zurafa", history=True)[0]
    assert "eski cevap" not in brain.read(found["name"])["body"] and "son cevap" in brain.read(found["name"])["body"]


def test_the_page_brings_its_own_typeface_and_nothing_from_outside(site):
    assert site("/geist.woff", key="")[1][:4] == b"wOFF"
    page = site("/")[1].decode()
    assert "http://" not in page.replace("http://www.w3.org/2000/svg", "") and "https://" not in page


def test_the_browser_is_opened_without_showing_the_key(home, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(web.webbrowser, "open", lambda address: seen.append((address, (home.state / "open.html").read_text())))
    monkeypatch.setattr(web.ThreadingHTTPServer, "serve_forever", lambda self: None)
    web.run(home)
    address, door = seen[0]
    assert address.startswith("file:") and capsys.readouterr().out.split()[0] in door and not (home.state / "open.html").exists()


def test_a_page_older_than_the_memory_changes_nothing_else(site, home, notes):
    facts.record(home, "A", "multi\nline", "one", "user", "chat")
    id = json.loads(site("/api/overview")[1])["facts"][0]["id"]
    assert site("/api/fact", {"id": id, "subject": "A", "key": "multiline", "value": "two"})[0] == 200
    assert [f["value"] for f in json.loads(site("/api/overview")[1])["facts"]] == ["two"]
    status, body = site("/api/fact", {"id": id, "subject": "A", "key": "multi\nline", "value": "three"})
    assert status == 400 and b"changed meanwhile" in body
    (home.notes / "Other.md").write_text("---\naliases: [inbox/x]\n---\nz")
    assert site("/api/archive", {"name": "inbox/x"})[0] == 400 and not notes.retired()
    assert b"1 MB" in site("/api/capture", {"text": "x" * 1_000_001})[1]
