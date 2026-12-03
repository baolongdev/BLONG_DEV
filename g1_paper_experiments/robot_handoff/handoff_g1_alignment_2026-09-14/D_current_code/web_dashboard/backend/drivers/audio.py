#!/usr/bin/env python3
"""
audio.py — Âm thanh của G1: âm lượng loa + luồng mic.

Hai nguồn khác nhau, đừng lẫn:

  1. ÂM LƯỢNG — qua RPC `AudioClient.GetVolume()` (service rt/api/audiohub).
     Là RPC nên có thể timeout; xem chú thích ở _refresh_volume().

  2. MIC — topic `rt/audio_msg` (unitree_go/AudioData_).
     Đo trên robot này: 0 gói trong 6 s, tức mic KHÔNG phát sẵn. Nó chỉ chạy khi
     firmware bật ghi âm. Vì vậy "không có gói" là trạng thái BÌNH THƯỜNG, phải
     báo là "không phát" chứ không phải lỗi.

Vì sao dùng g1/audio chứ không phải a2/audio: SDK có hai AudioClient, `a2` là
cho robot A2. Cùng tên hàm nhưng khác service name, gọi nhầm thì RPC treo tới
timeout rồi trả lỗi khó hiểu.

PHÁT FILE: play_wav_bytes() nhận WAV người dùng upload. Robot CHỈ nhận PCM
16 kHz / mono / 16-bit (xem example/g1/audio của SDK) — file thường không đúng
định dạng đó, nên module tự chuyển bằng audioop thay vì bắt người dùng đi
convert tay. Không dùng ffmpeg: máy này không có.

TTS sự kiện nằm ở drivers/tts.py; upload/phát WAV vẫn là một đường độc lập.
"""

import audioop
import io
import re
import threading
import time
import wave
from pathlib import Path
from typing import Optional, Tuple

from . import dds

TOPIC_AUDIO = "rt/audio_msg"

# Nhịp hỏi âm lượng. Âm lượng gần như không đổi, và mỗi lần hỏi là một RPC —
# hỏi dày chỉ làm nghẽn thêm kênh sport/audiohub vốn đã đông.
VOLUME_POLL_S = 5.0
# Quá ngần này không có gói mic = luồng không chạy.
MIC_STALE_S = 2.0
# RPC timeout: audiohub trả lời nhanh, 2 s là quá đủ.
RPC_TIMEOUT_S = 2.0

_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_subscriber = None
_client = None

_volume: Optional[int] = None
_volume_ts: float = 0.0
_volume_err: Optional[str] = None

_mic_count: int = 0
_mic_bytes: int = 0
_mic_ts: float = 0.0
_err: Optional[str] = None


def _on_audio(msg):
    """Callback mic. CHỈ đếm, không giữ PCM.

    Giữ lại buffer âm thanh ở đây là ghi âm — không phải việc của một endpoint
    trạng thái, và tốn bộ nhớ vô ích khi không ai nghe.
    """
    global _mic_count, _mic_bytes, _mic_ts
    try:
        n = len(bytes(msg.data))
    except Exception:
        n = 0
    with _lock:
        _mic_count += 1
        _mic_bytes += n
        _mic_ts = time.time()


def _refresh_volume():
    """Một lượt hỏi âm lượng. Không raise — lỗi RPC ghi vào _volume_err.

    Giữ giá trị cũ khi RPC lỡ: âm lượng không tự đổi, nên một lần timeout
    KHÔNG phải bằng chứng nó thay đổi. Xoá về None sẽ làm UI nhấp nháy đúng
    kiểu FSM đã gặp.
    """
    global _volume, _volume_ts, _volume_err
    if _client is None:
        return
    try:
        code, data = _client.GetVolume()
        if code == 0 and isinstance(data, dict) and "volume" in data:
            with _lock:
                _volume = int(data["volume"])
                _volume_ts = time.time()
                _volume_err = None
        elif code == 3104:
            # AudioHub đôi lúc trả NO-REPLY khi DDS đang tải cao. Giữ âm lượng
            # trước đó và không biến lỗi tạm thời thành cảnh báo đỏ trên UI.
            with _lock:
                _volume_err = None
        else:
            with _lock:
                _volume_err = f"GetVolume code={code}"
    except Exception as e:
        with _lock:
            _volume_err = f"{type(e).__name__}: {e}"


