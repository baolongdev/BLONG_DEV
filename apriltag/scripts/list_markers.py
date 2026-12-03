#!/usr/bin/env python3
"""In bảng mapping AprilTag ID → object."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apriltag import load_registry


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--config",
        default=str(_ROOT / "config" / "markers.yaml"),
    )
    p.add_argument("--json", action="store_true", help="Xuất JSON")
    args = p.parse_args()

    reg = load_registry(args.config)
    if args.json:
        print(json.dumps(reg.summary(), ensure_ascii=False, indent=2))
        return 0

    print(f"Family: {reg.family}")
    print(f"Default tag size: {reg.default_tag_size_m} m")
    print()
    print(f"{'ID':>4}  {'name':<14}  {'Tiếng Việt':<16}  {'kind':<10}  size(m)")
    print("-" * 60)
    for tid, m in reg.items():
        print(
            f"{tid:>4}  {m.name:<14}  {m.label_vi:<16}  {m.kind:<10}  {m.tag_size_m:.3f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
