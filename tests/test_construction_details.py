"""Construction details (construction-details/): ids, languages and links into the catalogue.

Geometry is checked by the solver in elementplan-data-schema:
``python scripts/validate_reference.py PATH/TO/pragmaticbim-reference construction_details``.

``detail_type`` and ``functions[].function`` must use notations from
``values/detail-type.yaml`` and ``values/interface-function.yaml`` (data-contract SKOS).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
LANGS = {"de", "fr", "it", "en"}
PATHS = sorted((REPO_ROOT / "construction-details").glob("*.yaml"))


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _ids(folder: str) -> set[str]:
    return {_load(path)["id"] for path in (REPO_ROOT / folder).glob("*.yaml") if not path.name.startswith("_")}


def _value_notations(stem: str) -> set[str]:
    record = _load(REPO_ROOT / "values" / f"{stem}.yaml")
    return set(record["values"]["en"])


def _dicts(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _dicts(value)


@pytest.fixture(scope="module")
def catalogue() -> dict[str, set[str]]:
    return {"element": _ids("elements"), "product": _ids("products")}


@pytest.fixture(scope="module")
def detail_types() -> set[str]:
    return _value_notations("detail-type")


@pytest.fixture(scope="module")
def interface_functions() -> set[str]:
    return _value_notations("interface-function")


def test_details_exist():
    assert PATHS


def test_codes_and_sort_orders_are_unique():
    records = [_load(path) for path in PATHS]
    for key in ("code", "sort_order"):
        values = [record[key] for record in records]
        assert len(values) == len(set(values)), key


@pytest.mark.parametrize("path", PATHS, ids=lambda path: path.stem)
def test_detail_record(path, catalogue, detail_types, interface_functions):
    record = _load(path)
    assert record["id"] == f"pragmaticbim:detail/{path.stem}"
    assert record["code"] == f"DET-{path.stem.upper()}"
    assert record["detail_type"] in detail_types, record["detail_type"]
    assert "definition" in record
    for node in _dicts(record):
        for key in ("name", "definition"):
            if key in node:
                assert set(node[key]) == LANGS and all(node[key].values()), node[key]
        for key, known in catalogue.items():
            if key in node:
                assert node[key] in known, f"unknown {key} {node[key]}"
        if "function" in node:
            assert node["function"] in interface_functions, node["function"]
