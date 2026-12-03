"""OTA/bootstrap provisioning for a virtual Xiaozhi device.

This module only retrieves configuration. It never downloads or installs
firmware and never fabricates hardware activation proofs.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urljoin, urlparse

import httpx

from . import storage
from .identity import synchronize_profile_device_id


class ProvisioningError(RuntimeError):
    def __init__(self, code: str, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _private_allowed():
    return (os.environ.get("G1_XIAOZHI_ALLOW_PRIVATE_URLS", "0").lower() in {"1", "true", "yes"}
            or os.environ.get("G1_ENV", "production").lower() in {"development", "test"})


def validate_outbound_url(url: str, *, websocket: bool = False) -> str:
    parsed = urlparse(url)
    schemes = {"ws", "wss"} if websocket else {"http", "https"}
    if parsed.scheme not in schemes or not parsed.hostname or parsed.username or parsed.password:
        raise ProvisioningError("INVALID_URL", "URL must use an approved scheme and contain no credentials")
    if parsed.port and not (1 <= parsed.port <= 65535):
        raise ProvisioningError("INVALID_URL", "URL port is invalid")
    host = parsed.hostname
    if host in {"localhost", "localhost.localdomain"}:
        if not _private_allowed() and os.environ.get("G1_ENV", "production") == "production":
            raise ProvisioningError("PRIVATE_URL_BLOCKED", "localhost is blocked in production")
        return url
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme in {"https", "wss"} else 80), type=socket.SOCK_STREAM)}
    except socket.gaierror as exc:
        raise ProvisioningError("DNS_FAILED", f"DNS resolution failed for {host}") from exc
    if not _private_allowed():
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified:
                raise ProvisioningError("PRIVATE_URL_BLOCKED", f"resolved address for {host} is not public")
    return url


def _system_info(row):
    """Build the OTA system-info shape used by Board::GetSystemInfoJson().

    This process is a virtual device, not an ESP32. Report its stable protocol
    identity and application/board identity, and omit ESP-only measurements
    (flash, heap, chip_info, partition table) rather than inventing values.
    """
    return {
        "version": 2,
        "language": "en-US",
        "mac_address": row["device_id"],
        "uuid": row["client_id"],
        "chip_model_name": "virtual-device",
        "application": {
            "name": "unitree-g1-dashboard",
            "version": row.get("app_version") or "1.0.0",
            "idf_version": "not-applicable",
            "elf_sha256": "",
        },
        "board": {
            "type": row.get("virtual_model") or "xiaozhi-virtual-device",
            "name": row.get("name") or "Unitree G1 Xiaozhi",
            "mac": row["device_id"],
        },
    }


def _result_view(row):
    return {
        "mode": row.get("mode", "manual"), "activation_status": row.get("activation_status", "NOT_CONFIGURED"),
        "activation_code": row.get("activation_code"), "activation_message": row.get("activation_message"),
        "activation_timeout_ms": row.get("activation_timeout_ms"), "firmware_version": row.get("firmware_version"),
        "last_provision_error": row.get("last_provision_error"),
    }


async def provision(profile_id):
    row = storage.get_profile(profile_id)
    if not row:
        raise ProvisioningError("NOT_FOUND", "Xiaozhi profile not found")
    try:
        row = synchronize_profile_device_id(profile_id, row)
    except RuntimeError as exc:
        raise ProvisioningError("DEVICE_MAC_UNAVAILABLE", str(exc)) from exc
    ota_url = row.get("ota_url")
    if not ota_url:
        raise ProvisioningError("NOT_CONFIGURED", "OTA URL is not configured")
    validate_outbound_url(ota_url)
    storage.update_provisioning(profile_id, activation_status="PROVISIONING", last_provision_error=None)
    headers = {
        # No ESP32 eFuse serial is available to this virtual client, so use
        # the upstream OTA v1 path. Never claim Activation-Version 2 or send
        # a fabricated Serial-Number/HMAC proof.
        "Activation-Version": "1", "Device-Id": row["device_id"], "Client-Id": row["client_id"],
        "Content-Type": "application/json", "Accept": "application/json",
        "Accept-Language": "en-US", "User-Agent": "unitree-g1-dashboard/3",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0), follow_redirects=False, verify=True) as client:
            response = await client.post(ota_url, headers=headers, json=_system_info(row))
    except httpx.ConnectTimeout as exc:
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED", last_provision_error="connection timeout")
        raise ProvisioningError("TIMEOUT", "OTA connection timed out") from exc
    except httpx.TransportError as exc:
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED", last_provision_error="transport error")
        raise ProvisioningError("NETWORK_ERROR", "OTA transport failed") from exc
    if 300 <= response.status_code < 400:
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED",
                                    last_provision_error="redirect blocked")
        raise ProvisioningError("REDIRECT_BLOCKED", "OTA redirects are blocked")
    if response.status_code in {401, 403}:
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED", last_provision_error=f"HTTP {response.status_code}")
        raise ProvisioningError("AUTH_REJECTED", "OTA authentication was rejected", status_code=response.status_code)
    if response.status_code != 200:
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED", last_provision_error=f"HTTP {response.status_code}")
        raise ProvisioningError("HTTP_ERROR", f"OTA returned HTTP {response.status_code}", status_code=response.status_code)
    try:
        payload = response.json()
    except ValueError as exc:
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED", last_provision_error="invalid JSON")
        raise ProvisioningError("INVALID_RESPONSE", "OTA response is not valid JSON") from exc
    if not isinstance(payload, dict):
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED",
                                    last_provision_error="response must be an object")
        raise ProvisioningError("INVALID_RESPONSE", "OTA response must be an object")
    websocket_cfg = payload.get("websocket") if isinstance(payload.get("websocket"), dict) else {}
    mqtt_cfg = payload.get("mqtt") if isinstance(payload.get("mqtt"), dict) else None
    ws_url = websocket_cfg.get("url")
    if ws_url is not None and not isinstance(ws_url, str):
        storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED",
                                    last_provision_error="invalid WebSocket URL")
        raise ProvisioningError("INVALID_RESPONSE", "OTA WebSocket URL must be a string")
    if ws_url:
        try:
            validate_outbound_url(ws_url, websocket=True)
        except ProvisioningError as exc:
            storage.update_provisioning(profile_id, activation_status="PROVISIONING_FAILED",
                                        last_provision_error=exc.code)
            raise
    activation = payload.get("activation") if isinstance(payload.get("activation"), dict) else {}
    challenge = activation.get("challenge") if isinstance(activation.get("challenge"), str) else None
    code = activation.get("code") if isinstance(activation.get("code"), str) else None
    message = activation.get("message") if isinstance(activation.get("message"), str) else None
    timeout_ms = activation.get("timeout_ms") if isinstance(activation.get("timeout_ms"), int) else None
    activation_signal = bool(code or challenge or message or timeout_ms is not None)
    status = "UNSUPPORTED_HARDWARE_ACTIVATION" if challenge else ("WAITING_FOR_USER" if activation_signal else "NOT_REQUIRED")
    if mqtt_cfg and not ws_url:
        status = "UNSUPPORTED_TRANSPORT"
    fields = {
        "activation_status": status, "activation_code": code, "activation_message": message,
        "activation_challenge": challenge, "activation_timeout_ms": timeout_ms,
        "server_time_ms": (payload.get("server_time") or {}).get("timestamp") if isinstance(payload.get("server_time"), dict) else None,
        "firmware_version": (payload.get("firmware") or {}).get("version") if isinstance(payload.get("firmware"), dict) else None,
        "last_provision_error": "MQTT transport is not supported" if mqtt_cfg and not ws_url else None,
    }
    if ws_url:
        fields["websocket_url"] = ws_url
    result = storage.update_provisioning(profile_id, **fields)
    if websocket_cfg.get("token"):
        storage.save_profile({"device_id": row["device_id"], "name": row["name"], "websocket_url": ws_url or row["websocket_url"], "token": websocket_cfg["token"], "mode": "ota", "ota_url": row["ota_url"], "virtual_model": row.get("virtual_model"), "app_version": row.get("app_version"), "protocol_version": row["protocol_version"], "auto_reconnect": bool(row["auto_reconnect"])}, profile_id)
        result = storage.get_profile(profile_id)
    return {"ok": True, "profile": storage._view(result), "provisioning": _result_view(result), "mqtt_present": bool(mqtt_cfg)}
