# Unitree G1 Dashboard - Makefile
#
# Chạy nhanh:
#   make start     Build + chạy production (backend :8080 + frontend :3000)
#   make dev       Chạy dev, hot-reload (backend nền + next dev foreground)
#   make stop      Dừng cả hai
#   make status    Xem trạng thái
#
# Gõ `make` hoặc `make help` để xem toàn bộ lệnh.

SHELL := /bin/bash
.DEFAULT_GOAL := help

# -- Cấu hình (override được: make start FRONTEND_PORT=4000) --
BACKEND_PORT  ?= 8080
FRONTEND_PORT ?= 3000
PYTHON        ?= python

ROOT      := $(shell pwd)
FRONTEND  := $(ROOT)/frontend
BE_LOG    := /tmp/g1-dashboard-backend.log
FE_LOG    := /tmp/g1-dashboard-frontend.log
# camera_process.py (tiến trình riêng chạy capture D435i, xem
# drivers/camera_supervisor.py) tự log ra đây — mặc định TRÙNG với biến môi
# trường CAMERA_PROC_LOG mà camera_supervisor.py dùng nếu không override.
CAM_LOG   := /tmp/g1-dashboard-camera.log
BE_PID    := /tmp/g1-dashboard-backend.pid
FE_PID    := /tmp/g1-dashboard-frontend.pid
DEV_HOST_IP := $(shell hostname -I 2>/dev/null | awk '{print $$1}')
DEV_HOST_ORIGINS := $(shell hostname -I 2>/dev/null | awk '{ for (i = 1; i <= NF; i++) printf ",http://%s:3000", $$i }')
comma := ,
DEV_ALLOWED_ORIGINS := http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001$(DEV_HOST_ORIGINS)

# Backend được khởi động bằng nhiều cmdline khác nhau tuỳ lối vào:
#   make            -> python -u backend/server.py --port N
#   npm run dev:backend -> python3 backend/server.py eth1 --port 8080
#   chạy tay trong backend/ -> python -u server.py eth0 --port 8080
# Nên pkill theo đường dẫn ("backend/server.py") luôn hụt ít nhất một dạng, để
# lại tiến trình mồ côi giữ cổng -> lần start sau chết vì "address already in
# use". Dò theo cổng đang LISTEN là cách duy nhất bắt được mọi dạng.
BE_PORT_PIDS = ss -ltnpH "sport = :$(BACKEND_PORT)" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | sort -u
FE_PORT_PIDS = ss -ltnpH "sport = :$(FRONTEND_PORT)" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | sort -u

# LƯU Ý: frontend/next.config.mjs dùng output:"export" nên `next start` KHÔNG chạy được.
# Bản production phải phục vụ thư mục frontend/out/ bằng static server.
# Port phải là 3000 hoặc 3001 thì src/lib/resolveApiBase.js mới trỏ API sang :8080.

.PHONY: help setup setup-hooks build start start-dev stop stop-quiet be-start be-stop reap \
        restart dev dev-backend dev-frontend sensor-bin diagnose \
        status urls logs logs-backend logs-frontend logs-camera test test-backend test-frontend clean

# -- Trợ giúp --
help:
	@echo ""
	@echo "  Unitree G1 Dashboard"
	@echo "  ------------------------------------------------------------"
	@echo "  make setup       Cài dependencies + bật git hooks (chạy 1 lần)"
	@echo ""
	@echo "  make start       Build + chạy production (nền)"
	@echo "  make start-dev   Build + chạy dev, tắt auth (chỉ localhost/LAN cô lập)"
	@echo "  make dev         Chạy dev, hot-reload (Ctrl+C để dừng)"
	@echo "  make stop        Dừng backend + frontend"
	@echo "  make restart     stop + start"
	@echo ""
	@echo "  make build       Chỉ build frontend -> frontend/out/"
	@echo "  make status      Trạng thái tiến trình, port, LiDAR"
	@echo "  make diagnose    Chẩn đoán kết nối backend (HOST=... đổi đích)"
	@echo "  make sensor-bin  Build g1_read_sensors_example (DDS reader)"
	@echo "  make logs        Xem log cả ba (backend/frontend/camera, Ctrl+C để thoát)"
	@echo "  make logs-camera Chỉ log tiến trình camera (camera_process.py)"
	@echo "  make test        Chạy pytest + vitest"
	@echo "  make clean       Xoá frontend/out và frontend/.next"
	@echo ""
	@echo "  Port: backend=$(BACKEND_PORT)  frontend=$(FRONTEND_PORT)"
	@echo ""

