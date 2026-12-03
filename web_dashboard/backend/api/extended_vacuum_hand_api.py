"""Narrow, authenticated through the existing application middleware."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool

from drivers.extended_vacuum_hand import client

router = APIRouter(prefix="/api/extended-vacuum-hand", tags=["extended-vacuum-hand"])


class SystemRequest(BaseModel):
    enabled: StrictBool


def _response(result):
    return JSONResponse(content=result, status_code=200 if result["ok"] else 502,
                        headers={"Cache-Control": "no-store"})


@router.get("/status")
def status():
    return _response(client.status())


@router.post("/system")
def system(body: SystemRequest):
    return _response(client.set_system(body.enabled))
