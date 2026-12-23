"""Проверка пар: список сомнительных и применение решений."""
import json

import pytest

from reader import cli, library
from tests.test_align import pairs  # noqa: F401  книга из четырёх предложений


def test_list_shows_doubtful_pairs_with_neighbours(pairs, capsys):  # noqa: F811
    cli.main(["pairs"])
    rows = json.loads(capsys.readouterr().out)
    assert [(r["id"], r["de_from"], r["ru_from"]) for r in rows] == [(pairs.ids[1], 2, 3), (pairs.ids[2], 3, None)]
    assert rows[0]["de"] == "Zwei." and rows[0]["ru"] == "Два."
    assert rows[0]["before"] == {"de": "Eins.", "ru": "Один. Один ещё."} and rows[0]["after"] == {"de": "Drei.", "ru": None}


def test_s34_decisions_are_applied_in_order(pairs, tmp_path, capsys):  # noqa: F811
    a, b, c, _ = pairs.ids
    file = tmp_path / "decisions.json"
    file.write_text(json.dumps([{"id": b, "verdict": "fix", "ru_from": 2, "ru_to": 3}, {"id": c, "verdict": "missing"}]))
    cli.main(["pairs", str(file)])
    assert pairs() == [(1, 1, "исправленная"), (2, 3, "исправленная"), (None, None, "точная"), (4, 4, "точная")]
    assert "Применено решений: 2" in capsys.readouterr().out


def test_wrong_decision_changes_nothing(pairs, tmp_path):  # noqa: F811
    before = pairs()
    file = tmp_path / "decisions.json"
    file.write_text(json.dumps([{"id": pairs.ids[1], "verdict": "ok"}, {"id": pairs.ids[0], "verdict": "fix", "ru_from": 3, "ru_to": 9}]))
    with pytest.raises(SystemExit):
        cli.main(["pairs", str(file)])
    assert pairs() == before


def test_decision_merges_neighbours(pairs, tmp_path, con):  # noqa: F811
    file = tmp_path / "decisions.json"
    file.write_text(json.dumps([{"id": pairs.ids[1], "verdict": "merge", "to": pairs.ids[2]}]))
    cli.main(["pairs", str(file)])
    assert [r["de_to"] for r in con.execute("select de_to from pair order by de_from")] == [1, 3, 4]
