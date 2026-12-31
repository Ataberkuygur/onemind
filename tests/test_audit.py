import json
import os
import time
import zipfile

import pytest

from onemind import importer, store, transcript
from onemind.cli import main
from onemind.notes import parse


def test_a_backup_brings_only_notes_and_facts(tmp_path):
    for name in (".claude/settings.json", "notes/a.exe", "facts/x/y.jsonl"):
        with zipfile.ZipFile(tmp_path / "b.zip", "w") as archive:
            archive.writestr(name, "{}")
            archive.writestr("manifest.json", json.dumps({name: store.digest(b"{}")}))
        with pytest.raises(ValueError, match="not a backup"):
            store.restore(tmp_path / "b.zip", tmp_path / "new")


def test_a_few_lines_do_not_unfold_into_gigabytes(tmp_path):
    lines = ["a: &a [x, x, x, x, x, x, x, x, x]"] + [f"{b}: &{b} [{', '.join(['*' + a] * 9)}]" for a, b in zip("abcdefg", "bcdefgh", strict=True)]
    start = time.time()
    note = parse("n", tmp_path / "n.md", ("---\n" + "\n".join(lines) + "\ntitle: *h\n---\nhi").encode())
    assert note.broken and note.marked and len(note.title) < 10 and time.time() - start < 1


@pytest.mark.parametrize("command", ["uv run onemind search x", "python -m onemind facts", "ONEMIND_HOME=/a onemind --home b brief x", "onemind search x"])
def test_what_our_own_command_showed_is_not_recalled(command):
    assert transcript.TYPED.search(command) and not transcript.TYPED.search("ls onemind; grep x facts")


def test_private_things_stay_out_of_the_import_and_the_doctor(home, capsys):
    folder = os.path.expanduser("~/.claude/projects/p/memory")
    os.makedirs(folder)
    with open(f"{folder}/a.md", "w") as file:
        file.write("---\nprivate: true\n---\nsecret")
    assert importer._own() == ([], 0)
    for name in ("x/same.md", "y/same.md"):
        (home.notes / name).parent.mkdir()
        (home.notes / name).write_text("z")
    (home.notes / "Quiet.md").write_text("---\nprivate: true\n---\n[[same]]")
    main(["doctor"])
    out = capsys.readouterr().out
    assert "fits several" in out and "Quiet" not in out
