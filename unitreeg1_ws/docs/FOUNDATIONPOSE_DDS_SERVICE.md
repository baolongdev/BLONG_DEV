# FoundationPose warm-model DDS service

## Purpose

`foundationpose.service` separates the dashboard from the CUDA inference
process. The dashboard no longer imports FoundationPose, launches the tracking
script, reads its files, or sends Unix signals.

The service consists of two processes:

```text
foundationpose_service.py       lightweight supervisor; always available
  └── foundationpose_dds.py     replaceable CUDA worker
```

The supervisor owns DDS commands and results. The worker owns YOLOE,
FoundationPose, Warp, nvdiffrast, and their CUDA context. Stopping a tracking
session keeps the worker warm. Unloading terminates the worker and reliably
returns its CUDA memory while leaving the supervisor available.

## Lifecycle

| Model state | Session state | Models in GPU memory | Camera subscribed |
|---|---|---:|---:|
| `cold` | `idle` | no | no |
| `loading` | `idle` | loading | no |
| `warm` | `warm_idle` | yes | no |
| `warm` | `starting` / `tracking` | yes | yes |
| `warm` | `paused_no_yolo` | yes | yes |
| `model_fault` | `idle` | unknown/absent | no |

The default boot state is `warm_idle`. No RGB-D subscriber exists in that
state, so the subscriber-aware RealSense service can stop alignment and frame
publication. Dashboard **Start** creates the subscriptions and begins YOLOE
acquisition. Dashboard **Stop** closes them but retains both models.

If Start is received while `cold`, the supervisor loads the worker first and
then starts tracking automatically.

## Install or update the systemd unit

```bash
cd /home/unitree/unitreeg1_ws

sudo install -m 0644 \
  systemd/foundationpose.service \
  /etc/systemd/system/foundationpose.service

sudo systemctl daemon-reload
sudo systemctl enable --now foundationpose.service
```

After updating Python files, restart the service:

```bash
sudo systemctl restart foundationpose.service
```

Inspect it with:

```bash
systemctl status foundationpose.service --no-pager
journalctl -u foundationpose.service -f
```

The unit runs the supervisor with the FoundationPose Python 3.8 virtual
environment. The worker uses this tested configuration:

```text
RGB transport              raw
YOLOE profile              accurate
YOLOE mode                 prompt-free
pipeline rate              3 Hz
mesh                       scripts/box.obj
mesh scale                 1.0
registration iterations    2
tracking iterations        4
pose-mask alpha            0.35
```

Override worker arguments without editing Python by creating
`/etc/default/foundationpose`. Later duplicate arguments win:

```bash
sudoedit /etc/default/foundationpose
```

Example:

```bash
FOUNDATIONPOSE_WORKER_EXTRA_ARGS="--track-iters 3 --pipeline-rate-hz 2"
```

Then restart the service.

## Local lifecycle CLI

Run commands from the workspace:

```bash
cd /home/unitree/unitreeg1_ws

.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py status
.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py start
.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py reset
.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py stop
```

Model-memory administration is intentionally local-only:

```bash
# Load both models and remain warm/idle.
.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py load

# Terminate the CUDA worker and release its model/context memory.
.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py unload

# Replace a failed or unhealthy worker and load clean models.
.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py restart-worker
```

The administrative socket is `/run/foundationpose/control.sock`, mode `0660`,
inside a systemd `RuntimeDirectory` owned by `unitree`. `load`, `unload`, and
`restart-worker` are rejected on the DDS control topic.

An unload is stronger than `del model; torch.cuda.empty_cache()`: terminating
the worker also destroys native CUDA allocations retained by Warp,
nvdiffrast, PyTorch, and loaded extensions.

## Standalone DDS inspection window

The viewer is independent of the dashboard and does not load YOLOE,
FoundationPose, or access the RealSense device. It subscribes to the service's
status, pose, and annotated-JPEG topics directly:

```bash
cd /home/unitree/unitreeg1_ws

.venvs/foundationpose-jp5/bin/python \
  scripts/foundationpose_dds_viewer.py
```

Keyboard controls:

| Key | Action |
|---|---|
| `T` | Start tracking; a cold service automatically loads first |
| `R` | Reset/re-register the active pose |
| `X` | Stop tracking but retain warm models |
| `S` | Save the current annotated window |
| `Q` or Escape | Close only the viewer |

The default screenshot is
`inspection/foundationpose_dds_view.jpg`. Closing the viewer does not stop the
FoundationPose service or tracking session.

## DDS contract for the dashboard

All names below are DDS wire topic names, including the ROS 2 `rt/` prefix.

