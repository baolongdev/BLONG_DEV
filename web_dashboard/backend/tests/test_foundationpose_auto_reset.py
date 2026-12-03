"""Kiểm tra nhanh logic watchdog auto-reset của drivers/foundationpose_dds.py.

Chạy trực tiếp (không cần pytest): python3 backend/tests/test_foundationpose_auto_reset.py
Mock _lock/_status/_pose + intrinsics để gọi _pose_yolo_divergence() và mô phỏng
vòng _auto_reset_loop() với time.sleep đã vá.
"""
import os
import sys
import time
import threading
from unittest import mock

sys.path.insert(0, "backend")

with mock.patch.dict(os.environ, {"FOUNDATIONPOSE_AUTO_RESET": "1"}):
    from drivers import foundationpose_dds as fp

MATRIX_OK = [[1, 0, 0, 0.20], [0, 1, 0, 0.02], [0, 0, 1, 0.80], [0, 0, 0, 1]]
# fx=600, cx=424: u = 600*0.20/0.80 + 424 = 574; tâm YOLO (424,240)
# → dist = hypot(150, 15)/848 ≈ 17.8% > ngưỡng 12%.
BBOX_CENTER = [0.45, 0.40, 0.55, 0.60]   # tâm (0.5, 0.5)*848x480 = (424, 240)
CAM = (600.0, 600.0, 424.0, 240.0, 848, 480)


def set_state(pose_valid=True, valid=True, state="tracking", conf=0.9, bbox=BBOX_CENTER):
    now = time.monotonic()
    fp._status = {"pose_valid": pose_valid}
    fp._status_ts = now
    fp._pose = {
        "valid": valid,
        "matrix": MATRIX_OK,
        "diagnostic": {
            "tracking_state": state,
            "yolo_confidence": conf,
            "yolo_bbox_norm": bbox,
        },
    }
    fp._pose_ts = now


def reset_caches():
    fp._status = None
    fp._pose = None
    fp._status_ts = 0.0
    fp._pose_ts = 0.0


def main():
    fails = []
    def check(name, cond):
        print(("PASS" if cond else "FAIL"), name)
        if not cond:
            fails.append(name)

    with mock.patch.object(fp, "_camera_intrinsics", return_value=CAM), \
         mock.patch.object(fp.time, "sleep", lambda *_: None):
        # 1. tracking + lệch lớn → divergence > ngưỡng 12%
        set_state()
        div = fp._pose_yolo_divergence()
        check("lệch lớn được đo (> 0.12)", div is not None and div > 0.12)

        # 2. thùng KHÔNG di chuyển (bbox khớp chiếu pose) → divergence nhỏ
        u_fp = 600 * 0.10 / 0.80 + 424
        v_fp = 600 * 0.02 / 0.80 + 240
        bbox_fit = [(u_fp - 60) / 848, (v_fp - 50) / 480, (u_fp + 60) / 848, (v_fp + 50) / 480]
        set_state(bbox=bbox_fit)
        div2 = fp._pose_yolo_divergence()
        check("khớp nhau → divergence nhỏ (< 0.12)", div2 is not None and div2 < 0.12)

        # 3. pipeline đang tự phục hồi → bỏ qua
        set_state(state="reacquiring")
        check("reacquiring → None", fp._pose_yolo_divergence() is None)

        # 4. tin cậy YOLO thấp → bỏ qua
        set_state(conf=0.3)
        check("conf thấp → None", fp._pose_yolo_divergence() is None)

        # 5. pose cũ quá 2s → bỏ qua
        set_state()
        fp._pose_ts -= 5.0
        check("pose stale → None", fp._pose_yolo_divergence() is None)

        # 6. không đủ bbox → bỏ qua
        set_state(bbox=None)
        check("thiếu bbox → None", fp._pose_yolo_divergence() is None)

        # 7. vòng lặp: đủ nhịp liên tiếp thì gửi đúng 1 lệnh reset rồi cooldown
        set_state()  # trạng thái lệch lớn
        sent = []
        with mock.patch.object(fp, "send_command", side_effect=lambda c: sent.append(c)):
            t = threading.Thread(target=fp._auto_reset_loop, daemon=True)
            t.start()
            deadline = time.time() + 10
            while not sent and time.time() < deadline:
                time.sleep(0.05)
            time.sleep((fp.AUTO_RESET_COOLDOWN_S + 1) * 0.02)
            # cooldown thật là 8s — trong test chỉ chờ thêm chút rồi đếm
        check("đã gửi reset sau đủ nhịp", sent == ["reset"])
        check("đếm auto_reset_count tăng", fp._auto_reset_count >= 1)
        t.join(timeout=0.1)

    # dọn thread daemon (vòng while True vẫn chạy — tiến trình test kết thúc là xong)
    print("KẾT QUẢ:", "ĐẠT" if not fails else f"TRƯỢT {fails}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
