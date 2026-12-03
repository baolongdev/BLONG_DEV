"""Persist dual-arm poses and play sequences (JSON on disk).

Port nội bộ 1:1 từ arm_ctrl/pose_store.py — DEFAULT_STORE_PATH giữ NGUYÊN
~/.config/arm_ctrl/poses.json (có chủ đích: tư thế đã lưu qua CLI/TUI arm_ctrl
trước đây vẫn phải thấy được ở đây, không tạo file riêng).
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .constants import ARM_JOINT_IDS, G1_JOINT_SERIAL_NAMES

DEFAULT_STORE_PATH = Path.home() / ".config" / "arm_ctrl" / "poses.json"

# Quick slots shown in TUI (1–9)
SLOT_NAMES = [f"slot{i}" for i in range(1, 10)]


def _default_doc() -> Dict[str, Any]:
    return {"version": 1, "poses": {}, "sequences": {"main": []}}


class PoseStore:
    """Named dual-arm poses + named sequences of pose names."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else DEFAULT_STORE_PATH
        self._doc = _default_doc()
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self._doc = _default_doc()
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raw = _default_doc()
            self._doc = {
                "version": int(raw.get("version", 1)),
                "poses": dict(raw.get("poses") or {}),
                "sequences": dict(raw.get("sequences") or {"main": []}),
            }
            if "main" not in self._doc["sequences"]:
                self._doc["sequences"]["main"] = []
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            self._doc = _default_doc()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self._doc, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        tmp.replace(self.path)

    # ----- poses -----

    @staticmethod
    def snapshot_from_qmap(qmap: Dict[int, float], *, note: str = "") -> Dict[str, Any]:
        """Build pose dict from motor_id → q (full arm 14 or subset)."""
        q: Dict[str, float] = {}
        for mid in ARM_JOINT_IDS:
            if mid in qmap:
                q[str(mid)] = float(qmap[mid])
        return {
            "q": q,
            "note": note,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }

    def put_pose(self, name: str, qmap: Dict[int, float], *, note: str = "") -> None:
        name = name.strip()
        if not name:
            raise ValueError("empty pose name")
        self._doc["poses"][name] = self.snapshot_from_qmap(qmap, note=note)
        self.save()

    def get_pose(self, name: str) -> Optional[Dict[str, Any]]:
        return self._doc["poses"].get(name)

    def get_pose_qmap(self, name: str) -> Optional[Dict[int, float]]:
        """Motor id → q for a stored pose, or None if unusable.

        Every entry is validated here rather than trusted: load() is careful
        about the document shape but says nothing about what is inside "q",
        and this output is streamed straight at the robot. A hand-edited or
        truncated file used to raise ValueError/TypeError out of this call —
        from inside the curses TUI, mid-session. Bad entries are dropped;
        a pose with nothing usable left reads as missing.
        """
        pose = self.get_pose(name)
        if not pose or not isinstance(pose.get("q"), dict):
            return None
        out: Dict[int, float] = {}
        for k, v in pose["q"].items():
            try:
                mid = int(k)
                q = float(v)
            except (TypeError, ValueError):
                continue
            if mid in ARM_JOINT_IDS and math.isfinite(q):
                out[mid] = q
        return out if out else None

    def delete_pose(self, name: str) -> bool:
        if name not in self._doc["poses"]:
            return False
        del self._doc["poses"][name]
        # drop from all sequences
        for seq_name, steps in list(self._doc["sequences"].items()):
            self._doc["sequences"][seq_name] = [s for s in steps if s != name]
        self.save()
        return True

    def list_poses(self) -> List[str]:
        return sorted(self._doc["poses"].keys())

    def slot_name(self, n: int) -> str:
        if n < 1 or n > 9:
            raise ValueError("slot must be 1..9")
        return f"slot{n}"

    def put_slot(self, n: int, qmap: Dict[int, float], *, note: str = "") -> str:
        name = self.slot_name(n)
        self.put_pose(name, qmap, note=note or f"slot {n}")
        return name

    def delete_slot(self, n: int) -> bool:
        return self.delete_pose(self.slot_name(n))

    def get_slot_qmap(self, n: int) -> Optional[Dict[int, float]]:
        return self.get_pose_qmap(self.slot_name(n))

    def slot_filled(self) -> List[int]:
        return [i for i in range(1, 10) if self.get_pose(self.slot_name(i))]

    # ----- sequences -----

    def list_sequences(self) -> List[str]:
        return sorted(self._doc["sequences"].keys())

    def get_sequence(self, name: str = "main") -> List[str]:
        return list(self._doc["sequences"].get(name, []))

    def set_sequence(self, name: str, steps: Sequence[str]) -> None:
        # only keep existing poses
        clean = [s for s in steps if s in self._doc["poses"]]
        self._doc["sequences"][name] = clean
        self.save()

    def append_sequence(self, pose_name: str, seq: str = "main") -> None:
        if pose_name not in self._doc["poses"]:
            raise KeyError(f"pose {pose_name!r} not found")
        self._doc["sequences"].setdefault(seq, []).append(pose_name)
        self.save()

    def clear_sequence(self, seq: str = "main") -> None:
        self._doc["sequences"][seq] = []
        self.save()

    def format_summary(self) -> str:
        lines = [f"store: {self.path}", "poses:"]
        if not self._doc["poses"]:
            lines.append("  (empty)")
        for name in self.list_poses():
            p = self._doc["poses"][name]
            nq = len(p.get("q") or {})
            lines.append(f"  {name:16}  joints={nq}  {p.get('ts', '')}  {p.get('note', '')}")
        lines.append("sequences:")
        for sn in self.list_sequences():
            steps = self.get_sequence(sn)
            lines.append(f"  {sn}: {steps if steps else '(empty)'}")
        return "\n".join(lines)


def pose_to_rows(qmap: Dict[int, float]) -> str:
    """Pretty print pose."""
    lines = []
    for mid in ARM_JOINT_IDS:
        if mid not in qmap:
            continue
        nm = G1_JOINT_SERIAL_NAMES.get(mid, str(mid))
        lines.append(f"  {mid:2d} {nm:22} {qmap[mid]: .4f}")
    return "\n".join(lines)
