#!/usr/bin/env python3
"""Attach isolated scenario ``adds`` to abstract circulation hubs.

Every non-exclusive option's added rooms must reach public / semi-public /
private circulation or the lobby via ``room_relationships``, so Elementplan
can merge selected scenarios into one Raumbeziehungen graph.

Usage (from repo root)::

    python scripts/attach_scenario_rooms_to_hubs.py --dry-run
    python scripts/attach_scenario_rooms_to_hubs.py
    python scripts/attach_scenario_rooms_to_hubs.py --check
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "usage_scenarios"
ROOM_TYPES = ROOT / "room_types"

ROOM = "pragmaticbim:room-type/"
PUBLIC = ROOM + "public-circulation"
SEMI = ROOM + "semi-public-circulation"
PRIVATE = ROOM + "private-circulation"
LOBBY = ROOM + "lobby"
HUBS = {PUBLIC, SEMI, PRIVATE, LOBBY}

UNIT_TARGETS = {
    ROOM + "dwelling",
    ROOM + "hotel-unit",
    ROOM + "office-suite",
    ROOM + "shop",
    ROOM + "food-service-unit",
    ROOM + "healthcare-unit",
    ROOM + "laboratory-unit",
    ROOM + "apartment-unit",
}

rt_yaml = YAML()
rt_yaml.preserve_quotes = True
rt_yaml.width = 100
rt_yaml.indent(mapping=2, sequence=2, offset=0)


def _load_publicish() -> set[str]:
    out: set[str] = set()
    for path in ROOM_TYPES.glob("*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        slug = path.stem
        if slug.startswith("exterior-") or slug in {
            "street",
            "platform",
            "ramp",
            "playground",
            "garden-area",
            "courtyard",
            "covered-yard",
            "covered-walkway",
            "portico",
            "roof-terrace",
            "technical-plant-pad",
            "underground-waste-container",
        }:
            out.add(data["id"])
    return out


PUBLICISH = _load_publicish()


def _adjacency(rels: list[dict[str, Any]]) -> dict[str, set[str]]:
    adj: dict[str, set[str]] = defaultdict(set)
    for rel in rels:
        fr, to = rel["from_room_type"], rel["to_room_type"]
        adj[fr].add(to)
        adj[to].add(fr)
    return adj


def _reaches_hub(node: str, adj: dict[str, set[str]], seen: set[str] | None = None) -> bool:
    if seen is None:
        seen = set()
    if node in HUBS:
        return True
    if node in seen:
        return False
    seen.add(node)
    return any(_reaches_hub(n, adj, seen) for n in adj.get(node, ()))


def _local_roots(adds: set[str], rels: list[dict[str, Any]]) -> list[str]:
    incoming: dict[str, int] = defaultdict(int)
    for rel in rels:
        if rel["to_room_type"] in adds and rel["from_room_type"] in adds:
            incoming[rel["to_room_type"]] += 1
    roots = [room for room in sorted(adds) if incoming[room] == 0]
    return roots or sorted(adds)


def _choose_hub(option: dict[str, Any], scenario: dict[str, Any]) -> str:
    target = option.get("target")
    scope = scenario.get("scope")
    adds = set(option.get("adds") or [])
    if target in UNIT_TARGETS or scope == "unit":
        return PRIVATE
    if adds & PUBLICISH:
        return PUBLIC
    return SEMI


def plan_fixes() -> list[dict[str, Any]]:
    fixes: list[dict[str, Any]] = []
    for path in sorted(SCENARIOS.glob("*.yaml")):
        scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
        for option in scenario.get("options") or []:
            if option.get("exclusive") or not option.get("adds"):
                continue
            adds = set(option["adds"])
            rels = list(option.get("room_relationships") or [])
            adj = _adjacency(rels)
            if all(_reaches_hub(room, adj) for room in adds):
                continue
            hub = _choose_hub(option, scenario)
            roots = [room for room in _local_roots(adds, rels) if not _reaches_hub(room, adj)]
            if not roots:
                # Degenerate: every root reaches hub but some leaf does not — attach leaves.
                roots = sorted(room for room in adds if not _reaches_hub(room, adj))
            existing = {(r["from_room_type"], r["to_room_type"]) for r in rels}
            new_edges = []
            for root in roots:
                edge = (hub, root)
                if edge not in existing:
                    new_edges.append({"from_room_type": hub, "to_room_type": root})
                    existing.add(edge)
            if new_edges:
                fixes.append(
                    {
                        "path": path,
                        "option_id": option["id"],
                        "hub": hub,
                        "edges": new_edges,
                    }
                )
    return fixes


def apply_fixes(fixes: list[dict[str, Any]]) -> int:
    by_path: dict[Path, list[dict[str, Any]]] = defaultdict(list)
    for fix in fixes:
        by_path[fix["path"]].append(fix)
    touched = 0
    for path, path_fixes in by_path.items():
        data = rt_yaml.load(path.read_text(encoding="utf-8"))
        options = {opt["id"]: opt for opt in data.get("options") or []}
        for fix in path_fixes:
            option = options[fix["option_id"]]
            rels = list(option.get("room_relationships") or [])
            rels.extend(fix["edges"])
            option["room_relationships"] = rels
        buf = __import__("io").StringIO()
        rt_yaml.dump(data, buf)
        path.write_text(buf.getvalue(), encoding="utf-8")
        touched += 1
    return touched


def check() -> None:
    problems: list[str] = []
    for path in sorted(SCENARIOS.glob("*.yaml")):
        scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
        for option in scenario.get("options") or []:
            if option.get("exclusive") or not option.get("adds"):
                continue
            adds = set(option["adds"])
            adj = _adjacency(list(option.get("room_relationships") or []))
            missing = [room for room in sorted(adds) if not _reaches_hub(room, adj)]
            if missing:
                problems.append(f"{option['id']}: {missing}")
            # Concrete hubs must not be from-nodes (keep abstract convention).
            for rel in option.get("room_relationships") or []:
                if rel["from_room_type"] in {
                    ROOM + "street",
                    ROOM + "corridor",
                    ROOM + "hallway",
                }:
                    problems.append(f"{option['id']}: concrete from-node {rel['from_room_type']}")
    if problems:
        print(f"check failed: {len(problems)}", file=sys.stderr)
        for row in problems[:40]:
            print(row, file=sys.stderr)
        raise SystemExit(1)
    print("check ok: every added room reaches a circulation hub or lobby")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check()
        return
    fixes = plan_fixes()
    print(f"{len(fixes)} options need hub edges")
    for fix in fixes:
        print(
            f"  {fix['option_id'].split('/')[-1]}: "
            f"+{len(fix['edges'])} from {fix['hub'].split('/')[-1]}"
        )
    if args.dry_run:
        return
    n = apply_fixes(fixes)
    print(f"updated {n} scenario files")
    check()


if __name__ == "__main__":
    main()
