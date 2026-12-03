#!/usr/bin/env bash
set -eo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WS=/home/unitree/unitreeg1_ws

# shellcheck disable=SC1091
source /opt/ros/humble/setup.bash
# shellcheck disable=SC1091
source "${WS}/install/setup.bash"

G1_NAV_ENV_QUIET=1
# shellcheck disable=SC1091
source "${WS}/scripts/env.sh"

exec python3 "${SCRIPT_DIR}/apriltag_reference_node.py" \
  --config "${SCRIPT_DIR}/reference_tag_box_front.yaml"
