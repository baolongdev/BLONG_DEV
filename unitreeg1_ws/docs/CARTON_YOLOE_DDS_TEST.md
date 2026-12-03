# Standalone YOLOE Carton Segmentation over DDS

This test intentionally runs before any FoundationPose integration. It checks
whether YOLOE can select a carton and produce a stable binary mask from the
RealSense RGB stream published by `realsense-rgbd.service`.

## Why this uses Python 3.8

The robot is JetPack 5.1.1 / L4T 35.3.1. Its working NVIDIA GPU wheel is:

```text
Python 3.8
torch 2.0.0+nv23.05
CUDA 11.4
torchvision 0.15.1
```

The system Python 3.10 has no CUDA-enabled PyTorch. FoundationPose and YOLOE
therefore share `.venvs/foundationpose-jp5`; FoundationPose is not migrated to
Python 3.10.

## Script

```text
scripts/test_carton_yoloe_dds.py
```

It does not open `/dev/video*`. It subscribes to:

```text
rt/camera/aligned/color/compressed
```

The existing camera service remains the sole camera owner.

The detector and stabilization stages are reused from:

```text
third_party/carton-scene-segmentation/app.py
third_party/carton-scene-segmentation/config.yaml
```

The carton path includes:

1. YOLOE instance segmentation.
2. Duplicate suppression.
3. Enter/keep confidence hysteresis.
4. Morphological close and open.
5. Largest connected component selection.
6. Temporal mask EMA.
7. Missed-inference hold.
8. Stable contour extraction and visualization.

## Prompt modes

### Prompt-free — recommended first test

This is the default. It uses YOLOE's built-in large vocabulary and does not
need an external text encoder. Labels containing terms such as `box`,
`carton`, `cardboard`, `package`, `parcel`, or `crate` are mapped to
`carton_box`. The current prompt-free model labels the Heineken carton as
`gift wrap` in one orientation and `product` in another, so both observed terms
are included in the default aliases.

Override the accepted built-in label substrings when diagnosing or tightening
the filter:

```bash
--prompt-free-labels 'box,carton,cardboard,package,parcel,crate,gift wrap,product'
```

The fast profile downloads:

```text
third_party/carton-scene-segmentation/models/yoloe-26n-seg-pf.pt
```

Download/check only:

```bash
cd /home/unitree/unitreeg1_ws

.venvs/foundationpose-jp5/bin/python scripts/test_carton_yoloe_dds.py \
  --profile fast \
  --prompt-mode prompt-free \
  --download-only
```

Run the live OpenCV test:

```bash
cd /home/unitree/unitreeg1_ws

.venvs/foundationpose-jp5/bin/python scripts/test_carton_yoloe_dds.py \
  --profile fast \
  --prompt-mode prompt-free \
  --device 0 \
  --window-max-width 900 \
  --window-max-height 700
```

Press `Q` or `Esc` to quit and `S` to save immediately.

### Text prompts — closer to the reference project

This reproduces the prompt groups in `config.yaml`, including `cardboard box`,
`carton box`, and `shipping box`.

It requires both:

```text
yoloe-26n-seg.pt       approximately 12 MB
mobileclip2_b.ts       approximately 242 MB
```

Downloads are written atomically and `.part` transfers are resumed when the
server supports HTTP ranges:

```bash
.venvs/foundationpose-jp5/bin/python scripts/test_carton_yoloe_dds.py \
  --profile fast \
  --prompt-mode text \
  --download-only
```

Use text mode only after prompt-free behavior has been inspected, because the
text encoder is much larger.

## Headless bounded test

Nine DDS frames with the fast profile produce three inference updates because
its configured stride is three:

```bash
.venvs/foundationpose-jp5/bin/python scripts/test_carton_yoloe_dds.py \
  --profile fast \
  --prompt-mode prompt-free \
  --device 0 \
  --headless \
  --max-frames 9 \
  --save-period 0.1
```

## Outputs

Annotated RGB:

```text
third_party/carton-scene-segmentation/outputs/latest_carton_dds.jpg
```

Stable binary mask:

```text
third_party/carton-scene-segmentation/outputs/latest_carton_mask.png
```

The mask contains `255` for accepted carton pixels and `0` elsewhere. When no
carton is accepted it is intentionally all zero. This mask is the artifact that
can later replace FoundationPose's manual initialization ROI.

## Profiles

| Profile | Model | Input size | Inference stride |
|---|---|---:|---:|
| `fast` | YOLOE-26n | 384 | 3 |
| `balanced` | YOLOE-26s | 512 | 2 |
| `accurate` | YOLOE-26s | 768 | 1 |

Begin with `fast`. Move the textured carton through near, far, rotated,
partially occluded, table, and floor scenes. Test visually similar boxes and
the black tray as negative cases before integrating the mask with
FoundationPose.

## Current verification result

The prompt-free fast profile ran successfully on the Orin GPU and DDS stream.
An empty verification scene produced `carton=OFF` and an all-zero mask.

With the Heineken carton in view, a raw-label diagnostic showed that the model
recognized its region as `gift wrap` with high confidence. After adding that
explicit alias, the bounded live test produced:

```text
carton=ON
confidence=0.77-0.79
warm inference=61-70 ms
stable mask pixels=7276
```

The resulting mask followed the visible carton silhouette and excluded the
nearby hand, chair, floor, and robot hardware. Diagnostic artifacts are:

```text
inspection/carton_alias_overlay.jpg
inspection/carton_alias_mask.png
```

These aliases are useful for validating the pipeline but are not unique
product recognition: `product` is especially broad. Other packaged objects
could match. Test difficult negative objects before trusting the published
pose; train a carton-specific segmentation model for strong identity gating.

## End-to-end FoundationPose integration

After the standalone detector is accepted, run automatic segmentation,
registration, tracking, and mask-overlap validation with:

```bash
cd /home/unitree/unitreeg1_ws

.venvs/foundationpose-jp5/bin/python scripts/foundationpose_dds.py \
  --dds-schema ros2 \
  --init-source yoloe \
  --yoloe-profile fast \
  --yoloe-prompt-mode prompt-free \
  --yoloe-validation-iou 0.25 \
  --yoloe-reacquire-count 3 \
  --mesh scripts/box.obj \
  --mesh-scale 1.0 \
  --register-iters 10 \
  --track-iters 4 \
  --display-scale 2 \
  --window-max-width 900 \
  --window-max-height 700 \
  --pose-mask-alpha 0.35
```

See `docs/FOUNDATIONPOSE_BOX_USAGE.md` for the pose contract, all arguments,
headless operation, and recovery behavior. Runtime mismatch checks never
trigger registration automatically: tracking resumes from the previous pose,
and a strong mismatch is surfaced as a latched manual-reset diagnostic.

The integrated bounded test successfully produced a stable pose near
`X=-0.09 m`, `Y=-0.08..+0.01 m`, `Z=1.11..1.13 m` as the scene changed. A
fresh YOLOE mask and the CAD silhouette projected from the tracked pose had
IoU `0.780`; the default validation threshold is intentionally much lower at
`0.25`.
