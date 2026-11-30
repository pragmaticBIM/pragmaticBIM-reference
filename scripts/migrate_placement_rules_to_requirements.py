#!/usr/bin/env python3
"""One-shot: move room_types placement_rules into requirements/*.yaml + links.

No dual-read. Run from repo root:
  python scripts/migrate_placement_rules_to_requirements.py
"""

from __future__ import annotations

import re
from pathlib import Path

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
ROOM_TYPES = ROOT / "room_types"
REQUIREMENTS = ROOT / "requirements"

SEVERITY = {
    "required": "violation",
    "preferred": "warning",
    "violation": "violation",
    "warning": "warning",
}

yaml = YAML()
yaml.preserve_quotes = True
yaml.width = 100
yaml.indent(mapping=2, sequence=2, offset=0)


def _slug(rule_id: str) -> str:
    text = str(rule_id or "")
    if "/" in text:
        text = text.rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "placement"


def _requirement_id(rule_id: str) -> str:
    slug = _slug(rule_id)
    if str(rule_id).startswith("pragmaticbim:requirement/"):
        return str(rule_id)
    return f"pragmaticbim:requirement/{slug}"


def _map_variant(variant: dict) -> dict:
    out: dict = {}
    for src, dst in (
        ("relation", "relation"),
        ("target", "target"),
        ("side", "side"),
        ("distance", "distance"),
        ("value", "value"),
        ("quantifier", "quantifier"),
        ("comment", "comment"),
    ):
        if src in variant and variant[src] is not None:
            out[dst] = variant[src]
    if variant.get("scope") in ("each_target", "some_target", "all") and "quantifier" not in out:
        out["quantifier"] = variant["scope"]
    if variant.get("room_side") == "outside" or variant.get("outside") is True:
        out["outside"] = True
    return out


def _map_rule(rule: dict, *, room_type_id: str, config_id: str, kind: str, function: str) -> dict:
    rule_id = str(rule.get("id") or "")
    req_id = _requirement_id(rule_id)
    severity = SEVERITY.get(str(rule.get("severity") or "required").lower(), "violation")
    source = rule.get("source") if isinstance(rule.get("source"), dict) else {"kind": "default"}
    subject: dict = {
        "scope": "space",
        "room_types": [room_type_id],
        "configuration": config_id,
    }
    if kind == "equipment" and function:
        subject["equipment_functions"] = [function]
    elif kind == "openings" and function:
        subject["opening_functions"] = [function]

    target: dict = {}
    if rule.get("relation"):
        target["placement_relation"] = rule["relation"]
    if rule.get("target") is not None:
        target["placement_target"] = rule["target"]
    if rule.get("side") is not None:
        target["placement_side"] = rule["side"]
    if rule.get("distance") is not None:
        target["placement_distance"] = rule["distance"]
    if rule.get("value") is not None:
        target["placement_value"] = rule["value"]
    if rule.get("quantifier") is not None:
        target["placement_quantifier"] = rule["quantifier"]
    elif rule.get("scope") in ("each_target", "some_target", "all"):
        target["placement_quantifier"] = rule["scope"]
    if rule.get("room_side") == "outside" or rule.get("outside") is True:
        target["placement_outside"] = True
    variants = rule.get("variants")
    if isinstance(variants, list) and variants:
        target["placement_variants"] = [
            _map_variant(dict(v)) for v in variants if isinstance(v, dict)
        ]

    req = {
        "id": req_id,
        "status": "active",
        "requirement_status": "checkable",
        "requirement_kind": "spatial",
        "severity": severity,
        "jurisdiction": ["general"],
        "source": dict(source),
        "subject": subject,
        "target": target,
    }
    if rule.get("comment"):
        comment = str(rule["comment"])
        req["description"] = {"de": comment, "en": comment}
    return req


def migrate_file(path: Path) -> tuple[int, int]:
    data = yaml.load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return 0, 0
    room_type_id = str(data.get("id") or "")
    wrote = linked = 0
    configs = data.get("configurations")
    if not isinstance(configs, list):
        return 0, 0
    changed = False
    for config in configs:
        if not isinstance(config, dict):
            continue
        config_id = str(config.get("id") or "")
        for kind, key in (("equipment", "equipment"), ("openings", "openings")):
            items = config.get(key)
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                rules = item.get("placement_rules")
                if not isinstance(rules, list) or not rules:
                    if "placement_rules" in item:
                        del item["placement_rules"]
                        changed = True
                    continue
                function = str(item.get("function") or "")
                req_ids = []
                existing = item.get("requirements")
                if isinstance(existing, list):
                    req_ids = [str(x) for x in existing if x]
                for rule in rules:
                    if not isinstance(rule, dict):
                        continue
                    req = _map_rule(
                        dict(rule),
                        room_type_id=room_type_id,
                        config_id=config_id,
                        kind=kind,
                        function=function,
                    )
                    req_id = req["id"]
                    out_path = REQUIREMENTS / f"{_slug(req_id)}.yaml"
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    with out_path.open("w", encoding="utf-8") as fh:
                        yaml.dump(req, fh)
                    wrote += 1
                    if req_id not in req_ids:
                        req_ids.append(req_id)
                        linked += 1
                del item["placement_rules"]
                item["requirements"] = req_ids
                changed = True
    if changed:
        with path.open("w", encoding="utf-8") as fh:
            yaml.dump(data, fh)
    return wrote, linked


def main() -> None:
    REQUIREMENTS.mkdir(parents=True, exist_ok=True)
    total_wrote = total_linked = 0
    for path in sorted(ROOM_TYPES.glob("*.yaml")):
        wrote, linked = migrate_file(path)
        total_wrote += wrote
        total_linked += linked
        if wrote:
            print(f"{path.name}: {wrote} requirements, {linked} links")
    remaining = sum(
        1 for p in ROOM_TYPES.glob("*.yaml") if "placement_rules:" in p.read_text(encoding="utf-8")
    )
    print(f"done: wrote={total_wrote} links={total_linked} files_with_placement_rules_left={remaining}")


if __name__ == "__main__":
    main()
