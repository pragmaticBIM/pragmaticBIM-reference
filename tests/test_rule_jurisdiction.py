"""Catalogue jurisdiction codes follow the LinkML pattern (lowercase / general)."""

from __future__ import annotations

from pathlib import Path

import yaml

from tests.jurisdiction_helpers import assert_valid_jurisdiction_codes

REPO = Path(__file__).resolve().parents[1]


def test_catalogue_rules_use_lowercase_jurisdiction() -> None:
    for path in sorted((REPO / "requirements").glob("*.yaml")):
        if path.name == "fixture_spacing.yaml":
            continue
        rule = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert_valid_jurisdiction_codes(
            rule.get("jurisdiction"),
            path=path,
            require_present=True,
        )


def test_vkf_rules_carry_edition_and_valid_from() -> None:
    for path in sorted((REPO / "requirements").glob("vkf-*.yaml")):
        rule = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert rule.get("edition") == "2015", path
        assert rule.get("valid_from") == "2015-01-01", path


def test_regulations_use_lowercase_jurisdiction() -> None:
    for path in sorted((REPO / "regulations").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not str(data.get("id") or "").startswith("pragmaticbim:regulation/"):
            continue
        codes = assert_valid_jurisdiction_codes(
            data.get("jurisdiction"),
            path=path,
            allow_empty=True,
            require_present=True,
        )
        default_for = data.get("default_for") or {}
        if "jurisdictions" in default_for:
            assert_valid_jurisdiction_codes(
                default_for.get("jurisdictions"),
                path=f"{path} default_for.jurisdictions",
                allow_empty=True,
            )
        for code in codes:
            assert code != "general", f"{path}: regulations use country codes or []"


def test_workflows_use_jurisdiction_not_countries() -> None:
    for path in sorted((REPO / "workflows").glob("*.yaml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert "countries" not in workflow, path
        assert_valid_jurisdiction_codes(
            workflow.get("jurisdiction"),
            path=path,
            allow_empty=True,
        )


def test_usage_scenarios_jurisdiction_is_general_or_valid() -> None:
    for path in sorted((REPO / "usage_scenarios").glob("*.yaml")):
        scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert_valid_jurisdiction_codes(
            scenario.get("jurisdiction"),
            path=path,
            require_present=True,
        )


def test_swiss_value_lists_and_benchmarks_are_ch() -> None:
    for path in sorted((REPO / "values").glob("ebkp-h-*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data.get("jurisdiction") == ["ch"], path
        assert_valid_jurisdiction_codes(data["jurisdiction"], path=path)
    for path in sorted((REPO / "benchmarks").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data.get("jurisdiction") == ["ch"], path


def test_phase_catalogues_carry_country_jurisdiction() -> None:
    expected = {
        "sia.yaml": ["ch"],
        "hoai.yaml": ["de"],
        "riba.yaml": ["gb"],
        "aia.yaml": ["us"],
        "lm-vm.yaml": ["se"],
        "ns-3467.yaml": ["no"],
        "ybl.yaml": ["hu"],
    }
    for name, codes in expected.items():
        path = REPO / "phases" / name
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data.get("jurisdiction") == codes, path
        assert_valid_jurisdiction_codes(codes, path=path)


def test_swiss_project_goal_levels_are_ch() -> None:
    expected = {
        "pragmaticbim:project-goal-level/energy-standard-legal",
        "pragmaticbim:project-goal-level/energy-standard-minergie",
        "pragmaticbim:project-goal-level/energy-standard-minergie-p",
        "pragmaticbim:project-goal-level/energy-standard-minergie-a",
        "pragmaticbim:project-goal-level/certification-minergie-eco",
        "pragmaticbim:project-goal-level/certification-snbs",
        "pragmaticbim:project-goal-level/certification-dgnb-sgni",
        "pragmaticbim:project-goal-level/ghg-target-sia-390-1",
        "pragmaticbim:project-goal-level/accessibility-minimum",
        "pragmaticbim:project-goal-level/sound-insulation-minimum",
        "pragmaticbim:project-goal-level/sound-insulation-increased",
    }
    found: set[str] = set()
    for path in sorted((REPO / "project_goals").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for level in data.get("levels") or []:
            lid = level.get("id")
            if lid in expected:
                assert level.get("jurisdiction") == ["ch"], lid
                found.add(lid)
    assert found == expected
