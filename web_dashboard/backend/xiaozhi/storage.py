import base64
import hashlib
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

from cryptography.fernet import Fernet, InvalidToken

from .identity import normalize_device_id, stable_client_id


_lock = threading.RLock()


def _path():
    return os.environ.get("G1_XIAOZHI_DB", os.path.join(os.path.dirname(__file__), "xiaozhi.sqlite3"))


def _fernet():
    secret = os.environ.get("G1_XIAOZHI_SECRET_KEY", "")
    if not secret:
        raise RuntimeError("G1_XIAOZHI_SECRET_KEY is required when a Xiaozhi token is configured")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(key)


def _db():
    db = sqlite3.connect(_path(), timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS xiaozhi_profiles (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, device_id TEXT NOT NULL,
        client_id TEXT NOT NULL, websocket_url TEXT NOT NULL,
        protocol_version INTEGER NOT NULL, token_ciphertext TEXT,
        auto_reconnect INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )""")
    columns = {
        "mode": "TEXT NOT NULL DEFAULT 'manual'",
        "ota_url": "TEXT",
        "virtual_model": "TEXT",
        "app_version": "TEXT",
        "activation_status": "TEXT NOT NULL DEFAULT 'NOT_CONFIGURED'",
        "activation_code": "TEXT",
        "activation_message": "TEXT",
        "activation_challenge": "TEXT",
        "activation_timeout_ms": "INTEGER",
        "server_time_ms": "INTEGER",
        "firmware_version": "TEXT",
        "last_provision_error": "TEXT",
        "mcp_enabled": "INTEGER NOT NULL DEFAULT 0",
        "mcp_policy": "TEXT NOT NULL DEFAULT 'read-only'",
        "mcp_tools_json": "TEXT NOT NULL DEFAULT '[]'",
        "mcp_timeout_ms": "INTEGER NOT NULL DEFAULT 2000",
        "mcp_max_concurrency": "INTEGER NOT NULL DEFAULT 2",
    }
    existing = {row[1] for row in db.execute("PRAGMA table_info(xiaozhi_profiles)")}
    for name, definition in columns.items():
        if name not in existing:
            db.execute(f"ALTER TABLE xiaozhi_profiles ADD COLUMN {name} {definition}")
    db.commit()
    return db


def _now():
    return datetime.now(timezone.utc).isoformat()


def _token_encrypt(token):
    return _fernet().encrypt(token.encode()).decode() if token else None


def _token_decrypt(value):
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Xiaozhi token cannot be decrypted") from exc


def _view(row):
    activation_status = row["activation_status"]
    if row["activation_challenge"]:
        activation_status = "UNSUPPORTED_HARDWARE_ACTIVATION"
    elif row["activation_code"] or (row["activation_message"] and activation_status == "WAITING_FOR_USER"):
        activation_status = "WAITING_FOR_USER"
    elif activation_status == "ACTIVATED":
        activation_status = "NOT_CONFIGURED"
    elif activation_status in {"UNSUPPORTED_HARDWARE_ACTIVATION", "WAITING_FOR_USER"}:
        activation_status = "NOT_CONFIGURED"
    return {"id": row["id"], "name": row["name"], "device_id": row["device_id"],
            "client_id": row["client_id"], "websocket_url": row["websocket_url"],
            "protocol_version": row["protocol_version"],
            "token_configured": bool(row["token_ciphertext"]),
            "auto_reconnect": bool(row["auto_reconnect"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "mode": row["mode"], "ota_url": row["ota_url"],
            "virtual_model": row["virtual_model"], "app_version": row["app_version"],
            "activation_status": activation_status,
            "activation_code": row["activation_code"],
            "activation_message": row["activation_message"],
            "activation_timeout_ms": row["activation_timeout_ms"],
            "firmware_version": row["firmware_version"],
            "last_provision_error": row["last_provision_error"],
            "mcp_enabled": bool(row["mcp_enabled"]), "mcp_policy": row["mcp_policy"],
            "mcp_tools": json.loads(row["mcp_tools_json"] or "[]"),
            "mcp_timeout_ms": row["mcp_timeout_ms"], "mcp_max_concurrency": row["mcp_max_concurrency"]}


def list_profiles():
    with _lock, _db() as db:
        return [_view(row) for row in db.execute("SELECT * FROM xiaozhi_profiles ORDER BY created_at")]


def get_profile(profile_id):
    with _lock, _db() as db:
        row = db.execute("SELECT * FROM xiaozhi_profiles WHERE id = ?", (str(profile_id),)).fetchone()
        return dict(row) if row else None


def save_profile(data, profile_id=None):
    device_id = normalize_device_id(data["device_id"])
    client_id = stable_client_id(data.get("client_id"))
    now = _now()
    with _lock, _db() as db:
        if profile_id:
            current = db.execute("SELECT * FROM xiaozhi_profiles WHERE id = ?", (str(profile_id),)).fetchone()
            if not current:
                return None
            identity_changed = current["device_id"] != device_id
            next_mode = data.get("mode", current["mode"])
            next_ota_url = data.get("ota_url", current["ota_url"])
            ota_endpoint_changed = next_mode == "ota" and next_ota_url != current["ota_url"]
            provisioning_config_changed = identity_changed or any(
                data.get(key, current[key]) != current[key]
                for key in ("mode", "ota_url", "virtual_model", "app_version", "protocol_version")
            )
            token = data.get("token")
            # Credentials provisioned by an old OTA host must not silently be
            # reused with a different OTA host. An explicitly supplied token
            # in this same update is retained.
            ciphertext = (None if ota_endpoint_changed else current["token_ciphertext"]) if token is None else _token_encrypt(token)
            websocket_url = data.get("websocket_url", "" if ota_endpoint_changed else current["websocket_url"])
            db.execute("""UPDATE xiaozhi_profiles SET name=?, device_id=?, websocket_url=?,
                protocol_version=?, token_ciphertext=?, auto_reconnect=?, mode=?, ota_url=?,
                virtual_model=?, app_version=?, mcp_enabled=?, mcp_tools_json=?, updated_at=? WHERE id=?""",
                (data.get("name", current["name"]), device_id, websocket_url,
                 data.get("protocol_version", current["protocol_version"]), ciphertext,
                 int(data.get("auto_reconnect", bool(current["auto_reconnect"]))),
                 data.get("mode", current["mode"]), data.get("ota_url", current["ota_url"]),
                 data.get("virtual_model", current["virtual_model"]), data.get("app_version", current["app_version"]),
                 int(data.get("mcp_enabled", bool(current["mcp_enabled"]))),
                 json.dumps(data.get("mcp_tools", json.loads(current["mcp_tools_json"] or "[]")), separators=(",", ":")),
                 now, str(profile_id)))
            if provisioning_config_changed:
                # Activation data and endpoints are bound to the identity and
                # OTA configuration that produced them. Never carry stale
                # activation state across a relevant configuration change.
                db.execute("""UPDATE xiaozhi_profiles SET activation_status='NOT_CONFIGURED',
                    activation_code=NULL, activation_message=NULL, activation_challenge=NULL,
                    activation_timeout_ms=NULL, server_time_ms=NULL, firmware_version=NULL,
                    last_provision_error=NULL WHERE id=?""", (str(profile_id),))
            profile_id = str(profile_id)
        else:
            profile_id = str(uuid.uuid4())
            db.execute("""INSERT INTO xiaozhi_profiles
                (id,name,device_id,client_id,websocket_url,protocol_version,token_ciphertext,
                 auto_reconnect,created_at,updated_at,mode,ota_url,virtual_model,app_version)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (profile_id, data["name"], device_id, client_id, data["websocket_url"],
                 data.get("protocol_version", 1), _token_encrypt(data.get("token")),
                 int(data.get("auto_reconnect", True)), now, now, data.get("mode", "manual"),
                 data.get("ota_url"), data.get("virtual_model", "xiaozhi-virtual-device"),
                 data.get("app_version", "1.0.0")))
            db.execute("UPDATE xiaozhi_profiles SET mcp_enabled=?, mcp_tools_json=? WHERE id=?",
                       (int(bool(data.get("mcp_enabled", False))), json.dumps(data.get("mcp_tools") or [], separators=(",", ":")), profile_id))
        db.commit()
        row = db.execute("SELECT * FROM xiaozhi_profiles WHERE id = ?", (profile_id,)).fetchone()
        return dict(row)


