"""Guard the level texts of the project goals (group ziele): neutral and cumulative."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LANGS = ("de", "fr", "it", "en")
NATIONAL = re.compile(r"SIA \d|SIA D\d|SN \d|eBKP|VKF|Minergie|kantonal|cantonal")


def _goals() -> list[tuple[str, dict[str, Any]]]:
    goals = []
    for path in sorted((ROOT / "project_goals").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if data.get("group") == "ziele":
            goals.append((path.name, data))
    return goals


def _is_cumulative(goal: dict[str, Any]) -> bool:
    comment = str(goal.get("comment") or "").lower()
    return "kumulativ" in comment and "nicht kumulativ" not in comment


GOALS = _goals()


@pytest.mark.parametrize(("name", "goal"), GOALS, ids=[name for name, _ in GOALS])
def test_goal_texts_have_no_national_references(name: str, goal: dict[str, Any]) -> None:
    texts = [("description", goal.get("description") or {})]
    for level in goal.get("levels") or []:
        texts.append((f"{level['code']} name", level.get("name") or {}))
        texts.append((f"{level['code']} description", level.get("description") or {}))
    for where, text in texts:
        for lang in LANGS:
            match = NATIONAL.search(str(text.get(lang) or ""))
            assert not match, f"{name} {where} [{lang}]: {match.group(0) if match else ''}"


@pytest.mark.parametrize(
    ("name", "goal"),
    [(name, goal) for name, goal in GOALS if _is_cumulative(goal)],
    ids=[name for name, goal in GOALS if _is_cumulative(goal)],
)
def test_cumulative_levels_repeat_the_lower_level(name: str, goal: dict[str, Any]) -> None:
    levels = sorted(goal["levels"], key=lambda level: level["sort_order"])
    for lower, higher in zip(levels, levels[1:]):
        if not lower.get("activated_workflows"):
            continue
        for lang in LANGS:
            lower_text = str(lower["description"][lang]).strip()
            higher_text = str(higher["description"][lang]).strip()
            assert higher_text.startswith(lower_text), f"{name} {higher['code']} [{lang}]"
            assert len(higher_text) > len(lower_text), f"{name} {higher['code']} [{lang}]"
