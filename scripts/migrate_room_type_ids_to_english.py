#!/usr/bin/env python3
"""Deprecate German room-type id slugs; recreate English ids from name.en.

Old ids are kept on the new records as ``legacy_ids``. Nested configuration /
equipment / opening ids and requirement ids/filenames are rewritten.

Usage (from repo root)::

    python scripts/migrate_room_type_ids_to_english.py --dry-run
    python scripts/migrate_room_type_ids_to_english.py
    python scripts/migrate_room_type_ids_to_english.py --check
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[1]
ROOM_TYPES = ROOT / "room_types"
REQUIREMENTS = ROOT / "requirements"

# Manual overrides when name.en slugify is awkward or collides.
SLUG_OVERRIDES: dict[str, str] = {
    # examples (kept empty unless needed at runtime)
}

# Abstract hubs created on this branch before English rename (not in git HEAD).
EXTRA_LEGACY: dict[str, list[str]] = {
    "public-circulation": ["pragmaticbim:room-type/oeffentliche-erschliessung"],
    "semi-public-circulation": ["pragmaticbim:room-type/halboeffentliche-erschliessung"],
    "private-circulation": ["pragmaticbim:room-type/private-erschliessung"],
}

MAP_PATH = ROOT / "scripts" / "room_type_id_en_map.json"

# Longest German tokens first so multi-word pieces win.
SUFFIX_TOKEN_MAP: list[tuple[str, str]] = [
    ("tuer-frei", "door-clear"),
    ("nicht-fensterwand", "not-window-wall"),
    ("nicht-baden", "not-bathing"),
    ("unterrichtswand", "teaching-wall"),
    ("patient-care", "patient-care"),
    ("lab-work", "lab-work"),
    ("sitzgruppe", "seating-group"),
    ("waschbasin", "washbasin"),  # already EN
    ("washbasin", "washbasin"),
    ("arbeitsplatz", "workplace"),
    ("besprechung", "meeting"),
    ("tageslicht", "daylight"),
    ("aktenschrank", "filing-cabinet"),
    ("lichtschalter", "light-switch"),
    ("steckdose", "power-outlet"),
    ("innenwand", "interior-wall"),
    ("aussenwand", "exterior-wall"),
    ("fenster", "window"),
    ("zugang", "access"),
    ("aussen", "exterior"),
    ("kitchen", "kitchen"),
    ("serving", "serving"),
    ("working", "working"),
    ("sleeping", "sleeping"),
    ("examination", "examination"),
    ("laundry", "laundry"),
    ("teaching", "teaching"),
    ("default", "default"),
    ("large", "large"),
    ("medium", "medium"),
    ("small", "small"),
    ("hoehe", "height"),
    ("tuer", "door"),
]

TEXT_EXTENSIONS = {".yaml", ".yml", ".py", ".md", ".mdc", ".json", ".ttl", ".txt"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "output", "media"}

rt_yaml = YAML()
rt_yaml.preserve_quotes = True
rt_yaml.width = 100
rt_yaml.indent(mapping=2, sequence=2, offset=0)


def slugify(en: str) -> str:
    text = en.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    text = re.sub(r"-{2,}", "-", text)
    return text


def translate_suffix(suffix: str) -> str:
    """Translate a requirement slug suffix (after the room slug) to English tokens."""
    remaining = suffix
    parts: list[str] = []
    while remaining:
        matched = False
        for de, en in SUFFIX_TOKEN_MAP:
            if remaining == de or remaining.startswith(de + "-"):
                parts.append(en)
                remaining = remaining[len(de) :].lstrip("-")
                matched = True
                break
        if not matched:
            # Allow already-English leftover tokens (letters/digits/hyphen chunks).
            m = re.match(r"([a-z0-9]+)", remaining)
            if not m:
                raise ValueError(f"cannot translate requirement suffix token in {suffix!r} at {remaining!r}")
            token = m.group(1)
            if not re.fullmatch(r"[a-z0-9]+", token):
                raise ValueError(f"unknown requirement suffix token {token!r} in {suffix!r}")
            # Reject leftover German-looking tokens not in the map.
            germanish = {
                "hoehe",
                "tuer",
                "steckdose",
                "lichtschalter",
                "zugang",
                "aussen",
                "fenster",
                "arbeitsplatz",
                "besprechung",
                "unterrichtswand",
                "aktenschrank",
                "tageslicht",
                "innenwand",
                "aussenwand",
                "sitzgruppe",
            }
            if token in germanish:
                raise ValueError(f"unmapped German token {token!r} in suffix {suffix!r}")
            parts.append(token)
            remaining = remaining[len(token) :].lstrip("-")
    return "-".join(parts)


def build_slug_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    reverse: dict[str, str] = {}
    for path in sorted(ROOM_TYPES.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        old = path.stem
        if old in SLUG_OVERRIDES:
            new = SLUG_OVERRIDES[old]
        else:
            en = (data.get("name") or {}).get("en")
            if not en or not str(en).strip():
                raise SystemExit(f"{path}: missing name.en")
            new = slugify(str(en))
        if not new or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", new):
            raise SystemExit(f"{path}: invalid English slug {new!r} from {en!r}")
        if new in reverse and reverse[new] != old:
            raise SystemExit(f"slug collision {new!r}: {reverse[new]} and {old}")
        # Already English and unchanged
        mapping[old] = new
        reverse[new] = old
    return mapping


def _replace_ids_in_text(text: str, mapping: dict[str, str]) -> str:
    # Longest old slug first to avoid partial replacements.
    for old, new in sorted(mapping.items(), key=lambda kv: len(kv[0]), reverse=True):
        if old == new:
            continue
        for prefix in (
            "pragmaticbim:room-type-configuration/",
            "pragmaticbim:room-type-equipment/",
            "pragmaticbim:room-type-opening/",
            "pragmaticbim:room-type/",
            "pragmaticbim:requirement/",
        ):
            text = text.replace(f"{prefix}{old}", f"{prefix}{new}")
    return text


def _rewrite_preserving_legacy_ids(text: str, mapping: dict[str, str]) -> str:
    """Apply id rewrites but leave ``legacy_ids:`` list values untouched."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_legacy = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("legacy_ids:"):
            in_legacy = True
            out.append(line)
            continue
        if in_legacy:
            if stripped.startswith("-"):
                out.append(line)  # keep legacy entry verbatim
                continue
            if stripped.startswith("#"):
                out.append(line)
                continue
            if stripped and ":" in stripped:
                in_legacy = False
            else:
                out.append(line)
                continue
        out.append(_replace_ids_in_text(line, mapping))
    return "".join(out)


