#!/usr/bin/env python3
"""Test the carton-scene YOLOE segmentation pipeline on the camera DDS RGB topic.

This is deliberately independent of FoundationPose.  It reuses the detector and
stabilization implementation in ``third_party/carton-scene-segmentation/app.py``
but consumes the subscriber-aware RealSense service instead of opening /dev/video*.
Official YOLOE weights are downloaded into that project's ``models`` directory.
"""

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import socket
import struct
import sys
import threading
import time
from typing import Optional, Tuple
import urllib.request

import cv2
import numpy as np


WORKSPACE = Path(__file__).resolve().parents[1]
PROJECT = WORKSPACE / "third_party" / "carton-scene-segmentation"
VENDORED_CLIP = PROJECT / "vendor" / "CLIP-main"
DEFAULT_CONFIG = PROJECT / "config.yaml"
DEFAULT_OUTPUT = PROJECT / "outputs" / "latest_carton_dds.jpg"
DEFAULT_MASK_OUTPUT = PROJECT / "outputs" / "latest_carton_mask.png"
MODEL_RELEASE = "https://github.com/ultralytics/assets/releases/download/v8.4.0"
TEXT_ENCODER_NAME = "mobileclip2_b.ts"
TEXT_ENCODER_URL = MODEL_RELEASE + "/" + TEXT_ENCODER_NAME
OFFICIAL_MODELS = {
    "yoloe-26n-seg.pt": MODEL_RELEASE + "/yoloe-26n-seg.pt",
    "yoloe-26s-seg.pt": MODEL_RELEASE + "/yoloe-26s-seg.pt",
    "yoloe-26n-seg-pf.pt": MODEL_RELEASE + "/yoloe-26n-seg-pf.pt",
    "yoloe-26s-seg-pf.pt": MODEL_RELEASE + "/yoloe-26s-seg-pf.pt",
}


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("fast", "balanced", "accurate"),
                        default="fast")
    parser.add_argument(
        "--prompt-mode", choices=("prompt-free", "text"), default="prompt-free",
        help="built-in 4585-class vocabulary, or reference-repo text prompts",
    )
    parser.add_argument(
        "--prompt-free-labels",
        default=("box,carton,cardboard,package,parcel,crate,shipping container,"
                 "gift wrap,gift card,product"),
        help="comma-separated built-in label substrings accepted as carton_box",
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--model", help="local custom .pt, or official YOLOE filename")
    parser.add_argument("--model-dir", default=str(PROJECT / "models"))
    parser.add_argument("--download-only", action="store_true",
                        help="download/check weights and exit without initializing DDS")
    parser.add_argument("--device", help="Ultralytics device: 0 or cpu; default auto")
    parser.add_argument("--dds-interface", help="robot LAN interface; default auto")
    parser.add_argument("--dds-domain", type=int, default=0)
    parser.add_argument("--rgb-topic", default="rt/camera/aligned/color/compressed")
    parser.add_argument("--startup-timeout-ms", type=int, default=5000)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT),
                        help="latest annotated JPEG, overwritten periodically")
    parser.add_argument("--mask-output", default=str(DEFAULT_MASK_OUTPUT),
                        help="latest stable binary carton mask")
    parser.add_argument("--save-period", type=float, default=0.5)
    parser.add_argument("--max-frames", type=int, help="stop after this many DDS frames")
    parser.add_argument("--window-max-width", type=int, default=900)
    parser.add_argument("--window-max-height", type=int, default=700)
    return parser.parse_args()


def detect_robot_interface() -> str:
    import fcntl

    for _, name in socket.if_nameindex():
        if name == "lo":
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                packed = fcntl.ioctl(
                    sock.fileno(), 0x8915, struct.pack("256s", name[:15].encode())
                )
            address = socket.inet_ntoa(packed[20:24])
            with open("/sys/class/net/{}/operstate".format(name), encoding="ascii") as state:
                if state.read().strip() == "up" and address.startswith("192.168.123."):
                    return name
        except OSError:
            continue
    raise RuntimeError("no UP interface with a 192.168.123.x robot-LAN address")


