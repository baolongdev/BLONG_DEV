#!/usr/bin/env python3
"""
RealSense D435i WebSocket streaming server.
Captures RGB frames from D435i and streams them to browser via WebSocket.

Usage:
    python3 scripts/realsense-server.py [--port 8765] [--width 1280] [--height 720] [--fps 30]
"""
import argparse
import json
import sys
import threading
import time

import cv2
import numpy as np

try:
    import pyrealsense2 as rs
except ImportError:
    print("[ERROR] pyrealsense2 not installed. Run: pip3 install pyrealsense2")
    sys.exit(1)

try:
    from websocket_server import WebsocketServer
except ImportError:
    print("[INFO] websocket-server not found, installing...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "websocket-server"])
    from websocket_server import WebsocketServer


class RealSenseServer:
    def __init__(self, host="0.0.0.0", port=8765, width=1280, height=720, fps=30):
        self.host = host
        self.port = port
        self.width = width
        self.height = height
        self.fps = fps
        self.pipeline = None
        self.running = False
        self.clients = set()

    def _init_realsense(self):
        """Initialize RealSense pipeline with RGB stream."""
        self.pipeline = rs.pipeline()
        config = rs.config()

        # Enable RGB stream
        config.enable_stream(rs.stream.color, self.width, self.height, rs.format.rgb8, self.fps)

        # Start pipeline
        profile = self.pipeline.start(config)

        # Get RGB intrinsics for calibration data
        rgb_profile = profile.get_stream(rs.stream.color)
        self.intrinsics = rgb_profile.as_video_stream_profile().get_intrinsics()

        print(f"[realsense] RGB stream started: {self.width}x{self.height}@{self.fps}fps")
        print(f"[realsense] FOV: {np.degrees(self.intrinsics.fx)} deg (fx)")
        print(f"[realsense] Intrinsics: fx={self.intrinsics.fx:.1f} fy={self.intrinsics.fy:.1f} "
              f"cx={self.intrinsics.ppx:.1f} cy={self.intrinsics.ppy:.1f}")
        print(f"[realsense] Distortion: {self.intrinsics.coeffs}")

        return True

    def _capture_frame(self):
        """Capture a single RGB frame from the D435i."""
        if not self.pipeline:
            return None

        frames = self.pipeline.wait_for_frames()
        color_frame = frames.get_color_frame()
        if not color_frame:
            return None

        # Convert to numpy array (RGB)
        rgb = np.asanyarray(color_frame.get_data())

        # Encode as JPEG for efficient WebSocket transfer
        # D435i RGB is RGB, but OpenCV expects BGR for imencode
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        _, jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 80])

        return jpeg.tobytes()

    def _get_calibration(self):
        """Return camera calibration data as JSON."""
        intr = self.intrinsics
        return {
            "width": intr.width,
            "height": intr.height,
            "fx": intr.fx,
            "fy": intr.fy,
            "cx": intr.ppx,
            "cy": intr.ppy,
            "fovX": float(np.degrees(2 * np.arctan(intr.width / (2 * intr.fx)))),
            "fovY": float(np.degrees(2 * np.arctan(intr.height / (2 * intr.fy)))),
            "distCoeffs": list(intr.coeffs),
            "model": str(intr.model),
        }

    def _broadcast_loop(self):
        """Main loop: capture and broadcast frames to all connected clients."""
        interval = 1.0 / self.fps
        while self.running:
            t0 = time.time()

            jpeg = self._capture_frame()
            if jpeg is None:
                time.sleep(0.01)
                continue

            for client_id in list(self.clients):
                try:
                    self.server.send_message(client_id, jpeg)
                except Exception:
                    self.clients.discard(client_id)

            elapsed = time.time() - t0
            sleep_time = interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    def _on_connect(self, client, server):
        """Handle new WebSocket client connection."""
        client_id = client["id"]
        self.clients.add(client_id)
        print(f"[ws] Client connected: {client_id} (total: {len(self.clients)})")

        # Send calibration data
        calib_msg = json.dumps({
            "type": "calibration",
            "calib": self._get_calibration(),
        })
        server.send_message(client_id, calib_msg)

    def _on_disconnect(self, client, server):
        """Handle WebSocket client disconnection."""
        client_id = client["id"]
        self.clients.discard(client_id)
        print(f"[ws] Client disconnected: {client_id} (total: {len(self.clients)})")

    def _on_message(self, client, server, message):
        """Handle messages from browser clients."""
        try:
            data = json.loads(message)
            msg_type = data.get("type", "")

            if msg_type == "ping":
                server.send_message(client["id"], json.dumps({"type": "pong"}))
            elif msg_type == "get_calibration":
                calib_msg = json.dumps({
                    "type": "calibration",
                    "calib": self._get_calibration(),
                })
                server.send_message(client["id"], calib_msg)
        except (json.JSONDecodeError, KeyError):
            pass

    def start(self):
        """Start the RealSense server."""
        print("[realsense] Initializing D435i...")
        if not self._init_realsense():
            print("[ERROR] Failed to initialize RealSense")
            return

        print(f"[ws] Starting WebSocket server on {self.host}:{self.port}")
        self.server = WebsocketServer(host=self.host, port=self.port)
        self.server.set_fn_new_client(self._on_connect)
        self.server.set_fn_client_left(self._on_disconnect)
        self.server.set_fn_message_received(self._on_message)

        self.running = True

        # Start broadcast in a separate thread
        self.broadcast_thread = threading.Thread(target=self._broadcast_loop, daemon=True)
        self.broadcast_thread.start()

        print(f"[realsense] Ready! Connect from browser to ws://{self.host}:{self.port}")
        print(f"[realsense] D435i intrinsics: fx={self.intrinsics.fx:.1f} fy={self.intrinsics.fy:.1f}")
        print("[realsense] Press Ctrl+C to stop.")

        # Run WebSocket server (blocking)
        try:
            self.server.run_forever()
        except KeyboardInterrupt:
            self.stop()

    def stop(self):
        """Stop the server and release resources."""
        self.running = False
        if self.pipeline:
            self.pipeline.stop()
        print("[realsense] Stopped.")


def main():
    parser = argparse.ArgumentParser(description="RealSense D435i WebSocket server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="WebSocket port (default: 8765)")
    parser.add_argument("--width", type=int, default=1280, help="RGB width (default: 1280)")
    parser.add_argument("--height", type=int, default=720, help="RGB height (default: 720)")
    parser.add_argument("--fps", type=int, default=30, help="Target FPS (default: 30)")
    args = parser.parse_args()

    server = RealSenseServer(
        host=args.host,
        port=args.port,
        width=args.width,
        height=args.height,
        fps=args.fps,
    )
    server.start()


if __name__ == "__main__":
    main()
