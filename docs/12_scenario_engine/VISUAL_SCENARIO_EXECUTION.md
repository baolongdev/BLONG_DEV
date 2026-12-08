# Trình soạn thảo kịch bản và execution engine

> Cập nhật 2026-12-08 · SCN-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E07 contract

**English technical abstract.** A visual graph is validated and executed sequentially by a backend runner with bounded branching, cancellation and driver-specific confirmations.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Kịch bản ghép goal Nav2, căn thùng, pose/IK, cử chỉ, bàn tay/hút và audio/camera. Dùng XYFlow để biểu diễn graph node/edge.

## 2. Cơ sở lý thuyết

Directed graph ánh xạ node, edge và branch handle sang flow có thứ tự. Validation trước chạy kiểm tra contract và khả năng kết thúc. Logic dừng có thể tác động lên driver đang chờ.

## 3. Kiến trúc và luồng dữ liệu

Editor → REST save/run → `_validate_graph` → `_run_loop` → dispatch driver → trạng thái progress/error hằng bước → UI.

## 4. Hiện thực trong mã nguồn

`_validate_graph` kiểm tra node/edge và luồng engage arm. `_run_goto`, `_run_align_box`, `_run_arm_joints`, `_run_vacuum_system` ánh xạ hành động tới driver. `_sleep_cancellable` và `stop` hỗ trợ dừng.

## 5. Giao diện và hợp đồng dữ liệu

| Route | Hợp đồng |
| --- | --- |
| `GET/POST /api/script/definition` | Bản definition đang làm/lưu |
| `GET/POST /api/script/saved` | Danh sách và lưu bản đặt tên |
| `POST /api/script/run`, `POST /api/script/stop` | Run graph, dừng |
| `GET /api/script/status` | Tiến độ và trạng thái lỗi |

## 6. Cấu hình

Schema editor trong `blockDefs.js`. Runner áp mặc định và giới hạn riêng từng block. Kiểm tra saved definition và quyền operator ở môi trường đích.

## 7. Cài đặt và thực thi

Xây kịch bản từ graph trong UI. Đọc test runner và dùng fake drivers/offline để xem behavior. Kịch bản có motion cần riêng quyền vận hành và quan sát khi chạy thật.

## 8. Luồng vận hành

Chọn block, nối nhánh, lưu → validate → áp driver theo đúng thứ tự → xác nhận driver → đánh dấu block hoặc dừng lỗi. Khi cancel, gửi dừng đến đường đang chạy theo cơ chế của driver.

## 9. Kiểm thử và kiểm chứng

E07 bao gồm validation, simulation driver và vacuum/arm cases. Chưa có test full scenario gắp–nâng–đặt được xác minh trong chữ ký evidence.

## 10. Xử lý sự cố

| Triệu chứng | Kiểm tra | Hướng xử lý |
| --- | --- | --- |
| Run bị từ chối | node loại lạ, edge, guard hoặc quyền | Đọc error code trả về và sửa graph |
| Stack dừng ở vacuum | Confirmation/timeout | Kiểm tra trạng thái vật lý trước resume |

## 11. Hạn chế và phát triển

Thiếu trace định lượng decision latency/end-to-end. Cần record graph revision, operator conditions, trạng thái driver và recovery ở từng bước.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Các thao tác robot được biểu diễn bằng đồ thị trực quan và thực thi qua một runner có kiểm tra cấu trúc và xác nhận theo driver. Cơ chế dừng khi lỗi hỗ trợ tái lập kịch bản trong phòng thí nghiệm, còn độ tin cậy tác vụ phụ thuộc từng phần cứng.

## Trạng thái graph, thread và điều kiện dừng

Graph có `nodes` và `edges`. `nodes[].data.blockType` quyết định dispatch, `params` là đối số handler. Cạnh và handle chọn nhánh tiếp theo. `_validate_graph` kiểm loại khối hỗ trợ và luồng điều kiện trước `start`. Cờ `_running`, `_thread` và `_stop_event` được thay đổi dưới khóa. Validation thành công chỉ cho phép thử chạy graph, mỗi driver vẫn có điều kiện riêng.

| Điểm vào | Before | State/output | Failure |
| --- | --- | --- | --- |
| start | Graph hợp lệ và runner rảnh | Event mới, daemon thread, `taskStarted` | `invalid_graph`, `already_running` hoặc lỗi validator |
| _run_loop | start node có đường ra | State active_node_id, variables, loop_counts | `start_not_connected`, `missing_node`, driver errors hoặc `script_step_limit` (100.000 bước) |
| armJoints | Không còn motion đang quản lý | Hủy motion/follow trước, đợi tối đa 2 s trong nhánh này | `motion_not_stopped` khi không xác nhận được |
| stop | Điều phối runner và managed motion | Set event, cancel, join tối đa 2 s, stop_follow. Nếu thread còn sống, giữ running và msg_code stopping | Ack `ok` không xác nhận thread đã kết thúc hoặc robot đã dừng |
| status | Read lock | active_node_id, msg/error codes và align_progress | HMI phải giữ trạng thái lỗi/đang dừng đến khi có tín hiệu mới |

[Run loop](../../web_dashboard/backend/drivers/script_runner.py#L832) · [Start/stop/status](../../web_dashboard/backend/drivers/script_runner.py#L981).

Lưu graph revision trước thử. Mỗi step trace cần node, branch handle, thời gian bắt đầu/kết thúc và driver result. Cần phân biệt failure khi validation với failure sau khi đã áp tác động. Một stop event không rollback tất cả thiết bị về trạng thái ban đầu. Kịch bản triển khai mới phải kiểm thử driver timeout, CANCEL sau goal success và hai lệnh start xen nhau, trên fixture trước khi đưa lên robot.

## 13. Tham chiếu và truy xuất

- [`web_dashboard/frontend/src/features/mapping/script/blockDefs.js`](../../web_dashboard/frontend/src/features/mapping/script/blockDefs.js)
- [`web_dashboard/frontend/package.json`](../../web_dashboard/frontend/package.json)
- [`web_dashboard/backend/api/script_api.py`](../../web_dashboard/backend/api/script_api.py)
- [`web_dashboard/backend/drivers/script_runner.py`](../../web_dashboard/backend/drivers/script_runner.py)
- [`web_dashboard/backend/tests/test_script_runner.py`](../../web_dashboard/backend/tests/test_script_runner.py)