# -- Cài đặt --
setup:
	@echo "-> Bật git hooks (.githooks)..."
	@git config core.hooksPath .githooks
	@chmod +x .githooks/* 2>/dev/null || true
	@echo "  core.hooksPath = $$(git config core.hooksPath)"
	@echo "-> Cài frontend deps..."
	@cd $(FRONTEND) && npm install
	@echo "-> Cài backend deps (dev)..."
	@pip install -r backend/requirements.txt -r backend/requirements-dev.txt
	@echo "[OK] Xong. Test: make test"

setup-hooks:
	@git config core.hooksPath .githooks
	@chmod +x .githooks/* 2>/dev/null || true
	@echo "[OK] Đã bật hooks (bỏ qua cài deps)."

# -- Build --
build:
	@echo "-> Build frontend (static export)..."
	@cd $(FRONTEND) && npm run build
	@echo "[OK] Xong -> frontend/out/"

# -- Production --
start: build
	@$(MAKE) --no-print-directory stop-quiet
	@set -a; if [ -f "$(ROOT)/.env" ]; then . "$(ROOT)/.env"; fi; set +a; \
	G1_ENV=$${G1_ENV:-production} G1_AUTH_MODE=$${G1_AUTH_MODE:-required} G1_CORS_ALLOW_ALL=$${G1_CORS_ALLOW_ALL:-0} G1_ALLOWED_ORIGINS=$${G1_ALLOWED_ORIGINS:-$(DEV_ALLOWED_ORIGINS)} G1_NAV_AUTO_START_MAPPING=$${G1_NAV_AUTO_START_MAPPING:-1} $(MAKE) --no-print-directory be-start
	@echo "-> Khởi động frontend :$(FRONTEND_PORT)..."
	@( cd $(FRONTEND) && exec setsid npx --yes serve out -l $(FRONTEND_PORT) -c $(ROOT)/frontend/out/serve.json ) > $(FE_LOG) 2>&1 < /dev/null & echo $$! > $(FE_PID)
	@for i in $$(seq 1 30); do \
	    curl -sf -m 2 -o /dev/null http://localhost:$(FRONTEND_PORT)/ && break; \
	    sleep 1; \
	done
	@if curl -sf -m 3 -o /dev/null http://localhost:$(FRONTEND_PORT)/; then \
	    echo "[OK] Frontend chạy (PID $$(cat $(FE_PID)))"; \
	else \
	    echo "[FAIL] Frontend lỗi. Log:"; tail -20 $(FE_LOG); exit 1; \
	fi
	@echo ""
	@$(MAKE) --no-print-directory urls

start-dev: build
	@$(MAKE) --no-print-directory stop-quiet
	@set -a; if [ -f "$(ROOT)/.env" ]; then . "$(ROOT)/.env"; fi; set +a; \
	G1_ENV=development G1_AUTH_MODE=disabled G1_CORS_ALLOW_ALL=1 G1_XIAOZHI_SECRET_KEY=$${G1_XIAOZHI_SECRET_KEY:-dev-only-local-key-change-me} G1_ALLOWED_ORIGINS=$(DEV_ALLOWED_ORIGINS) G1_NAV_AUTO_START_MAPPING=$${G1_NAV_AUTO_START_MAPPING:-0} $(MAKE) --no-print-directory be-start
	@echo "-> Khởi động frontend :$(FRONTEND_PORT)..."
	@( cd $(FRONTEND) && exec setsid npx --yes serve out -l $(FRONTEND_PORT) -c $(ROOT)/frontend/out/serve.json ) > $(FE_LOG) 2>&1 < /dev/null & echo $$! > $(FE_PID)
	@$(MAKE) --no-print-directory urls

stop:
	@echo "-> Dừng backend..."
	@$(MAKE) --no-print-directory be-stop
	@echo "-> Dừng frontend..."
	@if [ -f $(FE_PID) ] && kill -0 $$(cat $(FE_PID)) 2>/dev/null; then \
	    kill $$(cat $(FE_PID)) 2>/dev/null || true; \
	    echo "  Đã dừng PID $$(cat $(FE_PID))"; \
	else \
	    echo "  Không có PID file, dọn tiến trình còn sót..."; \
	fi
	@rm -f $(FE_PID)
	@$(MAKE) --no-print-directory reap
	@echo "[OK] Đã dừng"

# Bản im lặng, dùng nội bộ trước khi start (không báo lỗi nếu chưa chạy gì)
stop-quiet:
	@$(MAKE) --no-print-directory be-stop > /dev/null 2>&1 || true
	@[ -f $(FE_PID) ] && kill $$(cat $(FE_PID)) 2>/dev/null || true
	@rm -f $(FE_PID)
	@$(MAKE) --no-print-directory reap

# -- Backend: start/stop (nội bộ) --
#
# Dừng theo 3 lớp, vì không lớp nào một mình đủ:
#   1. PID file - trúng khi lần start trước do make chạy, nhưng file có thể ôi
#      (trỏ vào tiến trình đã chết) trong khi instance cũ vẫn sống.
#   2. pkill theo pattern nới rộng - bắt cả python/python3 và cả dạng chạy từ
#      trong backend/ (cmdline không có tiền tố "backend/").
#   3. Dò PID theo cổng LISTEN - chốt chặn cuối, đúng kể cả khi cmdline lạ.
# Backend không tự thoát ngay khi nhận SIGTERM (thread Livox/DDS chặn) nên vẫn
# cần bước SIGKILL sau khi chờ.
BE_PROC_PIDS = pgrep -f 'python[0-9.]*( -[a-zA-Z]*)* .*server\.py' 2>/dev/null
# camera_process.py bình thường tự thoát khi backend SIGTERM cha nó
# (camera_supervisor.stop() chạy trong lifespan shutdown) — pattern này chỉ
# để dọn trường hợp backend bị kill -9 đột ngột (SIGTERM không kịp chạy tới
# lifespan shutdown), để lại camera_process.py mồ côi giữ /dev/video*.
CAM_PROC_PIDS = pgrep -f 'python[0-9.]*( -[a-zA-Z]*)* .*camera_process\.py' 2>/dev/null

be-stop:
	@if [ -f $(BE_PID) ] && kill -0 $$(cat $(BE_PID)) 2>/dev/null; then \
	    echo "  SIGTERM backend (PID $$(cat $(BE_PID)))"; \
	    kill $$(cat $(BE_PID)) 2>/dev/null || true; \
	fi
	@rm -f $(BE_PID)
	@pkill -f 'python[0-9.]*( -[a-zA-Z]*)* .*server\.py' 2>/dev/null || true
	@for i in $$(seq 1 10); do \
	    [ -z "$$($(BE_PORT_PIDS))" ] && [ -z "$$($(BE_PROC_PIDS))" ] && [ -z "$$($(CAM_PROC_PIDS))" ] && break; \
	    sleep 0.5; \
	done
	@pids=$$(printf '%s\n%s\n%s\n' "$$($(BE_PORT_PIDS))" "$$($(BE_PROC_PIDS))" "$$($(CAM_PROC_PIDS))" | sort -u | tr '\n' ' '); \
	if [ -n "$$(echo $$pids | tr -d '[:space:]')" ]; then \
	    echo "  Tiến trình cũ còn sống - SIGKILL: $$pids"; \
	    kill -9 $$pids 2>/dev/null || true; \
	    sleep 1; \
	fi

# -u bắt buộc: thiếu nó, stdout của Python bị block-buffer khi ghi ra file còn
# stderr (nơi uvicorn báo lỗi bind) thì không -> log đảo thứ tự và `tail` cắt mất
# đúng dòng lỗi cần đọc. setsid tách backend khỏi terminal gọi `make start`;
# nếu không, một terminal/runner đóng process group ngay sau khi Make kết thúc có
# thể giết backend dù nohup đã tách stdin/stdout (frontend đã làm như vậy).
be-start:
	@echo "-> Khởi động backend :$(BACKEND_PORT)..."
# env -u: tẩy các biến ROS/Python mà một shell nào đó có thể đang mang theo
# (vd: sau khi `source ~/unitreeg1_ws/scripts/env.sh`, PYTHONNOUSERSITE=1 làm
# python bỏ qua user-site -> mất fastapi; RMW/CYCLONEDDS làm kênh DDS
# in-process lỗi). Trả về đúng baseline sạch đã chứng minh ổn định.
	@env -u PYTHONNOUSERSITE -u RMW_IMPLEMENTATION -u ROS_DOMAIN_ID \
	    -u CYCLONEDDS_URI -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
	    LD_LIBRARY_PATH=/opt/ros/humble/lib \
	    PYTHONPATH=/opt/ros/humble/local/lib/python3.10/dist-packages:/opt/ros/humble/lib/python3.10/site-packages \
	    nohup setsid $(PYTHON) -u backend/server.py --port $(BACKEND_PORT) > $(BE_LOG) 2>&1 & echo $$! > $(BE_PID)
	@for i in $$(seq 1 30); do \
	    curl -sf -m 2 -o /dev/null http://localhost:$(BACKEND_PORT)/api/health && break; \
	    kill -0 $$(cat $(BE_PID)) 2>/dev/null || break; \
	    sleep 1; \
	done
	@if curl -sf -m 3 -o /dev/null http://localhost:$(BACKEND_PORT)/api/health; then \
	    echo "[OK] Backend chạy (PID $$(cat $(BE_PID)))  log: $(BE_LOG)"; \
	else \
	    echo "[FAIL] Backend lỗi:"; \
	    grep -iE "error|traceback|exception|address already in use" $(BE_LOG) | head -10; \
	    echo "  -- 25 dòng cuối --"; \
	    tail -25 $(BE_LOG); \
	    exit 1; \
	fi

# Dọn tiến trình frontend còn sót: SIGTERM, chờ, rồi SIGKILL.
reap:
	@pkill -f "[s]erve out -l $(FRONTEND_PORT)" 2>/dev/null || true
	@pkill -f "[n]ext dev -p $(FRONTEND_PORT)" 2>/dev/null || true
	@for i in 1 2 3 4 5; do \
	    [ -z "$$($(FE_PORT_PIDS))" ] && break; \
	    sleep 1; \
	done
	@pids=$$($(FE_PORT_PIDS)); \
	[ -n "$$pids" ] && kill -9 $$pids 2>/dev/null || true
	@sleep 1

restart: stop start

# -- Dev (hot-reload) --
dev:
	@$(MAKE) --no-print-directory stop-quiet
	@G1_ENV=development G1_AUTH_MODE=disabled G1_CORS_ALLOW_ALL=1 G1_ALLOWED_ORIGINS=$(DEV_ALLOWED_ORIGINS) $(MAKE) --no-print-directory be-start
	@echo ""
	@$(MAKE) --no-print-directory urls
	@echo "-> Frontend dev :$(FRONTEND_PORT) - Ctrl+C để dừng"
	@echo "  (backend vẫn chạy nền sau khi thoát; dùng 'make stop' để tắt hẳn)"
	@echo ""
	@$(MAKE) --no-print-directory dev-frontend

dev-backend:
	@$(MAKE) --no-print-directory be-stop
	@echo "Backend :$(BACKEND_PORT) foreground - Ctrl+C de dung"
	@G1_ENV=development G1_AUTH_MODE=disabled G1_CORS_ALLOW_ALL=1 G1_ALLOWED_ORIGINS=$(DEV_ALLOWED_ORIGINS) env -u PYTHONNOUSERSITE -u RMW_IMPLEMENTATION -u ROS_DOMAIN_ID \
	    -u CYCLONEDDS_URI -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
	    -u LD_LIBRARY_PATH -u PYTHONPATH \
	    $(PYTHON) -u backend/server.py --port $(BACKEND_PORT)

# Gọi thẳng next thay vì `npm run dev`, vì script trong package.json hardcode -p 3001
# nên sẽ bỏ qua FRONTEND_PORT.
dev-frontend:
	@cd $(FRONTEND) && npx next dev -p $(FRONTEND_PORT) -H 0.0.0.0

# -- Trạng thái --
status:
	@echo ""
	@echo "  Backend  :$(BACKEND_PORT)"
	@if curl -sf -m 3 http://localhost:$(BACKEND_PORT)/api/health > /dev/null 2>&1; then \
	    echo "    [OK] $$(curl -s -m 3 http://localhost:$(BACKEND_PORT)/api/health)"; \
	else \
	    echo "    [FAIL] không phản hồi"; \
	fi
	@echo ""
	@echo "  Frontend :$(FRONTEND_PORT)"
	@for p in / /dashboard /mapping /pose; do \
	    code=$$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://localhost:$(FRONTEND_PORT)$$p 2>/dev/null); \
	    if [ "$$code" = "200" ]; then echo "    [OK] $$p"; else echo "    [FAIL] $$p (HTTP $$code)"; fi; \
	done
	@echo ""
	@echo "  LiDAR"
	@curl -s -m 3 http://localhost:$(BACKEND_PORT)/api/sensors/livox/status 2>/dev/null \
	    | $(PYTHON) -c 'import sys,json; d=json.load(sys.stdin); print("    connected={}  points={:,}  frames={}/{}  voxel={}m".format(d.get("connected"), d.get("point_count",0), d.get("accum_frames"), d.get("accum_max"), d.get("voxel_m")))' \
	    2>/dev/null || echo "    [FAIL] khong lay duoc"
	@echo ""

# Chẩn đoán kết nối tới một backend bất kỳ (mặc định localhost).
#   make diagnose                  -> localhost:8080
#   make diagnose HOST=10.0.0.5    -> máy khác
HOST ?= localhost
diagnose:
	@echo ""
	@echo "  Chẩn đoán $(HOST):$(BACKEND_PORT)"
	@echo "  ------------------------------------------------------------"
	@printf "  1. Cổng TCP        : "
	@if timeout 3 bash -c "echo > /dev/tcp/$(HOST)/$(BACKEND_PORT)" 2>/dev/null; then \
	    echo "[OK] mở"; \
	else \
	    echo "[FAIL] đóng hoặc không tới được (kiểm tra backend đã chạy chưa: make status)"; \
	fi
	@printf "  2. /api/health     : "
	@h=$$(curl -s --connect-timeout 3 http://$(HOST):$(BACKEND_PORT)/api/health 2>/dev/null); \
	if [ -n "$$h" ]; then echo "[OK] $$h"; else echo "[FAIL] không phản hồi"; fi
	@printf "  3. /stream (SSE)   : "
	@s=$$(timeout 2 curl -s --connect-timeout 3 http://$(HOST):$(BACKEND_PORT)/stream 2>/dev/null | head -3); \
	if [ -n "$$s" ]; then echo "[OK] có dữ liệu"; else echo "[FAIL] không phản hồi"; fi
	@printf "  4. CORS header     : "
	@c=$$(curl -s -I --connect-timeout 3 -H "Origin: http://test.com" \
	    http://$(HOST):$(BACKEND_PORT)/api/health 2>/dev/null | grep -i access-control | head -1); \
	if [ -n "$$c" ]; then echo "[OK] $$c"; else echo "[FAIL] thiếu - trình duyệt sẽ chặn cross-origin"; fi
	@printf "  5. Tiến trình local: "
	@pids=$$($(BE_PORT_PIDS)); \
	if [ -n "$$pids" ]; then echo "[OK] PID $$pids đang giữ :$(BACKEND_PORT)"; \
	else echo "[--] không có (bình thường nếu backend chạy ở máy khác)"; fi
	@echo ""

# Build g1_read_sensors_example (DDS reader cho SSE). Backend chạy được không có
# nó, nhưng log sẽ báo "Sensor bin : NOT FOUND".
SDK_ROOT ?= $(ROOT)/..
sensor-bin:
	@echo "-> Build g1_read_sensors_example từ $(SDK_ROOT)..."
	@cmake -S "$(SDK_ROOT)" -B "$(SDK_ROOT)/build_rebuild" -DCMAKE_BUILD_TYPE=Release
	@cmake --build "$(SDK_ROOT)/build_rebuild" --target g1_read_sensors_example -j$$(nproc)
	@echo "[OK] $(SDK_ROOT)/build_rebuild/bin/g1_read_sensors_example"
	@echo "  Khởi động lại backend: make restart"

urls:
	@echo "  Mở trình duyệt:"
	@for ip in $$(hostname -I 2>/dev/null); do \
	    case "$$ip" in *:*) continue ;; esac; \
	    echo "    http://$$ip:$(FRONTEND_PORT)"; \
	done
	@echo "    http://localhost:$(FRONTEND_PORT)"
	@echo "  Trang frontend:"
	@echo "    /"
	@echo "    /dashboard"
	@echo "    /mapping"
	@echo "    /pose"
	@echo "  Backend API: http://localhost:$(BACKEND_PORT)"
	@echo "  Swagger:     http://localhost:$(BACKEND_PORT)/docs"
	@echo ""

# -- Log --
logs:
	@touch $(BE_LOG) $(FE_LOG) $(CAM_LOG)
	@tail -f $(BE_LOG) $(FE_LOG) $(CAM_LOG)

logs-backend:
	@tail -f $(BE_LOG)

logs-frontend:
	@tail -f $(FE_LOG)

logs-camera:
	@touch $(CAM_LOG)
	@tail -f $(CAM_LOG)

# -- Test --
test: test-backend test-frontend

test-backend:
	@echo "-> pytest..."
	@cd backend && $(PYTHON) -m pytest -q

test-frontend:
	@echo "-> vitest..."
	@cd $(FRONTEND) && npm run test:run

# -- Dọn dẹp --
clean:
	@rm -rf $(FRONTEND)/out $(FRONTEND)/.next
	@echo "[OK] Đã xoá frontend/out và frontend/.next"