def rewrite_room_type_file(path: Path, old: str, new: str) -> Path:
    data = rt_yaml.load(path.read_text(encoding="utf-8"))
    old_id = f"pragmaticbim:room-type/{old}"
    new_id = f"pragmaticbim:room-type/{new}"
    data["id"] = new_id
    legacy = list(data.get("legacy_ids") or [])
    # Never store the live id as a legacy alias.
    legacy = [item for item in legacy if item != new_id]
    if old != new and old_id not in legacy:
        legacy = [old_id, *legacy]
    for extra in EXTRA_LEGACY.get(new, []):
        if extra != new_id and extra not in legacy:
            legacy = [extra, *legacy]
    if legacy:
        data["legacy_ids"] = legacy
    elif "legacy_ids" in data:
        del data["legacy_ids"]

    # Nested ids embedding the old slug
    text_buf = _dump(data)
    if old != new:
        text_buf = text_buf.replace(
            f"pragmaticbim:room-type-configuration/{old}",
            f"pragmaticbim:room-type-configuration/{new}",
        )
        text_buf = text_buf.replace(
            f"pragmaticbim:room-type-equipment/{old}",
            f"pragmaticbim:room-type-equipment/{new}",
        )
        text_buf = text_buf.replace(
            f"pragmaticbim:room-type-opening/{old}",
            f"pragmaticbim:room-type-opening/{new}",
        )
    target = ROOM_TYPES / f"{new}.yaml"
    if path != target and target.exists():
        raise SystemExit(f"target exists: {target}")
    path.write_text(text_buf, encoding="utf-8")
    if path != target:
        path.rename(target)
    return target


