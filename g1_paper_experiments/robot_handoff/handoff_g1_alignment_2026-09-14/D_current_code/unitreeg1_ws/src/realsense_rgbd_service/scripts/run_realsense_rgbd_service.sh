#!/usr/bin/env bash
set -eo pipefail

source /opt/ros/humble/setup.bash
source /home/unitree/unitreeg1_ws/install/setup.bash
set -u

# The shared robot CycloneDDS profile contains this variable. Resolve it at
# every restart so boot ordering and interface renames do not hard-code eth1.
G1_NAV_DDS_INTERFACE="$(
  ip -o -4 addr show | awk '$4 ~ /^192\.168\.123\.164\// {print $2; exit}'
)"
if [[ -z "${G1_NAV_DDS_INTERFACE}" ]]; then
  echo "Waiting for the interface carrying 192.168.123.164" >&2
  exit 1
fi
export G1_NAV_DDS_INTERFACE

# (2026-08-22) stream_without_subscribers:=true = camera stream LIÊN TỤC dù
# không ai subscribe — trước đây false khiến camera nghỉ khi vắng người xem và
# mất ~2s poll + 30 frame warmup mỗi lần có người mở lại, dashboard lúc nào
# cũng thấy "chậm". YOLO/FoundationPose (worker chạy thường trực) là subscriber
# chính nên tài nguyên KHÔNG đổi so với trước; chỉ bỏ cơ chế ngủ-thức dậy.
exec /home/unitree/unitreeg1_ws/install/realsense_rgbd_service/lib/realsense_rgbd_service/realsense_rgbd_service_node \
  --ros-args \
  -p 'serial:="242322075905"' \
  -p width:=640 \
  -p height:=480 \
  -p fps:=15 \
  -p jpeg_quality:=88 \
  -p warmup_frames:=30 \
  -p poll_seconds:=2.0 \
  -p idle_timeout_seconds:=8.0 \
  -p hold_camera_open:=true \
  -p stream_without_subscribers:=true