def _reader_thread(iface: Optional[str]):
    global _subscriber, _client, _err

    if iface:
        for _ in range(30):
            if _stop_event.is_set():
                return
            ok, err = dds.ensure_factory(iface)
            if ok:
                break
            _stop_event.wait(1.0)
        else:
            _err = f"DDS chưa sẵn sàng trên {iface}: {err}"
            print(f"[audio] {_err}")
            return
    else:
        for _ in range(30):
            if _stop_event.is_set():
                return
            if dds._factory_iface is not None:
                break
            _stop_event.wait(1.0)
        else:
            print("[audio] DDS factory chưa init — bỏ qua âm thanh")
            return

    dds.ensure_sdk_path()
    try:
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.g1.audio.g1_audio_client import AudioClient
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import AudioData_
    except ImportError as e:
        _err = f"unitree_sdk2py không dùng được: {e}"
        print(f"[audio] {_err}")
        return

    # entity_lock: AudioClient.Init() tạo entity DDS — cyclonedds encode
    # TypeObject không thread-safe khi trùng lúc với livox/odom/bms.
    try:
        with dds.entity_lock:
            c = AudioClient()
            c.SetTimeout(RPC_TIMEOUT_S)
            c.Init()
        _client = c
        print("[audio] AudioClient sẵn sàng (rt/api/audiohub)")
    except Exception as e:
        _err = f"AudioClient lỗi: {e}"
        print(f"[audio] {_err}")

    try:
        with dds.entity_lock:
            _subscriber = ChannelSubscriber(TOPIC_AUDIO, AudioData_)
            _subscriber.Init(_on_audio, 10)
        print(f"[audio] subscribed to {TOPIC_AUDIO}")
    except Exception as e:
        print(f"[audio] subscribe {TOPIC_AUDIO} error: {e}")

    while not _stop_event.wait(VOLUME_POLL_S):
        _refresh_volume()


def start(iface: Optional[str] = None) -> bool:
    global _thread
    if _thread is not None and _thread.is_alive():
        return True
    _stop_event.clear()
    _thread = threading.Thread(
        target=_reader_thread, args=(iface,), daemon=True, name="audio-dds",
    )
    _thread.start()
    return True


def stop():
    global _subscriber, _client
    _stop_event.set()
    sub, _subscriber = _subscriber, None
    _client = None
    if sub is not None:
        try:
            sub.Close()
        except Exception:
            pass


# --- phát file --------------------------------------------------------------

# Robot chỉ nhận đúng định dạng này (SDK example g1/audio kiểm tra cứng).
TARGET_RATE = 16000
TARGET_CHANNELS = 1
TARGET_WIDTH = 2          # 16-bit

# Trần dung lượng file nhận. 16 kHz mono 16-bit = 32 KB/giây, nên 16 MB ≈ 8 phút
# âm thanh — quá đủ, mà chặn được việc một file lớn ăn hết RAM khi decode.
MAX_UPLOAD_BYTES = 16 * 1024 * 1024

# Thư viện file đã lưu — nằm cạnh state.json (backend/), KHÔNG dùng
# ~/.config/ như PoseStore (đó là để dùng CHUNG với CLI/TUI arm_ctrl ngoài;
# thư viện âm thanh này chỉ dashboard này dùng, không có tool ngoài nào chia
# sẻ). Lưu dạng WAV ĐÃ CHUYỂN SẴN (16kHz/mono/16-bit) — phát lại không cần
# decode/convert lần nữa.
AUDIO_LIBRARY_DIR = Path(__file__).resolve().parent.parent / "audio_library"

