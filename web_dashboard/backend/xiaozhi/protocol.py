import json


CLIENT_HELLO = {
    "type": "hello", "version": 1,
    "features": {"mcp": False, "aec": False},
    "transport": "websocket",
    "audio_params": {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60},
}


def decode_text(message):
    if not isinstance(message, str):
        return None
    try:
        value = json.loads(message)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def authorization_header(token):
    """Match the upstream client's Bearer handling without double-prefixing."""
    value = str(token or "").strip()
    if not value:
        return None
    if "\r" in value or "\n" in value:
        raise ValueError("Xiaozhi token contains invalid header characters")
    return value if value.casefold().startswith("bearer ") else f"Bearer {value}"


def valid_server_hello(message):
    return (isinstance(message, dict) and message.get("type") == "hello"
            and message.get("transport") == "websocket")


def negotiated_audio_params(message):
    """Validate the Opus downlink parameters we can actually play on G1.

    The speaker bridge accepts mono PCM16. Opus supports a finite set of
    decoder rates; accepting an arbitrary rate or stereo and then marking the
    connection READY leads to decoder errors or distorted speaker output.
    Older server hellos without audio_params retain the dashboard's 24 kHz
    mono default.
    """
    raw = message.get("audio_params")
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("audio_params must be an object")

    audio_format = raw.get("format", "opus")
    if audio_format != "opus":
        raise ValueError("server downlink format must be opus")

    sample_rate = raw.get("sample_rate", 24000)
    channels = raw.get("channels", 1)
    frame_duration = raw.get("frame_duration", 60)
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or sample_rate not in {8000, 12000, 16000, 24000, 48000}:
        raise ValueError("unsupported Opus sample_rate")
    if isinstance(channels, bool) or not isinstance(channels, int) or channels != 1:
        raise ValueError("server downlink must be mono for the G1 speaker")
    if isinstance(frame_duration, bool) or not isinstance(frame_duration, int) or frame_duration not in {10, 20, 40, 60, 120}:
        raise ValueError("unsupported Opus frame_duration")
    return {"format": "opus", "sample_rate": sample_rate,
            "channels": channels, "frame_duration": frame_duration}
