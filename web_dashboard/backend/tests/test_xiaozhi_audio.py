import math
import struct

from xiaozhi.audio import OpusDecoder, OpusEncoder, resample_pcm16


def _tone(samples=960, rate=16000):
    return b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(samples))


def test_opus_roundtrip_is_real_and_not_silent():
    pcm = _tone()
    encoder = OpusEncoder(16000, 1)
    decoder = OpusDecoder(16000, 1)
    packet = encoder.encode(pcm, 960)
    decoded = decoder.decode(packet)
    assert packet and len(decoded) == 1920
    values = struct.unpack("<%dh" % (len(decoded) // 2), decoded)
    assert max(abs(value) for value in values) > 1000
    encoder.close()
    decoder.close()


def test_pcm16_resampler_changes_sample_count_without_silencing_signal():
    source = _tone()
    target = resample_pcm16(source, 16000, 24000)
    assert len(target) == 2880
    assert max(abs(value) for value in struct.unpack("<%dh" % (len(target) // 2), target)) > 1000


def test_pcm_frame_is_60_ms_at_16khz_mono():
    assert len(_tone()) == 960 * 2


def test_robot_mic_reader_rejoins_after_socket_error(monkeypatch):
    from drivers import audio
    received = []
    sockets = []

    class Stop:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, _seconds):
            return self.stopped

    stop = Stop()

    class Sock:
        def __init__(self, *_args):
            self.number = len(sockets)
            self.closed = False
            self.memberships = []
            sockets.append(self)

        def setsockopt(self, level, option, value):
            if option == audio.socket.IP_ADD_MEMBERSHIP:
                self.memberships.append(value)

        def bind(self, address):
            assert address == ("", 5555)

        def settimeout(self, _seconds):
            pass

        def recvfrom(self, _size):
            if self.number == 0:
                raise OSError("network reset")
            stop.stopped = True
            return b"\x01\x00" * 512, ("192.168.123.161", 5555)

        def close(self):
            self.closed = True

    monkeypatch.setattr(audio, "_stop_event", stop)
    monkeypatch.setattr(audio, "_interface_ipv4", lambda iface: "192.168.123.164")
    monkeypatch.setattr(audio.socket, "socket", Sock)
    monkeypatch.setattr(audio, "_on_audio", received.append)
    monkeypatch.setattr(audio, "_mic_udp_reconnects", 0)
    monkeypatch.setattr(audio, "_mic_udp_error", None)
    audio._mic_udp_reader("robot-lan")
    assert len(sockets) == 2
    assert all(sock.closed and len(sock.memberships) == 1 for sock in sockets)
    assert len(received) == 1
    assert audio._mic_udp_reconnects == 1
    assert audio._mic_udp_error is None
