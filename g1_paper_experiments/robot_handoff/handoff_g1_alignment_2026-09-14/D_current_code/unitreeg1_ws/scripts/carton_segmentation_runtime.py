"""Small Ultralytics segmentation adapter used by FoundationPose."""

from dataclasses import dataclass
from pathlib import Path
import time
from typing import Optional

import cv2
import numpy as np


@dataclass
class SegmentedObject:
    mask: np.ndarray
    confidence: float
    class_id: int
    class_name: str
    stale_updates: int = 0


class FineTunedYoloRuntime:
    """Return the strongest target mask from a standard YOLO segment model."""

    def __init__(self, model_path: str, device: str = "0", image_size: int = 640,
                 confidence: float = 0.25, class_id: Optional[int] = None) -> None:
        path = Path(model_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"segmentation checkpoint does not exist: {path}")
        from ultralytics import YOLO

        self.model_path = path
        self.device = device
        self.image_size = image_size
        self.confidence = confidence
        self.class_id = class_id
        try:
            self.model = YOLO(str(path), task="segment")
        except (ModuleNotFoundError, AttributeError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"cannot load segmentation checkpoint {path}: {exc}. "
                "This Jetson uses Python 3.8/NumPy 1.x; export an inference-only "
                "TorchScript model from the training environment and pass it with "
                "--detector-model. Do not upgrade the FoundationPose NumPy stack."
            ) from exc
        self.names = dict(self.model.names)
        if class_id is not None and class_id not in self.names:
            raise ValueError(
                f"target class {class_id} is absent; checkpoint classes are {self.names}"
            )
        self.inference_ms = 0.0

    def update(self, frame_bgr: np.ndarray, force: bool = False):
        del force  # The scheduler, rather than this adapter, owns inference rate.
        started = time.perf_counter()
        results = self.model.predict(
            source=frame_bgr, conf=self.confidence, imgsz=self.image_size,
            # Pipeline chỉ cần đúng một thùng mạnh nhất. Giới hạn từ NMS giúp
            # giảm hậu xử lý/chép mask mà không thay đổi weights hay threshold.
            device=self.device, max_det=1, verbose=False, retina_masks=True,
        )
        self.inference_ms = (time.perf_counter() - started) * 1000.0
        if not results:
            return None, self.inference_ms, True
        result = results[0]
        if result.boxes is None or result.masks is None or len(result.boxes) == 0:
            return None, self.inference_ms, True
        confidences = result.boxes.conf.detach().cpu().numpy()
        classes = result.boxes.cls.detach().cpu().numpy().astype(int)
        candidates = [index for index, candidate in enumerate(classes)
                      if self.class_id is None or candidate == self.class_id]
        if not candidates:
            return None, self.inference_ms, True
        index = max(candidates, key=lambda candidate: float(confidences[candidate]))
        mask = result.masks.data[index].detach().cpu().numpy()
        if mask.shape != frame_bgr.shape[:2]:
            mask = cv2.resize(mask, (frame_bgr.shape[1], frame_bgr.shape[0]),
                              interpolation=cv2.INTER_NEAREST)
        class_id = int(classes[index])
        detected = SegmentedObject(
            mask=np.where(mask > 0.5, 255, 0).astype(np.uint8),
            confidence=float(confidences[index]), class_id=class_id,
            class_name=str(result.names[class_id]),
        )
        return detected, self.inference_ms, True

    @property
    def description(self) -> str:
        target = "highest-confidence" if self.class_id is None else str(self.class_id)
        return (f"finetuned-yolo {self.model_path.name} {self.image_size}px "
                f"class={target} device={self.device}")
