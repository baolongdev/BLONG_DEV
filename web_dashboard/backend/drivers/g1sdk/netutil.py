"""Network interface resolution — port nội bộ từ arm_ctrl/controller.py
(chỉ 2 hàm list_interfaces()/resolve_network(), không cần gì khác của
ArmActionController). Không đụng DDS/unitree_sdk2py — chỉ đọc /sys/class/net.
"""

from pathlib import Path
from typing import List, Optional


def list_interfaces() -> List[str]:
    base = Path("/sys/class/net")
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.name != "lo")


def resolve_network(network: Optional[str]) -> Optional[str]:
    if network is None:
        return None
    n = network.strip()
    if n in ("", "auto", "none", "-"):
        return None
    available = list_interfaces()
    # Prefer interfaces that are UP with carrier for clearer errors
    oper = {}
    for name in available:
        p = Path(f"/sys/class/net/{name}/operstate")
        oper[name] = p.read_text().strip() if p.exists() else "?"
    if n not in available and not Path(f"/sys/class/net/{n}").exists():
        hint = ", ".join(f"{i}({oper.get(i, '?')})" for i in available) or "(none)"
        raise RuntimeError(
            f"Interface {n!r} not found. Available: {hint}\n"
            f"  Robot LAN is usually eth1 (192.168.123.x). Try: -n eth1"
        )
    state = oper.get(n, "?")
    if state in ("down", "lowerlayerdown", "notpresent"):
        up = [i for i, s in oper.items() if s == "up"]
        raise RuntimeError(
            f"Interface {n!r} is {state} (no link). "
            f"UP interfaces: {', '.join(up) or '(none)'}\n"
            f"  Try: -n eth1   (robot LAN) or -n auto"
        )
    return n