# Gửi khối 16000 byte = 0,5 giây (16kHz/mono/16-bit). Khối 3 giây làm UI
# tiến độ nhảy theo nấc lớn và file ngắn gần như nhảy thẳng từ 0 lên 100%.
CHUNK_BYTES = 16000
CHUNK_LEAD_S = 0.10       # gửi chunk sau hơi sớm để không tạo khe im lặng
FINAL_DRAIN_S = 0.30      # cho audiohub phát hết buffer cuối trước PlayStop
# app_name là định danh phiên ở audiohub, không phải nhãn UI. Dùng một tên
# ngắn/cố định để PlayStop luôn dọn đúng phiên cũ kể cả file kế tiếp có tên
# dài hoặc khác tên. Tên file thật vẫn nằm trong _play_state["name"].
FILE_STREAM_APP_NAME = "dashboard_file"
# AudioHub đôi lúc trả mã lỗi tạm thời khi robot vừa bắt đầu bước đi (DDS và
# audiohub cùng chịu tải). Hai lần thử là quá ngắn: một câu TTS sẽ phát tiếng
# bíp đầu rồi bị PlayStop trong finally. Giữ stream và retry đủ lâu để vượt
# qua một nhịp bận ngắn của audiohub.
PLAY_RPC_RETRIES = 5
PLAY_RPC_RETRY_S = 0.20
PLAY_START_GUARD_S = 0.05

_play_lock = threading.Lock()
_play_thread: Optional[threading.Thread] = None
_play_stop = threading.Event()
_play_state = {"playing": False, "name": None, "sent": 0, "total": 0, "error": None}


def _chunk_pacing_s(chunk_bytes: int, final: bool) -> float:
    duration = chunk_bytes / float(TARGET_RATE * TARGET_CHANNELS * TARGET_WIDTH)
    return max(0.05, duration + FINAL_DRAIN_S if final else duration - CHUNK_LEAD_S)


def _decode_wav(raw: bytes) -> Tuple[bytes, dict]:
    """WAV bytes → PCM 16 kHz mono 16-bit. Ném ValueError với lý do tiếng Việt.

    Dùng `wave` + `audioop` (đều trong stdlib) chứ không phải ffmpeg — máy này
    không cài ffmpeg. Đổi lại chỉ nhận WAV/PCM: MP3/AAC nén thì stdlib không
    giải được, và báo rõ còn hơn phát ra tiếng rè.
    """
    try:
        with wave.open(io.BytesIO(raw), "rb") as w:
            ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
            frames = w.readframes(w.getnframes())
    except wave.Error as e:
        raise ValueError(
            f"không đọc được WAV ({e}). Chỉ nhận .wav PCM — mp3/m4a phải "
            f"chuyển sang wav trước."
        )
    if not frames:
        raise ValueError("file không có dữ liệu âm thanh")

    src = {"channels": ch, "sample_rate": rate, "bits": width * 8,
           "duration_s": round(len(frames) / max(1, ch * width * rate), 2)}

    # 8/24/32-bit → 16-bit
    if width != TARGET_WIDTH:
        try:
            frames = audioop.lin2lin(frames, width, TARGET_WIDTH)
        except audioop.error as e:
            raise ValueError(f"không đổi được sang 16-bit: {e}")
        width = TARGET_WIDTH

    # stereo/đa kênh → mono
    if ch == 2:
        frames = audioop.tomono(frames, width, 0.5, 0.5)
    elif ch != 1:
        raise ValueError(f"file có {ch} kênh — chỉ hỗ trợ mono hoặc stereo")

    # đổi tần số lấy mẫu về 16 kHz
    if rate != TARGET_RATE:
        frames, _ = audioop.ratecv(frames, width, 1, rate, TARGET_RATE, None)

    return frames, src


# --- thư viện file đã lưu ------------------------------------------------

def _safe_library_name(name: str) -> str:
    """Chỉ cho chữ/số (Unicode, kể cả tiếng Việt có dấu)/khoảng trắng/gạch
    ngang/gạch dưới — chặn path traversal (../, /) và ký tự gây lỗi filesystem
    bằng cách XOÁ HẲN mọi ký tự khác, không phải escape/encode."""
    safe = re.sub(r"[^\w\- ]", "", name, flags=re.UNICODE).strip()
    if not safe:
        raise ValueError("tên file không hợp lệ (chỉ chữ/số/khoảng trắng/gạch ngang)")
    return safe


