"""livox_ros2's PROCESSING_ENABLED toggle (2026-08-26).

Default is OFF ("chỉ lấy dữ liệu rồi show lên thôi, bớt xử lý" — user
request this session): _build_payload() must skip voxel-downsample/density
filter and just range-filter + decimate when off, and actually run the full
pipeline when a script block turns it on.
"""

import struct

import numpy as np

from drivers import livox_ros2


def _make_duplicate_heavy_cloud(n=2000):
    """Points clustered into few voxel cells — voxel_downsample() collapses
    this hard, so the "processing enabled" vs "disabled" point counts differ
    clearly and the test isn't just checking a no-op."""
    rng = np.random.default_rng(0)
    base = rng.uniform(-0.02, 0.02, size=(n, 4)).astype(np.float32)
    base[:, 0] += 2.0  # keep points outside the self-return range filter
    base[:, 3] = 0.0
    return base


def test_default_is_processing_disabled():
    # Module-level default at import time — this asserts the actual shipped
    # default, not a value some other test left behind.
    assert livox_ros2.PROCESSING_ENABLED is False


def test_disabled_processing_skips_voxel_downsample():
    original = livox_ros2.get_processing_enabled()
    try:
        livox_ros2.set_processing_enabled(False)
        pts = _make_duplicate_heavy_cloud()
        payload = livox_ros2._build_payload(frames=[pts])
        (n,) = struct.unpack_from("<I", payload, 0)
        # Off: only the (cheap) range filter ran — no voxel collapse, so the
        # point count survives close to input size (self-return exclusion
        # aside, which these synthetic points are already outside of).
        assert n == len(pts)
    finally:
        livox_ros2.set_processing_enabled(original)


def test_enabled_processing_runs_voxel_downsample():
    original = livox_ros2.get_processing_enabled()
    try:
        livox_ros2.set_processing_enabled(True)
        pts = _make_duplicate_heavy_cloud()
        payload = livox_ros2._build_payload(frames=[pts])
        (n,) = struct.unpack_from("<I", payload, 0)
        # On: voxel_downsample (default VOXEL_M=0.03) collapses this tight
        # cluster down to very few cells — must be far fewer points than input.
        assert n < len(pts) / 2
    finally:
        livox_ros2.set_processing_enabled(original)


def test_status_reports_processing_enabled_flag():
    original = livox_ros2.get_processing_enabled()
    try:
        livox_ros2.set_processing_enabled(True)
        assert livox_ros2.get_status()["filter"]["processing_enabled"] is True
        livox_ros2.set_processing_enabled(False)
        assert livox_ros2.get_status()["filter"]["processing_enabled"] is False
    finally:
        livox_ros2.set_processing_enabled(original)
