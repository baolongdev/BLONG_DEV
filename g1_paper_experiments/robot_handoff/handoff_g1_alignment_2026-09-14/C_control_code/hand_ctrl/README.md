# Inspire RH56DFQ Hand Control — Unitree G1 EDU

Điều khiển tay robot Inspire RH56DFQ (5 ngón, 6 motor/ngón) trên Unitree G1 EDU qua DDS (`rt/inspire/cmd`, `rt/inspire/state`).

## Bắt đầu nhanh

```bash
python3 scripts/hand_cli.py state              # đọc trạng thái
python3 scripts/hand_cli.py open               # mở cả hai tay
python3 scripts/hand_cli.py preset pinch       # áp dụng preset
python3 scripts/hand_cli.py tui                 # TUI fullscreen
python3 scripts/hand_cli.py repl                # REPL tương tác

python3 scripts/hand_cli.py tui

/home/unitree/projects/DFX_inspire_service/build/inspire_g1 --right /dev/ttyUSB1 --left /dev/ttyUSB2 --network eth1
```

## Tài liệu

| File                                             | Nội dung                                      |
| ------------------------------------------------ | --------------------------------------------- |
| [01-overview](docs/01-overview.md)               | Tổng quan, motor layout, kiến trúc            |
| [02-requirements](docs/02-requirements.md)       | Yêu cầu hệ thống                              |
| [03-installation](docs/03-installation.md)       | Cài đặt                                       |
| [04-quickstart](docs/04-quickstart.md)           | Bắt đầu nhanh                                 |
| [05-cli](docs/05-cli.md)                         | Hướng dẫn CLI (`hand_cli.py`)                 |
| [06-tui](docs/06-tui.md)                         | Hướng dẫn TUI & Four Fingers TUI              |
| [07-python-api](docs/07-python-api.md)           | Python API (InspireHandController, constants) |
| [08-smooth](docs/08-smooth.md)                   | SmoothHand — motion S-curve mượt              |
| [09-scripts-demo](docs/09-scripts-demo.md)       | Các script demo                               |
| [10-presets](docs/10-presets.md)                 | Tham chiếu pose presets                       |
| [11-troubleshooting](docs/11-troubleshooting.md) | Xử lý lỗi                                     |
