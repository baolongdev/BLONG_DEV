"""A port conflict must fail before camera lifespan creates DDS readers."""

import socket
import sys

import pytest


def test_busy_camera_port_does_not_initialize_camera_application(monkeypatch):
    import camera_process
    initialized = []
    monkeypatch.setattr(camera_process, "create_app", lambda iface: initialized.append(iface))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]
        monkeypatch.setattr(sys, "argv", ["camera_process.py", "--iface", "test",
                                          "--port", str(port)])
        with pytest.raises(OSError):
            camera_process.main()
    assert initialized == []


def test_camera_server_owns_the_listener_socket_without_fd_duplication(monkeypatch):
    import camera_process
    import uvicorn
    observed = []
    monkeypatch.setattr(sys, "argv", ["camera_process.py", "--iface", "test", "--port", "0"])
    monkeypatch.setattr(camera_process, "create_app", lambda iface: object())

    class Server:
        def __init__(self, _config):
            pass

        def run(self, sockets):
            assert len(sockets) == 1
            observed.append(sockets[0])
            assert sockets[0].getsockname()[1] > 0
            sockets[0].close()

    monkeypatch.setattr(uvicorn, "Server", Server)
    camera_process.main()
    assert len(observed) == 1
    assert observed[0].fileno() == -1
