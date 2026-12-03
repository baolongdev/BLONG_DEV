#!/usr/bin/env bash
# run_inspire_g1.sh — chọn đúng network interface đang nối LAN robot
# (192.168.123.x) rồi exec build/inspire_g1 với interface đó, thay vì hard-code
# tên interface trong systemd unit.
#
# Lý do: trên máy này cáp robot đổi qua lại giữa eth0/eth1 tuỳ thứ tự kernel
# đánh số lúc boot (xem backend/config.py:find_robot_lan_iface() của
# web_dashboard — cùng logic, port sang bash cho service C++ này vì nó không
# tự phát hiện interface như phía Python).
#
# Serial port phải/trái (--right/--left) và DDS domain (0, mặc định trong
# inspire_g1.cpp) giữ nguyên theo README của project.
set -euo pipefail

BIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/build"
BIN="${BIN_DIR}/inspire_g1"
RIGHT_SERIAL="${INSPIRE_RIGHT_SERIAL:-/dev/ttyUSB1}"
LEFT_SERIAL="${INSPIRE_LEFT_SERIAL:-/dev/ttyUSB2}"

# Cùng thứ tự ưu tiên với ROBOT_IFACE_CANDIDATES ở backend/config.py.
CANDIDATES=(eth2 eth1 eth0 enP8p1s0 enp2s0)
ROBOT_LAN_PREFIX="192.168.123."

find_robot_lan_iface() {
  local best="" best_rank=999
  local name ip rank i
  for name in /sys/class/net/*; do
    name="$(basename "$name")"
    [ "$name" = "lo" ] && continue
    [ "$(cat "/sys/class/net/${name}/operstate" 2>/dev/null || echo down)" = "up" ] || continue
    ip="$(ip -4 -o addr show dev "$name" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -n1)"
    [ -n "$ip" ] || continue
    case "$ip" in
      "${ROBOT_LAN_PREFIX}"*) ;;
      *) continue ;;
    esac
    rank=999
    for i in "${!CANDIDATES[@]}"; do
      if [ "${CANDIDATES[$i]}" = "$name" ]; then rank=$i; break; fi
    done
    if [ "$rank" -lt "$best_rank" ]; then
      best="$name"
      best_rank="$rank"
    fi
  done
  echo "$best"
}

IFACE=""
for attempt in $(seq 1 15); do
  IFACE="$(find_robot_lan_iface)"
  [ -n "$IFACE" ] && break
  echo "[run_inspire_g1] chưa thấy interface nào có IP ${ROBOT_LAN_PREFIX}x (lần ${attempt}/15) — chờ 2s..." >&2
  sleep 2
done

if [ -z "$IFACE" ]; then
  echo "[run_inspire_g1] CẢNH BÁO: không tìm thấy interface robot LAN — để --network rỗng (unitree_sdk2 tự chọn)." >&2
else
  echo "[run_inspire_g1] dùng network interface: ${IFACE}" >&2
fi

exec "$BIN" \
  --right "$RIGHT_SERIAL" \
  --left "$LEFT_SERIAL" \
  --network "$IFACE" \
  --namespace inspire
