#!/usr/bin/env python3
"""List placement requirements by source.kind per room type."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import yaml

from generators import room_rules as rr

ROOT = Path(__file__).resolve().parents[1]
ROOM_TYPES = ROOT / "room_types"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--default-only",
        action="store_true",
        help="Print only rules with source.kind default",
    )
    args = parser.parse_args()
    totals: Counter[str] = Counter()
    for path in sorted(ROOM_TYPES.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        for config in data.get("configurations") or []:
            for _, entry in rr.configuration_entries(config):
                for rule in rr.entry_placement_rules(entry):
                    kind = str((rule.get("source") or {}).get("kind") or "")
                    totals[kind] += 1
                    if args.default_only and kind != "default":
                        continue
                    if not args.default_only:
                        continue
                    print(f"{path.name}\t{rule['id']}\t{kind}")
    print("by source.kind:", dict(totals))


if __name__ == "__main__":
    main()
