"""Construction details (construction-details/): ids, languages and links into the catalogue.

Geometry is checked by the solver in elementplan-data-schema:
``python scripts/validate_reference.py PATH/TO/pragmaticbim-reference construction_details``.
"""

from __future__ import annotations

import re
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


def _dicts(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _dicts(value)


def _items(record: dict):
    """Layers, members and parts of a detail with their key. Air is not a product."""
    for assembly in record["assemblies"]:
        for layer in assembly["layers"]:
            key = f"{assembly['key']}.{layer['key']}"
            yield key, layer
            if "members" in layer:
                yield f"{key}.members", layer["members"]
    for part in record.get("parts") or []:
        yield part["key"], part


@pytest.fixture(scope="module")
def catalogue() -> dict[str, set[str]]:
    return {"element": _ids("elements"), "product": _ids("products")}


def test_details_exist():
    assert PATHS


def test_codes_and_sort_orders_are_unique():
    records = [_load(path) for path in PATHS]
    for key in ("code", "sort_order"):
        values = [record[key] for record in records]
        assert len(values) == len(set(values)), key


@pytest.mark.parametrize("path", PATHS, ids=lambda path: path.stem)
def test_detail_record(path, catalogue):
    record = _load(path)
    assert record["id"] == f"pragmaticbim:detail/{path.stem}"
    assert record["code"] == f"DET-{path.stem.upper()}"
    assert record["detail_type"].startswith("DT-")
    assert "definition" in record
    for node in _dicts(record):
        for key in ("name", "definition"):
            if key in node:
                assert set(node[key]) == LANGS and all(node[key].values()), node[key]
        for key, known in catalogue.items():
            if key in node:
                assert node[key] in known, f"unknown {key} {node[key]}"


@pytest.mark.parametrize("path", PATHS, ids=lambda path: path.stem)
def test_product_classes(path):
    """Codes are well formed, and an active detail has one for every item.

    ``validate_reference.py --contract PATH`` in elementplan-data-schema checks
    that the codes exist in the data contract.
    """
    record = _load(path)
    missing = []
    for key, item in _items(record):
        if item["material"] == "air":
            continue
        code = item.get("product_class")
        if code is None:
            missing.append(key)
        else:
            assert re.fullmatch(r"[A-Z][A-Za-z]+-[A-Z0-9]+(-[A-Z0-9]+)*", code), f"{key}: {code}"
    assert not (missing and record["status"] == "active"), f"items without product class: {missing}"
