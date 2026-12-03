import os
import re
import uuid
from pathlib import Path


_MAC = re.compile(r"^[0-9a-fA-F]{12}$")
_INTERFACE = re.compile(r"^[A-Za-z0-9_.:-]{1,15}$")


def normalize_device_id(value: str) -> str:
    compact = re.sub(r"[^0-9a-fA-F]", "", value or "")
    if not _MAC.fullmatch(compact):
        raise ValueError("Device ID must be a 6-byte MAC address")
    first = int(compact[:2], 16)
    if first & 1:
        raise ValueError("Device ID must be unicast")
    if not any(int(compact[index:index + 2], 16) for index in range(0, 12, 2)):
        raise ValueError("Device ID cannot be the all-zero address")
    compact = compact.lower()
    return ":".join(compact[i:i + 2] for i in range(0, 12, 2))


def device_interface() -> str:
    interface = os.environ.get("G1_XIAOZHI_DEVICE_INTERFACE", "eth0").strip()
    if not _INTERFACE.fullmatch(interface):
        raise RuntimeError("G1_XIAOZHI_DEVICE_INTERFACE must be a network interface name")
    return interface


def device_id_source() -> str:
    """Return whether Xiaozhi identity is pinned or read from a NIC."""
    return "configured_override" if os.environ.get("G1_XIAOZHI_DEVICE_ID", "").strip() else "device_network_interface"


def get_device_id(interface: str | None = None, *, sysfs_root: str | Path = "/sys/class/net") -> str:
    """Return the configured Xiaozhi identity, or read it from the device NIC.

    An explicit ``interface`` argument is intended for NIC inspection/tests and
    bypasses the configured virtual identity. Runtime callers omit it, allowing
    an operator-pinned Device-Id to remain stable through provisioning and
    reconnects.
    """
    if interface is None:
        configured = os.environ.get("G1_XIAOZHI_DEVICE_ID", "").strip()
        if configured:
            try:
                return normalize_device_id(configured)
            except ValueError as exc:
                raise RuntimeError("G1_XIAOZHI_DEVICE_ID must be a valid unicast MAC address") from exc
    interface = interface or device_interface()
    if not _INTERFACE.fullmatch(interface):
        raise RuntimeError("invalid Xiaozhi network interface name")
    address_path = Path(sysfs_root) / interface / "address"
    try:
        address = address_path.read_text(encoding="ascii").strip()
    except OSError as exc:
        raise RuntimeError(
            f"cannot read MAC for interface {interface}; check the interface or set G1_XIAOZHI_DEVICE_INTERFACE"
        ) from exc
    try:
        return normalize_device_id(address)
    except ValueError as exc:
        raise RuntimeError(f"interface {interface} does not have a valid unicast MAC address") from exc


def generate_device_id() -> str:
    """Return the pinned Xiaozhi identity or the configured NIC MAC."""
    return get_device_id()


def synchronize_profile_device_id(profile_id, row=None):
    """Apply an explicit server-side Device-Id override to a saved profile.

    Without an explicit override, the persisted profile identity is authoritative.
    A NIC MAC is only a default for creating a new profile; changing network
    interfaces must not silently change an enrolled Xiaozhi identity.
    """
    from . import storage

    row = row or storage.get_profile(profile_id)
    if not row:
        raise RuntimeError("Xiaozhi profile not found")
    if not os.environ.get("G1_XIAOZHI_DEVICE_ID", "").strip():
        return row
    actual = get_device_id()
    if row.get("device_id") != actual:
        updated = storage.save_profile({"device_id": actual}, profile_id)
        if not updated:
            raise RuntimeError("could not synchronize Xiaozhi device identity")
        return updated
    return row


def stable_client_id(value=None) -> str:
    return str(value or uuid.uuid4())
