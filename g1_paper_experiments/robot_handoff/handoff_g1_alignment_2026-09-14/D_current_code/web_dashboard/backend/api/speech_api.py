"""speech_api.py — chỉnh câu thoại TTS theo sự kiện (trang ẩn /speech).

    GET  /api/speech/catalog   — toàn bộ event: câu mặc định + override đã lưu
                                 + câu đang dùng thật, cả 2 ngôn ngữ
    PUT  /api/speech/catalog   — lưu/xoá override MỘT event × MỘT ngôn ngữ
                                 (text rỗng = xoá override, dùng lại mặc định)
    POST /api/speech/preview   — phát thử một câu bất kỳ qua loa robot,
                                 KHÔNG lưu — để nghe trước khi lưu
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import io
import wave

import state_store
from drivers import speech_catalog

router = APIRouter(tags=["speech"])


@router.get("/api/speech/catalog")
def api_speech_catalog_get():
    return JSONResponse(content=speech_catalog.get_catalog())


class SpeechOverrideRequest(BaseModel):
    key: str
    locale: str
    text: str = ""


@router.put("/api/speech/catalog")
def api_speech_catalog_set(req: SpeechOverrideRequest):
    lang = speech_catalog.normalize_locale(req.locale)
    if req.key not in speech_catalog.list_event_keys():
        return JSONResponse(content={"ok": False, "error": f"event không hợp lệ: {req.key}"})
    overrides = dict(state_store.get_section("speechOverrides") or {})
    override_key = f"{lang}:{req.key}"
    text = req.text.strip()
    if text:
        overrides[override_key] = text
    else:
        overrides.pop(override_key, None)
    state_store.replace_section("speechOverrides", overrides)
    return JSONResponse(content={"ok": True, "catalog": speech_catalog.get_catalog()[req.key]})


class SpeechPreviewRequest(BaseModel):
    text: str
    locale: str = "vi"


class SpeechSaveRequest(SpeechPreviewRequest):
    name: str


@router.post("/api/speech/preview")
def api_speech_preview(req: SpeechPreviewRequest):
    from drivers import audio, tts
    try:
        pcm = tts.synthesize_preview(req.text, req.locale)
    except Exception as e:  # noqa: BLE001 — bất kỳ lỗi tổng hợp/ffmpeg nào đều là lỗi thường gặp
        return JSONResponse(content={"ok": False, "error": str(e)})
    return JSONResponse(content=audio.play_pcm(pcm, name="tts-preview"))


@router.post("/api/speech/save")
def api_speech_save(req: SpeechSaveRequest):
    """Tổng hợp câu thoại thành WAV chuẩn và lưu vào thư viện âm thanh."""
    from drivers import audio, tts
    try:
        pcm = tts.synthesize_preview(req.text, req.locale)
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
            wav.writeframes(pcm)
        return JSONResponse(content=audio.save_to_library(out.getvalue(), req.name))
    except Exception as e:  # noqa: BLE001
        return JSONResponse(content={"ok": False, "error": str(e)})
