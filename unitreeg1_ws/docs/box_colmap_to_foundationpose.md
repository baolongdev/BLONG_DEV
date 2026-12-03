# Textured Box Reconstruction for FoundationPose

This guide creates a FoundationPose-compatible model of the printed box using
RGB photographs and COLMAP. The measured physical dimensions are:

| Object axis | Dimension | Metres |
|---|---:|---:|
| X — length | 355 mm | 0.355 m |
| Y — width | 235 mm | 0.235 m |
| Z — height | 145 mm | 0.145 m |

The desired final asset is:

```text
box_model/
├── box.obj
├── box.mtl
└── box_texture.png
```

The OBJ must have dimensions `0.355 x 0.235 x 0.145` in metres, its origin at
the geometric centre, X along the 355 mm side, Y along the 235 mm side, and Z
along the 145 mm side. The OBJ, MTL, and texture must stay together.

## 1. Understand the pipeline

COLMAP performs two different reconstruction stages:

1. Structure-from-Motion estimates camera poses, sparse 3D points, and camera
   parameters from matching RGB features. Bundle adjustment jointly refines
   these quantities.
2. Multi-view stereo calculates dense depth maps and fuses them into
   `fused.ply`. A mesher converts the dense cloud into a surface.

COLMAP's monocular reconstruction has arbitrary scale and coordinate axes. The
box measurements provide the missing metric scale. The reconstructed geometry
also usually has rounded corners and noisy planar faces. Consequently, the
recommended final model is an exact `355 x 235 x 145 mm` cuboid carrying the
recovered photographs as textures. The COLMAP cloud remains useful for camera
pose recovery, texture preparation, and verifying the physical shape.

## 2. Capture the photographs

### Recommended: fixed box, moving camera

Keep the box stationary and move the camera around it. This satisfies COLMAP's
static-scene assumption.

- Capture 80–150 sharp RGB photographs.
- Make at least three rings: below-centre, centre-height, and above-centre.
- Maintain approximately 70–85% overlap between neighbouring photographs.
- Move sideways between photographs; do not only rotate the camera in place.
- Fill most of the image with the box without clipping it.
- Keep zoom, focus, resolution, and exposure fixed.
- Use diffuse, constant lighting and avoid glare on tape or glossy printing.
- Keep hands and the robot out of the box silhouette.
- Capture the top and all four sides. Capture the bottom separately if its
  texture matters.

### Alternative: fixed camera, rotating box

This can work only when the background is excluded from feature matching.
Create a per-image binary mask with the box white and everything else black.
The printed box must provide enough stable features. Do not include a hand or
turntable in the white region.

For an input image named `000001.jpg`, COLMAP expects its mask to be named
`000001.jpg.png`.

```text
box_scan/
├── images/
│   ├── 000001.jpg
│   └── 000002.jpg
└── masks/
    ├── 000001.jpg.png
    └── 000002.jpg.png
```

All masks must have exactly the same width and height as their photographs.
Black pixels prevent feature extraction; nonzero pixels retain features.

## 3. Create the project directories

Run from the workspace:

```bash
cd /home/unitree/unitreeg1_ws
mkdir -p box_scan/images box_scan/masks box_scan/sparse box_scan/dense
```

Copy the photographs into `box_scan/images`. If the box was stationary while
the camera moved, masks are still useful but are not strictly required. If the
box rotated, masks are required.

Before a long reconstruction, confirm that COLMAP sees the GPU:

```bash
colmap -h
nvidia-smi
```

## 4. Run sparse reconstruction and bundle adjustment

The following manual pipeline permits masks. Remove the
`--ImageReader.mask_path` line if masks are not being used.

```bash
colmap feature_extractor \
  --database_path /home/unitree/unitreeg1_ws/box_scan/database.db \
  --image_path /home/unitree/unitreeg1_ws/box_scan/images \
  --ImageReader.mask_path /home/unitree/unitreeg1_ws/box_scan/masks \
  --ImageReader.single_camera 1
```

Use exhaustive matching for a photograph collection:

```bash
colmap exhaustive_matcher \
  --database_path /home/unitree/unitreeg1_ws/box_scan/database.db
```

