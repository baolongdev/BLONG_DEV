# Sơ đồ kiến trúc và tích hợp

> Cập nhật 2026-12-08 · DOC-DIAG · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · mô tả tĩnh

Sơ đồ dùng cấu hình checkout và mối liên hệ qua code. Cạnh điều kiện hoặc nét đứt biểu thị điều kiện cấu hình, phép biến đổi dùng bởi consumer hoặc readiness dữ liệu. Không dùng sơ đồ làm graph live.

## 1. Kiến trúc tổng thể

**CURRENT IMPLEMENTATION.** Đường quan sát và điều khiển chia backend/ROS/DDS. Robot command cần qua authority và guard theo profile.

[Điểm truy xuất](../../../web_dashboard/backend/server.py)

```mermaid
flowchart LR
    Operator --> Dashboard
    Dashboard --> FastAPI
    FastAPI --> ROS2
    FastAPI --> DDS
    ROS2 --> Nav2
    Nav2 --> Guard
    Guard --> G1
    DDS --> G1
    DDS --> FoundationPose
    FastAPI --> Xiaozhi
```

## 2. Phần cứng và máy tính

**CURRENT IMPLEMENTATION.** Jetson điều phối USB camera và LAN robot. Audio và actuator phụ có đường sở hữu riêng.

[Điểm truy xuất](../../../docs/inventory/ENVIRONMENT_SNAPSHOT.md)

```mermaid
flowchart LR
    D435i --> Jetson[Jetson Orin NX]
    Livox --> Robot[Robot and vendor streams]
    Robot --> Jetson
    Jetson --> Browser
    Jetson --> Inspire
    Jetson --> Tasmota
    Robot --- Audio[Robot microphone and speaker]
```

## 3. Graph ROS 2 của profile Nav

**CURRENT IMPLEMENTATION.** Cạnh qua Collision Monitor phụ thuộc launch. Guard vẫn là lớp downstream bắt buộc của profile Nav được mô tả.

[Điểm truy xuất](../../../unitreeg1_ws/src/g1_nav_bringup/launch/robot_nav.launch.py)

```mermaid
flowchart LR
    Odom[dog_odom] --> Body[g1_body_tf]
    Odom --> Adapter[g1_localization_adapter]
    Adapter --> Nav2
    Cloud[g1_cloud_filter] --> Nav2
    Nav2 --> Mux[g1_velocity_mux]
    Mux --> Monitor[Collision Monitor if enabled]
    Mux --> Guard[g1_velocity_guard]
    Monitor --> Guard
    Guard --> Bridge[g1_robot_interface]
```

## 4. DDS và các participant

**CURRENT IMPLEMENTATION.** DDS phải tương thích type và QoS ở mỗi participant. Chỉ publish tên topic không chứng minh consumer nhận.

[Điểm truy xuất](../../../unitreeg1_ws/src/g1_nav_bringup/config/cyclonedds_robot.xml)

```mermaid
flowchart LR
    Vendor[Robot DDS participant] --> LowState
    LowState --> Dashboard
    Vendor --> Livox
    Livox --> CloudFilter
    RealSense --> RGBD[ROS compatible DDS streams]
    RGBD --> Worker[FoundationPose worker]
    Worker --> Supervisor
    Supervisor --> Pose[FoundationPose status and pose]
    Pose --> Dashboard
```

## 5. TF theo cấu hình

**CURRENT IMPLEMENTATION.** Map-to-odom do localization adapter cung cấp theo profile. Cạnh camera optical biểu thị calibration ở consumer, cần kiểm TF deployed riêng.

[Điểm truy xuất](../../../unitreeg1_ws/src/g1_nav_safety/src/body_tf_node.cpp)

```mermaid
flowchart TD
    Map[map] --> Odom[odom]
    Odom --> Base[base_footprint]
    Base --> Body[robot_center]
    Body --> LiDAR[livox_frame]
    Optical[camera_color_optical_frame] --> Object[object pose]
    Body -. Calibration in consumers .-> Optical
```

## 6. Perception data pipeline

