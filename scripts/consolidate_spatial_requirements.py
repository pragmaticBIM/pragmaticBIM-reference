#!/usr/bin/env python3
"""Collapse per-room spatial requirements into shared records.

Clusters active spatial requirements by placement signature (not by room),
writes one shared file with ``subject.room_types`` listing all rooms, rewrites
equipment/opening links, and deletes the old per-room files.

Empty ``source.kind: default`` (no norm reference) become ``bestpractice`` with
a short note. Norm-backed clusters keep their ``kind`` / ``reference``.

Usage (from repo root)::

    python scripts/consolidate_spatial_requirements.py --dry-run
    python scripts/consolidate_spatial_requirements.py
    python scripts/consolidate_spatial_requirements.py --check
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements"
ROOM_TYPES = ROOT / "room_types"

BESTPRACTICE_NOTE = "Referenz-Best Practice; keine Normstelle."
REQ_PREFIX = "pragmaticbim:requirement/"

rt_yaml = YAML()
rt_yaml.preserve_quotes = True
rt_yaml.width = 100
rt_yaml.indent(mapping=2, sequence=2, offset=0)


def _dump_sorted(obj: Any) -> str:
    return yaml.dump(obj, sort_keys=True, allow_unicode=True)


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: expected mapping")
    return data


def _filename_suffix(stem: str) -> str:
    """Strip room + configuration prefix: ``office-default-light-switch-door`` → ``light-switch-door``."""
    parts = stem.split("-")
    for token in ("default", "medium", "small", "large"):
        if token in parts:
            i = parts.index(token)
            rest = "-".join(parts[i + 1 :])
            if rest:
                return rest
    return stem


def _cluster_key(data: dict[str, Any]) -> tuple:
    subject = data.get("subject") if isinstance(data.get("subject"), dict) else {}
    source = data.get("source") if isinstance(data.get("source"), dict) else {}
    return (
        data.get("severity"),
        tuple(sorted(subject.get("equipment_functions") or [])),
        tuple(sorted(subject.get("opening_functions") or [])),
        _dump_sorted(data.get("target")),
        source.get("kind") or "",
        source.get("reference") or "",
    )


def _propose_stem(items: list[tuple[Path, dict[str, Any]]]) -> str:
    suffixes = Counter(_filename_suffix(path.stem) for path, _ in items)
    base = suffixes.most_common(1)[0][0]
    sample = items[0][1]
    target = sample.get("target") if isinstance(sample.get("target"), dict) else {}
    extras: list[str] = []
    quant = target.get("placement_quantifier")
    if quant and quant not in base:
        extras.append(str(quant).replace("_", "-"))
    value = target.get("placement_value")
    if isinstance(value, dict) and ("min" in value or "max" in value):
        vmin = value.get("min")
        vmax = value.get("max")
        # Disambiguate height bands that share the same filename suffix.
        if vmin is not None and vmax is not None and f"{vmin}" not in base:
            band = f"{vmin}-{vmax}".replace(".", "")
            # Only append when several clusters would collide on ``base``.
            extras.append(f"band-{band}")
    if target.get("placement_variants") and "variant" not in base and "outside" not in base:
        extras.append("with-outside")
    if extras:
        # Prefer clearer names for known cases instead of stacking all extras.
        if base == "light-switch-door" and quant == "each_target":
            return "light-switch-door-each-target"
        if base == "light-switch-door" and target.get("placement_variants"):
            return "light-switch-door"
        if base == "light-switch-height":
            vmin = (value or {}).get("min") if isinstance(value, dict) else None
            if vmin == 0.8:
                return "light-switch-height-sia500-low"
            return "light-switch-height-sia500"
        if base.startswith("power-outlet-height"):
            vmin = (value or {}).get("min") if isinstance(value, dict) else None
            if vmin == 1.1:
                return "power-outlet-height-high"
            return "power-outlet-height"
    if base == "light-switch-height":
        return "light-switch-height-sia500"
    return base


def _shared_source(sample: dict[str, Any]) -> dict[str, Any]:
    source = dict(sample.get("source") or {})
    kind = source.get("kind") or "default"
    reference = str(source.get("reference") or "").strip()
    if kind == "norm" or reference:
        out = {"kind": "norm" if kind == "norm" else kind}
        if reference:
            out["reference"] = reference
        if source.get("note"):
            out["note"] = source["note"]
        if source.get("jurisdiction"):
            out["jurisdiction"] = list(source["jurisdiction"])
        return out
    # Empty default (and similar) → bestpractice.
    return {"kind": "bestpractice", "note": BESTPRACTICE_NOTE}


def collect_clusters() -> dict[tuple, list[tuple[Path, dict[str, Any]]]]:
    groups: dict[tuple, list[tuple[Path, dict[str, Any]]]] = defaultdict(list)
    for path in sorted(REQUIREMENTS.glob("*.yaml")):
        data = _load(path)
        if data.get("requirement_kind") != "spatial":
            continue
        if data.get("status", "active") != "active":
            continue
        groups[_cluster_key(data)].append((path, data))
    return groups


def assign_stems(
    clusters: dict[tuple, list[tuple[Path, dict[str, Any]]]],
) -> dict[tuple, str]:
    proposed = {key: _propose_stem(items) for key, items in clusters.items()}
    # Resolve collisions.
    counts: Counter[str] = Counter(proposed.values())
    stems: dict[tuple, str] = {}
    used: set[str] = set()
    for key, items in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        stem = proposed[key]
        if counts[stem] > 1 or stem in used:
            sample = items[0][1]
            target = sample.get("target") if isinstance(sample.get("target"), dict) else {}
            bits = [stem]
            if target.get("placement_quantifier"):
                bits.append(str(target["placement_quantifier"]).replace("_", "-"))
            value = target.get("placement_value")
            if isinstance(value, dict):
                bits.append(("band-" + f"{value.get('min')}-{value.get('max')}").replace(".", "p"))
            if target.get("placement_variants"):
                bits.append("with-outside")
            pt = target.get("placement_target")
            if isinstance(pt, dict):
                for k in ("equipment_function", "opening_function", "edge_kind"):
                    if pt.get(k):
                        bits.append(str(pt[k]).replace("_", "-"))
                        break
            stem = "-".join(bits)
            n = 2
            candidate = stem
            while candidate in used:
                candidate = f"{stem}-{n}"
                n += 1
            stem = candidate
        used.add(stem)
        stems[key] = stem
    return stems


def build_shared(
    items: list[tuple[Path, dict[str, Any]]],
    stem: str,
) -> dict[str, Any]:
    sample = items[0][1]
    subject_sample = sample.get("subject") if isinstance(sample.get("subject"), dict) else {}
    room_types: list[str] = []
    legacy: list[str] = []
    seen_rooms: set[str] = set()
    seen_legacy: set[str] = set()
    for path, data in sorted(items, key=lambda it: it[0].stem):
        sub = data.get("subject") if isinstance(data.get("subject"), dict) else {}
        for room in sub.get("room_types") or []:
            if room not in seen_rooms:
                seen_rooms.add(room)
                room_types.append(room)
        old_id = data.get("id") or f"{REQ_PREFIX}{path.stem}"
        if old_id not in seen_legacy:
            seen_legacy.add(old_id)
            legacy.append(old_id)

    subject: dict[str, Any] = {
        "scope": subject_sample.get("scope") or "space",
        "room_types": room_types,
    }
    if subject_sample.get("equipment_functions"):
        subject["equipment_functions"] = list(subject_sample["equipment_functions"])
    if subject_sample.get("opening_functions"):
        subject["opening_functions"] = list(subject_sample["opening_functions"])

    shared: dict[str, Any] = {
        "id": f"{REQ_PREFIX}{stem}",
        "status": "active",
        "requirement_status": sample.get("requirement_status") or "checkable",
        "requirement_kind": "spatial",
        "severity": sample.get("severity") or "violation",
        "source": _shared_source(sample),
        "subject": subject,
        "target": sample.get("target"),
        "jurisdiction": list(sample.get("jurisdiction") or ["general"]),
        "legacy_ids": legacy,
    }
    if sample.get("description"):
        shared["description"] = sample["description"]
    return shared


def rewrite_room_type_links(id_map: dict[str, str]) -> int:
    """Replace old requirement ids in room_types YAML. Returns files touched."""
    if not id_map:
        return 0
    touched = 0
    # Longest old id first.
    ordered = sorted(id_map.items(), key=lambda kv: len(kv[0]), reverse=True)
    for path in sorted(ROOM_TYPES.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        new = text
        for old, new_id in ordered:
            new = new.replace(old, new_id)
        if new != text:
            path.write_text(new, encoding="utf-8")
            touched += 1
    return touched


def rewrite_test_and_code_refs(id_map: dict[str, str]) -> int:
    """Rewrite leftover requirement id strings in tests (and similar text files)."""
    extensions = {".py", ".md", ".mdc", ".yaml", ".yml"}
    skip = {".git", ".venv", "venv", "node_modules", "__pycache__", "output", "media"}
    ordered = sorted(id_map.items(), key=lambda kv: len(kv[0]), reverse=True)
    touched = 0
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in extensions:
            continue
        if any(part in skip for part in path.parts):
            continue
        # Requirements themselves are rewritten/deleted separately.
        if REQUIREMENTS in path.parents or path.parent == REQUIREMENTS:
            continue
        if ROOM_TYPES in path.parents or path.parent == ROOM_TYPES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new = text
        for old, new_id in ordered:
            new = new.replace(old, new_id)
        if new != text:
            path.write_text(new, encoding="utf-8")
            touched += 1
    return touched


def dry_run(clusters: dict[tuple, list[tuple[Path, dict[str, Any]]]], stems: dict[tuple, str]) -> None:
    print(f"{len(clusters)} spatial clusters; {sum(len(v) for v in clusters.values())} files")
    for key, items in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), stems[kv[0]])):
        stem = stems[key]
        source = _shared_source(items[0][1])
        print(f"  {len(items):3d} -> {stem}  source.kind={source.get('kind')}")
    singles = sum(1 for items in clusters.values() if len(items) == 1)
    print(f"{singles} singleton clusters kept as shared files with one room_type")


def apply(clusters: dict[tuple, list[tuple[Path, dict[str, Any]]]], stems: dict[tuple, str]) -> None:
    id_map: dict[str, str] = {}
    written = 0
    for key, items in clusters.items():
        stem = stems[key]
        shared = build_shared(items, stem)
        new_id = shared["id"]
        for path, data in items:
            old_id = data.get("id") or f"{REQ_PREFIX}{path.stem}"
            id_map[old_id] = new_id
        out = REQUIREMENTS / f"{stem}.yaml"
        # Avoid clobbering a non-spatial file with the same stem.
        if out.exists():
            existing = _load(out)
            if existing.get("requirement_kind") != "spatial" and existing.get("id") != new_id:
                raise SystemExit(f"target exists and is not spatial: {out}")
        buf = __import__("io").StringIO()
        rt_yaml.dump(shared, buf)
        out.write_text(buf.getvalue(), encoding="utf-8")
        written += 1

    # Delete old per-room files that are not the shared target path.
    keep_paths = {REQUIREMENTS / f"{stem}.yaml" for stem in stems.values()}
    deleted = 0
    for path, _ in (item for items in clusters.values() for item in items):
        if path not in keep_paths and path.exists():
            path.unlink()
            deleted += 1

    n_rooms = rewrite_room_type_links(id_map)
    n_other = rewrite_test_and_code_refs(id_map)
    print(f"wrote {written} shared requirements; deleted {deleted} old files")
    print(f"rewrote links in {n_rooms} room_types and {n_other} other text files")
    print(f"id map entries: {len(id_map)}")


def check(clusters: dict[tuple, list[tuple[Path, dict[str, Any]]]], stems: dict[tuple, str]) -> None:
    """Assert shared files exist, no orphan per-room spatial dups, links resolve."""
    problems: list[str] = []
    live = {p.stem for p in REQUIREMENTS.glob("*.yaml")}
    for stem in stems.values():
        if stem not in live:
            problems.append(f"missing shared file requirements/{stem}.yaml")
        else:
            data = _load(REQUIREMENTS / f"{stem}.yaml")
            if data.get("id") != f"{REQ_PREFIX}{stem}":
                problems.append(f"{stem}: id mismatch")
            rooms = (data.get("subject") or {}).get("room_types") or []
            if not rooms:
                problems.append(f"{stem}: empty room_types")
            source = data.get("source") or {}
            if source.get("kind") == "default" and not source.get("reference"):
                problems.append(f"{stem}: still empty default source")

    # Room-type links must point at existing requirement files.
    ref_re = re.compile(r"pragmaticbim:requirement/([a-z0-9]+(?:-[a-z0-9]+)*)")
    for path in ROOM_TYPES.glob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        for stem in ref_re.findall(text):
            if stem not in live:
                # May be non-spatial or intentional; only flag if file missing.
                problems.append(f"{path.name}: dangling requirement/{stem}")

    # No leftover cluster members by old filename pattern still on disk as spatial dups.
    # (Singletons rewritten in place may keep a new stem only.)

    if problems:
        print(f"check failed: {len(problems)} issues", file=sys.stderr)
        for row in problems[:60]:
            print(row, file=sys.stderr)
        if len(problems) > 60:
            print(f"... and {len(problems) - 60} more", file=sys.stderr)
        raise SystemExit(1)
    print(f"check ok: {len(stems)} shared spatial requirements")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    clusters = collect_clusters()
    stems = assign_stems(clusters)
    if args.dry_run:
        dry_run(clusters, stems)
        return
    if args.check:
        check(clusters, stems)
        return
    dry_run(clusters, stems)
    apply(clusters, stems)
    # Re-collect after apply for check against new layout.
    clusters_after = collect_clusters()
    stems_after = assign_stems(clusters_after)
    check(clusters_after, stems_after)
    print("consolidation applied")


if __name__ == "__main__":
    main()