def _dump(data) -> str:
    from io import StringIO

    buf = StringIO()
    rt_yaml.dump(data, buf)
    return buf.getvalue()


def rewrite_requirement_file(path: Path, mapping: dict[str, str]) -> Path | None:
    stem = path.stem
    old_slug = None
    for old in sorted(mapping.keys(), key=len, reverse=True):
        if stem == old or stem.startswith(old + "-"):
            old_slug = old
            break
    if old_slug is None:
        text = path.read_text(encoding="utf-8")
        new_text = _replace_ids_in_text(text, mapping)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
        return None

    new_slug = mapping[old_slug]
    if stem == old_slug:
        new_stem = new_slug
    else:
        suffix = stem[len(old_slug) + 1 :]
        new_stem = f"{new_slug}-{translate_suffix(suffix)}"

    text = path.read_text(encoding="utf-8")
    # Replace room slug inside any requirement id first, then force this file's id
    # to the fully English stem (room + translated suffix).
    text = _replace_ids_in_text(text, mapping)
    interim = f"pragmaticbim:requirement/{new_slug}-{stem[len(old_slug) + 1 :]}" if stem != old_slug else f"pragmaticbim:requirement/{new_slug}"
    new_req = f"pragmaticbim:requirement/{new_stem}"
    text = text.replace(interim, new_req)
    text = text.replace(f"pragmaticbim:requirement/{stem}", new_req)
    # Ensure leading id: line matches filename stem
    text = re.sub(
        r"^id:\s*['\"]?pragmaticbim:requirement/[^\s'\"]+['\"]?",
        f"id: {new_req}",
        text,
        count=1,
        flags=re.M,
    )

    target = REQUIREMENTS / f"{new_stem}.yaml"
    if path != target and target.exists() and target.resolve() != path.resolve():
        raise SystemExit(f"requirement target exists: {target}")
    path.write_text(text, encoding="utf-8")
    if path != target:
        path.rename(target)
    return target


def sync_requirement_links(mapping: dict[str, str]) -> int:
    """Rewrite requirement refs whose room slug is EN but suffix still German."""
    existing = {p.stem for p in REQUIREMENTS.glob("*.yaml")}
    ref_re = re.compile(r"pragmaticbim:requirement/([a-z0-9]+(?:-[a-z0-9]+)*)")
    id_map: dict[str, str] = {}
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for stem in ref_re.findall(text):
            if stem in existing:
                continue
            candidate = stem
            changed = True
            while changed:
                changed = False
                for de, en in SUFFIX_TOKEN_MAP:
                    if de == en:
                        continue
                    if f"-{de}-" in f"-{candidate}-" or candidate.endswith(f"-{de}") or candidate.startswith(f"{de}-"):
                        nxt = candidate.replace(de, en)
                        if nxt != candidate:
                            candidate = nxt
                            changed = True
            if candidate in existing:
                id_map[f"pragmaticbim:requirement/{stem}"] = f"pragmaticbim:requirement/{candidate}"
    if not id_map:
        return 0
    n = 0
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new = text
        for old, new_id in sorted(id_map.items(), key=lambda kv: len(kv[0]), reverse=True):
            new = new.replace(old, new_id)
        if new != text:
            path.write_text(new, encoding="utf-8")
            n += 1
    return n


def global_rewrite(mapping: dict[str, str]) -> int:
    changed = 0
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        # Room type and requirement files already handled for renames; still rewrite refs.
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new_text = _rewrite_preserving_legacy_ids(text, mapping)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            changed += 1
    return changed