**CURRENT IMPLEMENTATION.** CameraInfo và hai stream giữ stamp. Callback đến khác lúc không tự chứng minh source thiếu đồng bộ.

[Điểm truy xuất](../../../unitreeg1_ws/src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp)

```mermaid
flowchart LR
    D435i --> Align[Align depth to color]
    Align --> Images[RGB and aligned depth]
    Align --> Info[CameraInfo]
    Images --> Pair[Pair by source stamps]
    Info --> Pair
    Pair --> Perception
    Images --> Dashboard
```

## 7. Detector đến FoundationPose

**CURRENT IMPLEMENTATION.** Sơ đồ bao quát nhánh detector fine-tuned và fallback YOLOE. Kết quả mask cấp registration và kiểm health.

[Điểm truy xuất](../../../unitreeg1_ws/scripts/foundationpose_dds.py)

```mermaid
flowchart LR
    RGB --> Backend[YOLOE or fine-tuned detector]
    Backend --> Mask
    Mask --> Register
    Depth --> Register
    CameraInfo --> Register
    Mesh --> Register
    Register --> Track[track_one]
    Track --> Health
    Health --> Valid[Pose and status]
```

## 8. FoundationPose đến IK

**CURRENT IMPLEMENTATION.** Validity DDS và camera/body transform phải được kiểm trước target hai tay. Gate model được tách khỏi endpoint accuracy.

[Điểm truy xuất](../../../web_dashboard/backend/drivers/box_grip_ik.py)

```mermaid
flowchart LR
    FP[camera_T_object] --> Convert[Transform to robot]
    Extrinsic --> Convert
    Convert --> Targets[box_grip_targets]
    BoxSize --> Targets
    Targets --> Left[Left solve_arm_ik]
    Targets --> Right[Right solve_arm_ik]
    Left --> Result[Residual and bounded solution]
    Right --> Result
    Result --> Review[Operator checks before applying]
```

## 9. SLAM và navigation

**CURRENT IMPLEMENTATION.** Map pose, cloud và costmap được nhập ở nhiều nhịp. Đồng nhất frame và profile trước khi so kết quả.

[Điểm truy xuất](../../../unitreeg1_ws/src/g1_nav_bringup/config/nav2.yaml)

```mermaid
flowchart LR
    VendorSLAM --> Adapter[g1_localization_adapter]
    Adapter --> NavPose[Map pose and odom]
    NavPose --> Smac[Smac State Lattice]
    Map --> Costmaps
    CloudFilter --> Costmaps
    Costmaps --> Smac
    Costmaps --> MPPI[MPPI Omni]
    Smac --> MPPI
    MPPI --> Smoother
    Smoother --> Mux
    Mux --> Guard
```

## 10. State machine thùng carton

**PARTIALLY IMPLEMENTED.** Bước operator xác nhận giữ, đặt và thả trong workflow đánh dấu phần còn cần nghiệm thu vật lý.

[Điểm truy xuất](../../../docs/10_box_handling/BOX_HANDLING_WORKFLOW.md)

Xem state machine và sequence trong tài liệu workflow, có ghi rõ những cổng cần operator và phần chưa kiểm chứng.

## 11. Frontend và backend

**CURRENT IMPLEMENTATION.** HTTP session và media có hợp đồng auth khác nhau. Ghi error ở đúng biên trước kết luận robot disconnected.

[Điểm truy xuất](../../../web_dashboard/backend/server.py)

```mermaid
sequenceDiagram
    participant UI as Next.js dashboard
    participant API as FastAPI
    participant Drivers
    participant Bus as ROS 2 and DDS
    UI->>API: HTTP session and state request
    API->>Drivers: read authorized state or dispatch operation
    Drivers->>Bus: read or command as allowed
    Bus-->>Drivers: data or result
    Drivers-->>API: normalized response
    API-->>UI: JSON or authorized media stream
```

## 12. Runner kịch bản

**CURRENT IMPLEMENTATION.** Các block dispatch theo graph đã validate và có giới hạn. Stop ack và thread terminal là hai dấu.

[Điểm truy xuất](../../../web_dashboard/backend/drivers/script_runner.py)