def _library_matches(name: str):
    """Tìm file theo tên logic (stem), kể cả trong thư mục con.

    Các bộ câu thoại dựng sẵn được nhóm trong ``output_wav/`` trong khi file
    upload từ panel vẫn lưu ở thư mục gốc. API cố ý chỉ nhận *tên*, không nhận
    đường dẫn; như vậy không mở lại path traversal khi cho phép quét đệ quy.
    File ở thư mục gốc được ưu tiên để người dùng có thể upload bản thay thế.
    """
    safe_name = _safe_library_name(name)
    direct = AUDIO_LIBRARY_DIR / f"{safe_name}.wav"
    if direct.is_file():
        return safe_name, [direct]
    matches = sorted(
        p for p in AUDIO_LIBRARY_DIR.rglob("*.wav")
        if p.is_file() and p.stem == safe_name
    )
    return safe_name, matches


def _resolve_library_path(name: str) -> Tuple[str, Path]:
    safe_name, matches = _library_matches(name)
    if not matches:
        raise FileNotFoundError("không tìm thấy file")
    if len(matches) > 1:
        raise ValueError(
            f'có nhiều file cùng tên "{safe_name}" trong thư viện — đổi tên một file'
        )
    return safe_name, matches[0]


def list_library() -> dict:
    AUDIO_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    seen_names = set()
    paths = sorted(
        AUDIO_LIBRARY_DIR.rglob("*.wav"),
        key=lambda p: (len(p.relative_to(AUDIO_LIBRARY_DIR).parts), str(p).casefold()),
    )
    for p in paths:
        # API phát/xoá dùng stem làm định danh. Không đưa tên trùng vào panel
        # vì select không thể phân biệt chúng; trả mục lỗi rõ để người dùng
        # đổi tên thay vì âm thầm phát nhầm file.
        if p.stem in seen_names:
            continue
        seen_names.add(p.stem)
        try:
            with wave.open(str(p), "rb") as w:
                duration = w.getnframes() / float(w.getframerate())
        except (wave.Error, OSError):
            duration = None
        stat = p.stat()
        items.append({
            "name": p.stem,
            "size_bytes": stat.st_size,
            "duration_s": round(duration, 2) if duration is not None else None,
            "uploaded_at": stat.st_mtime,
            "relative_path": str(p.relative_to(AUDIO_LIBRARY_DIR)),
        })
    return {"ok": True, "items": items}


def save_to_library(raw: bytes, name: str) -> dict:
    """Giải mã + chuyển về 16kHz/mono/16-bit rồi LƯU LẠI (khác play_wav_bytes:
    không phát ngay) — ghi đè nếu trùng tên, giống hành vi file manager thường."""
    if len(raw) > MAX_UPLOAD_BYTES:
        return {"ok": False,
                "error": f"file quá lớn ({len(raw) // 1024} KB), tối đa "
                         f"{MAX_UPLOAD_BYTES // 1024 // 1024} MB"}
    try:
        safe_name = _safe_library_name(name)
        pcm, src = _decode_wav(raw)
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    AUDIO_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    path = AUDIO_LIBRARY_DIR / f"{safe_name}.wav"
    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(TARGET_CHANNELS)
        w.setsampwidth(TARGET_WIDTH)
        w.setframerate(TARGET_RATE)
        w.writeframes(pcm)
    tmp.replace(path)

    return {
        "ok": True, "name": safe_name,
        "duration_s": round(len(pcm) / (TARGET_RATE * TARGET_WIDTH), 2),
        "source": src,
        "converted": (src["sample_rate"] != TARGET_RATE
                      or src["channels"] != TARGET_CHANNELS
                      or src["bits"] != TARGET_WIDTH * 8),
    }


def delete_from_library(name: str) -> dict:
    try:
        safe_name, path = _resolve_library_path(name)
    except (ValueError, FileNotFoundError) as e:
        return {"ok": False, "error": str(e)}
    path.unlink()
    return {"ok": True, "name": safe_name}


def rename_in_library(name: str, new_name: str) -> dict:
    try:
        safe_name, path = _resolve_library_path(name)
        target = AUDIO_LIBRARY_DIR / f"{_safe_library_name(new_name)}.wav"
    except (ValueError, FileNotFoundError) as e:
        return {"ok": False, "error": str(e)}
    if target != path and target.exists():
        return {"ok": False, "error": "tên file đã tồn tại"}
    path.rename(target)
    return {"ok": True, "name": target.stem}


