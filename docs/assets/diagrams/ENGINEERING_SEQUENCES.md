# Sơ đồ kỹ thuật theo biên biến đổi và lỗi

> Cập nhật 2026-12-08 · DOC-DIAG-V2 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · Phân tích tĩnh và bằng chứng lịch sử

## Camera và calibration reference

**CURRENT IMPLEMENTATION · riêng holdout chưa duyệt.** Phép đổi camera–body là input tại consumer và không phải kết quả khoá cứng của align RGB/depth. Reference ngoài được giữ riêng để đo độ lệch theo setup.

```mermaid
flowchart LR
    Depth --> Deproject[Depth intrinsics]
    Deproject --> Color[Depth to color calibration]
    Color --> Aligned[Aligned depth and color K]
    Aligned --> Pose[Object pose in optical frame]
    Pose --> Robot[Box pose in robot frame]
    Calibration[Camera to body calibration] --> Robot
    Survey[Independent survey] --> Holdout[Holdout error]
    Robot --> Holdout
```

## Supervisor và validity gate

**CURRENT IMPLEMENTATION.** RGB-D được ghép loại bỏ mẫu cũ. Supervisor phát validity với ma trận và diagnostic; downstream phải kiểm từng trường qua reset.

```mermaid
flowchart LR
    Frames --> Pair[Exact source stamp pair]
    Pair --> Register[Register with fresh mask]
    Register --> Track[Track using prior]
    Track --> Health{Geometry and detector health}
    Health -->|valid| Files[Pose file and diagnostic]
    Health -->|degraded or lost| Retry[Reacquire or report invalid]
    Retry --> Register
    Files --> Supervisor
    Supervisor --> DDS[Matrix and valid in DDS JSON]
```

## Giải IK và đối chiếu hai đầu tay

**CURRENT IMPLEMENTATION · đo physical endpoint là bước bổ sung.** Residual numerical và physical palm gap phải lưu riêng. Hai solver paths sử dụng source/mode khác và đều yêu cầu các gate trước apply.

```mermaid
flowchart LR
    CameraPose --> Targets[Carton and two palm targets]
    Targets --> FK[Forward kinematics per arm]
    FK --> Jacobian[Numerical Jacobian]
    Jacobian --> DLS[Damped least squares and clamp]
    DLS --> Gate[Residual and joint limits]
    Gate --> Preview
    Gate --> Apply[Authorized driver apply]
    Apply -. Measurement scheduled separately .-> Palm[Independent palm measurement]
```

## Map đến footprint và profile

**CURRENT IMPLEMENTATION · clearance dưới tải cần đo.** Map, costmap và filtered cloud nhận dữ liệu khác nhau. Footprint phải được xác nhận ở cả bên sử dụng cloud và local/global costmaps.

```mermaid
flowchart LR
    VendorSLAM --> Adapter
    Adapter --> TF[Map to odom]
    TF --> Nav2
    RawCloud --> Filter
    Footprint --> Filter
    Footprint --> Global[Global costmap]
    Footprint --> Local[Local costmap]
    Filter --> Global
    Filter --> Local
    Global --> Nav2
    Local --> Nav2
```

## Audio buffer và wake

**CURRENT IMPLEMENTATION.** Luồng audio robot và browser được cấp theo mode và owner. Drain phối hợp kết thúc lượt phát với rearm của mic.

```mermaid
flowchart LR
    Mic --> Encode[PCM to Opus]
    Encode --> WS[Profile WebSocket]
    WS --> Decode[Opus to PCM]
    Decode --> Queue[Bounded playback queue]
    Queue --> Output[Browser or robot speaker]
    Output --> Drain
    Drain --> Rearm[Generation checked rearm]
    Rearm --> Mic
```

## Quy trình pause, lỗi và báo trạng thái

**CURRENT IMPLEMENTATION · tác vụ vật lý còn PARTIALLY IMPLEMENTED.** Stop ở runner đặt event và yêu cầu downstream cancel. Trạng thái software thread và dừng robot được xác nhận độc lập.

```mermaid
stateDiagram-v2
    [*] --> Validating
    Validating --> Running : graph accepted
    Validating --> Rejected : validation failed
    Running --> Stopping : event set
    Running --> Failed : driver failure
    Stopping --> Stopping : worker still running
    Stopping --> Finished : worker exited
    Running --> Finished : graph terminal
    Finished --> [*]
    Rejected --> [*]
    Failed --> [*]
```

## Thử nghiệm visual servoing

**PROPOSED ARCHITECTURE.** Dùng phép so correction trên capture và bản đo độc lập. Chỉ đưa vào đường hardware sau khi nghiệm thu offline và xác nhận guard/ownership.

```mermaid
flowchart LR
    Captures --> Pose[Fresh pose and uncertainty]
    Pose --> Controller[Candidate bounded visual correction]
    Controller --> Offline[Offline trajectory evaluation]
    Reference[Independent reference] --> Offline
    Offline --> Review[Safety and approval review]
    Review -. Proposed phase only .-> Attended[Supervised hardware trial]
```

[Workflow A–H](../../01_system_architecture/END_TO_END_WORKFLOWS.md) · [Source locator](../../inventory/EVIDENCE_INDEX.md) · [Sơ đồ gốc](README.md).
