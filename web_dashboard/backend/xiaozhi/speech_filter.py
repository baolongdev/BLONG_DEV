"""Small, deterministic filters for the robot microphone voice path.

The STT filter is deliberately conservative: it only blocks well-known
broadcast/advertisement phrases and never invents a replacement transcript.
"""

from __future__ import annotations

import re
import unicodedata


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.replace("đ", "d")
    return " ".join(text.split())


# Keep this list narrow and explicit.  These are common TV/video phrases that
# were observed as phantom STT turns in the robot's room, not user commands.
HALLUCINATION_PATTERNS = (
    "la la school",
    "lalaschool",
    "ghien mi go",
    "ghien mi gõ",
    "subscribe",
    "dang ky kenh",
    "đăng ký kênh",
    "cam on ... da theo doi",
    "cam on da theo doi",
    "cam on ban da xem",
    "da theo doi kenh",
    "da xem video",
    "like va share",
    "like and share",
    "nut chuong",
    "nút chuông",
    "vietsub",
)


def hallucination_match(text: str) -> str | None:
    normalized = _fold(text)
    for pattern in HALLUCINATION_PATTERNS:
        folded = _fold(pattern)
        if folded and folded in normalized:
            return folded
    # Catch the variable part of common Vietnamese call-to-action sentences
    # without blocking ordinary conversation containing just “cảm ơn”.
    if re.search(r"\b(kenh|channel)\b.*\b(subscribe|dang ky)\b", normalized):
        return "channel subscribe"
    if re.search(r"\b(share|like)\b.*\b(nut chuong|bell)\b", normalized):
        return "like/share bell"
    if re.search(r"\bcam on (?:cac )?ban da theo doi(?: va hen gap lai)?\b", normalized):
        return "video sign-off"
    return None


def is_hallucinated_stt(text: str) -> bool:
    return hallucination_match(text) is not None