For sequential frames extracted from a video, `sequential_matcher` is faster:

```bash
colmap sequential_matcher \
  --database_path /home/unitree/unitreeg1_ws/box_scan/database.db
```

Use only one matcher, not both. Then build the sparse reconstruction:

```bash
colmap mapper \
  --database_path /home/unitree/unitreeg1_ws/box_scan/database.db \
  --image_path /home/unitree/unitreeg1_ws/box_scan/images \
  --output_path /home/unitree/unitreeg1_ws/box_scan/sparse
```

Inspect the result:

```bash
colmap gui
```

Import `box_scan/sparse/0`. A good result registers most photographs into one
model and shows camera positions surrounding the box. If COLMAP produces
several disconnected sparse models, improve image overlap or remove blurry and
repetitive frames before continuing.

## 5. Generate the dense point cloud

Undistort the registered images:

```bash
mkdir -p /home/unitree/unitreeg1_ws/box_scan/dense/0

colmap image_undistorter \
  --image_path /home/unitree/unitreeg1_ws/box_scan/images \
  --input_path /home/unitree/unitreeg1_ws/box_scan/sparse/0 \
  --output_path /home/unitree/unitreeg1_ws/box_scan/dense/0 \
  --output_type COLMAP
```

Calculate dense depth and normal maps:

```bash
colmap patch_match_stereo \
  --workspace_path /home/unitree/unitreeg1_ws/box_scan/dense/0 \
  --workspace_format COLMAP \
  --PatchMatchStereo.geom_consistency true
```

Fuse the depth maps:

```bash
colmap stereo_fusion \
  --workspace_path /home/unitree/unitreeg1_ws/box_scan/dense/0 \
  --workspace_format COLMAP \
  --input_type geometric \
  --output_path /home/unitree/unitreeg1_ws/box_scan/dense/0/fused.ply
```

Verify the cloud:

```bash
ls -lh /home/unitree/unitreeg1_ws/box_scan/dense/0/fused.ply
```

`fused.ply` is the dense coloured reconstruction. It is not yet the box model;
it can contain the table, turntable, and background.

## 6. Isolate and align the box cloud

Open the dense cloud in CloudCompare or MeshLab:

```bash
cloudcompare /home/unitree/unitreeg1_ws/box_scan/dense/0/fused.ply
```

In CloudCompare:

1. Use the segment/scissors tool to retain only the box.
2. Inspect from several directions and remove table/background points.
3. Remove small disconnected clusters and obvious outliers.
4. Fit planes to the large box faces if needed.
5. Rotate the cloud so the long, medium, and short dimensions align with X, Y,
   and Z respectively.
6. Translate the geometric centre to `(0, 0, 0)`.
7. Export the selection as `box_scan/box_cloud_unscaled.ply`.

Do not smooth the cloud aggressively: that rounds the corners and changes the
measured dimensions.

## 7. Recover metric scale

First align the reconstructed box with X/Y/Z. Measure its current X extent in
CloudCompare. Let that value be `L_reconstructed`. The required uniform scale
is:

```text
scale = 0.355 / L_reconstructed
```

For example, if the reconstructed X extent is `2.470` arbitrary units:

```text
scale = 0.355 / 2.470 = 0.1437247
```

Apply this same scale to X, Y, and Z. Do not independently force all three
dimensions by non-uniformly stretching a photogrammetry mesh; that can conceal
reconstruction errors and distort its texture. After uniform scaling, verify:

```text
X ≈ 0.355 m
Y ≈ 0.235 m
Z ≈ 0.145 m
```

Small deviations are expected in the reconstructed cloud. Large deviations
indicate incorrect axis alignment, insufficient view coverage, or a poor
reconstruction.

## 8. Produce the final exact box mesh

For pose estimation, exact planar geometry is preferable to the noisy
photogrammetry surface. Create a clean cuboid in Blender or with Trimesh:

```bash
cd /home/unitree/unitreeg1_ws

python3 - <<'PY'
import trimesh

# X length, Y width, Z height, all in metres.
mesh = trimesh.creation.box(extents=[0.355, 0.235, 0.145])
mesh.export("box_scan/box_exact_untextured.obj")

print("origin:", mesh.centroid)
print("extents [m]:", mesh.extents)
PY
```

