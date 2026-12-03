import os
import sys

# Existing driver/API tests exercise command handlers directly without a
# credential fixture. Keep that legacy harness explicit and isolated; the
# application default remains fail-closed (G1_AUTH_MODE=required).
os.environ.setdefault("G1_AUTH_MODE", "disabled")
os.environ.setdefault("G1_ENV", "test")

# Cho phép `import config, sensors, server` khi chạy `pytest backend/tests` từ repo root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
