#!/usr/bin/env python3
"""
Sinh ảnh AprilTag để in (tag36h11, ID theo config/markers.yaml).

  python scripts/generate_print_tags.py
  python scripts/generate_print_tags.py --out print --tag-mm 80
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apriltag import load_registry


def generate_tag_image(dictionary, tag_id: int, size_px: int) -> np.ndarray:
    if hasattr(cv2.aruco, "generateImageMarker"):
        img = cv2.aruco.generateImageMarker(dictionary, int(tag_id), int(size_px))
    else:
        img = np.zeros((size_px, size_px), dtype=np.uint8)
        cv2.aruco.drawMarker(dictionary, int(tag_id), int(size_px), img, 1)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


def with_quiet_zone(tag: np.ndarray, border_px: int) -> np.ndarray:
    h, w = tag.shape[:2]
    canvas = np.full((h + 2 * border_px, w + 2 * border_px), 255, dtype=np.uint8)
    canvas[border_px : border_px + h, border_px : border_px + w] = tag
    return canvas


def make_labeled(tag_gray: np.ndarray, tag_id: int, name: str, label_vi: str, label_en: str) -> np.ndarray:
    label_h = 120
    page = np.full((tag_gray.shape[0] + label_h, tag_gray.shape[1], 3), 255, dtype=np.uint8)
    page[: tag_gray.shape[0]] = cv2.cvtColor(tag_gray, cv2.COLOR_GRAY2BGR)
    lines = [
        f"ID {tag_id}  |  {name}",
        f"{label_vi}  /  {label_en}",
        "AprilTag 36h11  |  print 100% scale",
    ]
    y0 = tag_gray.shape[0] + 32
    for i, line in enumerate(lines):
        cv2.putText(
            page,
            line,
            (20, y0 + i * 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 0, 0),
            2,
            cv2.LINE_AA,
        )
    return page


def make_a4_sheet(dictionary, registry, tag_mm: float, dpi: int = 300) -> np.ndarray:
    # A4 @ dpi
    sheet_w = int(210 / 25.4 * dpi)
    sheet_h = int(297 / 25.4 * dpi)
    sheet = np.full((sheet_h, sheet_w, 3), 255, dtype=np.uint8)

    cv2.putText(
        sheet,
        "AprilTag 36h11  -  Workspace markers",
        (80, 100),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.6,
        (0, 0, 0),
        3,
        cv2.LINE_AA,
    )
    cv2.putText(
        sheet,
        f"Print at 100% scale. Outer black square target ~ {tag_mm:.0f} mm.",
        (80, 160),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (40, 40, 40),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        sheet,
        "ID0 Carton | ID1 Table1 | ID2 Table2 | ID3 Ground",
        (80, 210),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (40, 40, 40),
        2,
        cv2.LINE_AA,
    )

    target_tag_px = max(64, int(tag_mm / 25.4 * dpi))
    quiet = max(40, int(8 / 25.4 * dpi))  # ~8 mm quiet zone

    margin_top = 280
    margin_x = 120
    cell_w = (sheet_w - 2 * margin_x) // 2
    cell_h = (sheet_h - margin_top - 120) // 2

    for idx, (tid, info) in enumerate(registry.items()):
        row, col = divmod(idx, 2)
        tag = generate_tag_image(dictionary, tid, 512)
        tag = cv2.resize(tag, (target_tag_px, target_tag_px), interpolation=cv2.INTER_NEAREST)
        gray_block = with_quiet_zone(tag, quiet)
        block_h = gray_block.shape[0] + 100
        block = np.full((block_h, gray_block.shape[1], 3), 255, dtype=np.uint8)
        block[: gray_block.shape[0]] = cv2.cvtColor(gray_block, cv2.COLOR_GRAY2BGR)
        label = f"ID {tid}: {info.label_vi} ({info.name})"
        # ASCII-safe fallback already from registry; OpenCV putText is limited to ASCII
        safe = (
            label.replace("à", "a")
            .replace("á", "a")
            .replace("ạ", "a")
            .replace("ả", "a")
            .replace("ã", "a")
            .replace("ă", "a")
            .replace("ằ", "a")
            .replace("ắ", "a")
            .replace("ặ", "a")
            .replace("ẳ", "a")
            .replace("ẵ", "a")
            .replace("â", "a")
            .replace("ầ", "a")
            .replace("ấ", "a")
            .replace("ậ", "a")
            .replace("ẩ", "a")
            .replace("ẫ", "a")
            .replace("è", "e")
            .replace("é", "e")
            .replace("ẹ", "e")
            .replace("ẻ", "e")
            .replace("ẽ", "e")
            .replace("ê", "e")
            .replace("ề", "e")
            .replace("ế", "e")
            .replace("ệ", "e")
            .replace("ể", "e")
            .replace("ễ", "e")
            .replace("ì", "i")
            .replace("í", "i")
            .replace("ị", "i")
            .replace("ỉ", "i")
            .replace("ĩ", "i")
            .replace("ò", "o")
            .replace("ó", "o")
            .replace("ọ", "o")
            .replace("ỏ", "o")
            .replace("õ", "o")
            .replace("ô", "o")
            .replace("ồ", "o")
            .replace("ố", "o")
            .replace("ộ", "o")
            .replace("ổ", "o")
            .replace("ỗ", "o")
            .replace("ơ", "o")
            .replace("ờ", "o")
            .replace("ớ", "o")
            .replace("ợ", "o")
            .replace("ở", "o")
            .replace("ỡ", "o")
            .replace("ù", "u")
            .replace("ú", "u")
            .replace("ụ", "u")
            .replace("ủ", "u")
            .replace("ũ", "u")
            .replace("ư", "u")
            .replace("ừ", "u")
            .replace("ứ", "u")
            .replace("ự", "u")
            .replace("ử", "u")
            .replace("ữ", "u")
            .replace("ỳ", "y")
            .replace("ý", "y")
            .replace("ỵ", "y")
            .replace("ỷ", "y")
            .replace("ỹ", "y")
            .replace("đ", "d")
            .replace("À", "A")
            .replace("Á", "A")
            .replace("Đ", "D")
        )
        cv2.putText(
            block,
            safe,
            (10, gray_block.shape[0] + 50),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (0, 0, 0),
            2,
            cv2.LINE_AA,
        )

        x0 = margin_x + col * cell_w + max(0, (cell_w - block.shape[1]) // 2)
        y0 = margin_top + row * cell_h + 20
        y1, x1 = y0 + block.shape[0], x0 + block.shape[1]
        if y1 <= sheet_h and x1 <= sheet_w:
            sheet[y0:y1, x0:x1] = block
        else:
            print(f"WARN: clip tag {tid} at ({x0},{y0})-({x1},{y1})", file=sys.stderr)

    return sheet


def main() -> int:
    p = argparse.ArgumentParser(description="Generate printable AprilTag images")
    p.add_argument("--config", default=str(_ROOT / "config" / "markers.yaml"))
    p.add_argument("--out", default=str(_ROOT / "print"))
    p.add_argument("--tag-mm", type=float, default=80.0, help="Target outer black square size (mm)")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--tag-px", type=int, default=600, help="Resolution of single tag PNG")
    args = p.parse_args()

    registry = load_registry(args.config)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    border = max(40, args.tag_px // 8)

    for tid, info in registry.items():
        tag = generate_tag_image(dictionary, tid, args.tag_px)
        pure = with_quiet_zone(tag, border)
        pure_path = out_dir / f"apriltag_id{tid}_{info.name}.png"
        cv2.imwrite(str(pure_path), pure)
        print(f"wrote {pure_path}")

        labeled = make_labeled(pure, tid, info.name, info.label_vi, info.label_en)
        lab_path = out_dir / f"apriltag_id{tid}_{info.name}_print.png"
        cv2.imwrite(str(lab_path), labeled)
        print(f"wrote {lab_path}")

    sheet = make_a4_sheet(dictionary, registry, args.tag_mm, args.dpi)
    sheet_path = out_dir / "apriltag_all_A4_print.png"
    cv2.imwrite(str(sheet_path), sheet)
    print(f"wrote {sheet_path}")

    guide = out_dir / "HUONG_DAN_IN.txt"
    lines = [
        "Huong dan in AprilTag",
        "=====================",
        "",
        "File:",
        "  apriltag_idN_<name>.png       - tag thuan (khuyen nghi in)",
        "  apriltag_idN_<name>_print.png - tag + nhan chu",
        "  apriltag_all_A4_print.png     - 4 tag tren 1 trang A4",
        "",
        "Cai dat in:",
        "  - Giay trang, mat mi",
        "  - Scale: 100% / Actual size (KHONG fit-to-page)",
        f"  - Muc tieu: canh vuong den ngoai ~ {args.tag_mm:.0f} mm",
        "",
        "Gan marker:",
    ]
    for tid, info in registry.items():
        lines.append(f"  ID {tid} -> {info.label_vi} ({info.name})")
    lines += [
        "",
        "Sau khi in: do canh tag, cap nhat tag_size_m trong config/markers.yaml neu lech.",
        "Quiet zone trang quanh tag: giu nguyen, dung cat sat canh den.",
    ]
    guide.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {guide}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
