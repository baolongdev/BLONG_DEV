"""
state_api.py — REST API for persistent application state with revision tracking.

Endpoints:
    GET  /api/state           — Full state with revision
    GET  /api/state/{section} — Single section
    PUT  /api/state           — Merge-patch with revision check
    PUT  /api/state/{section} — Replace single section
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import state_store

router = APIRouter()


@router.get("/api/state")
def api_get_state():
    """Read full application state with revision info."""
    snapshot = state_store.get_full_snapshot()
    return JSONResponse(content=snapshot)


@router.get("/api/state/{section}")
def api_get_section(section: str):
    """Read a single state section."""
    val = state_store.get_section(section)
    if val is None:
        return JSONResponse(content={"error": f"section '{section}' not found"}, status_code=404)
    return JSONResponse(content=val)


@router.put("/api/state")
async def api_update_state(request: Request):
    """Merge-patch shared state with optional revision check.

    Body:
        {
            "patch": { ... },               // fields to merge (required)
            "expectedRevision": 25,          // optional: optimistic concurrency
            "clientId": "device-abc"         // optional: for logging
        }

    Legacy format (backward compatible):
        { "visual": {...}, "camera": {...} }  // treated as patch directly
    """
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse(content={"error": "body must be a JSON object"}, status_code=400)

    # Support both new format {"patch": {...}} and legacy format {key: val, ...}
    if "patch" in body and isinstance(body["patch"], dict):
        patch = body["patch"]
        expected_revision = body.get("expectedRevision")
        client_id = body.get("clientId", "")
    else:
        # Legacy format: entire body is the patch
        patch = body
        expected_revision = body.get("expectedRevision")
        client_id = body.get("clientId", "")

    if not isinstance(patch, dict):
        return JSONResponse(content={"error": "patch must be a JSON object"}, status_code=400)

    result, error = state_store.apply_patch(
        patch,
        expected_revision=expected_revision,
        client_id=client_id,
    )

    status_code = 200
    if error == "revision conflict":
        status_code = 409

    return JSONResponse(content=result, status_code=status_code)


@router.put("/api/state/{section}")
async def api_update_section(section: str, request: Request):
    """Replace a single section. Body: new value for the section.

    Supports optional expectedRevision in body.
    """
    body = await request.json()

    # Support { "value": ..., "expectedRevision": N } or bare value
    if isinstance(body, dict) and "value" in body:
        value = body["value"]
        expected_revision = body.get("expectedRevision")
    else:
        value = body
        expected_revision = None

    result, error = state_store.replace_section(
        section, value, expected_revision=expected_revision
    )

    status_code = 200
    if error == "revision conflict":
        status_code = 409

    return JSONResponse(content=result, status_code=status_code)
