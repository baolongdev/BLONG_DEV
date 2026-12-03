import state_store
from drivers import speech_catalog, tts


def test_catalog_normalizes_locale_and_contains_natural_vietnamese():
    assert speech_catalog.normalize_locale("vi-VN") == "vi"
    assert speech_catalog.normalize_locale("unknown") == "vi"
    text = speech_catalog.get_message("emergencyStop", "vi-VN")
    assert "dừng khẩn cấp" in text
    assert text.endswith(".")


def test_get_message_prefers_saved_override_over_default(monkeypatch):
    monkeypatch.setattr(
        state_store, "get_section",
        lambda section: {"vi:emergencyStop": "Câu tuỳ chỉnh."} if section == "speechOverrides" else {},
    )
    assert speech_catalog.get_message("emergencyStop", "vi") == "Câu tuỳ chỉnh."
    # Ngôn ngữ khác không override — vẫn dùng mặc định.
    assert speech_catalog.get_message("emergencyStop", "en") != "Câu tuỳ chỉnh."


def test_get_message_falls_back_to_default_when_override_is_blank(monkeypatch):
    monkeypatch.setattr(
        state_store, "get_section",
        lambda section: {"vi:emergencyStop": ""} if section == "speechOverrides" else {},
    )
    assert "dừng khẩn cấp" in speech_catalog.get_message("emergencyStop", "vi")


def test_get_catalog_reports_default_override_and_effective(monkeypatch):
    monkeypatch.setattr(
        state_store, "get_section",
        lambda section: {"vi:emergencyStop": "Câu tuỳ chỉnh."} if section == "speechOverrides" else {},
    )
    entry = speech_catalog.get_catalog()["emergencyStop"]
    assert entry["vi"]["override"] == "Câu tuỳ chỉnh."
    assert entry["vi"]["effective"] == "Câu tuỳ chỉnh."
    assert entry["vi"]["default"] != "Câu tuỳ chỉnh."
    assert entry["en"]["override"] == ""
    assert entry["en"]["effective"] == entry["en"]["default"]


def test_render_event_caches_speech_and_prepends_category_cue(tmp_path, monkeypatch):
    calls = []

    def fake_synthesize(text, locale, output):
        calls.append((text, locale))
        output.write_bytes(b"\x01\x00" * 100)

    monkeypatch.setattr(tts, "TTS_CACHE_DIR", tmp_path)
    monkeypatch.setattr(tts, "_synthesize_speech", fake_synthesize)
    pcm1, meta1 = tts.render_event("destinationReached", "success", "vi")
    pcm2, meta2 = tts.render_event("destinationReached", "success", "vi")

    assert len(calls) == 1
    assert pcm1 == pcm2
    assert pcm1.endswith(b"\x01\x00" * 100)
    assert len(pcm1) > 200
    assert meta1["cached"] is False
    assert meta2["cached"] is True
