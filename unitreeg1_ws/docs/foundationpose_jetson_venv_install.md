# FoundationPose on Jetson Orin NX with a pure Python venv

This guide is specific to this machine:

- Jetson Orin NX (`aarch64`), JetPack/L4T 35.3.1 (JetPack 5.1.1)
- NVIDIA kernel `5.10.104-tegra`
- CUDA 11.4 and cuDNN 8.6 already installed by JetPack
- Ubuntu userspace currently exposes Python 3.10
- FoundationPose checkout: `/home/unitree/unitreeg1_ws/third_party/FoundationPose`
- Application: `/home/unitree/unitreeg1_ws/scripts/foundationpose_dds.py`
- Mesh: `/home/unitree/unitreeg1_ws/scripts/box.obj` (metres, 0.355 x 0.235 x 0.145)

This is a normal PEP 405 virtual environment. It does not use Conda. `uv` is
used only to obtain an isolated CPython 3.8 interpreter, because NVIDIA's CUDA
PyTorch wheel for JetPack 5.1.x is a `cp38` wheel and cannot be installed into
the system's Python 3.10. Do **not** install generic PyPI PyTorch: on this
Jetson it will normally be CPU-only or incompatible with the JetPack CUDA
stack.

Official references:

- [NVIDIA: Installing PyTorch for Jetson](https://docs.nvidia.com/deeplearning/deeplearning/frameworks/install-pytorch-jetson-platform/index.html)
- [uv managed Python versions](https://docs.astral.sh/uv/concepts/python-versions/)
- [uv virtual environments](https://docs.astral.sh/uv/pip/environments/)
- [FoundationPose upstream](https://github.com/NVlabs/FoundationPose)

## 0. Check the device before changing packages

Run these commands first:

```bash
cat /etc/nv_tegra_release
uname -a
findmnt -no SOURCE,FSTYPE,OPTIONS /
dpkg --audit
nvcc --version
```

Expected versions are L4T `R35.3.1`, kernel `5.10.104-tegra`, and CUDA 11.4.
`dpkg --audit` should print nothing.

The root mount reported `ro` during the last inspection. If the `findmnt`
output still contains `ro` rather than `rw`, stop before running `apt`. Check
why the root filesystem became read-only:

```bash
sudo dmesg -T | grep -Ei 'I/O error|EXT4-fs error|read-only|nvme'
sudo journalctl -b -p warning..alert --no-pager
```

Do not blindly remount a filesystem read-write if the kernel logged ext4 or
NVMe errors. Rebooting and checking the disk may be necessary first.

## 1. Install operating-system build dependencies

Do not run a distribution upgrade and do not replace the JetPack CUDA/cuDNN
packages. Once `/` is confirmed read-write:

```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential gcc-10 g++-10 gfortran cmake ninja-build git git-lfs \
  curl wget pkg-config patchelf \
  libopenblas-dev liblapack-dev libeigen3-dev \
  libboost-system-dev libboost-program-options-dev pybind11-dev \
  libssl-dev libffi-dev libbz2-dev liblzma-dev libreadline-dev \
  libsqlite3-dev libncursesw5-dev \
  libjpeg-dev libpng-dev libtiff-dev \
  libavcodec-dev libavformat-dev libavutil-dev libswscale-dev \
  libv4l-dev libgtk-3-dev \
  libgl1-mesa-dev libglu1-mesa-dev libegl1-mesa-dev \
  libx11-dev libxrandr-dev libxi-dev libxinerama-dev libxcursor-dev \
  libusb-1.0-0-dev
```

Seeing `Processing triggers for initramfs-tools` at the end of an `apt`
operation is normal. See the troubleshooting section at the end of this file
for the warnings observed on this device.

## 2. Create the Python 3.8 venv

Install `uv` for the current user, then let it download an `aarch64` CPython
3.8 and seed a normal venv with pip:

```bash
cd /home/unitree/unitreeg1_ws
python3 -m pip install --user --upgrade uv
export PATH="/home/unitree/.local/bin:$PATH"
uv python install 3.8
mkdir -p /home/unitree/unitreeg1_ws/.venvs
uv venv --python 3.8 --seed \
  /home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5
source /home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5/bin/activate
python --version
python -m pip --version
```

`python --version` must report Python 3.8.x. From this point onward, every
`python` and `pip` command must run with this venv active.

Before installing anything, run this fail-fast check. It must print the venv
path and `3.8`; otherwise stop and activate the venv again:

```bash
test "$VIRTUAL_ENV" = "/home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5" \
  || { echo 'ERROR: FoundationPose venv is not active'; false; }
test "$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" = "3.8" \
  || { echo 'ERROR: FoundationPose requires Python 3.8 on JetPack 5.1.1'; false; }
which python
python --version
```

If pip prints `Defaulting to user installation because normal site-packages
is not writeable`, the venv is not active. Stop immediately; a correctly
activated venv installs into `$VIRTUAL_ENV` and never defaults to
`/home/unitree/.local/lib/python3.10`.

Set the build environment in every new terminal:

```bash
source /home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5/bin/activate
export CUDA_HOME=/usr/local/cuda
export PATH="$CUDA_HOME/bin:/home/unitree/.local/bin:$PATH"
export LD_LIBRARY_PATH="$VIRTUAL_ENV/lib:/usr/local/lib:$CUDA_HOME/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export CC=/usr/bin/gcc-10
export CXX=/usr/bin/g++-10
export CUB_HOME=/usr/local/cuda/include
export TORCH_CUDA_ARCH_LIST=8.7
export MAX_JOBS=2
```

`MAX_JOBS=2` is intentional: several source builds can otherwise exhaust the
Orin's 16 GB RAM. Keep swap enabled and close GPU-heavy applications.

## 3. Install NVIDIA's JetPack PyTorch wheel

Repeat the guard before installing PyTorch:

```bash
test "$VIRTUAL_ENV" = "/home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5" \
  || { echo 'ERROR: FoundationPose venv is not active'; false; }
python -c 'import sys; assert sys.version_info[:2] == (3, 8), sys.version'
```

```bash
python -m pip install --upgrade \
  'pip==23.3.2' 'setuptools==69.5.1' wheel
python -m pip install 'numpy==1.24.4' 'Cython==0.29.36' packaging ninja
  python -m pip install --no-cache-dir \
    'https://developer.download.nvidia.com/compute/redist/jp/v511/pytorch/torch-2.0.0+nv23.05-cp38-cp38-linux_aarch64.whl'
```

Verify CUDA immediately. Do not continue if this says `False`:

```bash
python - <<'PY'
import torch
print('torch:', torch.__version__)
print('CUDA available:', torch.cuda.is_available())
print('CUDA runtime:', torch.version.cuda)
if torch.cuda.is_available():
    print('GPU:', torch.cuda.get_device_name(0))
PY
```



Keep NumPy at 1.24.4: it is the last NumPy release supporting Python 3.8 and
is compatible with this older NVIDIA PyTorch build.

## 4. Build torchvision for the NVIDIA PyTorch build

There is no suitable generic `aarch64` CUDA torchvision wheel for this exact
stack, so build the matching release:

```bash
mkdir -p /home/unitree/unitreeg1_ws/third_party/build-src
cd /home/unitree/unitreeg1_ws/third_party/build-src
git clone --branch v0.15.1 --depth 1 \
  https://github.com/pytorch/vision.git torchvision
cd torchvision
export BUILD_VERSION=0.15.1
export USE_CUDA=1
python -m pip install --no-build-isolation .
```

Verify it:

```bash
python - <<'PY'
import torch, torchvision
print(torch.__version__, torchvision.__version__)
print('CUDA:', torch.cuda.is_available())
PY
```

If `build-src/torchvision` already exists, do not clone over it; enter the
directory, confirm `git describe --tags` is `v0.15.1`, and rerun the install.

## 5. Install the Python-only dependencies

The versions below still support Python 3.8 and avoid NumPy 2:

```bash
python -m pip install \
  'scipy==1.10.1' 'scikit-learn==1.3.2' 'h5py==3.10.0' \
  'joblib==1.3.2' 'PyYAML==6.0.1' 'ruamel.yaml==0.18.6' \
  'imageio==2.35.1' 'trimesh==4.4.9' 'transformations==2022.9.26' \
  'matplotlib==3.7.5' 'pandas==2.0.3' 'Pillow==10.4.0' \
  'pyrender==0.1.45' 'PyOpenGL==3.1.7' 'PyOpenGL-accelerate==3.1.7' \
  'kornia==0.7.3' 'omegaconf==2.3.0' 'psutil==6.0.0' \
  'tqdm==4.66.5' 'scikit-image==0.21.0' \
  'einops==0.8.0' 'fvcore==0.1.5.post20221221' \
  'iopath==0.1.10' 'pybind11==2.11.1' gdown
```

Do not run the repository's current `pip install -r requirements.txt` on this
JetPack setup: it requests NumPy 2 and unpinned generic GPU packages.

## 6. Install OpenCV; do not install Open3D

The aarch64 Python 3.8 wheel works on this device and is much faster than a
source build:

```bash
python -m pip install 'opencv-python==4.8.1.78'
python -c "import cv2; print('OpenCV:', cv2.__version__)"
```

Open3D is not required. This checkout uses NumPy for model-point voxel
downsampling, Trimesh for optional debug point-cloud export, and OpenCV for the
complete user-facing visualization. `offscreen_renderer.py` still has an
optional Open3D import, but the live DDS path never imports that module.

## 8. Build PyTorch3D, nvdiffrast, and Warp

All CUDA extensions must be compiled after the NVIDIA PyTorch wheel is
installed and with build isolation disabled.

### PyTorch3D

```bash
cd /home/unitree/unitreeg1_ws/third_party/build-src
git clone --branch v0.7.4 --depth 1 \
  https://github.com/facebookresearch/pytorch3d.git pytorch3d
cd pytorch3d
python -m pip install --no-build-isolation .
```

### nvdiffrast

```bash
cd /home/unitree/unitreeg1_ws/third_party/build-src
git clone --branch v0.3.3 --depth 1 \
  https://github.com/NVlabs/nvdiffrast.git nvdiffrast
cd nvdiffrast
python -m pip install --no-build-isolation .
```

### NVIDIA Warp

Use the older Warp source compatible with CUDA 11.4 instead of installing the
current generic `warp-lang` wheel:

```bash
cd /home/unitree/unitreeg1_ws/third_party/build-src
git clone --branch v1.0.2 --depth 1 \
  https://github.com/NVIDIA/warp.git warp
cd warp
python build_lib.py --cuda_path="$CUDA_HOME" --quick --no_standalone
python -m pip install --no-build-isolation .
```

The `third_party/build-src/warp` checkout on this device contains the required
JetPack 5 patches: CUDA 11.4 minimum, `/usr/bin/g++-10` as NVCC host compiler,
and dynamic NVRTC linking because Jetson does not ship all desktop static
NVRTC libraries. Preserve those local changes if rebuilding Warp.

Verify the imports and trigger a tiny CUDA allocation:

```bash
python - <<'PY'
import torch
import pytorch3d
import nvdiffrast.torch as dr
import warp as wp
wp.init()
x = torch.ones(1, device='cuda')
print('CUDA tensor:', x)
print('PyTorch3D:', pytorch3d.__file__)
print('nvdiffrast:', dr.__file__)
print('Warp CUDA devices:', wp.get_cuda_devices())
PY
```

## 9. Build FoundationPose's `mycpp` extension

Do not use `build_all.sh`: it assumes a `/kaolin` checkout and uses 11 build
jobs. Kaolin and BundleSDF are not required for CAD-based RGB-D pose tracking.

```bash
cd /home/unitree/unitreeg1_ws/third_party/FoundationPose
cmake -S mycpp -B mycpp/build \
  -DCMAKE_BUILD_TYPE=Release \
  -DPYTHON_EXECUTABLE="$VIRTUAL_ENV/bin/python" \
  -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build mycpp/build --parallel 2
PYTHONPATH="$PWD/mycpp/build:$PYTHONPATH" \
  python -c "import mycpp; print('mycpp:', mycpp.__file__)"
```

## 10. Install DDS bindings in this venv

CycloneDDS 0.10.2 is already installed system-wide under `/usr/local`; build
the matching Python binding and install the local Unitree SDK package without
letting it replace the pinned numerical packages:

```bash
export CYCLONEDDS_HOME=/usr/local
python -m pip install 'cyclonedds==0.10.2'
python -m pip install --no-deps -e \
  /home/unitree/projects/unitree_sdk2_python
python - <<'PY'
import cyclonedds
import unitree_sdk2py
print('cyclonedds:', cyclonedds.__file__)
print('unitree_sdk2py:', unitree_sdk2py.__file__)
PY
```

If `/home/unitree/projects/unitree_sdk2_python` is moved later, reinstall it
from its new path because `-e` creates an editable reference.

## 11. Put both network checkpoints in the expected directories

FoundationPose needs one refiner and one scorer. The refiner checkpoint is
already present. The scorer is still missing.

```bash
cd /home/unitree/unitreeg1_ws/third_party/FoundationPose
mkdir -p weights/2023-10-28-18-33-37
mkdir -p weights/2024-01-11-20-02-45
```

Expected layout:

```text
weights/
├── 2023-10-28-18-33-37/
│   ├── config.yml
│   └── model_best.pth       # refiner
└── 2024-01-11-20-02-45/
    ├── config.yml
    └── model_best.pth       # scorer
```

Retry the missing scorer files with the venv's `gdown`:

```bash
python -m gdown 1kQkQG-q_VvLRozv30hyeLB7P_jiEEqiE \
  -O weights/2024-01-11-20-02-45/config.yml
python -m gdown 1Zdjnkn4EHOI5_k08apofwRgTjWpai4E4 \
  -O weights/2024-01-11-20-02-45/model_best.pth
```

Google Drive may rate-limit the large checkpoint. If it does, use the browser
link printed by `gdown`, download the file manually, and move it into the exact
directory above. Do not place both `model_best.pth` files in the repository
root; they have the same filename but different roles.

The refiner currently on this device has this known checksum:

```text
774700586ddc435d408fc01c9809c43e151232936369dfbea0f0f964ba471d60
```

Verify it with:

```bash
sha256sum weights/2023-10-28-18-33-37/model_best.pth
```

## 12. Run all environment checks

```bash
source /home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5/bin/activate
export CUDA_HOME=/usr/local/cuda
export PATH="$CUDA_HOME/bin:/home/unitree/.local/bin:$PATH"
export LD_LIBRARY_PATH="$VIRTUAL_ENV/lib:/usr/local/lib:$CUDA_HOME/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="/home/unitree/unitreeg1_ws/third_party/FoundationPose/mycpp/build${PYTHONPATH:+:$PYTHONPATH}"
cd /home/unitree/unitreeg1_ws/third_party/FoundationPose
python check_env.py
python -m pip check
```

Do not proceed to pose inference until `check_env.py` reports successful
imports for torch, PyTorch3D, nvdiffrast, Trimesh, OpenCV, Warp, `mycpp`, and
`estimater`, and both weight directories contain their files. Open3D is
deliberately absent.

## 13. Test DDS camera input without loading FoundationPose

Connect to the robot LAN, then run:

```bash
cd /home/unitree/unitreeg1_ws
python scripts/foundationpose_dds.py \
  --inspect-only --dds-interface eth1 --display-scale 2
```

This writes `third_party/FoundationPose/debug_dds/camera_preview.jpg` and
prints the valid metric-depth range. The dashboard camera hubs on this device
are lazy. If both topics time out while DDS discovery otherwise works,
activate the existing local camera service once:

```bash
curl -sS 'http://127.0.0.1:8091/api/sensors/d435i/color?meta=1'
curl -sS 'http://127.0.0.1:8091/api/sensors/d435i/depth?meta=1'
```

Do not start another RealSense process if `fuser /dev/video0` shows that the
dashboard owns it. `scripts/realsense_rgbd_dds_publisher.py` is only a
standalone fallback when the dashboard camera process is not running.

If automatic network-interface detection fails, find the interface whose
address is `192.168.123.x` and pass it explicitly:

```bash
ip -br address
python scripts/foundationpose_dds.py --inspect-only --dds-interface eth1
```

Replace `eth1` with the actual interface name.

## 14. Run pose estimation with the reconstructed box mesh

Interactive initialization (draw a rectangle around the visible box on the
first frame):

```bash
cd /home/unitree/unitreeg1_ws
python scripts/foundationpose_dds.py \
  --mesh /home/unitree/unitreeg1_ws/scripts/box.obj \
  --dds-interface eth1 \
  --display-scale 2
```

The OBJ is already in metres, so leave `--mesh-scale` at `1.0`. The MTL and
texture must stay next to the OBJ:

```text
scripts/box.obj
scripts/box.mtl
scripts/box_texture.png
```

For a headless run, provide a depth-image ROI in `x,y,width,height` pixels:

```bash
python scripts/foundationpose_dds.py \
  --mesh /home/unitree/unitreeg1_ws/scripts/box.obj \
  --roi 20,10,30,25 \
  --dds-interface eth1 \
  --display-scale 2 \
  --headless
```

The ROI above is only an example. Use coordinates measured in the incoming
depth frame. The latest output matrix is written to:

```text
/home/unitree/unitreeg1_ws/third_party/FoundationPose/debug_dds/latest_pose.txt
```

The same loop writes the moderate two-panel visualization to:

```text
/home/unitree/unitreeg1_ws/third_party/FoundationPose/debug_dds/latest_overlay.jpg
```

The OpenCV window/JPEG contains the projected 3D box and XYZ axes, metric
X/Y/Z and range, tracking FPS, RGB-depth timestamp delta, an object-origin
cross, and a TURBO metric-depth panel. Use `R` to choose a new ROI and
re-register, or `Q`/Escape to quit. Add `--no-depth-panel` for RGB only;
`--max-frames 3` makes a useful bounded smoke test.

It is `camera_T_object`: mesh/object coordinates transformed into the depth
camera optical frame (`+X` right, `+Y` down, `+Z` forward).

The dashboard stream has no CameraInfo topic. Its current service publishes
640x480 RGB from a separate color capture and 424x240 depth; the consumer
centre-crops and resizes RGB. This is adequate for visualization but not
calibrated grasping. For accurate poses, publish RealSense color aligned to
depth or measure the registration, then pass calibrated `--fx --fy --cx --cy`
and `--rgb-crop`.

This live path was verified on 2026-08-14 with CUDA registration over all 252
hypotheses and two subsequent tracking frames (about 4.8 FPS with one tracking
iteration). The selected smoke-test object was not the reconstructed cardboard
box, so that test proves software execution and visualization, not pose
accuracy. Put the physical 355 x 235 x 145 mm box in view and select only its
pixels for the real run.

## About the initramfs warnings

The observed block was:

```text
Processing triggers for initramfs-tools ...
update-initramfs: Generating /boot/initrd.img-5.10.104-tegra
W: Possible missing firmware ... xusb.bin ...
W: Possible missing firmware ... xc3028... / dvb-fe-xc4000...
W: Couldn't identify type of root file system for fsck hook
```

Current checks show:

- `nvidia-l4t-kernel`, `nvidia-l4t-initrd`, and `nvidia-l4t-firmware` all have
  the matching L4T 35.3.1 version and are marked installed.
- `dpkg --audit` is empty.
- `/boot/initrd.img-5.10.104-tegra` exists and is about 30 MB.
- The `xc3028` and `xc4000` files are firmware for optional TV tuner drivers.
  They are irrelevant to FoundationPose, the RealSense/dashboard camera, and
  CUDA.
- The XUSB warnings come from the Tegra USB host driver. A warning alone does
  not prove that the running Orin lacks operational USB firmware. Do not copy
  random firmware from the internet or from another JetPack release.
- The fsck-hook message can occur with a custom Jetson boot/root layout. This
  machine's root filesystem is ext4 on `/dev/nvme0n1p1`, although it was
  reported mounted read-only during the latest inspection.

After any apt operation, use these checks:

```bash
dpkg --audit
ls -lh /boot/initrd.img-"$(uname -r)"
lsinitramfs /boot/initrd.img-"$(uname -r)" >/dev/null \
  && echo 'initramfs archive is readable'
systemctl --failed
lsusb
sudo dmesg -T | grep -Ei 'firmware|xusb|xhci|usb'
```

If `apt` exits successfully, `dpkg --audit` is empty, the initramfs archive is
readable, and USB devices work, these warnings do not block the FoundationPose
installation. Investigate further before rebooting only if one of these is
true:

- `update-initramfs` or `apt` returned a nonzero exit code;
- the root filesystem unexpectedly became read-only after ext4/NVMe errors;
- USB cameras or other USB devices no longer enumerate;
- the boot initramfs is absent or `lsinitramfs` cannot read it.

If USB is actually broken, collect the command outputs above and repair using
packages from the exact JetPack/L4T 35.3.1 release. Do not install firmware or
a kernel from generic Ubuntu or from a different JetPack version.

## Re-entering the environment later

Every new terminal needs:

```bash
source /home/unitree/unitreeg1_ws/.venvs/foundationpose-jp5/bin/activate
export CUDA_HOME=/usr/local/cuda
export PATH="$CUDA_HOME/bin:/home/unitree/.local/bin:$PATH"
export LD_LIBRARY_PATH="$VIRTUAL_ENV/lib:/usr/local/lib:$CUDA_HOME/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="/home/unitree/unitreeg1_ws/third_party/FoundationPose/mycpp/build${PYTHONPATH:+:$PYTHONPATH}"
export CC=/usr/bin/gcc-10
export CXX=/usr/bin/g++-10
export CUB_HOME=/usr/local/cuda/include
export TORCH_CUDA_ARCH_LIST=8.7
export MAX_JOBS=2
```