```mermaid
flowchart TD
    Graph --> Validate[Validate nodes edges and controls]
    Validate --> Decision{Valid graph}
    Decision -->|yes| Dispatch[Run current block]
    Decision -->|no| Reject
    Dispatch --> Driver
    Driver --> Result{Success and not cancelled}
    Result -->|yes| Next[Select next edge or finish]
    Result -->|no| Stop[Report fault or cancel]
    Next --> Dispatch
```

## 13. Voice interaction

**CURRENT IMPLEMENTATION.** Voice browser và robot có input/output khác nhau. Forward audio rate nằm trong hello của phiên.

[Điểm truy xuất](../../../web_dashboard/backend/xiaozhi/connection_manager.py)

```mermaid
sequenceDiagram
    participant User
    participant Input as Browser or G1 microphone
    participant Client as ConnectionManager
    participant Server as Xiaozhi server
    participant Output as Browser or G1 speaker
    User->>Input: wake or authorized conversation input
    Input->>Client: PCM
    Client->>Server: Opus audio
    Server->>Server: STT then LLM then TTS
    Server-->>Client: control events and Opus
    Client-->>Output: decoded PCM
    Output-->>User: playback
```

## 14. MCP và telemetry

**CURRENT IMPLEMENTATION.** Lookup local và telemetry read cache chịu allowlist, freshness, giới hạn payload và session check.

[Điểm truy xuất](../../../web_dashboard/backend/xiaozhi/mcp/dispatcher.py)

```mermaid
flowchart LR
    Server[Xiaozhi upstream] --> Session[ConnectionManager]
    Session --> Dispatcher
    Dispatcher --> Policy[Profile allowlist and session]
    Policy --> Registry
    Registry --> Cache[Telemetry and status cache]
    Registry --> Knowledge[Heineken Markdown search]
    Cache --> Reply[JSON RPC result]
    Knowledge --> Reply
    Reply --> Server
```

## 15. Startup dependencies

**CURRENT IMPLEMENTATION.** Ordering từ unit template là mốc startup. Readiness dựa status, dữ liệu và consumer, không chỉ service active.

[Điểm truy xuất](../../../docs/03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md)

```mermaid
flowchart LR
    Network[network-online target] --> RealSense[realsense-rgbd.service]
    Network --> Nav[g1-nav-controller.service]
    RealSense --> Foundation[foundationpose.service]
    Foundation --> Align[g1-box-alignment.service]
    Nav --> Align
    ROS[ROS overlay and RMW] --> Nav
    Model[Assets and venv] --> Foundation
    Nav -. Data readiness .-> Backend
    Foundation -. Pose readiness .-> Backend
    Backend --> UI
```

## 16. Lỗi và an toàn

**CURRENT IMPLEMENTATION.** Watchdog và latch giúp fail-closed ở biên phần mềm. Dừng cơ khí kiểm bằng phương pháp được duyệt riêng.

[Điểm truy xuất](../../../docs/15_safety_reliability/SAFETY_ARCHITECTURE.md)

```mermaid
flowchart TD
    Session[Authorized operator] --> Owner{Ownership and goal ready}
    Owner -->|no| Reject[Reject or hold]
    Owner -->|yes| Mux
    Mux --> Guard{Fresh command and health}
    Guard -->|no| Zero[Suppress velocity or publish zero]
    Guard -->|yes| Bridge[g1_robot_interface]
    Bridge --> FSM{Valid FSM and ownership}
    FSM -->|yes| RPC[Unitree Sport RPC]
    FSM -->|no| Zero
    RPC --> Monitor[Result and freshness]
    Monitor --> Zero
```

## Sơ đồ V2 theo module

[Sơ đồ kỹ thuật V2](ENGINEERING_SEQUENCES.md) mở rộng alignment RGB-D, supervisor và validity, từng bước giải IK, cloud/footprint, queue thoại, nhánh hủy và visual servoing dự kiến. [Workflow A–H](../../01_system_architecture/END_TO_END_WORKFLOWS.md) nêu schema, authority và điểm failure của từng sơ đồ. Các graph gốc phân biệt cạnh điều kiện thuộc launch với kết nối bắt buộc trong từng profile.
