"""Shared checks for catalogue ``jurisdiction`` codes."""

from __future__ import annotations

import re
from typing import Any

# LinkML: general | ISO 3166-1 alpha-2 | ISO 3166-2 subdivision
JURISDICTION_PATTERN = re.compile(r"^(general|[a-z]{2}(-[a-z0-9]{1,3})?)$")


def assert_valid_jurisdiction_codes(
    codes: Any,
    *,
    path: Any,
    allow_empty: bool = False,
    require_present: bool = False,
) -> list[str]:
    """Validate a jurisdiction list. Returns the normalised list (may be empty)."""
    if codes is None:
        assert not require_present, f"{path}: jurisdiction is required"
        return []
    assert isinstance(codes, list), f"{path}: jurisdiction must be a list"
    if not codes:
        assert allow_empty or not require_present, f"{path}: jurisdiction must not be empty"
        return []
    has_general = "general" in codes
    has_country = any(c != "general" for c in codes)
    assert not (has_general and has_country), (
        f"{path}: do not mix general with country codes: {codes!r}"
    )
    for code in codes:
        assert isinstance(code, str), f"{path}: jurisdiction code must be str, got {code!r}"
        assert code == code.lower(), f"{path}: jurisdiction {code!r} must be lowercase"
        assert JURISDICTION_PATTERN.match(code), (
            f"{path}: jurisdiction {code!r} must match {JURISDICTION_PATTERN.pattern}"
        )
    return list(codes)


def workflow_jurisdiction(workflow: dict[str, Any]) -> list[str]:
    """Canonical workflow jurisdiction; countries must not appear on workflows."""
    assert "countries" not in workflow, (
        f"{workflow.get('id') or workflow}: use jurisdiction, not countries"
    )
    return list(workflow.get("jurisdiction") or [])