def delete_profile(profile_id):
    with _lock, _db() as db:
        cur = db.execute("DELETE FROM xiaozhi_profiles WHERE id = ?", (str(profile_id),))
        db.commit()
        return cur.rowcount > 0


def token_for(row):
    return _token_decrypt(row.get("token_ciphertext"))


def update_provisioning(profile_id, **fields):
    allowed = {"activation_status", "activation_code", "activation_message", "activation_challenge",
               "activation_timeout_ms", "server_time_ms", "firmware_version", "last_provision_error",
               "websocket_url"}
    values = {key: value for key, value in fields.items() if key in allowed}
    if not values:
        return get_profile(profile_id)
    values["updated_at"] = _now()
    assignments = ", ".join(f"{key}=?" for key in values)
    with _lock, _db() as db:
        db.execute(f"UPDATE xiaozhi_profiles SET {assignments} WHERE id=?", (*values.values(), str(profile_id)))
        db.commit()
    return get_profile(profile_id)


def update_mcp(profile_id, *, enabled=None, policy=None, tools=None, timeout_ms=None, max_concurrency=None):
    fields = {}
    if enabled is not None:
        fields["mcp_enabled"] = int(bool(enabled))
    if policy is not None:
        fields["mcp_policy"] = policy
    if tools is not None:
        fields["mcp_tools_json"] = json.dumps(list(tools), separators=(",", ":"))
    if timeout_ms is not None:
        fields["mcp_timeout_ms"] = max(250, min(int(timeout_ms), 10000))
    if max_concurrency is not None:
        fields["mcp_max_concurrency"] = max(1, min(int(max_concurrency), 4))
    if not fields:
        return get_profile(profile_id)
    fields["updated_at"] = _now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, _db() as db:
        db.execute(f"UPDATE xiaozhi_profiles SET {assignments} WHERE id=?", (*fields.values(), str(profile_id)))
        db.commit()
    return get_profile(profile_id)
