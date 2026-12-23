"""У каждой строки таблицы состояний, которая входит в первый этап, есть тест с её ID в названии."""
import re
from pathlib import Path

HERE = Path(__file__).parent
STAGE_1 = {f"S{n}" for n in [*range(1, 38), 42, 43, *range(80, 99), *range(150, 167)]}


def test_every_stage_1_state_has_a_test():
    table = (HERE.parent / "docs/system/states.md").read_text(encoding="utf-8")
    rows = STAGE_1 & set(re.findall(r"^\| (S\d+) ", table, re.M))  # в нумерации есть пропуски
    assert len(rows) == 70
    names = set()
    for file in HERE.rglob("test_*.py"):
        for name, param in re.findall(r"^\s*def (test_\w+)|\bid=\"([^\"]+)\"", file.read_text(encoding="utf-8"), re.M):
            names |= {n.upper() for n in re.findall(r"(?<![a-z0-9])s\d+(?![0-9])", (name or param).replace("_", " "))}
    missing = sorted(rows - names, key=lambda s: int(s[1:]))
    assert not missing, f"нет тестов: {', '.join(missing)}"