def play_from_library(name: str) -> dict:
    """Phát một file đã lưu — đọc lại nguyên WAV đã convert sẵn, tái dùng
    play_wav_bytes() (đã 16kHz/mono/16-bit nên _decode_wav() bên trong chỉ đi
    qua, không convert lại gì)."""
    try:
        safe_name, path = _resolve_library_path(name)
    except (ValueError, FileNotFoundError) as e:
        return {"ok": False, "error": str(e)}
    raw = path.read_bytes()
    return play_wav_bytes(raw, name=safe_name)


# --- text-to-speech (cảnh báo bằng giọng nói) --------------------------------

def speak_async(text: str) -> None:
    """Nói một câu qua loa robot (TtsMaker), KHÔNG chờ kết quả — gọi từ vòng
    lặp follow (20Hz, xem locomotion.py) không được phép bị chặn bởi một RPC
    TTS. Nuốt lỗi: cảnh báo bằng giọng nói là tiện ích, không phải an toàn —
    an toàn đã có nhờ việc DỪNG VẬN TỐC xảy ra TRƯỚC lời gọi này, không phụ
    thuộc câu nói có tới nơi hay không.

    Dùng TtsMaker chứ không phải play_wav_bytes()/PlayStream(): đã xác nhận
    TRỰC TIẾP trên robot này TtsMaker phát ra tiếng thật, còn PlayStream (phát
    file WAV) hiện trả code=0 (thành công) nhưng KHÔNG nghe thấy gì — kể cả
    chạy nguyên văn script mẫu của Unitree SDK — nguyên nhân chưa rõ. Một cảnh
    báo an toàn không được phép dựa vào đường phát còn đang có bug.
    """
    def _run():
        try:
            if _client is not None:
                _client.TtsMaker(text, 0)
        except Exception as e:
            print(f"[audio] speak_async lỗi: {e}")
    threading.Thread(target=_run, daemon=True, name="audio-speak").start()


def _play_worker(pcm: bytes, name: str):
    global _play_state
    client = _client
    stream_id = str(int(time.time() * 1000))
    total = len(pcm)
    off = 0
    err = None
    try:
        # Dọn phiên sót từ lần phát trước/backend bị ngắt giữa chừng. Với một
        # app_name cố định, lệnh này bắt đúng stream cũ thay vì phải đoán tên
        # file trước đó.
        try:
            client.PlayStop(FILE_STREAM_APP_NAME)
        except Exception:
            pass  # cleanup best-effort; không chặn lần phát mới chỉ vì phiên cũ
        if _play_stop.wait(PLAY_START_GUARD_S):
            return
        while off < total and not _play_stop.is_set():
            chunk = pcm[off:off + CHUNK_BYTES]
            code = None
            for attempt in range(PLAY_RPC_RETRIES):
                code, _ = client.PlayStream(FILE_STREAM_APP_NAME, stream_id, chunk)
                if code == 0:
                    break
                if attempt + 1 < PLAY_RPC_RETRIES:
                    _play_stop.wait(PLAY_RPC_RETRY_S)
            if code != 0:
                err = (f"robot từ chối khối dữ liệu (code={code}, "
                       f"đã thử {PLAY_RPC_RETRIES} lần)")
                break
            off += len(chunk)
            with _lock:
                _play_state["sent"] = off
            # Chờ theo thời lượng PCM sau MỌI chunk, nhất là chunk cuối. Nếu
            # stop ngay sau RPC, file thoại ngắn (chỉ 1 chunk) có lúc loa chưa
            # kịp phát; nếu luôn chỉ chờ 1s, file dài bị gửi nhanh hơn playback
            # và tích luỹ độ trễ trong buffer.
            _play_stop.wait(_chunk_pacing_s(len(chunk), off >= total))
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    finally:
        try:
            # Luôn gọi PlayStop, kể cả khi lỗi hay bị huỷ giữa chừng: bỏ qua
            # bước này thì robot giữ stream mở và lần phát sau bị chồng tiếng.
            if client is not None:
                client.PlayStop(FILE_STREAM_APP_NAME)
        except Exception:
            pass
        with _lock:
            _play_state["playing"] = False
            _play_state["error"] = err


