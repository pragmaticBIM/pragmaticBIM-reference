"""Usage scenario ids, uses and legacy ids."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SCENARIO = "pragmaticbim:usage-scenario/"
OPTION = "pragmaticbim:scenario-option/"
USE = "pragmaticbim:use/"

WASTE_USES = (
    "arbeit", "beherbergung", "bildung", "gastronomie", "gesundheit", "labor", "logistik",
    "produktion", "rechenzentrum", "sport", "verkauf", "verkehr", "versammlung",
)
ORGANIC_USES = tuple(use for use in WASTE_USES if use != "labor") + ("wohnen",)
TOILET_USES = (
    "beherbergung", "bildung", "gastronomie", "gesundheit", "sport", "verkauf", "verkehr",
    "versammlung",
)
# Shared scenario → (uses that had a per-use copy, old option suffix → new option suffix).
SHARED = {
    "abfall-entsorgen": (
        WASTE_USES,
        {"kehricht": "kehricht", "papier": "papier", "glas": "glas", "pet": "pet"},
    ),
    "bioabfall-entsorgen": (
        ORGANIC_USES,
        {"im-abfallraum": "im-abfallraum", "aussen": "aussen"},
    ),
    "toiletten-benutzen": (
        TOILET_USES,
        {"separate": "separate", "all-gender": "all-gender"},
    ),
}


def _scenarios() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in sorted((REPO_ROOT / "usage_scenarios").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), path
        assert data["id"] not in out, f"{path}: duplicate id"
        out[data["id"]] = data
    return out


def _use_ids() -> set[str]:
    return {
        yaml.safe_load(path.read_text(encoding="utf-8"))["id"]
        for path in (REPO_ROOT / "uses").glob("*.yaml")
    }


def _legacy_targets(scenarios: dict[str, dict[str, Any]]) -> tuple[dict[str, str], dict[str, str]]:
    """Old scenario id → live scenario id, old option id → live option id."""
    live = set(scenarios)
    live_options = {option["id"] for item in scenarios.values() for option in item.get("options") or []}
    scenario_map: dict[str, str] = {}
    option_map: dict[str, str] = {}
    for scenario in scenarios.values():
        for old in scenario.get("legacy_ids") or []:
            assert old.startswith(SCENARIO), f"{scenario['id']}: {old}"
            assert old not in live, f"{scenario['id']}: legacy id {old} is still live"
            assert old not in scenario_map, f"{old} maps twice"
            scenario_map[old] = scenario["id"]
        for option in scenario.get("options") or []:
            for old in option.get("legacy_ids") or []:
                assert old.startswith(OPTION), f"{option['id']}: {old}"
                assert old not in live_options, f"{option['id']}: legacy id {old} is still live"
                assert old not in option_map, f"{old} maps twice"
                option_map[old] = option["id"]
    return scenario_map, option_map


def test_option_ids_unique() -> None:
    seen: set[str] = set()
    for scenario in _scenarios().values():
        for option in scenario.get("options") or []:
            assert option["id"] not in seen, f"duplicate option id {option['id']}"
            seen.add(option["id"])


def test_uses_reference_known_uses() -> None:
    known = _use_ids()
    for scenario in _scenarios().values():
        uses = scenario.get("uses") or []
        assert len(uses) == len(set(uses)), scenario["id"]
        assert not set(uses) - known, f"{scenario['id']}: unknown uses {sorted(set(uses) - known)}"
        for option in scenario.get("options") or []:
            if "uses" not in option:
                continue
            assert option["uses"], f"{option['id']}: empty uses"
            assert not set(option["uses"]) - set(uses), f"{option['id']}: uses outside the scenario's uses"


def test_legacy_ids_resolve_once() -> None:
    _legacy_targets(_scenarios())


def test_shared_scenarios_replace_per_use_copies() -> None:
    scenarios = _scenarios()
    scenario_map, option_map = _legacy_targets(scenarios)
    for slug, (uses, suffixes) in SHARED.items():
        scenario_id = SCENARIO + slug
        scenario = scenarios[scenario_id]
        assert scenario.get("scope") == "project", scenario_id
        assert "use" not in scenario, scenario_id
        assert set(scenario["uses"]) >= {USE + use for use in uses}, scenario_id
        for use in uses:
            old = f"{slug}-{use}"
            assert SCENARIO + old not in scenarios, f"per-use copy {old} still exists"
            assert scenario_map.get(SCENARIO + old) == scenario_id, f"{old} has no legacy mapping"
            for old_suffix, new_suffix in suffixes.items():
                old_option = f"{OPTION}{old}-{old_suffix}"
                assert option_map.get(old_option) == f"{OPTION}{slug}-{new_suffix}", old_option
    kompost = OPTION + "bioabfall-entsorgen-wohnen-kompost"
    assert option_map.get(kompost) == OPTION + "bioabfall-entsorgen-kompost", kompost


ROOM = "pragmaticbim:room-type/"
ABSTRACT_HUBS = {
    ROOM + "public-circulation",
    ROOM + "semi-public-circulation",
    ROOM + "private-circulation",
}
CONCRETE_CIRCULATION_HUBS = {ROOM + "street", ROOM + "corridor", ROOM + "hallway"}


def _room_types() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in sorted((REPO_ROOT / "room_types").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        out[data["id"]] = data
    return out


def test_added_rooms_have_relationship_edges() -> None:
    for scenario in _scenarios().values():
        for option in scenario.get("options") or []:
            if option.get("exclusive"):
                continue
            adds = option.get("adds") or []
            if not adds:
                continue
            edged: set[str] = set()
            for rel in option.get("room_relationships") or []:
                edged.add(rel["from_room_type"])
                edged.add(rel["to_room_type"])
            missing = [room for room in adds if room not in edged]
            assert not missing, f"{option['id']}: adds without edges {missing}"


def test_circulation_hubs_are_abstract() -> None:
    """Amenity/unit edges use abstract Erschliessung, not Strasse/Flur/Gang as from-nodes."""
    for scenario in _scenarios().values():
        for option in scenario.get("options") or []:
            adds = set(option.get("adds") or [])
            for rel in option.get("room_relationships") or []:
                fr = rel["from_room_type"]
                assert fr not in CONCRETE_CIRCULATION_HUBS, (
                    f"{option['id']}: use abstract Erschliessung instead of {fr}"
                )
                to = rel["to_room_type"]
                # Concrete Flur/Gang/Strasse as destination only when that room is added (access path).
                if to in CONCRETE_CIRCULATION_HUBS:
                    assert to in adds, (
                        f"{option['id']}: {to} as hub destination must be concrete add or abstract"
                    )


def test_abstract_erschliessung_room_types() -> None:
    rooms = _room_types()
    for hub_id in sorted(ABSTRACT_HUBS):
        item = rooms[hub_id]
        assert item.get("room_type_kind") == "abstract", hub_id
        assert item.get("realized_by"), hub_id
        assert not item.get("configurations"), hub_id
        assert hub_id.split("/")[-1] not in {
            a.split("/")[-1]
            for scenario in _scenarios().values()
            for option in scenario.get("options") or []
            for a in option.get("adds") or []
        }, f"{hub_id} must never appear in adds"
    assert rooms[ROOM + "public-circulation"]["realized_by"] == [ROOM + "street"]
    assert ROOM + "hallway" in rooms[ROOM + "private-circulation"]["realized_by"]
    assert ROOM + "corridor" in rooms[ROOM + "semi-public-circulation"]["realized_by"]


def test_corridor_has_no_default_net_planned_area() -> None:
    corridor = _room_types()[ROOM + "corridor"]
    for configuration in corridor.get("configurations") or []:
        for preset in configuration.get("attribute_presets") or []:
            assert preset.get("name") != "NetPlannedArea", "Corridor must not set default NetPlannedArea"


def test_zur_einheit_uses_semi_public_with_concrete_children() -> None:
    scenario = _scenarios()[SCENARIO + "zur-einheit-gelangen"]
    halb = ROOM + "semi-public-circulation"
    for option in scenario["options"]:
        rels = {(r["from_room_type"], r["to_room_type"]) for r in option["room_relationships"]}
        assert (ROOM + "lobby", halb) in rels, option["id"]
        adds = set(option["adds"])
        for child in adds - {ROOM + "lobby"}:
            assert (halb, child) in rels, f"{option['id']}: missing {halb} → {child}"
        assert halb not in adds, option["id"]


def test_residential_entry_connects_from_semi_public_circulation() -> None:
    entry = ROOM + "residential-entry"
    semi_public = ROOM + "semi-public-circulation"
    forbidden_sources = {ROOM + "public-circulation", ROOM + "private-circulation"}
    for scenario in _scenarios().values():
        for option in scenario.get("options") or []:
            rels = option.get("room_relationships") or []
            for rel in rels:
                if rel["to_room_type"] == entry:
                    assert rel["from_room_type"] not in forbidden_sources, (
                        f"{option['id']}: {rel['from_room_type']} must not lead into {entry}"
                    )
            if entry in (option.get("adds") or []):
                pairs = {(r["from_room_type"], r["to_room_type"]) for r in rels}
                assert (semi_public, entry) in pairs, (
                    f"{option['id']}: missing {semi_public} → {entry}"
                )


_ENGLISH_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def test_active_room_type_slugs_are_english() -> None:
    for room in _room_types().values():
        if room.get("status", "active") != "active":
            continue
        slug = room["id"].rsplit("/", 1)[-1]
        assert _ENGLISH_SLUG.fullmatch(slug), room["id"]
        # Live id must match name.en slugify (allow known already-english stems).
        en = (room.get("name") or {}).get("en") or ""
        expected = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", en.lower().replace("&", " and ")).strip("-"))
        assert slug == expected, f"{room['id']}: slug {slug!r} != name.en {en!r} → {expected!r}"


def test_room_type_legacy_ids_resolve_once() -> None:
    rooms = _room_types()
    live = set(rooms)
    seen: dict[str, str] = {}
    for room in rooms.values():
        for old in room.get("legacy_ids") or []:
            if not isinstance(old, str) or not old.startswith(ROOM):
                continue
            assert old not in live, f"{room['id']}: legacy id {old} is still live"
            assert old not in seen, f"{old} maps to both {seen[old]} and {room['id']}"
            seen[old] = room["id"]
    # Spot-check German → English aliases used before the migration.
    assert seen[ROOM + "flur"] == ROOM + "corridor"
    assert seen[ROOM + "abfallraum"] == ROOM + "waste-room"
    assert seen[ROOM + "buero"] == ROOM + "office"
    assert seen[ROOM + "oeffentliche-erschliessung"] == ROOM + "public-circulation"
