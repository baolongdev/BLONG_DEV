# Bắt đầu nhanh

```bash
cd hand_ctrl

# Đọc trạng thái hiện tại
python3 scripts/hand_cli.py state

# Mở cả hai tay
python3 scripts/hand_cli.py open

# Đóng cả hai tay (nắm tay)
python3 scripts/hand_cli.py close

# Áp dụng pose preset
python3 scripts/hand_cli.py preset pinch
python3 scripts/hand_cli.py preset point
python3 scripts/hand_cli.py preset peace

# Điều khiển 1 ngón tay
python3 scripts/hand_cli.py set right index 0.8

# Điều khiển 6 ngón 1 tay
python3 scripts/hand_cli.py set left 0.5 0.5 0.5 0.5 0.7 0.3

# Mở TUI fullscreen
python3 scripts/hand_cli.py tui

# REPL tương tác
python3 scripts/hand_cli.py repl
```
