"""
Marker registry: map AprilTag ID → object metadata.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Fallback khi không đọc được YAML (không cần PyYAML cho map cứng).
DEFAULT_MARKERS: Dict[int, Dict[str, Any]] = {
    0: {
        "name": "carton_box",
        "label_vi": "Thùng carton",
        "label_en": "Carton box",
        "kind": "object",
        "color": (0, 165, 255),
        "tag_size_m": 0.08,
        # 6 hướng từ tâm tag (m): -X +X -Y +Y -Z +Z
        # thùng ID0: ±X 6cm, −Y 12cm, +Y 4cm, −Z 10cm, +Z 0
        "bbox_extents_m": [0.06, 0.06, 0.12, 0.04, 0.10, 0.0],
    },
    1: {
        "name": "table_1",
        "label_vi": "Bàn 1",
        "label_en": "Table 1",
        "kind": "surface",
        "color": (0, 255, 0),
        "tag_size_m": 0.08,
    },
    2: {
        "name": "table_2",
        "label_vi": "Bàn 2",
        "label_en": "Table 2",
        "kind": "surface",
        "color": (255, 128, 0),
        "tag_size_m": 0.08,
    },
    3: {
        "name": "ground",
        "label_vi": "Mặt đất",
        "label_en": "Ground",
        "kind": "reference",
        "color": (200, 200, 200),
        "tag_size_m": 0.08,
    },
}

DEFAULT_FAMILY = "tag36h11"
DEFAULT_TAG_SIZE_M = 0.08

# Package root: apriltag/ (parent of this package dir)
_PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = _PACKAGE_ROOT / "config" / "markers.yaml"


@dataclass(frozen=True)
class MarkerInfo:
    """Metadata gắn với một AprilTag ID."""

    tag_id: int
    name: str
    label_vi: str
    label_en: str
    kind: str  # object | surface | reference | unknown
    color: Tuple[int, int, int] = (0, 255, 255)  # BGR
    tag_size_m: float = DEFAULT_TAG_SIZE_M
    # 6 hướng từ tâm tag (m): (-X, +X, -Y, +Y, -Z, +Z)
    # X− trái, X+ phải, Y− lên, Y+ xuống, Z− vào thùng, Z+ về camera
    bbox_extents_m: Optional[Tuple[float, float, float, float, float, float]] = None
    # Cũ: (rộng, cao, sâu) — vẫn hỗ trợ nếu không có extents
    bbox_m: Optional[Tuple[float, float, float]] = None
    bbox_center_m: Optional[Tuple[float, float, float]] = None
    bbox_tag_on: str = "center"

    def display_label(self, lang: str = "vi") -> str:
        if lang.lower().startswith("en"):
            return self.label_en
        return self.label_vi

    @property
    def has_bbox(self) -> bool:
        if self.bbox_extents_m is not None:
            return any(v > 0 for v in self.bbox_extents_m)
        return self.bbox_m is not None and all(s > 0 for s in self.bbox_m)

    def resolved_extents_m(
        self,
    ) -> Optional[Tuple[float, float, float, float, float, float]]:
        """Extents 6 hướng (m) để vẽ bbox — ưu tiên bbox_extents_m."""
        if self.bbox_extents_m is not None:
            return self.bbox_extents_m
        if self.bbox_m is None:
            return None
        # Suy ra từ size + tag_on (tâm = tag)
        from .pose import object_bbox_corners_tag_frame

        corners = object_bbox_corners_tag_frame(
            self.bbox_m,
            center_offset_m=self.bbox_center_m,
            tag_on=self.bbox_tag_on,
        )
        xs, ys, zs = corners[:, 0], corners[:, 1], corners[:, 2]
        return (
            float(max(0.0, -xs.min())),
            float(max(0.0, xs.max())),
            float(max(0.0, -ys.min())),
            float(max(0.0, ys.max())),
            float(max(0.0, -zs.min())),
            float(max(0.0, zs.max())),
        )

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "tag_id": self.tag_id,
            "name": self.name,
            "label_vi": self.label_vi,
            "label_en": self.label_en,
            "kind": self.kind,
            "color": list(self.color),
            "tag_size_m": self.tag_size_m,
        }
        if self.bbox_extents_m is not None:
            out["bbox_extents_m"] = list(self.bbox_extents_m)
        if self.bbox_m is not None:
            out["bbox_m"] = list(self.bbox_m)
            out["bbox_tag_on"] = self.bbox_tag_on
        if self.bbox_center_m is not None:
            out["bbox_center_m"] = list(self.bbox_center_m)
        return out


def _as_color(value: Any) -> Tuple[int, int, int]:
    if value is None:
        return (0, 255, 255)
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return (int(value[0]), int(value[1]), int(value[2]))
    return (0, 255, 255)


def _as_vec3(value: Any) -> Optional[Tuple[float, float, float]]:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return (float(value[0]), float(value[1]), float(value[2]))
    return None


def _as_vec6(
    value: Any,
) -> Optional[Tuple[float, float, float, float, float, float]]:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 6:
        return tuple(float(value[i]) for i in range(6))  # type: ignore[return-value]
    return None


def _marker_from_raw(tag_id: int, raw: Dict[str, Any], default_size: float) -> MarkerInfo:
    return MarkerInfo(
        tag_id=int(tag_id),
        name=str(raw.get("name", f"tag_{tag_id}")),
        label_vi=str(raw.get("label_vi", f"Tag {tag_id}")),
        label_en=str(raw.get("label_en", f"Tag {tag_id}")),
        kind=str(raw.get("kind", "unknown")),
        color=_as_color(raw.get("color")),
        tag_size_m=float(raw.get("tag_size_m", default_size)),
        bbox_extents_m=_as_vec6(raw.get("bbox_extents_m")),
        bbox_m=_as_vec3(raw.get("bbox_m")),
        bbox_center_m=_as_vec3(raw.get("bbox_center_m")),
        bbox_tag_on=str(raw.get("bbox_tag_on", "center")),
    )


class MarkerRegistry:
    """Tra cứu object theo AprilTag ID."""

    def __init__(
        self,
        markers: Optional[Dict[int, MarkerInfo]] = None,
        family: str = DEFAULT_FAMILY,
        default_tag_size_m: float = DEFAULT_TAG_SIZE_M,
    ) -> None:
        self.family = family
        self.default_tag_size_m = default_tag_size_m
        self._markers: Dict[int, MarkerInfo] = dict(markers or {})

    @classmethod
    def from_defaults(cls) -> "MarkerRegistry":
        markers = {
            tid: _marker_from_raw(tid, raw, DEFAULT_TAG_SIZE_M)
            for tid, raw in DEFAULT_MARKERS.items()
        }
        return cls(
            markers=markers,
            family=DEFAULT_FAMILY,
            default_tag_size_m=DEFAULT_TAG_SIZE_M,
        )

    def get(self, tag_id: int) -> MarkerInfo:
        """Trả về MarkerInfo; tag chưa khai báo → unknown."""
        if tag_id in self._markers:
            return self._markers[tag_id]
        return MarkerInfo(
            tag_id=tag_id,
            name=f"unknown_{tag_id}",
            label_vi=f"Không rõ (ID {tag_id})",
            label_en=f"Unknown (ID {tag_id})",
            kind="unknown",
            color=(0, 0, 255),
            tag_size_m=self.default_tag_size_m,
        )

    def known_ids(self) -> List[int]:
        return sorted(self._markers.keys())

    def items(self) -> Iterable[Tuple[int, MarkerInfo]]:
        for tid in self.known_ids():
            yield tid, self._markers[tid]

    def object_name(self, tag_id: int, lang: str = "vi") -> str:
        return self.get(tag_id).display_label(lang)

    def tag_size(self, tag_id: int) -> float:
        return self.get(tag_id).tag_size_m

    def is_known(self, tag_id: int) -> bool:
        return tag_id in self._markers

    def register(self, info: MarkerInfo) -> None:
        self._markers[info.tag_id] = info

    def summary(self) -> List[Dict[str, Any]]:
        return [m.to_dict() for _, m in self.items()]


def _load_yaml(path: Path) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "Cần PyYAML để đọc config YAML: pip install pyyaml"
        ) from exc

    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config không hợp lệ: {path}")
    return data


def load_registry(config_path: Optional[str | Path] = None) -> MarkerRegistry:
    """
    Load MarkerRegistry từ YAML.

    Nếu path None → dùng config/markers.yaml.
    Nếu file không tồn tại → fallback DEFAULT_MARKERS.
    """
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not path.is_file():
        return MarkerRegistry.from_defaults()

    data = _load_yaml(path)
    family = str(data.get("family", DEFAULT_FAMILY))
    default_size = float(data.get("default_tag_size_m", DEFAULT_TAG_SIZE_M))
    raw_markers = data.get("markers") or {}

    markers: Dict[int, MarkerInfo] = {}
    for key, raw in raw_markers.items():
        if raw is None:
            continue
        tid = int(key)
        markers[tid] = _marker_from_raw(tid, dict(raw), default_size)

    if not markers:
        return MarkerRegistry.from_defaults()

    return MarkerRegistry(
        markers=markers,
        family=family,
        default_tag_size_m=default_size,
    )
