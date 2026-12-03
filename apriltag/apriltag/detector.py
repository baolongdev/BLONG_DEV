"""
AprilTag detector (OpenCV ArUco AprilTag dictionaries).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore

from .markers import MarkerInfo, MarkerRegistry, load_registry
from .pose import (
    default_camera_matrix,
    draw_object_bbox,
    estimate_pose,
    rvec_tvec_to_matrix,
)

# OpenCV family name → DICT_*
_FAMILY_MAP = {
    "tag16h5": "DICT_APRILTAG_16h5",
    "tag25h9": "DICT_APRILTAG_25h9",
    "tag36h10": "DICT_APRILTAG_36h10",
    "tag36h11": "DICT_APRILTAG_36h11",
    "16h5": "DICT_APRILTAG_16h5",
    "25h9": "DICT_APRILTAG_25h9",
    "36h10": "DICT_APRILTAG_36h10",
    "36h11": "DICT_APRILTAG_36h11",
}


@dataclass
class Detection:
    """Một AprilTag phát hiện được trên frame."""

    tag_id: int
    corners: np.ndarray  # (4, 2) float
    center: Tuple[float, float]
    marker: MarkerInfo
    rvec: Optional[np.ndarray] = None
    tvec: Optional[np.ndarray] = None
    pose_matrix: Optional[np.ndarray] = None  # 4x4 T_cam_tag

    @property
    def object_name(self) -> str:
        return self.marker.name

    @property
    def label_vi(self) -> str:
        return self.marker.label_vi

    @property
    def distance_m(self) -> Optional[float]:
        if self.tvec is None:
            return None
        t = np.asarray(self.tvec).reshape(3)
        return float(np.linalg.norm(t))

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "tag_id": self.tag_id,
            "object": self.marker.name,
            "label_vi": self.marker.label_vi,
            "label_en": self.marker.label_en,
            "kind": self.marker.kind,
            "center": [float(self.center[0]), float(self.center[1])],
            "corners": np.asarray(self.corners).reshape(4, 2).tolist(),
            "distance_m": self.distance_m,
        }
        if self.tvec is not None:
            out["tvec"] = np.asarray(self.tvec).reshape(3).tolist()
        if self.rvec is not None:
            out["rvec"] = np.asarray(self.rvec).reshape(3).tolist()
        return out


def _require_cv2() -> Any:
    if cv2 is None:
        raise ImportError(
            "Cần opencv-python (hoặc opencv-contrib-python) có module aruco.\n"
            "  pip install opencv-contrib-python"
        )
    if not hasattr(cv2, "aruco"):
        raise ImportError(
            "cv2.aruco không có — cài opencv-contrib-python (không chỉ opencv-python)."
        )
    return cv2


def _resolve_dictionary(family: str):
    cv = _require_cv2()
    key = family.strip().lower().replace(" ", "")
    dict_name = _FAMILY_MAP.get(key, _FAMILY_MAP.get(key.replace("tag", ""), None))
    if dict_name is None:
        dict_name = "DICT_APRILTAG_36h11"
    dict_id = getattr(cv.aruco, dict_name)
    return cv.aruco.getPredefinedDictionary(dict_id)


def _make_detector_params():
    cv = _require_cv2()
    # API OpenCV 4.7+ vs cũ
    if hasattr(cv.aruco, "DetectorParameters"):
        return cv.aruco.DetectorParameters()
    return cv.aruco.DetectorParameters_create()


class AprilTagDetector:
    """
    Phát hiện AprilTag trên ảnh BGR/gray và map sang object.

    Ví dụ:
        det = AprilTagDetector()
        detections = det.detect(frame)
        for d in detections:
            print(d.tag_id, d.label_vi, d.distance_m)
    """

    def __init__(
        self,
        registry: Optional[MarkerRegistry] = None,
        family: Optional[str] = None,
        camera_matrix: Optional[np.ndarray] = None,
        dist_coeffs: Optional[np.ndarray] = None,
        estimate_poses: bool = True,
    ) -> None:
        self.registry = registry or load_registry()
        self.family = family or self.registry.family
        self.camera_matrix = camera_matrix
        self.dist_coeffs = dist_coeffs
        self.estimate_poses = estimate_poses

        cv = _require_cv2()
        self._dictionary = _resolve_dictionary(self.family)
        self._params = _make_detector_params()

        # OpenCV 4.7+ ArucoDetector; fallback detectMarkers
        self._detector = None
        if hasattr(cv.aruco, "ArucoDetector"):
            self._detector = cv.aruco.ArucoDetector(self._dictionary, self._params)

    def detect(
        self,
        image: np.ndarray,
        camera_matrix: Optional[np.ndarray] = None,
        dist_coeffs: Optional[np.ndarray] = None,
    ) -> List[Detection]:
        """
        Detect tags trên frame.

        Args:
            image: BGR hoặc grayscale uint8
            camera_matrix / dist_coeffs: override calib cho frame này
        """
        cv = _require_cv2()
        if image is None or image.size == 0:
            return []

        if image.ndim == 3:
            gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
        else:
            gray = image

        if self._detector is not None:
            corners_list, ids, _rejected = self._detector.detectMarkers(gray)
        else:
            corners_list, ids, _rejected = cv.aruco.detectMarkers(
                gray, self._dictionary, parameters=self._params
            )

        if ids is None or len(ids) == 0:
            return []

        K = camera_matrix if camera_matrix is not None else self.camera_matrix
        dist = dist_coeffs if dist_coeffs is not None else self.dist_coeffs
        if K is None and self.estimate_poses:
            h, w = gray.shape[:2]
            K = default_camera_matrix(w, h)

        results: List[Detection] = []
        for i, tag_id_arr in enumerate(ids):
            tag_id = int(tag_id_arr[0] if hasattr(tag_id_arr, "__len__") else tag_id_arr)
            corners = np.asarray(corners_list[i], dtype=np.float64).reshape(4, 2)
            cx = float(np.mean(corners[:, 0]))
            cy = float(np.mean(corners[:, 1]))
            marker = self.registry.get(tag_id)

            rvec = tvec = pose_mat = None
            if self.estimate_poses and K is not None:
                pose = estimate_pose(corners, marker.tag_size_m, K, dist)
                if pose is not None:
                    rvec, tvec = pose
                    pose_mat = rvec_tvec_to_matrix(rvec, tvec)

            results.append(
                Detection(
                    tag_id=tag_id,
                    corners=corners,
                    center=(cx, cy),
                    marker=marker,
                    rvec=rvec,
                    tvec=tvec,
                    pose_matrix=pose_mat,
                )
            )
        return results

    def draw(
        self,
        image: np.ndarray,
        detections: Sequence[Detection],
        draw_axes: bool = True,
        draw_object_box: bool = True,
        axis_length_m: float = 0.05,
        lang: str = "vi",
    ) -> np.ndarray:
        """
        Vẽ lên ảnh BGR (in-place + return):
          - khung 4 góc tag
          - bbox 3D vật thể (nếu marker có bbox_m, vd thùng carton)
          - trục XYZ + nhãn
        """
        cv = _require_cv2()
        out = image
        K = self.camera_matrix
        dist = self.dist_coeffs
        if K is None and detections and self.estimate_poses:
            h, w = image.shape[:2]
            K = default_camera_matrix(w, h)
        if dist is None:
            dist = np.zeros((5, 1), dtype=np.float64)

        for d in detections:
            color = tuple(int(c) for c in d.marker.color)

            # 1) Bbox 3D thùng/vật thể (trước — to hơn khung tag)
            if (
                draw_object_box
                and d.marker.has_bbox
                and d.rvec is not None
                and d.tvec is not None
                and K is not None
            ):
                ext = d.marker.resolved_extents_m()
                draw_object_bbox(
                    out,
                    d.rvec,
                    d.tvec,
                    np.asarray(K, dtype=np.float64),
                    size_xyz_m=d.marker.bbox_m,
                    dist_coeffs=np.asarray(dist, dtype=np.float64),
                    center_offset_m=d.marker.bbox_center_m,
                    tag_on=d.marker.bbox_tag_on,
                    extents_m=ext,
                    color=color,
                    thickness=2,
                )

            # 2) Khung tag (nhỏ, giữa mặt trước)
            pts = d.corners.astype(np.int32).reshape((-1, 1, 2))
            cv.polylines(out, [pts], True, color, 2, cv.LINE_AA)

            label = f"ID {d.tag_id}: {d.marker.display_label(lang)}"
            if d.distance_m is not None:
                label += f"  {d.distance_m:.2f}m"
            if d.marker.has_bbox:
                ext = d.marker.resolved_extents_m()
                if ext is not None:
                    label += (
                        f"  [±X {ext[0]*100:.0f}/{ext[1]*100:.0f} "
                        f"±Y {ext[2]*100:.0f}/{ext[3]*100:.0f} "
                        f"±Z {ext[4]*100:.0f}/{ext[5]*100:.0f} cm]"
                    )

            x, y = int(d.center[0]), int(d.center[1])
            # nền chữ
            (tw, th), baseline = cv.getTextSize(label, cv.FONT_HERSHEY_SIMPLEX, 0.55, 1)
            tx = int(d.corners[0, 0])
            ty = int(d.corners[0, 1]) - 8
            if ty < th + 4:
                ty = int(d.corners[3, 1]) + th + 8
            cv.rectangle(
                out,
                (tx - 2, ty - th - 4),
                (tx + tw + 2, ty + baseline),
                color,
                -1,
            )
            cv.putText(
                out,
                label,
                (tx, ty),
                cv.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 0, 0),
                1,
                cv.LINE_AA,
            )
            cv.circle(out, (x, y), 4, color, -1)

            if (
                draw_axes
                and d.rvec is not None
                and d.tvec is not None
                and K is not None
            ):
                cv.drawFrameAxes(
                    out,
                    np.asarray(K, dtype=np.float64),
                    np.asarray(dist, dtype=np.float64),
                    d.rvec,
                    d.tvec,
                    float(axis_length_m),
                )
        return out

    def detect_objects(
        self,
        image: np.ndarray,
        **kwargs: Any,
    ) -> Dict[str, Detection]:
        """
        Detect và index theo object name (lần xuất hiện đầu tiên mỗi name).

        Returns:
            {"carton_box": Detection, "table_1": Detection, ...}
        """
        out: Dict[str, Detection] = {}
        for d in self.detect(image, **kwargs):
            if d.marker.name not in out:
                out[d.marker.name] = d
        return out