| Topic | ROS 2 wire type | Direction | Contents |
|---|---|---|---|
| `rt/foundationpose/control` | `std_msgs/msg/String` | dashboard → service | JSON command |
| `rt/foundationpose/status` | `std_msgs/msg/String` | service → dashboard | JSON heartbeat/status |
| `rt/foundationpose/pose` | `std_msgs/msg/String` | service → dashboard | JSON pose and diagnostics |
| `rt/foundationpose/overlay/compressed` | `sensor_msgs/msg/CompressedImage` | service → dashboard | annotated JPEG |

The status heartbeat is published at 2 Hz and immediately after a command.

### Control message

```json
{
  "command": "start",
  "command_id": "dashboard-1723456789-1"
}
```

Dashboard commands are:

| Button | Command |
|---|---|
| Start | `start` |
| Reset pose | `reset` |
| Stop | `stop` |
| Refresh status | `status` |

Use a unique `command_id`. Wait until `status.last_command_id` matches it. If
no acknowledgement arrives, retry the same id; commands are state-oriented,
so repeated Start or Stop should not create another worker.

### Status message

```json
{
  "timestamp": 1787050158.35,
  "model_state": "warm",
  "session_state": "tracking",
  "worker_pid": 50986,
  "desired_loaded": true,
  "pending_start": false,
  "pose_valid": true,
  "last_command_id": "dashboard-1723456789-1",
  "last_error": "",
  "yolo_confidence": 0.95,
  "yolo_cad_iou": 0.82,
  "interface": "eth1"
}
```

Treat status as unavailable when its timestamp is more than two seconds old.
Show the pose only while `pose_valid` is true and status is fresh.

### Pose message

The String payload contains:

```json
{
  "timestamp": 1787050158.35,
  "frame_id": "camera_color_optical_frame",
  "transform": "camera_T_object",
  "valid": true,
  "matrix": [
    [1.0, 0.0, 0.0, 0.12],
    [0.0, 1.0, 0.0, -0.08],
    [0.0, 0.0, 1.0, 0.94],
    [0.0, 0.0, 0.0, 1.0]
  ],
  "diagnostic": {}
}
```

`matrix` is `camera_T_object`: object mesh coordinates transformed into the
RealSense color optical frame (`+X` right, `+Y` down, `+Z` forward).

The dashboard should require both `pose.valid` and the latest
`status.pose_valid`. Stop, Reset, Start, and Unload establish a freshness
barrier in the supervisor so pose or JPEG files from a previous session are
not republished.

## Dashboard backend changes

Remove the embedded FoundationPose model/runtime and subprocess launcher from
the dashboard backend. In their place:

1. Create one DDS publisher for `rt/foundationpose/control`.
2. Create subscribers for status, pose, and compressed overlay.
3. Start/Reset/Stop API handlers publish commands and wait for matching
   `last_command_id` acknowledgements.
4. Cache only the latest status, valid pose, and JPEG; use queue depth 1 for
   pose/overlay data.
5. Invalidate the displayed pose immediately when Start, Reset, or Stop is
   clicked. Restore it only after a fresh valid pose message arrives.
6. Never open the RealSense device, import Torch/YOLOE/FoundationPose, read the
   worker's files, or send signals from the dashboard.
7. Do not expose load/unload/restart-worker in the normal UI.

Suggested REST behavior:

```text
POST /api/perception/foundationpose/start  -> publish start; HTTP 202
POST /api/perception/foundationpose/reset  -> publish reset; HTTP 202
POST /api/perception/foundationpose/stop   -> publish stop;  HTTP 202
GET  /api/perception/foundationpose/status -> return cached DDS status
GET  /api/perception/foundationpose/pose   -> return cached valid DDS pose
GET  /api/perception/foundationpose/frame  -> return latest DDS JPEG
```

Start can take tens of seconds from `cold`. The frontend should render the
reported sequence instead of applying a short HTTP timeout:

```text
cold → loading → warm_idle → starting → tracking
```

## Verification checklist

```bash
# 1. Service and warm worker
scripts/foundationposectl.py status

# 2. Start while the carton is visible
scripts/foundationposectl.py start
watch -n 0.5 scripts/foundationposectl.py status

# 3. Stop: expect warm + warm_idle and pose_valid=false
scripts/foundationposectl.py stop

# 4. Confirm no FoundationPose camera subscriber remains by checking the
#    RealSense service subscriber counters/status.

# 5. Release CUDA memory
scripts/foundationposectl.py unload

# 6. Confirm model_state=cold and worker_pid=null
scripts/foundationposectl.py status

# 7. Start from cold; expect automatic loading followed by acquisition
scripts/foundationposectl.py start
```
