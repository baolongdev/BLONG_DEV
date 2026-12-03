#!/usr/bin/env bash
# Launch the FoundationPose alignment controller in enforced dry-run mode.
set -eo pipefail

G1_ALIGNMENT_WS=/home/unitree/ACLAB_DEV/BLONG_DEV/unitreeg1_ws
G1_NAV_ENV_QUIET=1
# shellcheck disable=SC1091
source "${G1_ALIGNMENT_WS}/scripts/env.sh"

exec ros2 launch g1_box_alignment alignment_dry_run.launch.py
