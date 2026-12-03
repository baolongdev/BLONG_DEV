# Nhân C++ cho occupancy grid. Chỉ một file, không dependency.
#
#   make          -> occ2d_core.so
#   make clean
#
# occ2d_native.py cũng tự chạy lệnh này khi thiếu .so, nên bình thường không cần
# gọi tay. Không dùng pybind11 (máy này chưa cài) — nạp bằng ctypes.

CXX      ?= g++
TARGET   := occ2d_core.so
SRC      := occ2d_core.cpp

# -mcpu=native không phải trình biên dịch nào cũng nhận (và fail trên máy khác),
# nên thử trước rồi mới dùng.
MCPU := $(shell $(CXX) -mcpu=native -E -x c++ /dev/null >/dev/null 2>&1 && echo -mcpu=native)

# KHÔNG dùng -ffast-math: log-odds cần cộng trừ float đúng như numpy để so sánh
# được hai bản. Vòng lặp toàn số nguyên nên fast-math cũng chẳng giúp gì.
CXXFLAGS := -O3 -fPIC -shared -Wall -Wextra -fvisibility=hidden $(MCPU)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $@ $<
	@echo "built $@ $(MCPU)"

clean:
	rm -f $(TARGET)

.PHONY: clean
