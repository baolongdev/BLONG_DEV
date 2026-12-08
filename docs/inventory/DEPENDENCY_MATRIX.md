# Ma trận dependency

> Cập nhật 2026-12-08 · INV-DEPS · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · CONFIGURATION NOT VERIFIED ở vị trí triển khai mới

| Thành phần | Dependency và nguồn | Nơi cài | Cần chốt trước khi tái triển khai |
| --- | --- | --- | --- |
| ROS 2/Nav2 | ament, rclcpp, tf2, Nav2, Cyclone DDS. [package manifest](../../unitreeg1_ws/src/g1_nav_bringup/package.xml) | Jetson và overlay Humble | RMW, domain, interface, lifecycle, phiên bản plugin C++ |
| Unitree | [unitree_sdk2](https://github.com/unitreerobotics/unitree_sdk2), unitree_sdk2_python, schema [unitree_hg](../../unitreeg1_ws/src/unitree_hg/UPSTREAM.md) và [unitree_api](../../unitreeg1_ws/src/unitree_api/UPSTREAM.md) | LAN robot, backend/overlay | Firmware, kiểu DDS/QoS và quyền nguồn lệnh |
| RealSense | librealsense2, OpenCV và ROS 2. [CMake](../../unitreeg1_ws/src/realsense_rgbd_service/CMakeLists.txt) | Host D435i | USB, profile, quyền thiết bị, camera thay thế |
| Pose 6D | FoundationPose upstream, PyTorch, CUDA, nvdiffrast, trimesh và detector. [ghi chú Jetson](../../unitreeg1_ws/docs/foundationpose_jetson_venv_install.md) | Venv riêng | Revision upstream, extension ABI, weights, mesh, quyền sử dụng |
| Backend | FastAPI, Uvicorn, Cyclone DDS/Python, xử lý ảnh và audio. [requirements](../../web_dashboard/backend/requirements.txt) | Python backend | Xác thực, nguồn ROS, build native, môi trường Opus |
| Frontend | Next 14, React 18, Three.js, React Three Fiber, urdf-loader, XYFlow. [package](../../web_dashboard/frontend/package.json) | Node/frontend | Lockfile và cách phục vụ build theo môi trường |
| Xiaozhi | WebSocket, codec Opus, PocketSphinx tùy luồng, SQLite/Fernet và dịch vụ OTA/STT/LLM/TTS | Backend và máy chủ hội thoại | Profile, quyền token, model wake word, nhà cung cấp STT/LLM/TTS |
| Tay và hút | [Inspire](../../hand_ctrl/docs/02-requirements.md), Unitree DDS, Tasmota và nguồn phụ trợ | Robot và LAN phụ trợ | Bản firmware, dây nối, contact/holding feedback |
| Phụ trợ | [AprilTag](../../apriltag/requirements.txt), browser/OpenCV.js và [camera IP](../../ip-camera-viewer/README.md) | Máy khảo sát | Thiết bị, license, chứng thư theo từng host |

Giá trị cài thực tế trên host có trong [snapshot môi trường](ENVIRONMENT_SNAPSHOT.md). Dependency pin của nguồn bên ngoài xem [manifest tài sản](../19_operation_handover/MODEL_AND_DATA_ASSETS.md).