def play_wav_bytes(raw: bytes, name: str = "dashboard") -> dict:
    """Giải mã WAV rồi phát ra loa robot. Trả ngay, phát ở luồng nền."""
    global _play_thread, _play_state
    if _client is None:
        return {"ok": False, "error": "AudioClient chưa sẵn sàng"}
    if _mic_stream_active:
        return {"ok": False, "error": "đang stream mic — dừng mic trước khi phát file"}
    if len(raw) > MAX_UPLOAD_BYTES:
        return {"ok": False,
                "error": f"file quá lớn ({len(raw) // 1024} KB), tối đa "
                         f"{MAX_UPLOAD_BYTES // 1024 // 1024} MB"}
    try:
        pcm, src = _decode_wav(raw)
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    with _play_lock:
        if _play_state["playing"]:
            return {"ok": False, "error": "đang phát file khác — dừng trước đã"}
        _play_stop.clear()
        with _lock:
            _play_state = {"playing": True, "name": name, "sent": 0,
                           "total": len(pcm), "error": None}
        _play_thread = threading.Thread(
            target=_play_worker, args=(pcm, name), daemon=True, name="audio-play")
        _play_thread.start()

    return {
        "ok": True,
        "source": src,
        "duration_s": round(len(pcm) / (TARGET_RATE * TARGET_WIDTH), 2),
        "converted": (src["sample_rate"] != TARGET_RATE
                      or src["channels"] != TARGET_CHANNELS
                      or src["bits"] != TARGET_WIDTH * 8),
    }


def play_pcm(pcm: bytes, name: str = "tts") -> dict:
    """Phát PCM 16kHz/mono/16-bit đã chuẩn hoá (dùng cho TTS + cue)."""
    global _play_thread, _play_state
    if _client is None:
        return {"ok": False, "error": "AudioClient chưa sẵn sàng"}
    if _mic_stream_active:
        return {"ok": False, "error": "đang stream mic — dừng mic trước khi phát"}
    if not pcm or len(pcm) % TARGET_WIDTH:
        return {"ok": False, "error": "PCM không hợp lệ"}
    with _play_lock:
        if _play_state["playing"]:
            return {"ok": False, "error": "đang phát file khác — dừng trước đã"}
        _play_stop.clear()
        with _lock:
            _play_state = {"playing": True, "name": name, "sent": 0,
                           "total": len(pcm), "error": None}
        _play_thread = threading.Thread(
            target=_play_worker, args=(pcm, name), daemon=True, name="audio-tts")
        _play_thread.start()
    return {"ok": True, "duration_s": round(len(pcm) / (TARGET_RATE * TARGET_WIDTH), 2)}


def stop_play() -> dict:
    """Dừng phát ngay. An toàn khi gọi lúc không phát."""
    _play_stop.set()
    t = _play_thread
    if t is not None and t.is_alive():
        t.join(timeout=2.0)
    # Gọi PlayStop lần nữa phòng khi worker chết trước khi kịp dọn.
    try:
        if _client is not None:
            _client.PlayStop(FILE_STREAM_APP_NAME)
    except Exception:
        pass
    with _lock:
        _play_state["playing"] = False
    return {"ok": True}


def get_play_state() -> dict:
    with _lock:
        s = dict(_play_state)
    total = s.get("total") or 0
    s["progress"] = round(100 * s.get("sent", 0) / total, 1) if total else 0.0
    return s


def get_audio() -> dict:
    """Trạng thái âm thanh. Không blocking — chỉ đọc cache."""
    with _lock:
        vol, vol_ts, vol_err = _volume, _volume_ts, _volume_err
        n, nbytes, mic_ts = _mic_count, _mic_bytes, _mic_ts
        err = _err
    now = time.time()
    mic_age = (now - mic_ts) if mic_ts else float("inf")
    return {
        "ready": _client is not None,
        "volume": vol,                      # 0-100, None = chưa đọc được
        "volume_age_s": round(now - vol_ts, 1) if vol_ts else None,
        "volume_error": vol_err,
        # Mic không phát sẵn trên robot này — đó là bình thường, không phải lỗi.
        "mic_streaming": mic_age < MIC_STALE_S,
        "mic_packets": n,
        "mic_bytes": nbytes,
        "mic_age_s": round(mic_age, 1) if mic_ts else None,
        "error": err,
        "play": get_play_state(),
        # Push-to-talk từ mic TRÌNH DUYỆT người vận hành (ngược hướng với
        # "mic_streaming" ở trên — đó là mic THẬT của robot gửi VỀ dashboard,
        # cái này là dashboard gửi ĐI loa robot). Xem start_mic_stream() ở dưới.
        "user_mic_streaming": _mic_stream_active,
    }


