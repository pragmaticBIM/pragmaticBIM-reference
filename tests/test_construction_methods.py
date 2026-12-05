"""Construction methods: ordered steps with states, added parts, checks and met requirements."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
LANGS = ("de", "fr", "it", "en")
METHOD_KEYS = {
    "id", "code", "sort_order", "status", "jurisdiction", "name", "definition",
    "comment", "edition", "valid_from", "valid_until", "result_element", "products",
    "states", "steps",
}
STEP_KEYS = {
    "id", "sort_order", "name", "description", "required_states", "produced_states",
    "added_parts", "trades", "checklist", "tolerances", "hold_point", "met_requirements",
}
TOLERANCE_MEASURES = {"position", "dimension", "verticality", "flatness", "level", "alignment", "angle"}
EVIDENCE = {"visual", "photo", "measurement", "test_report", "sign_off"}


def _load(folder: str) -> list[dict[str, Any]]:
    return [
        yaml.safe_load(path.read_text(encoding="utf-8")) | {"_path": path}
        for path in sorted((REPO_ROOT / folder).glob("*.yaml"))
        if not path.name.startswith("_")
    ]


@lru_cache(maxsize=1)
def _ids(folder: str) -> frozenset[str]:
    return frozenset(item["id"] for item in _load(folder) if "id" in item)


METHODS = _load("construction_methods")


def _localized(value: Any, where: str) -> None:
    assert isinstance(value, dict), f"{where}: expected a localized text"
    for lang in LANGS:
        assert (value.get(lang) or "").strip(), f"{where}: missing {lang}"


def test_methods_exist() -> None:
    assert len(METHODS) >= 2


@pytest.mark.parametrize("method", METHODS, ids=lambda m: m["_path"].stem)
def test_method_fields_and_languages(method: dict[str, Any]) -> None:
    mid = method["id"]
    assert mid == f"pragmaticbim:construction-method/{method['_path'].stem}"
    assert set(method) - {"_path"} <= METHOD_KEYS, f"{mid}: unknown keys"
    _localized(method["name"], f"{mid} name")
    _localized(method["definition"], f"{mid} definition")
    for state in method["states"]:
        _localized(state["name"], f"{mid} state {state['id']}")
    for step in method["steps"]:
        sid = f"{mid}#{step['id']}"
        assert set(step) <= STEP_KEYS, f"{sid}: unknown keys (no geometry or project values in a step)"
        _localized(step["name"], f"{sid} name")
        if "hold_point" in step:
            _localized(step["hold_point"], f"{sid} hold_point")
        for check in step.get("checklist") or []:
            _localized(check["text"], f"{sid} checklist")
            assert check.get("evidence", "visual") in EVIDENCE, sid
        for tolerance in step.get("tolerances") or []:
            assert tolerance["measure"] in TOLERANCE_MEASURES, sid
            if "description" in tolerance:
                _localized(tolerance["description"], f"{sid} tolerance")
            assert "max_deviation" not in tolerance or tolerance.get("source"), (
                f"{sid}: a fixed tolerance value needs a source clause"
            )


@pytest.mark.parametrize("method", METHODS, ids=lambda m: m["_path"].stem)
def test_states_flow_in_order(method: dict[str, Any]) -> None:
    mid = method["id"]
    declared = [state["id"] for state in method["states"]]
    assert len(declared) == len(set(declared)), f"{mid}: duplicate state"
    external = {state["id"] for state in method["states"] if state.get("external")}
    produced: set[str] = set()
    for step in method["steps"]:
        for state in step.get("required_states") or []:
            assert state in external or state in produced, f"{mid}#{step['id']}: {state} not available yet"
        for state in step["produced_states"]:
            assert state in declared and state not in external, f"{mid}#{step['id']}: {state}"
            produced.add(state)
    assert set(declared) - external <= produced, f"{mid}: states never produced"


@pytest.mark.parametrize("method", METHODS, ids=lambda m: m["_path"].stem)
def test_references_resolve(method: dict[str, Any]) -> None:
    mid = method["id"]
    elements, products, requirements = _ids("elements"), _ids("products"), _ids("requirements")
    assert method["result_element"] in elements, mid
    for product in method.get("products") or []:
        assert product in products, f"{mid}: {product}"
    for step in method["steps"]:
        for part in step.get("added_parts") or []:
            assert part["element"] in elements, f"{mid}#{step['id']}: {part['element']}"
            assert "product" not in part or part["product"] in products
        for requirement in step.get("met_requirements") or []:
            assert requirement in requirements, f"{mid}#{step['id']}: {requirement}"