def mapping_from_legacy_ids() -> dict[str, str]:
    """Recover old→new from room_types legacy_ids (post-migration check)."""
    mapping: dict[str, str] = {}
    for path in sorted(ROOM_TYPES.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        new = path.stem
        new_id = data["id"]
        for item in data.get("legacy_ids") or []:
            if not isinstance(item, str) or not item.startswith("pragmaticbim:room-type/"):
                continue
            old = item.rsplit("/", 1)[-1]
            if old == new or item == new_id:
                continue
            if old in mapping and mapping[old] != new:
                raise SystemExit(f"legacy collision for {old}: {mapping[old]} vs {new}")
            mapping[old] = new
    return mapping


def repair_legacy_ids(mapping: dict[str, str] | None = None) -> int:
    """Restore German room-type aliases after a rewrite that mutated legacy_ids.

    Prefer ``mapping`` (old→new). If missing/identity, rebuild from git HEAD by
    matching ``code``, plus EXTRA_LEGACY for abstract hubs.
    """
    old_by_code: dict[str, str] = {}
    try:
        listed = subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", "HEAD", "room_types/"],
            text=True,
            cwd=ROOT,
        )
        for rel in listed.splitlines():
            if not rel.endswith(".yaml"):
                continue
            content = subprocess.check_output(["git", "show", f"HEAD:{rel}"], text=True, cwd=ROOT)
            data = yaml.safe_load(content)
            old_by_code[data["code"]] = data["id"].rsplit("/", 1)[-1]
    except (subprocess.CalledProcessError, FileNotFoundError):
        old_by_code = {}

    if mapping is None:
        mapping = {}
    effective = {old: new for old, new in mapping.items() if old != new}
    if not effective and old_by_code:
        for path in ROOM_TYPES.glob("*.yaml"):
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            old = old_by_code.get(data["code"])
            if old and old != path.stem:
                effective[old] = path.stem

    repaired = 0
    for path in sorted(ROOM_TYPES.glob("*.yaml")):
        data = rt_yaml.load(path.read_text(encoding="utf-8"))
        new = path.stem
        new_id = f"pragmaticbim:room-type/{new}"
        data["id"] = new_id
        legacy = [item for item in list(data.get("legacy_ids") or []) if item != new_id]

        # From effective map (old → this new)
        for old, mapped_new in effective.items():
            if mapped_new != new:
                continue
            old_id = f"pragmaticbim:room-type/{old}"
            if old_id not in legacy:
                legacy.insert(0, old_id)

        # From git HEAD by code
        code = data.get("code")
        if code and code in old_by_code:
            old = old_by_code[code]
            if old != new:
                old_id = f"pragmaticbim:room-type/{old}"
                if old_id not in legacy:
                    legacy.insert(0, old_id)

        for extra in EXTRA_LEGACY.get(new, []):
            if extra != new_id and extra not in legacy:
                legacy.insert(0, extra)

        # Drop accidental self aliases and duplicates while preserving order
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in legacy:
            if item == new_id or item in seen:
                continue
            seen.add(item)
            cleaned.append(item)

        before = list(data.get("legacy_ids") or [])
        if cleaned:
            data["legacy_ids"] = cleaned
        elif "legacy_ids" in data:
            del data["legacy_ids"]
        after = list(data.get("legacy_ids") or [])
        if after != before:
            path.write_text(_dump(data), encoding="utf-8")
            repaired += 1
    return repaired