# --- mic trình duyệt → loa robot (push-to-talk) ------------------------------
#
# KHÁC play_wav_bytes(): không giải mã/chunk sẵn một file có kích thước biết
# trước trong RAM — nhận PCM 16kHz/mono/16-bit trực tiếp TỪNG KHỐI NHỎ từ
# WebSocket (trình duyệt tự resample trước khi gửi, xem AudioPanel.jsx),
# forward thẳng qua PlayStream() ngay khi khối tới. KHÔNG tự chunk/sleep như
# _play_worker (vốn tự dàn nhịp 3s/khối cho file đã có sẵn toàn bộ dữ liệu) —
# ở đây nhịp THẬT do trình duyệt quyết định (gửi liên tục theo thời gian
# thực), thêm sleep nhân tạo vào giữa sẽ chỉ cộng dồn độ trễ.
#
# CHƯA ĐO ĐƯỢC trên phần cứng thật: PlayStream() được thiết kế/kiểm chứng cho
# nhịp phát file (khối lớn, nghỉ đều), chưa rõ hành vi khi nhận khối nhỏ liên
# tục ở nhịp thời gian thực (có tự đệm thêm gây trễ cộng dồn không, có giới
# hạn tần suất RPC không) — nếu tiếng bị trễ/giật khi thử thật, hướng điều
# chỉnh đầu tiên là đổi CHUNK_MS ở AudioPanel.jsx (khối lớn hơn = ít RPC hơn
# nhưng trễ hơn; khối nhỏ hơn = phản hồi nhanh hơn nhưng nhiều RPC hơn).
MIC_STREAM_NAME = "mic_live"

_mic_stream_lock = threading.Lock()
_mic_stream_active = False
_mic_stream_id: Optional[str] = None


def start_mic_stream() -> dict:
    """Mở phiên stream mic mới. Chặn nếu đang phát file (cùng chiếm loa robot,
    hai nguồn cùng lúc sẽ chồng tiếng)."""
    global _mic_stream_active, _mic_stream_id
    if _client is None:
        return {"ok": False, "error": "AudioClient chưa sẵn sàng"}
    with _mic_stream_lock:
        if _mic_stream_active:
            return {"ok": False, "error": "mic đang stream rồi"}
        with _lock:
            if _play_state["playing"]:
                return {"ok": False, "error": "đang phát file — dừng trước khi dùng mic"}
        _mic_stream_active = True
        _mic_stream_id = str(int(time.time() * 1000))
    return {"ok": True}


def stream_mic_chunk(pcm16: bytes) -> dict:
    """Gửi MỘT khối PCM 16kHz/mono/16-bit tới loa robot ngay lập tức — gọi từ
    WebSocket handler mỗi khi trình duyệt gửi lên một khối mới."""
    if not _mic_stream_active or _client is None:
        return {"ok": False, "error": "mic chưa bật stream"}
    try:
        code, _ = _client.PlayStream(MIC_STREAM_NAME, _mic_stream_id, pcm16)
        if code != 0:
            return {"ok": False, "error": f"robot từ chối khối mic (code={code})"}
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def stop_mic_stream() -> dict:
    """Đóng phiên stream mic — LUÔN gọi được (kể cả WebSocket rớt bất ngờ,
    handler phải gọi hàm này ở finally: không PlayStop() thì robot giữ stream
    mở, lần phát sau (file hoặc mic) bị chồng tiếng, giống lý do trong
    _play_worker())."""
    global _mic_stream_active, _mic_stream_id
    with _mic_stream_lock:
        if not _mic_stream_active:
            return {"ok": True, "was_active": False}
        _mic_stream_active = False
        try:
            if _client is not None:
                _client.PlayStop(MIC_STREAM_NAME)
        except Exception:
            pass
        _mic_stream_id = None
    return {"ok": True, "was_active": True}
