# Camera Viewer (Jetson Orin NX)

Web app xem camera **trên thiết bị** (RealSense D435i) — **React + Next.js + shadcn/ui** (frontend) và **Express** (backend), chạy trực tiếp trên **NVIDIA Orin NX (Ubuntu 20.04, JetPack)**.

```
ip-camera-viewer/
├── frontend/                  # Next.js App Router + Tailwind v4 + shadcn/ui (port 3000)
│   ├── app/                   # layout, page, globals.css (theme shadcn)
│   ├── components/            # CameraViewer, DeviceInfo
│   │   └── ui/                # shadcn components (button, card, select, badge…)
│   └── lib/                   # api client, utils (cn)
├── backend/                   # Express API + V4L2 stream (port 5050)
│   └── src/
│       ├── index.js           # bootstrap + graceful shutdown
│       ├── config.js          # env config
│       ├── middleware.js      # logger, 404, error handler tập trung
│       ├── routes/api.js      # tất cả routes
│       └── services/
│           └── localDevice.js # khảo sát phần cứng + stream V4L2
├── package.json               # scripts chạy cả 2
└── README.md
```

## Tính năng

- **Xem đồng thời 3 kênh của RealSense D435i**: RGB + Depth (jet colormap) + IR
- **AprilTag trên RGB (`/dev/video4`)**: detect realtime, vẽ **box 4 góc + trục XYZ + nhãn ID** (Python OpenCV + package `../apriltag`)
- **Nhóm camera theo thiết bị vật lý** (sysfs USB parent) — chọn D435i hiện 3 khung, camera khác hiện đúng số kênh nó hỗ trợ
- Depth Z16: pipeline `v4l2-ctl → Node colorize (jet LUT) → GStreamer jpegenc`
- **Khảo sát thiết bị**: OS, model, camera (phân loại rgb/depth/ir theo pixel format), IMU (gyro/accel), serial (lidar), USB, mạng
- UI minimal với **shadcn/ui** (Tailwind v4, lucide icons), responsive

## Cài đặt & chạy

```bash
cd ip-camera-viewer
npm run install:all
npm run dev            # backend :5050 + frontend :3000
```

Mở trình duyệt: **http://localhost:3000** (hoặc IP LAN/Tailscale của Jetson)

> Stream dùng GStreamer (có sẵn trên Jetson). Nếu không có, cài ffmpeg: `sudo apt install ffmpeg`

## API backend

| Method | Path | Mô tả |
|--------|------|--------|
| GET | `/api/health` | Health check |
| GET | `/api/system` | Thông tin thiết bị: OS, camera, IMU, serial, USB, mạng |
| GET | `/api/devices` | Danh sách node V4L2 (`/dev/video*`) kèm loại |
| GET | `/api/cameras` | Camera nhóm theo thiết bị vật lý (D435i = 1 nhóm 3 stream) |
| GET | `/api/local/stream` | Stream MJPEG (`?device=/dev/video0..N&width=&height=&fps=&apriltag=1`) — RGB mặc định `apriltag=1` (box + XYZ) |
| GET | `/api/local/snapshot` | Một frame JPEG (RGB/IR) |

## Phần cứng đã khảo sát (thiết bị này)

| Thành phần | Kết quả |
|---|---|
| Model | NVIDIA Orin NX Developer Kit (Ubuntu 20.04, kernel 5.10 tegra) |
| Depth camera | Intel RealSense D435i — `/dev/video0-3` (Depth/IR), `/dev/video4-5` (RGB) |
| Serial / Lidar | `/dev/ttyUSB0-3` (FTDI FT4232H quad UART), `/dev/ttyTHS0/3/4` (UART Jetson) |
| Mạng | eth1 `192.168.123.164` · wlan0 · tailscale0 `100.89.134.15` |
| Encoder | GStreamer có sẵn (jpegenc, nvjpegenc HW) |

- D435i = 2 camera IR (stereo, đo depth) + 1 RGB + IMU (gyro_3d/accel_3d qua IIO). Node V4L2: `video0`=Depth Z16, `video2`=IR GREY, `video4`=RGB YUYV (video1/3/5 là metadata).
- **Ràng buộc RealSense**: IR phải mở stream TRƯỚC depth (chung sensor stereo) — frontend start theo đợt: IR+RGB trước, depth sau 1.5s.
- Depth hiển thị bằng jet colormap (đen = không có dữ liệu, đỏ→xanh = gần→xa, max mặc định 5m — chỉnh `LOCAL_DEPTH_MAX_MM`).
- Lidar qua serial (`/dev/ttyUSB*`) hoặc UDP — danh sách cổng có trong `/api/system`.

## Cấu hình (backend/.env)

```bash
PORT=5050
LOCAL_VIDEO_DEVICE=/dev/video4   # camera mặc định
LOCAL_VIDEO_WIDTH=1280
LOCAL_VIDEO_HEIGHT=720
LOCAL_VIDEO_FPS=15
LOCAL_JPEG_QUALITY=80

# AprilTag overlay trên RGB (box + trục XYZ)
APRILTAG_OVERLAY=1               # 0 = tắt, dùng GStreamer thuần
# APRILTAG_PYTHON=python3
# APRILTAG_ROOT=../apriltag      # package detect (markers.yaml, family tag36h11)
# APRILTAG_AXIS_M=0.05
```

**AprilTag:** in marker từ `../apriltag/print/`, dán vào vật thể, đưa vào khung RGB. Tắt overlay: `?apriltag=0` hoặc `APRILTAG_OVERLAY=0`.

## Production

```bash
npm run build
npm start
```

## Tech

- Frontend: Next.js 15, React 19, TypeScript, Tailwind CSS v4, shadcn/ui, lucide-react
- Backend: Node.js 20, Express — tách routes/services/middleware, error handler tập trung, graceful shutdown
- Proxy rewrite: `/api/*` → backend `5050`
