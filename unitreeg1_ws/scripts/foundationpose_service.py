#!/usr/bin/env python3
"""Persistent DDS supervisor for the replaceable FoundationPose GPU worker."""

import argparse
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import struct
import subprocess
import threading
import time
from typing import Optional


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default="/home/unitree/ACLAB_DEV/BLONG_DEV/unitreeg1_ws")
    parser.add_argument("--state-dir", default="/run/foundationpose")
    parser.add_argument("--control-socket", default="/run/foundationpose/control.sock")
    parser.add_argument("--dds-domain", type=int, default=0)
    parser.add_argument("--dds-interface")
    parser.add_argument("--control-topic", default="rt/foundationpose/control")
    parser.add_argument("--status-topic", default="rt/foundationpose/status")
    parser.add_argument("--pose-topic", default="rt/foundationpose/pose")
    parser.add_argument(
        "--overlay-topic", default="rt/foundationpose/overlay/compressed"
    )
    parser.add_argument("--cold-start", action="store_true")
    parser.add_argument("--no-overlay", action="store_true")
    return parser.parse_args()


def detect_robot_interface():
    for _, name in socket.if_nameindex():
        if name == "lo":
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                packed = fcntl.ioctl(
                    sock.fileno(), 0x8915, struct.pack("256s", name[:15].encode())
                )
            address = socket.inet_ntoa(packed[20:24])
            state = Path("/sys/class/net") / name / "operstate"
            if state.read_text(encoding="ascii").strip() == "up" and address.startswith(
                "192.168.123."
            ):
                return name
        except OSError:
            continue
    raise RuntimeError("no UP interface with a 192.168.123.x robot-LAN address")


def configure_dds(domain, interface):
    from cyclonedds.idl import IdlStruct
    import cyclonedds.idl.types as types
    import re
    import unitree_sdk2py.core.channel as unitree_channel
    from unitree_sdk2py.core.channel import ChannelFactoryInitialize

    for name in ("ChannelConfigHasInterface", "ChannelConfigAutoDetermine"):
        value = getattr(unitree_channel, name)
        setattr(
            unitree_channel,
            name,
            re.sub(r"\s*<SharedMemory>.*?</SharedMemory>", "", value, flags=re.DOTALL),
        )
    ChannelFactoryInitialize(domain, interface)

    @dataclass
    class RosTime(IdlStruct, typename="builtin_interfaces::msg::dds_::Time_"):
        sec: types.int32
        nanosec: types.uint32

    @dataclass
    class Header(IdlStruct, typename="std_msgs::msg::dds_::Header_"):
        stamp: RosTime
        frame_id: str

    @dataclass
    class StringMessage(IdlStruct, typename="std_msgs::msg::dds_::String_"):
        data: str

    @dataclass
    class CompressedImage(
        IdlStruct, typename="sensor_msgs::msg::dds_::CompressedImage_"
    ):
        header: Header
        format: str
        data: types.sequence[types.uint8]

    return RosTime, Header, StringMessage, CompressedImage


# A reset arms _pose_not_before=inf and waits to observe the worker's
# resetting->starting lifecycle transition before re-arming it. If that
# transition is never observed (the worker only processes SIGUSR1 once a fresh
# detector mask is available, and a dropped/never-delivered signal leaves the
# wait pending), the old code kept _reset_waiting=True forever: every later
# reset returned early without signalling the worker, and pose_valid stayed
# false while the worker was in fact tracking normally. Bound the wait so the
# supervisor always recovers on its own.
RESET_WAIT_TIMEOUT_S = 15.0


