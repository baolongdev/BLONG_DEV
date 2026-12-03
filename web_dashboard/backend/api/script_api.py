"""
script_api.py — Chạy kịch bản (ScriptPanel.jsx) Ở BACKEND, sống qua reload.

    POST /api/script/run        — nhận nguyên đồ thị {nodes, edges} hiện tại, bắt
                                  đầu chạy trong thread nền (xem drivers/script_runner.py)
    POST /api/script/stop       — dừng kịch bản đang chạy (hợp tác — dừng ở ranh
                                  giới bước hiện tại, không cắt ngang một lệnh đang gửi)
    GET  /api/script/status     — {running, active_node_id, msg, error}, an toàn để poll
    GET  /api/script/definition — trả cây blocks {version, blocks} LƯU TRÊN BACKEND
    POST /api/script/definition — lưu cây blocks xuống file trên backend (nguồn sự thật)

Backend là nguồn sự thật cho việc sửa/lưu kịch bản — frontend chỉ gọi API để
show và lưu, KHÔNG còn dùng localStorage. Script lưu xuống file JSON
(script_definition.json) trong thư mục backend, bền vững qua restart backend.
"""

import json
import re
import time
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from drivers import script_runner

router = APIRouter(tags=["script"])

_SCRIPT_FILE = Path(__file__).resolve().parent / "script_definition.json"
_SCRIPTS_DIR = Path(__file__).resolve().parent / "saved_scripts"
_lock = threading.Lock()
_NAME_RE = re.compile(r"^[^/\\]{1,80}$")


def _script_path(name: str) -> Path:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name.strip()):
        raise ValueError("tên kịch bản không hợp lệ")
    return _SCRIPTS_DIR / f"{name.strip()}.json"


def _load_script() -> dict:
    """Đọc cây blocks từ file. Trả {"version": "ok", "definition": {...}} dạng
    chuẩn. Nếu chưa có file/hỏng → trả kịch bản trống."""
    try:
        with _lock:
            if _SCRIPT_FILE.exists():
                with open(_SCRIPT_FILE, "r", encoding="utf-8") as f:
                    return {"ok": True, "definition": json.load(f)}
    except Exception:
        pass
    return {"ok": True, "definition": {"version": 2, "blocks": []}}


def _save_script(definition: dict) -> dict:
    """Ghi cây blocks xuống file. Trả kết quả để frontend biết thành công."""
    try:
        with _lock:
            tmp = _SCRIPT_FILE.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(definition, f, ensure_ascii=False)
            tmp.replace(_SCRIPT_FILE)
        return {"ok": True}
    except Exception as error:
        return {"ok": False, "error": f"không lưu được kịch bản: {error}"}


def _list_saved_scripts() -> dict:
    with _lock:
        _SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
        items = []
        for path in sorted(_SCRIPTS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            items.append({"name": path.stem, "updated_at": path.stat().st_mtime})
        return {"ok": True, "scripts": items}


class ScriptGraph(BaseModel):
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]


class ScriptDefinition(BaseModel):
    version: int = 2
    blocks: Optional[List[Dict[str, Any]]] = None


class NamedScript(ScriptDefinition):
    name: str


@router.get("/api/script/definition")
def api_script_definition_get():
    return JSONResponse(content=_load_script())


@router.post("/api/script/definition")
def api_script_definition_save(definition: ScriptDefinition):
    body = definition.model_dump()
    result = _save_script(body)
    return JSONResponse(content=result)


@router.get("/api/script/saved")
def api_script_saved_list():
    return JSONResponse(content=_list_saved_scripts())


@router.get("/api/script/saved/{name}")
def api_script_saved_get(name: str):
    try:
        path = _script_path(name)
        with _lock:
            if not path.exists(): return JSONResponse(status_code=404, content={"ok": False, "error": "không tìm thấy kịch bản"})
            return JSONResponse(content={"ok": True, "name": path.stem, "definition": json.loads(path.read_text(encoding="utf-8"))})
    except (ValueError, OSError, json.JSONDecodeError) as error:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(error)})


@router.post("/api/script/saved")
def api_script_saved_save(script: NamedScript):
    try:
        path = _script_path(script.name)
        with _lock:
            _SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": script.version, "blocks": script.blocks}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        return JSONResponse(content={"ok": True, "name": path.stem, "updated_at": time.time()})
    except (ValueError, OSError) as error:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(error)})


@router.patch("/api/script/saved/{name}")
def api_script_saved_rename(name: str, script: NamedScript):
    try:
        old, new = _script_path(name), _script_path(script.name)
        with _lock:
            if not old.exists(): return JSONResponse(status_code=404, content={"ok": False, "error": "không tìm thấy kịch bản"})
            if new.exists() and old != new: return JSONResponse(status_code=409, content={"ok": False, "error": "tên kịch bản đã tồn tại"})
            old.replace(new)
        return JSONResponse(content={"ok": True, "name": new.stem})
    except (ValueError, OSError) as error:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(error)})


@router.delete("/api/script/saved/{name}")
def api_script_saved_delete(name: str):
    try:
        path = _script_path(name)
        with _lock:
            if not path.exists(): return JSONResponse(status_code=404, content={"ok": False, "error": "không tìm thấy kịch bản"})
            path.unlink()
        return JSONResponse(content={"ok": True})
    except (ValueError, OSError) as error:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(error)})


@router.post("/api/script/run")
def api_script_run(graph: ScriptGraph):
    return JSONResponse(content=script_runner.start(graph.model_dump()))


@router.post("/api/script/stop")
def api_script_stop():
    return JSONResponse(content=script_runner.stop())


@router.get("/api/script/status")
def api_script_status():
    return JSONResponse(content=script_runner.status())
