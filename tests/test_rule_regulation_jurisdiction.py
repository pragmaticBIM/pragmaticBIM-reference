"""A rule's jurisdiction must be covered by its linked regulation."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]


def _regulation_codes(regulation: dict) -> set[str]:
    codes = {str(c).strip().lower() for c in (regulation.get("jurisdiction") or []) if str(c).strip()}
    # Empty regulation jurisdiction = international; covers every rule code.
    return codes


def test_rule_jurisdiction_subset_of_regulation() -> None:
    regulations = {}
    for path in sorted((REPO / "regulations").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        rid = data.get("id")
        if str(rid or "").startswith("pragmaticbim:regulation/"):
            regulations[rid] = data

    for path in sorted((REPO / "requirements").glob("*.yaml")):
        if path.name == "fixture_spacing.yaml":
            continue
        rule = yaml.safe_load(path.read_text(encoding="utf-8"))
        source = rule.get("rule_source") or {}
        regulation_id = source.get("regulation")
        if not regulation_id:
            continue
        regulation = regulations.get(regulation_id)
        assert regulation is not None, f"{path}: unknown regulation {regulation_id}"
        reg_codes = _regulation_codes(regulation)
        if not reg_codes:
            # International regulation (e.g. IFC) may back any rule jurisdiction.
            continue
        rule_codes = {
            str(c).strip().lower()
            for c in (rule.get("jurisdiction") or [])
            if str(c).strip() and str(c).strip().lower() != "general"
        }
        assert rule_codes, f"{path}: rule linked to a national regulation needs jurisdiction"
        for code in rule_codes:
            covered = any(
                code == reg or code.startswith(reg + "-") or reg.startswith(code + "-")
                for reg in reg_codes
            )
            assert covered, (
                f"{path}: rule jurisdiction {code!r} not covered by "
                f"{regulation_id} {sorted(reg_codes)}"
            )
