import math
from datetime import date

import pytest
from conftest import make_classified

from vacancies_bot.state import State, StateError, load, prune, save


def test_round_trip(tmp_path):
    c = make_classified(title="QA", company="Foo", years=(5, math.inf), stack=["pytest"], stack_match=True)
    s = State(seen={"dou:1": "2026-11-22"}, pending=[c], counts={"senior_lead": 3},
              warnings=["DOU: x"], shown_keys={"foo|qa": "2026-11-21"}, last_brief_date="2026-11-21",
              last_new={"dou": "2026-11-20", "djinni": "2026-11-22"})
    save(s, tmp_path / "state" / "state.json")
    assert load(tmp_path / "state" / "state.json") == s


def test_round_trip_rejected_and_no_years(tmp_path):
    c = make_classified(reject="trainee", role="sdet", level="mixed", years=None)
    s = State(pending=[c])
    save(s, tmp_path / "s.json")
    assert load(tmp_path / "s.json") == s


def test_years_infinity_is_null_in_file(tmp_path):
    import json

    path = tmp_path / "s.json"
    save(State(pending=[make_classified(years=(5, math.inf))]), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["pending"][0]["vacancy"]["years"] == [5, None]
    assert data["pending"][0]["vacancy"]["published"] == "2026-11-22T09:00:00+02:00"


def test_save_is_deterministic_and_readable(tmp_path):
    s = State(seen={"b": "2026-11-02", "a": "2026-11-01"}, warnings=["Джинні: збій"])
    p1, p2 = tmp_path / "1.json", tmp_path / "2.json"
    save(s, p1)
    save(load(p1), p2)
    assert p1.read_bytes() == p2.read_bytes()
    text = p1.read_text(encoding="utf-8")
    assert "Джинні: збій" in text
    assert text.endswith("}\n")
    assert text.index('"a"') < text.index('"b"')


def test_save_leaves_no_temp_files(tmp_path):
    save(State(), tmp_path / "state" / "state.json")
    assert [p.name for p in (tmp_path / "state").iterdir()] == ["state.json"]


def test_save_failure_keeps_old_file(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    save(State(seen={"a": "2026-11-01"}), path)
    before = path.read_bytes()

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("vacancies_bot.state.os.replace", boom)
    with pytest.raises(OSError):
        save(State(seen={"b": "2026-11-02"}), path)
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["s.json"]


def test_load_missing_file(tmp_path):
    assert load(tmp_path / "nope.json") == State()


@pytest.mark.parametrize("content", ["{not json", "", "[]", '{"pending": [{"vacancy": {}}]}'])
def test_load_corrupt_file_raises(tmp_path, content):
    path = tmp_path / "s.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(StateError, match="s.json"):
        load(path)


def test_load_unreadable_file_raises(tmp_path):
    path = tmp_path / "s.json"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(StateError):
        load(path)


def test_prune():
    s = State(seen={"a": "2026-09-01", "b": "2026-11-01"}, shown_keys={"k1": "2026-10-01", "k2": "2026-11-10"})
    prune(s, date(2026, 11, 22))
    assert (s.seen, s.shown_keys) == ({"b": "2026-11-01"}, {"k2": "2026-11-10"})


def test_prune_boundaries():
    s = State(seen={"keep": "2026-09-23", "drop": "2026-09-22"}, shown_keys={"keep": "2026-10-23", "drop": "2026-10-22"})
    prune(s, date(2026, 11, 22))
    assert (list(s.seen), list(s.shown_keys)) == (["keep"], ["keep"])


def test_load_file_without_last_new(tmp_path):
    import json

    path = tmp_path / "s.json"
    save(State(), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["last_new"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load(path).last_new == {}