class DdsRgbSource:
    """Receive the standard ROS 2 CompressedImage wire type via Unitree DDS."""

    def __init__(self, interface: Optional[str], domain: int, topic: str) -> None:
        try:
            from cyclonedds.idl import IdlStruct
            import cyclonedds.idl.types as types
            import unitree_sdk2py.core.channel as unitree_channel
            from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        except ImportError as exc:
            raise RuntimeError("DDS input requires cyclonedds and unitree_sdk2py: {}".format(exc))

        for name in ("ChannelConfigHasInterface", "ChannelConfigAutoDetermine"):
            value = getattr(unitree_channel, name)
            setattr(unitree_channel, name, re.sub(
                r"\s*<SharedMemory>.*?</SharedMemory>", "", value, flags=re.DOTALL
            ))

        @dataclass
        class RosTime(IdlStruct, typename="builtin_interfaces::msg::dds_::Time_"):
            sec: types.int32
            nanosec: types.uint32

        @dataclass
        class Header(IdlStruct, typename="std_msgs::msg::dds_::Header_"):
            stamp: RosTime
            frame_id: str

        @dataclass
        class CompressedImage(IdlStruct, typename="sensor_msgs::msg::dds_::CompressedImage_"):
            header: Header
            format: str
            data: types.sequence[types.uint8]

        self._condition = threading.Condition()
        self._latest = None
        self._last_id = None
        self._error = None
        selected_interface = interface or detect_robot_interface()
        ChannelFactoryInitialize(domain, selected_interface)
        self._subscriber = ChannelSubscriber(topic, CompressedImage)
        self._subscriber.Init(self._callback, 1)
        self.description = "{} (domain {}, {})".format(topic, domain, selected_interface)

    def _callback(self, message) -> None:
        try:
            if "jpeg" not in message.format.lower() and "jpg" not in message.format.lower():
                raise ValueError("unsupported compressed format {!r}".format(message.format))
            image = cv2.imdecode(np.frombuffer(bytes(message.data), np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("OpenCV JPEG decode failed")
            stamp = message.header.stamp
            frame_id = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
            with self._condition:
                self._latest = (frame_id, image)
                self._error = None
                self._condition.notify_all()
        except Exception as exc:
            with self._condition:
                self._error = str(exc)
                self._condition.notify_all()

    def read(self, timeout_ms: int) -> Tuple[int, np.ndarray]:
        deadline = time.monotonic() + timeout_ms / 1000.0
        with self._condition:
            while True:
                if self._error:
                    raise RuntimeError("invalid DDS RGB frame: " + self._error)
                if self._latest is not None and self._latest[0] != self._last_id:
                    self._last_id = self._latest[0]
                    return self._latest[0], self._latest[1].copy()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("DDS RGB frame unavailable before timeout")
                self._condition.wait(remaining)

    def close(self) -> None:
        try:
            self._subscriber.Close()
        except Exception:
            pass


def download_url(url: str, destination: Path, minimum_bytes: int) -> Path:
    """Download an asset atomically, resuming a partial transfer when supported."""
    if destination.is_file() and destination.stat().st_size >= minimum_bytes:
        print("Asset already present: {}".format(destination), file=sys.stderr)
        return destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    existing = temporary.stat().st_size if temporary.is_file() else 0
    headers = {"User-Agent": "carton-yoloe-dds/1.0"}
    if existing:
        headers["Range"] = "bytes={}-".format(existing)
        print("Resuming {} at {:.1f} MiB".format(
            destination.name, existing / 1048576.0), file=sys.stderr)
    else:
        print("Downloading {} -> {}".format(url, destination), file=sys.stderr)
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        status = int(getattr(response, "status", response.getcode()))
        append = existing > 0 and status == 206
        if not append:
            existing = 0
        content_range = response.headers.get("Content-Range", "")
        match = re.search(r"/(\d+)$", content_range)
        if match:
            total = int(match.group(1))
        else:
            length = int(response.headers.get("Content-Length", "0") or 0)
            total = existing + length if length else 0
        written = existing
        progress_bucket = -1
        with temporary.open("ab" if append else "wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                written += len(chunk)
                if total:
                    bucket = int((100.0 * written / total) // 5)
                    if bucket != progress_bucket:
                        progress_bucket = bucket
                        print("{} download: {:3.0f}%".format(
                            destination.name, min(100.0, 100.0 * written / total)),
                            file=sys.stderr, flush=True)
    if total and written != total:
        raise RuntimeError("asset transfer incomplete: {} of {} bytes".format(written, total))
    if written < minimum_bytes:
        raise RuntimeError("downloaded asset is unexpectedly small: {} bytes".format(written))
    os.replace(str(temporary), str(destination))
    return destination.resolve()


def download_model(filename: str, model_dir: Path) -> Path:
    supplied = Path(filename).expanduser()
    if supplied.is_file():
        return supplied.resolve()
    basename = supplied.name
    if supplied.parent != Path("."):
        raise FileNotFoundError("model does not exist: {}".format(supplied))
    if basename not in OFFICIAL_MODELS:
        raise ValueError(
            "cannot auto-download {!r}; supported official names: {}".format(
                basename, ", ".join(sorted(OFFICIAL_MODELS))
            )
        )
    model_dir.mkdir(parents=True, exist_ok=True)
    destination = model_dir / basename
    return download_url(OFFICIAL_MODELS[basename], destination, 1_000_000)


def atomic_image_write(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.stem + ".tmp" + path.suffix)
    if not cv2.imwrite(str(temporary), image):
        raise RuntimeError("failed to write {}".format(temporary))
    os.replace(str(temporary), str(path))


def fit_preview(image: np.ndarray, max_width: int, max_height: int) -> np.ndarray:
    height, width = image.shape[:2]
    factors = [1.0]
    if max_width > 0:
        factors.append(max_width / width)
    if max_height > 0:
        factors.append(max_height / height)
    factor = min(factors)
    if factor >= 1.0:
        return np.ascontiguousarray(image)
    size = (max(1, int(round(width * factor))), max(1, int(round(height * factor))))
    return cv2.resize(image, size, interpolation=cv2.INTER_AREA)


class CartonYoloeRuntime:
    """Reusable carton segmenter shared by the standalone and pose pipelines."""

    def __init__(
        self,
        profile_name: str = "fast",
        prompt_mode: str = "prompt-free",
        prompt_free_labels: str = (
            "box,carton,cardboard,package,parcel,crate,shipping container,"
            "gift wrap,gift card,product"
        ),
        config_path: str = str(DEFAULT_CONFIG),
        model_name: Optional[str] = None,
        model_dir: str = str(PROJECT / "models"),
        device: Optional[str] = None,
    ) -> None:
        if VENDORED_CLIP.is_dir():
            sys.path.insert(0, str(VENDORED_CLIP))
        sys.path.insert(0, str(PROJECT))
        from app import (MaskSmoother, MultiPromptDetector, StableTracker, choose_device,
                         configure_torch, load_config)

        self.config = load_config(config_path)
        self.profile_name = profile_name
        self.prompt_mode = prompt_mode
        self.profile = self.config["profiles"][profile_name]
        selected_model = model_name or str(self.profile["model"])
        if prompt_mode == "prompt-free" and model_name is None:
            selected_model = selected_model.replace("-seg.pt", "-seg-pf.pt")
        self.model_dir = Path(model_dir).expanduser().resolve()
        self.model_path = download_model(selected_model, self.model_dir)
        if prompt_mode == "text":
            download_url(TEXT_ENCODER_URL, self.model_dir / TEXT_ENCODER_NAME, 200_000_000)

        self.device = device or choose_device(None)
        configure_torch(self.device)
        previous_directory = Path.cwd()
        try:
            os.chdir(str(self.model_dir))
            if prompt_mode == "text":
                self.detector = MultiPromptDetector(
                    mode="yoloe", model_path=str(self.model_path),
                    detector_config=self.config["detector"],
                    image_size=int(self.profile["image_size"]), device=self.device,
                )
            else:
                accepted_terms = tuple(
                    value.strip().lower().replace("_", " ")
                    for value in prompt_free_labels.split(",") if value.strip()
                )
                if not accepted_terms:
                    raise ValueError("prompt-free carton labels must not be empty")

                class PromptFreeCartonDetector(MultiPromptDetector):
                    def _category_for_label(self, raw_label: str) -> str:
                        label = raw_label.strip().lower().replace("_", " ")
                        return ("carton_box" if any(term in label for term in accepted_terms)
                                else "unknown")

                self.detector = PromptFreeCartonDetector(
                    mode="custom", model_path=str(self.model_path),
                    detector_config=self.config["detector"],
                    image_size=int(self.profile["image_size"]), device=self.device,
                )
        finally:
            os.chdir(str(previous_directory))

        category = "carton_box"
        tracking = self.config["tracking"]
        segmentation = self.config["segmentation"]
        polygon = self.config["polygon"]
        self.tracker = StableTracker(
            category=category,
            enter_confidence=float(tracking["enter_confidence"][category]),
            keep_confidence=float(tracking["keep_confidence"][category]),
            hold_frames=int(tracking["hold_frames"][category]),
            smoother=MaskSmoother(
                alpha=float(segmentation["temporal_mask_alpha"][category]),
                reset_iou=float(segmentation["temporal_reset_iou"][category]),
            ),
            segmentation_config=segmentation,
            polygon_config=polygon,
        )
        self.stride = max(1, int(self.profile["inference_stride"]))
        self.frame_count = 0
        self.last_object = None
        self.inference_ms = 0.0

    def update(self, frame_bgr: np.ndarray, force: bool = False):
        """Return ``(stable_object, inference_ms, inferred_this_frame)``."""
        self.frame_count += 1
        inferred = force or self.frame_count == 1 or self.frame_count % self.stride == 0
        if inferred:
            detections, self.inference_ms = self.detector.detect(frame_bgr)
            self.last_object = self.tracker.update(detections)
        return self.last_object, self.inference_ms, inferred

    @property
    def description(self) -> str:
        return "{} {} {}px stride={} device={}".format(
            self.prompt_mode, self.profile_name, self.profile["image_size"],
            self.stride, self.device,
        )


def main() -> int:
    args = arguments()
    if args.save_period <= 0 or args.window_max_width < 0 or args.window_max_height < 0:
        raise ValueError("invalid save period or window size")

    if VENDORED_CLIP.is_dir():
        sys.path.insert(0, str(VENDORED_CLIP))
    sys.path.insert(0, str(PROJECT))
    from app import (MaskSmoother, MultiPromptDetector, StableTracker, choose_device,
                     configure_torch, draw_label, draw_polygon, load_config, overlay_mask)

    config = load_config(args.config)
    profile = config["profiles"][args.profile]
    model_name = args.model or str(profile["model"])
    if args.prompt_mode == "prompt-free" and args.model is None:
        model_name = model_name.replace("-seg.pt", "-seg-pf.pt")
    model_dir = Path(args.model_dir).expanduser().resolve()
    model_path = download_model(model_name, model_dir)
    text_encoder_path = None
    if args.prompt_mode == "text":
        text_encoder_path = download_url(
            TEXT_ENCODER_URL, model_dir / TEXT_ENCODER_NAME, 200_000_000
        )
    if args.download_only:
        print(model_path)
        if text_encoder_path is not None:
            print(text_encoder_path)
        return 0

    device = args.device or choose_device(None)
    configure_torch(device)
    previous_directory = Path.cwd()
    try:
        # Ultralytics resolves the YOLOE text encoder relative to the process CWD.
        os.chdir(str(model_dir))
        if args.prompt_mode == "text":
            detector = MultiPromptDetector(
                mode="yoloe", model_path=str(model_path), detector_config=config["detector"],
                image_size=int(profile["image_size"]), device=device,
            )
        else:
            accepted_terms = tuple(
                value.strip().lower().replace("_", " ")
                for value in args.prompt_free_labels.split(",") if value.strip()
            )
            if not accepted_terms:
                raise ValueError("--prompt-free-labels must contain at least one term")

            class PromptFreeCartonDetector(MultiPromptDetector):
                def _category_for_label(self, raw_label: str) -> str:
                    label = raw_label.strip().lower().replace("_", " ")
                    return ("carton_box" if any(term in label for term in accepted_terms)
                            else "unknown")

            detector = PromptFreeCartonDetector(
                mode="custom", model_path=str(model_path), detector_config=config["detector"],
                image_size=int(profile["image_size"]), device=device,
            )
    finally:
        os.chdir(str(previous_directory))
    category = "carton_box"
    tracking = config["tracking"]
    segmentation = config["segmentation"]
    polygon = config["polygon"]
    tracker = StableTracker(
        category=category,
        enter_confidence=float(tracking["enter_confidence"][category]),
        keep_confidence=float(tracking["keep_confidence"][category]),
        hold_frames=int(tracking["hold_frames"][category]),
        smoother=MaskSmoother(
            alpha=float(segmentation["temporal_mask_alpha"][category]),
            reset_iou=float(segmentation["temporal_reset_iou"][category]),
        ),
        segmentation_config=segmentation,
        polygon_config=polygon,
    )

    display = config["display"]
    color = tuple(int(value) for value in display["colors"][category])
    text_color = tuple(int(value) for value in display["text_color"])
    stride = max(1, int(profile["inference_stride"]))
    output_path = Path(args.output).expanduser().resolve()
    mask_path = Path(args.mask_output).expanduser().resolve()
    source = DdsRgbSource(args.dds_interface, args.dds_domain, args.rgb_topic)
    print("Subscribing to DDS {}".format(source.description), file=sys.stderr)
    print("Model: {} | prompt mode: {} | device: {} | profile: {} | imgsz: {} | stride: {}".format(
        model_path, args.prompt_mode, device, args.profile, profile["image_size"], stride),
        file=sys.stderr)

    window = "YOLOE carton DDS — q quit, s save"
    if not args.headless:
        cv2.namedWindow(window, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    last_object = None
    inference_ms = 0.0
    last_save = 0.0
    count = 0
    try:
        while True:
            _, frame = source.read(args.startup_timeout_ms if count == 0 else 1500)
            count += 1
            if count == 1 or count % stride == 0:
                detections, inference_ms = detector.detect(frame)
                last_object = tracker.update(detections)

            rendered = frame.copy()
            state = "OFF"
            confidence = 0.0
            if last_object is not None:
                state = "HOLD({})".format(last_object.stale_updates) \
                    if last_object.stale_updates else "ON"
                confidence = last_object.confidence
                rendered = overlay_mask(rendered, last_object.mask, color,
                                        float(display["mask_alpha"]))
                draw_polygon(rendered, last_object.polygon, color,
                             int(display["contour_thickness"]), False)
                draw_label(rendered, "carton_box {:.2f}".format(confidence),
                           last_object.polygon, last_object.mask, color, text_color)

            hud = "YOLOE carton={} conf={:.2f} inference={:.1f} ms profile={}".format(
                state, confidence, inference_ms, args.profile
            )
            cv2.putText(rendered, hud, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52,
                        (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(rendered, hud, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52,
                        (255, 255, 255), 1, cv2.LINE_AA)

            now = time.monotonic()
            if now - last_save >= args.save_period:
                atomic_image_write(output_path, rendered)
                mask = (last_object.mask if last_object is not None
                        else np.zeros(frame.shape[:2], np.uint8))
                atomic_image_write(mask_path, mask)
                print("carton={} confidence={:.3f} inference_ms={:.1f} output={}".format(
                    state, confidence, inference_ms, output_path), flush=True)
                last_save = now

            key = -1
            if not args.headless:
                cv2.imshow(window, fit_preview(rendered, args.window_max_width,
                                               args.window_max_height))
                key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):
                return 0
            if key == ord("s"):
                atomic_image_write(output_path, rendered)
            if args.max_frames is not None and count >= args.max_frames:
                return 0
    finally:
        source.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:
        print("fatal: {}".format(exc), file=sys.stderr)
        raise SystemExit(1)