class FoundationPoseSupervisor:
    def __init__(self, args):
        self.args = args
        self.workspace = Path(args.workspace).resolve()
        self.state_dir = Path(args.state_dir).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.socket_path = Path(args.control_socket).resolve()
        self.lifecycle_path = self.state_dir / "worker_lifecycle.json"
        self.pipeline_status_path = self.state_dir / "latest_status.json"
        self.pose_path = self.state_dir / "latest_pose.txt"
        self.overlay_path = self.state_dir / "latest_overlay.jpg"
        self._lock = threading.RLock()
        self._dds_write_lock = threading.Lock()
        self._stop = threading.Event()
        self._child = None  # type: Optional[subprocess.Popen]
        self._desired_loaded = not args.cold_start
        self._pending_start = False
        self._last_command_id = ""
        self._last_error = ""
        self._last_pose_signature = None
        self._last_overlay_signature = None
        self._last_status_publish = 0.0
        self._pose_not_before = float("inf")
        self._reset_waiting = False
        self._reset_seen = False
        self._reset_requested_at = 0.0

        interface = args.dds_interface or detect_robot_interface()
        types = configure_dds(args.dds_domain, interface)
        self.RosTime, self.Header, self.StringMessage, self.CompressedImage = types
        from unitree_sdk2py.core.channel import ChannelPublisher, ChannelSubscriber

        self.status_publisher = ChannelPublisher(args.status_topic, self.StringMessage)
        self.pose_publisher = ChannelPublisher(args.pose_topic, self.StringMessage)
        self.overlay_publisher = ChannelPublisher(args.overlay_topic, self.CompressedImage)
        self.control_subscriber = ChannelSubscriber(args.control_topic, self.StringMessage)
        self.status_publisher.Init()
        self.pose_publisher.Init()
        self.overlay_publisher.Init()
        self.control_subscriber.Init(self._on_dds_command, 10)
        self.interface = interface

    def _worker_command(self):
        python = self.workspace / ".venvs/foundationpose-jp5/bin/python"
        script = self.workspace / "scripts/foundationpose_dds.py"
        model_dir = self.workspace / "models/heineken_small_robust/weights"
        exported_model = model_dir / "best.torchscript"
        # Chỉ tune runtime; không sửa/export/ghi đè weights. Các biến môi
        # trường cho phép quay lại cấu hình cũ mà không cần sửa code.
        # best.torchscript hiện tại được trace tĩnh ở 640; kích thước khác sẽ
        # làm head dùng anchor constants không khớp tensor. Vẫn cho phép
        # override về sau nếu thay bằng artifact dynamic, nhưng mặc định phải
        # giữ 640 để tuyệt đối không sửa/export lại model.
        detector_image_size = os.environ.get("FOUNDATIONPOSE_DETECTOR_IMAGE_SIZE", "640")
        track_iters = os.environ.get("FOUNDATIONPOSE_TRACK_ITERS", "2")
        # Raw 640x480 RGB is about 0.9 MiB/frame and can arrive tens of ms
        # after aligned depth over the robot DDS link. The camera service also
        # publishes a same-source-stamp JPEG stream; live 8 s probes showed
        # substantially lower callback skew for compressed RGB. Keep an
        # environment override for controlled A/B diagnostics.
        rgb_transport = os.environ.get("FOUNDATIONPOSE_RGB_TRANSPORT", "compressed").strip().lower()
        if rgb_transport not in ("raw", "compressed"):
            raise ValueError("FOUNDATIONPOSE_RGB_TRANSPORT must be raw or compressed")
        disable_visualization = os.environ.get(
            "FOUNDATIONPOSE_DISABLE_VISUALIZATION", "1"
        ).strip().lower() not in ("0", "false", "no")
        detector_args = (
            ["--detector-backend", "finetuned-yolo",
             "--detector-model", str(exported_model),
             "--detector-image-size", detector_image_size,
             "--detector-confidence", "0.25"]
            if exported_model.is_file() else
            ["--detector-backend", "yoloe", "--yoloe-profile", "accurate",
             "--yoloe-prompt-mode", "prompt-free"]
        )
        command = [
            str(python), str(script),
            "--service-worker", "--headless",
            "--lifecycle-output", str(self.lifecycle_path),
            "--pose-output", str(self.pose_path),
            "--diagnostic-output", str(self.pipeline_status_path),
            "--visualization-output", str(self.overlay_path),
            "--dds-schema", "ros2",
            "--rgb-transport", rgb_transport,
            "--init-source", "yoloe",
            "--yoloe-device", "0",
            "--yoloe-acquire-timeout", "20",
            "--yoloe-validation-iou", "0.25",
            "--yoloe-reacquire-count", "3",
            "--yoloe-reacquire-distance", "0.20",
            "--pipeline-rate-hz", "10",
            "--tracking-policy", "resilient",
            "--yolo-watchdog-rate-hz", "10",
            "--yolo-degraded-rate-hz", "10",
            "--yolo-reacquire-rate-hz", "10",
            "--yolo-mask-display-max-age", "0.2",
            "--health-fail-count", "3",
            "--health-recover-count", "2",
            "--reacquire-confirm-count", "3",
            "--out-of-view-visible-fraction", "0.10",
            "--min-projected-depth-coverage", "0.20",
            "--max-translation-speed", "1.5",
            "--max-rotation-speed-deg", "360",
            "--mesh", str(self.workspace / "scripts/box.obj"),
            "--mesh-scale", "1.0",
            "--register-iters", "2",
            "--track-iters", track_iters,
            # Keep the best-effort DDS JPEG below the practical UDP fragment
            # threshold. Scale 2 dashboards are typically 130-160 KiB and can
            # lose every sample even while small status messages arrive.
            "--display-scale", "1",
            "--pose-mask-alpha", "0.35",
            "--debug", "0",
        ]
        if disable_visualization:
            # CameraPanel vẽ contour/pose dạng vector từ diagnostic và không
            # dùng JPEG overlay riêng. Bỏ dựng + encode JPEG này giải phóng
            # CPU/I/O ở từng vòng inference; đặt env =0 để bật lại khi debug.
            command.append("--no-visualization")
        command.extend(detector_args)
        command.extend(shlex.split(os.environ.get("FOUNDATIONPOSE_WORKER_EXTRA_ARGS", "")))
        return command

    @staticmethod
    def _read_json(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _child_running(self):
        return self._child is not None and self._child.poll() is None

    def load(self):
        with self._lock:
            self._desired_loaded = True
            if self._child_running():
                return
            for path in (
                self.lifecycle_path,
                self.pipeline_status_path,
                self.pose_path,
                self.overlay_path,
            ):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["YOLO_AUTOINSTALL"] = "false"
            env["NO_ALBUMENTATIONS_UPDATE"] = "1"
            self._last_error = ""
            if not self._pending_start:
                self._pose_not_before = float("inf")
            self._child = subprocess.Popen(
                self._worker_command(), cwd=str(self.workspace), env=env,
                start_new_session=True,
            )

    def _terminate_child(self):
        child = self._child
        if child is None:
            return
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGINT)
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=3)
            except ProcessLookupError:
                pass
        self._child = None

    def unload(self):
        with self._lock:
            self._desired_loaded = False
            self._pending_start = False
            self._terminate_child()
            self._last_error = ""
            self._pose_not_before = float("inf")
            self._reset_waiting = False
            self._reset_seen = False
            self._invalidate_outputs()

    def restart(self):
        with self._lock:
            self._desired_loaded = True
            self._pending_start = False
            self._terminate_child()
            self.load()

    def start_tracking(self):
        with self._lock:
            lifecycle = self._read_json(self.lifecycle_path)
            already_starting = (
                self._child_running() and lifecycle.get("session_state") == "starting"
            )
            if already_starting and self._pose_not_before == float("inf"):
                # Session is live but pose publication is gated shut (a reset
                # that never completed, or a worker that began tracking on its
                # own after a service restart). Re-open the gate instead of
                # treating Start as a no-op: otherwise the dashboard shows
                # running=false forever with no command able to recover it.
                self._pose_not_before = time.time()
                self._reset_waiting = False
                self._reset_seen = False
                return
            if self._pending_start or already_starting:
                return
            self._pending_start = True
            self._desired_loaded = True
            self._pose_not_before = time.time()
            self._reset_waiting = False
            self._reset_seen = False
            self._invalidate_outputs()
            if not self._child_running():
                self.load()

    def stop_tracking(self):
        with self._lock:
            self._pending_start = False
            self._pose_not_before = float("inf")
            self._reset_waiting = False
            self._reset_seen = False
            self._invalidate_outputs()
            if self._child_running():
                os.kill(self._child.pid, signal.SIGHUP)

    def reset_pose(self):
        with self._lock:
            if not self._child_running():
                raise RuntimeError("FoundationPose model worker is not loaded")
            lifecycle = self._read_json(self.lifecycle_path)
            if lifecycle.get("session_state") not in ("starting", "resetting"):
                raise RuntimeError("no active tracking session to reset")
            if lifecycle.get("session_state") == "resetting":
                return
            if (
                self._reset_waiting
                and time.time() - self._reset_requested_at < RESET_WAIT_TIMEOUT_S
            ):
                return
            self._pose_not_before = float("inf")
            self._reset_waiting = True
            self._reset_seen = False
            self._reset_requested_at = time.time()
            self._invalidate_outputs()
            os.kill(self._child.pid, signal.SIGUSR1)

    def _invalidate_outputs(self):
        self._last_pose_signature = None
        self._last_overlay_signature = None
        for path in (self.pipeline_status_path, self.pose_path, self.overlay_path):
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def _model_and_session_state(self):
        lifecycle = self._read_json(self.lifecycle_path)
        diagnostic = self._read_json(self.pipeline_status_path)
        running = self._child_running()
        if not running:
            model_state = "cold" if not self._desired_loaded else "model_fault"
            session_state = "idle"
        else:
            model_state = lifecycle.get("model_state", "loading")
            session_state = lifecycle.get("session_state", "idle")
            if session_state == "starting" and diagnostic:
                session_state = diagnostic.get("state", session_state)
        return lifecycle, diagnostic, model_state, session_state

    def status(self):
        with self._lock:
            lifecycle, diagnostic, model_state, session_state = self._model_and_session_state()
            return {
                "timestamp": time.time(),
                "model_state": model_state,
                "session_state": session_state,
                "worker_pid": self._child.pid if self._child_running() else None,
                "desired_loaded": self._desired_loaded,
                "pending_start": self._pending_start,
                "pose_valid": (
                    bool(diagnostic.get("pose_valid", False))
                    and float(diagnostic.get("timestamp", 0.0)) >= self._pose_not_before
                    and session_state not in ("idle", "warm_idle")
                ),
                "last_command_id": self._last_command_id,
                "last_error": self._last_error or lifecycle.get("error", ""),
                "yolo_confidence": diagnostic.get("yolo_confidence"),
                "yolo_cad_iou": diagnostic.get("yolo_cad_iou"),
                # Detector liveness, published on the status topic so the
                # dashboard can tell "YOLO sees nothing" apart from "pose is
                # gated off" while tracking is down and the pose topic (which
                # carries the full diagnostic) is silent.
                "last_yolo_result": diagnostic.get("last_yolo_result"),
                "yolo_miss_count": diagnostic.get("yolo_miss_count"),
                "tracking_state": diagnostic.get("tracking_state"),
                "state_reason": diagnostic.get("state_reason"),
                "pose_age_ms": diagnostic.get("pose_age_ms"),
                "detector": diagnostic.get("detector"),
                "interface": self.interface,
            }

    def _publish_status(self):
        payload = json.dumps(self.status(), separators=(",", ":"))
        with self._dds_write_lock:
            self.status_publisher.Write(self.StringMessage(data=payload))
        self._last_status_publish = time.monotonic()

    def _publish_pose_if_changed(self):
        try:
            pose_stat = self.pose_path.stat()
            status_stat = self.pipeline_status_path.stat()
            signature = (pose_stat.st_mtime_ns, pose_stat.st_size, status_stat.st_mtime_ns)
        except OSError:
            return
        if signature == self._last_pose_signature:
            return
        self._last_pose_signature = signature
        diagnostic = self._read_json(self.pipeline_status_path)
        if float(diagnostic.get("timestamp", 0.0)) < self._pose_not_before:
            return
        try:
            rows = [
                [float(value) for value in line.split()]
                for line in self.pose_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except (OSError, ValueError):
            return
        payload = {
            "timestamp": diagnostic.get("timestamp", time.time()),
            "frame_id": "camera_color_optical_frame",
            "transform": "camera_T_object",
            "valid": bool(diagnostic.get("pose_valid", False)),
            "matrix": rows,
            "diagnostic": diagnostic,
        }
        with self._dds_write_lock:
            self.pose_publisher.Write(
                self.StringMessage(data=json.dumps(payload, separators=(",", ":")))
            )

    def _publish_overlay_if_changed(self):
        if self.args.no_overlay:
            return
        try:
            stat = self.overlay_path.stat()
            if stat.st_mtime < self._pose_not_before:
                return
            signature = (stat.st_mtime_ns, stat.st_size)
            if signature == self._last_overlay_signature:
                return
            data = self.overlay_path.read_bytes()
        except OSError:
            return
        self._last_overlay_signature = signature
        now_ns = time.time_ns()
        stamp = self.RosTime(sec=now_ns // 1_000_000_000, nanosec=now_ns % 1_000_000_000)
        header = self.Header(stamp=stamp, frame_id="camera_color_optical_frame")
        with self._dds_write_lock:
            self.overlay_publisher.Write(
                self.CompressedImage(header=header, format="jpeg", data=data)
            )

    def execute(self, command, command_id=""):
        command = str(command).strip().lower().replace("-", "_")
        with self._lock:
            self._last_command_id = str(command_id or "")
        if command in ("start", "start_tracking"):
            self.start_tracking()
        elif command in ("stop", "stop_session", "stop_tracking"):
            self.stop_tracking()
        elif command in ("reset", "reset_pose"):
            self.reset_pose()
        elif command == "load":
            self.load()
        elif command == "unload":
            self.unload()
        elif command in ("restart", "restart_worker"):
            self.restart()
        elif command != "status":
            raise ValueError("unknown command: " + command)
        self._publish_status()
        return self.status()

    def _on_dds_command(self, message):
        try:
            request = json.loads(message.data)
            command = str(request.get("command", ""))
            if command.lower() in ("load", "unload", "restart", "restart_worker"):
                raise ValueError("model lifecycle commands are local-CLI only")
            self.execute(command, request.get("command_id", ""))
        except Exception as exc:
            self._last_error = "DDS command rejected: " + str(exc)
            self._publish_status()

    def _socket_loop(self):
        try:
            self.socket_path.unlink()
        except FileNotFoundError:
            pass
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o660)
        server.listen(4)
        server.settimeout(0.5)
        try:
            while not self._stop.is_set():
                try:
                    connection, _ = server.accept()
                except socket.timeout:
                    continue
                with connection:
                    try:
                        raw = connection.recv(8192)
                        request = json.loads(raw.decode("utf-8"))
                        result = self.execute(
                            request.get("command", ""), request.get("command_id", "")
                        )
                        response = {"ok": True, "status": result}
                    except Exception as exc:
                        response = {"ok": False, "error": str(exc), "status": self.status()}
                    connection.sendall((json.dumps(response) + "\n").encode("utf-8"))
        finally:
            server.close()
            try:
                self.socket_path.unlink()
            except FileNotFoundError:
                pass

    def run(self):
        socket_thread = threading.Thread(target=self._socket_loop, daemon=True)
        socket_thread.start()
        if self._desired_loaded:
            self.load()
        self._publish_status()
        try:
            while not self._stop.wait(0.10):
                with self._lock:
                    if self._child is not None and self._child.poll() is not None:
                        code = self._child.returncode
                        self._child = None
                        if self._desired_loaded:
                            self._last_error = "model worker exited with code {}".format(code)
                    lifecycle = self._read_json(self.lifecycle_path)
                    lifecycle_state = lifecycle.get("session_state")
                    if self._reset_waiting and lifecycle_state == "resetting":
                        self._reset_seen = True
                    elif (
                        self._reset_waiting and self._reset_seen
                        and lifecycle_state == "starting"
                    ):
                        self._pose_not_before = float(lifecycle.get("timestamp", time.time()))
                        self._reset_waiting = False
                        self._reset_seen = False
                    elif (
                        self._reset_waiting
                        and time.time() - self._reset_requested_at >= RESET_WAIT_TIMEOUT_S
                    ):
                        # Transition never observed (see RESET_WAIT_TIMEOUT_S).
                        # Re-arm from the moment the reset was asked for rather
                        # than leaving _pose_not_before at inf, which would gate
                        # pose_valid off forever while tracking is healthy.
                        self._pose_not_before = self._reset_requested_at
                        self._reset_waiting = False
                        self._reset_seen = False
                        self._last_error = (
                            "reset timed out waiting for the worker to re-register; "
                            "publishing tracked pose again"
                        )
                    if (
                        self._pending_start and self._child_running()
                        and lifecycle.get("model_state") == "warm"
                        and lifecycle.get("session_state") == "warm_idle"
                    ):
                        os.kill(self._child.pid, signal.SIGUSR2)
                        self._pending_start = False
                self._publish_pose_if_changed()
                self._publish_overlay_if_changed()
                if time.monotonic() - self._last_status_publish >= 0.5:
                    self._publish_status()
        finally:
            self._stop.set()
            with self._lock:
                self._terminate_child()
            self.control_subscriber.Close()
            self.status_publisher.Close()
            self.pose_publisher.Close()
            self.overlay_publisher.Close()
            socket_thread.join(timeout=2)


def main():
    args = arguments()
    supervisor = FoundationPoseSupervisor(args)
    signal.signal(signal.SIGINT, lambda _signum, _frame: supervisor._stop.set())
    signal.signal(signal.SIGTERM, lambda _signum, _frame: supervisor._stop.set())
    supervisor.run()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print("fatal: {}".format(exc), file=__import__("sys").stderr)
        raise SystemExit(2)
