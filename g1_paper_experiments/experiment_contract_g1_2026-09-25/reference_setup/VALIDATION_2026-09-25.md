# RealSense-only reference validation — 2026-09-25

This is a read-only, static-camera validation of the AprilTag reference node.
No robot command was issued.

## Locked measurements

- AprilTag family / ID: `tag36h11` / `0`
- Measured outer black-square side: `130 mm`
- Box dimensions (length x depth x height): `355 x 235 x 145 mm`
- Placement used by the transform: tag centred on the vertical `355 x 145 mm`
  face, with tag edges parallel to the box edges.

The tag-size convention and placement were physically confirmed by the user
before the first paired static trial.

## Live check

- Status samples: `60`
- Valid samples: `60` (`100%`)
- Mean tag translation in `camera_color_optical_frame`:
  `[0.021873, -0.021653, 0.600857] m`
- Translation standard deviation, tag XYZ: `[0.081, 0.099, 0.716] mm`
- Translation standard deviation, derived box XYZ: `[0.201, 0.344, 0.949] mm`
- Mean / maximum rotation change from the first sample:
  `0.107 / 0.604 deg`
- Mean / maximum reprojection error: `0.206 / 0.350 px`
- Mean / minimum observed tag edge: `91.177 / 91.137 px`

These numbers validate detection and short-term repeatability at this single
static pose. They do not establish absolute pose accuracy or calibrated
uncertainty. The AprilTag and FoundationPose estimates also share the same
RealSense camera, so this is an algorithmically independent reference rather
than an independent-sensor ground truth.
