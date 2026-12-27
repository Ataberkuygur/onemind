import datetime as dt
import itertools

import pytest

from onemind import facts

TODAY = dt.date.today().isoformat()


def claim(value, kind="user", day="2026-01-01", at="1", **more):
    return dict(id=value + at, subject="Poppy", key="price", value=value, kind=kind, source="chat", effective_at=day,
                recorded_at=at, **more)


def current(rows):
    return [r["value"] for r in rows if r["status"] == "current"]


def test_the_answer_does_not_depend_on_the_order_of_writing():
    rows = [claim("100", day="2026-01-01"), claim("150", "inference", day="2026-01-02"), claim("200", day="2026-01-03")]
    answers = {tuple(current(facts.resolve(list(p)))) for p in itertools.permutations(rows)}
    assert answers == {("200",)}


def test_a_correction_on_the_same_day_wins(home):
    facts.record(home, "Poppy", "price", "100", "user", "chat")
    result = facts.record(home, "poppy", "Price", "200", "user", "chat")
    assert result["replaced"] == ["100"]
    assert current(facts.listing(home)) == ["200"]
    assert [r["value"] for r in facts.listing(home, history=True)] == ["100", "200"]


def test_a_guess_never_replaces_what_the_user_said(home):
    facts.record(home, "Poppy", "price", "100", "user", "chat", "2026-01-01")
    result = facts.record(home, "Poppy", "price", "999", "inference", "model")
    assert result["status"] == "unconfirmed" and result["current"]["value"] == "100"
    assert current(facts.listing(home)) == ["100"]
    assert "disagrees" in facts.listing(home)[0]["warning"]


def test_going_back_to_an_earlier_value_is_kept_but_a_retry_is_not(home):
    for value in ("open", "closed", "open", "open"):
        facts.record(home, "Shop", "state", value, "user", "chat")
    assert current(facts.listing(home)) == ["open"]
    assert len(facts.listing(home, history=True)) == 3


def test_private_and_public_claims_do_not_replace_each_other(home):
    facts.record(home, "Poppy", "price", "100", "user", "chat")
    assert "note" in facts.record(home, "Poppy", "price", "50", "user", "chat", private=True)
    assert current(facts.listing(home)) == ["100"]
    assert current(facts.listing(home, private=True)) == ["100", "50"]


@pytest.mark.parametrize("change", [dict(source=" "), dict(kind="fact"), dict(effective_at="20260101"), dict(due="2026-01-01"),
                                    dict(effective_at="2999-01-01"), dict(kind="inference", task="done"), dict(value="")])
def test_bad_claims_are_refused(home, change):
    good = dict(subject="Poppy", name="price", value="1", kind="user", source="chat")
    with pytest.raises(ValueError):
        facts.record(home, **good | change)
    assert facts.listing(home) == []


def test_a_torn_line_loses_nothing_else(home):
    facts.record(home, "A", "k", "1", "user", "chat")
    path = next(home.facts.glob("*.jsonl"))
    path.write_bytes(path.read_bytes() + b'{"id": "half')
    facts.record(home, "B", "k", "2", "user", "chat")
    rows, bad = facts.claims(home)
    assert len(rows) == 2 and bad == 1


def test_agenda_shows_overdue_and_today_until_done(home):
    day = dt.date.today()
    for name, delta in (("late", -3), ("today", 0), ("later", 5)):
        facts.record(home, "Work", name, name, "user", "chat", task="open", due=(day + dt.timedelta(delta)).isoformat())
    assert [c["key"] for c in facts.agenda(home)] == ["late", "today"]
    facts.record(home, "Work", "late", "late", "user", "chat", task="done")
    assert [c["key"] for c in facts.agenda(home)] == ["today"]
