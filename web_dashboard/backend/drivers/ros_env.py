"""Build the isolated ROS environment used by CLI subprocesses.

The backend keeps its inherited environment because robot-side ROS variables
conflict with in-process CycloneDDS. CLI children load and cache the g1_nav
workspace environment separately.
"""
import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

# Use the navigation workspace beside this dashboard. The old home-directory
# checkout can contain older helper binaries without the payload refresh flag.
ENV_SH = str(Path(__file__).resolve().parents[3] / "unitreeg1_ws" / "scripts" / "env.sh")

# Only these override the inherited env. PYTHONNOUSERSITE is deliberately NOT
# taken: env.sh sets it to 1, which hides the user-site packages (fastapi,
# cyclonedds python bindings) the dashboard depends on.
_ROS_KEYS = (
    # Needed by direct argv subprocesses such as managed_motion.py. The
    # backend itself is intentionally launched without sourcing ROS, so its
    # inherited PATH does not contain /opt/ros/humble/bin/ros2.
    "PATH",
    "RMW_IMPLEMENTATION",
    "ROS_DOMAIN_ID",
    "CYCLONEDDS_URI",
    "G1_NAV_DDS_INTERFACE",
    "PYTHONPATH",
    "AMENT_PREFIX_PATH",
    "LD_LIBRARY_PATH",
)

_cache = None  # {} = tried-and-failed (stop retrying), non-empty = usable


def get_ros_cli_env():
    """Merged env dict for a ros2 CLI subprocess, or None when env.sh can't be
    loaded (callers then fall back to inheriting the current environment).
    Cached for the process lifetime — env.sh is deterministic per boot."""
    global _cache
    if _cache is None:
        harvested = {}
        try:
            proc = subprocess.run(
                ["bash", "-c",
                 f"G1_NAV_ENV_QUIET=1 . '{ENV_SH}' >/dev/null 2>&1 && env -0"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=10, check=True,
            )
        except Exception as exc:
            log.warning("[nav2] cannot load %s (%s); ros2 CLI keeps inherited env",
                        ENV_SH, exc)
            _cache = {}
            return None
        for chunk in proc.stdout.decode("utf-8", "replace").split("\0"):
            key, sep, value = chunk.partition("=")
            if sep and key in _ROS_KEYS and value:
                harvested[key] = value
        if not harvested.get("RMW_IMPLEMENTATION"):
            log.warning("[nav2] %s exported no RMW_IMPLEMENTATION — env injection off",
                        ENV_SH)
            _cache = {}
            return None
        log.info("[nav2] ros2 CLI env ready: rmw=%s domain=%s uri=%s",
                 harvested.get("RMW_IMPLEMENTATION"),
                 harvested.get("ROS_DOMAIN_ID"),
                 harvested.get("CYCLONEDDS_URI"))
        _cache = harvested
    return {**os.environ, **_cache} if _cache else None