def apply(mapping: dict[str, str]) -> None:
    # Persist map for --check after filenames are already English.
    MAP_PATH.write_text(json.dumps(mapping, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 1) Room type files
    for old, new in sorted(mapping.items(), key=lambda kv: len(kv[0]), reverse=True):
        path = ROOM_TYPES / f"{old}.yaml"
        if not path.exists():
            # Already renamed
            if (ROOM_TYPES / f"{new}.yaml").exists():
                continue
            raise SystemExit(f"missing room type file {path}")
        rewrite_room_type_file(path, old, new)

    # 2) Requirement files (rename + suffix translate)
    for path in sorted(REQUIREMENTS.glob("*.yaml")):
        rewrite_requirement_file(path, mapping)

    # 3) Global string rewrite for remaining references
    n = global_rewrite(mapping)
    print(f"global rewrite touched {n} files")
    # 4) Fix requirement links where room slug is English but suffix still German
    n2 = sync_requirement_links(mapping)
    print(f"requirement link sync touched {n2} files")
    # 5) Ensure legacy_ids still hold German aliases (global rewrite must not mutate them)
    n3 = repair_legacy_ids(mapping)
    print(f"legacy_ids repair touched {n3} room types")


def check(mapping: dict[str, str]) -> None:
    """Fail if old room-type ids still appear outside legacy_ids."""
    effective = {old: new for old, new in mapping.items() if old != new}
    if not effective and MAP_PATH.exists():
        stored = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        effective = {old: new for old, new in stored.items() if old != new}
    if not effective:
        effective = mapping_from_legacy_ids()
    if not effective:
        raise SystemExit("check: no old→new mapping available (run apply first)")

    problems: list[str] = []
    skip_files = {Path(__file__).resolve(), MAP_PATH.resolve()}
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.resolve() in skip_files:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        in_legacy = False
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("legacy_ids:"):
                in_legacy = True
                continue
            if in_legacy:
                if stripped.startswith("-") or stripped.startswith("#") or not stripped:
                    continue
                if ":" in stripped:
                    in_legacy = False
                else:
                    continue
            if in_legacy or line.lstrip().startswith("#"):
                continue
            for old in effective:
                needle = f"pragmaticbim:room-type/{old}"
                if needle in line:
                    problems.append(f"{path}:{i}: {needle}")
    if problems:
        print(f"check failed: {len(problems)} leftover old room-type ids", file=sys.stderr)
        for row in problems[:50]:
            print(row, file=sys.stderr)
        if len(problems) > 50:
            print(f"... and {len(problems) - 50} more", file=sys.stderr)
        raise SystemExit(1)
    print(f"check ok: no active old room-type ids outside legacy_ids ({len(effective)} mapped)")


def dry_run(mapping: dict[str, str]) -> None:
    print(f"{len(mapping)} room types")
    changed = sum(1 for o, n in mapping.items() if o != n)
    print(f"{changed} will change slug; {len(mapping) - changed} already match name.en")
    for old, new in sorted(mapping.items()):
        mark = " " if old == new else "*"
        print(f"  {mark} {old} -> {new}")
    # Validate all requirement suffixes translate
    bad = 0
    for path in REQUIREMENTS.glob("*.yaml"):
        stem = path.stem
        for old in sorted(mapping.keys(), key=len, reverse=True):
            if stem.startswith(old + "-"):
                suffix = stem[len(old) + 1 :]
                try:
                    translate_suffix(suffix)
                except ValueError as exc:
                    print(f"SUFFIX {path.name}: {exc}", file=sys.stderr)
                    bad += 1
                break
    if bad:
        raise SystemExit(f"{bad} requirement suffixes cannot be translated")
    print("all requirement suffixes translate")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--repair-legacy",
        action="store_true",
        help="Only restore legacy_ids from git HEAD + EXTRA_LEGACY (post-migration fix).",
    )
    args = parser.parse_args()
    if args.repair_legacy:
        n = repair_legacy_ids()
        print(f"repaired legacy_ids on {n} room types")
        return
    mapping = build_slug_map()
    if args.dry_run:
        dry_run(mapping)
        return
    if args.check:
        check(mapping)
        return
    dry_run(mapping)
    apply(mapping)
    print("migration applied")


if __name__ == "__main__":
    main()
