"""api/speech_api.py — GET/PUT catalog + POST preview."""

import pytest
from fastapi.testclient import TestClient

import server
import state_store

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _clean_overrides(tmp_path, monkeypatch):
    """Isolate each test with a temporary state.json (own override store)."""
    monkeypatch.setattr(state_store, "_STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(state_store, "_revision", 0)
    yield


def test_catalog_get_lists_every_event_with_default_and_effective():
    body = client.get("/api/speech/catalog").json()
    assert "emergencyStop" in body
    entry = body["emergencyStop"]
    assert entry["vi"]["override"] == ""
    assert entry["vi"]["effective"] == entry["vi"]["default"]
    assert entry["en"]["default"] != entry["vi"]["default"]


def test_catalog_put_saves_override_and_get_reflects_it():
    result = client.put("/api/speech/catalog", json={
        "key": "emergencyStop", "locale": "vi", "text": "Câu tuỳ chỉnh.",
    })
    assert result.json()["ok"] is True

    body = client.get("/api/speech/catalog").json()
    assert body["emergencyStop"]["vi"]["override"] == "Câu tuỳ chỉnh."
    assert body["emergencyStop"]["vi"]["effective"] == "Câu tuỳ chỉnh."
    # Chỉnh MỘT event/ngôn ngữ không được xoá override của event khác — đây
    # chính là lý do speechOverrides dùng key phẳng "locale:event" thay vì
    # lồng {locale: {event: text}} (apply_patch chỉ merge nông một cấp).
    second = client.put("/api/speech/catalog", json={
        "key": "batteryLow", "locale": "vi", "text": "Pin yếu tuỳ chỉnh.",
    })
    assert second.json()["ok"] is True
    body2 = client.get("/api/speech/catalog").json()
    assert body2["emergencyStop"]["vi"]["override"] == "Câu tuỳ chỉnh."
    assert body2["batteryLow"]["vi"]["override"] == "Pin yếu tuỳ chỉnh."


def test_catalog_put_blank_text_clears_override():
    client.put("/api/speech/catalog", json={
        "key": "emergencyStop", "locale": "vi", "text": "Câu tuỳ chỉnh.",
    })
    result = client.put("/api/speech/catalog", json={
        "key": "emergencyStop", "locale": "vi", "text": "  ",
    })
    assert result.json()["ok"] is True
    body = client.get("/api/speech/catalog").json()
    assert body["emergencyStop"]["vi"]["override"] == ""


def test_catalog_put_rejects_unknown_event():
    result = client.put("/api/speech/catalog", json={
        "key": "notARealEvent", "locale": "vi", "text": "abc",
    })
    assert result.json()["ok"] is False


def test_preview_plays_synthesized_pcm(monkeypatch):
    from drivers import audio, tts
    monkeypatch.setattr(tts, "synthesize_preview", lambda text, locale=None: b"\x00\x01" * 10)
    calls = []
    monkeypatch.setattr(audio, "play_pcm", lambda pcm, name="tts": calls.append((pcm, name)) or {"ok": True})
    result = client.post("/api/speech/preview", json={"text": "xin chào", "locale": "vi"})
    assert result.json()["ok"] is True
    assert calls and calls[0][0] == b"\x00\x01" * 10


def test_preview_reports_synthesis_failure_without_crashing(monkeypatch):
    from drivers import tts
    monkeypatch.setattr(
        tts, "synthesize_preview",
        lambda text, locale=None: (_ for _ in ()).throw(RuntimeError("thiếu gTTS")),
    )
    result = client.post("/api/speech/preview", json={"text": "xin chào", "locale": "vi"})
    body = result.json()
    assert body["ok"] is False
    assert "thiếu gTTS" in body["error"]