This creates a correct untextured model immediately. It can already be used by
FoundationPose. To preserve the printed appearance, continue in Blender:

1. Import `box_exact_untextured.obj`.
2. Confirm dimensions are `0.355 m`, `0.235 m`, and `0.145 m`.
3. Keep object scale at `(1, 1, 1)` by applying transforms.
4. UV unwrap each box face.
5. Use frontal photographs of each printed face. Perspective-correct and crop
   each face into a rectangle before adding it to a texture atlas.
6. Assign the six atlas regions to the corresponding physical CAD faces.
7. Ensure the printed front/top directions agree with the chosen +X/+Y/+Z
   object axes.
8. Export as Wavefront OBJ with UVs, normals, material, and copied texture.

Place the result here:

```text
/home/unitree/unitreeg1_ws/box_model/
├── box.obj
├── box.mtl
└── box_texture.png
```

Do not add a fake bump or asymmetric geometric feature to resolve orientation.
The mesh geometry should match the physical box. The real printed texture can
provide the appearance asymmetry.

## 9. Validate the finished OBJ

Activate an environment containing `trimesh`, then run:

```bash
cd /home/unitree/unitreeg1_ws

python3 - <<'PY'
import numpy as np
import trimesh

path = "box_model/box.obj"
mesh = trimesh.load(path, force="mesh", process=False)

print("vertices:", len(mesh.vertices))
print("faces:", len(mesh.faces))
print("centroid [m]:", mesh.centroid)
print("extents [m]:", mesh.extents)
print("watertight:", mesh.is_watertight)
print("has UV coordinates:", getattr(mesh.visual, "uv", None) is not None)

expected = np.array([0.355, 0.235, 0.145])
if not np.allclose(mesh.extents, expected, atol=0.001):
    raise SystemExit(f"ERROR: expected {expected}, got {mesh.extents}")
if not np.allclose(mesh.centroid, np.zeros(3), atol=0.001):
    raise SystemExit("ERROR: mesh origin is not at its geometric centre")
print("FoundationPose geometry check passed")
PY
```

The one-millimetre tolerance in this check can be tightened if the measurements
and exported model are more precise.

## 10. Run FoundationPose

Use the finished model directly; its vertices are already in metres, so the
mesh scale remains `1.0`:

```bash
cd /home/unitree/unitreeg1_ws

python3 scripts/foundationpose_dds.py \
  --mesh /home/unitree/unitreeg1_ws/box_model/box.obj \
  --mesh-scale 1.0
```

Select a tight initial ROI around the box. The returned transform is
`camera_T_object`. With the coordinate convention in this guide, its object
frame has:

- origin at the geometric centre;
- +X along the 355 mm length;
- +Y along the 235 mm width;
- +Z along the 145 mm height.

The printed texture may help identify the labelled front/top directions, but
an untextured cuboid is geometrically unchanged by 180-degree rotations. Test
the pose overlay from several orientations before using it for grasp planning.

## 11. Acceptance checklist

- [ ] At least 70% overlap between neighbouring photographs.
- [ ] Most photographs registered into one COLMAP sparse model.
- [ ] `dense/0/fused.ply` exists and contains all visible box faces.
- [ ] Background and table geometry removed from the object cloud.
- [ ] Scaling was uniform and based on the measured 0.355 m length.
- [ ] Final mesh extents are `0.355 x 0.235 x 0.145 m`.
- [ ] Mesh origin is at the geometric centre.
- [ ] Mesh axes match the documented length/width/height convention.
- [ ] OBJ references the MTL and the MTL references the texture image.
- [ ] Texture faces correspond to the real printed faces.
- [ ] Pose overlays were visually checked before robot use.

## References

- [COLMAP reconstruction tutorial](https://colmap.github.io/tutorial.html)
- [COLMAP mask rules](https://colmap.github.io/faq.html#mask-image-regions)
- [COLMAP output formats](https://colmap.github.io/format.html)
- [FoundationPose repository](https://github.com/NVlabs/FoundationPose)

