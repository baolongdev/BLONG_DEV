# Ghi/phát chuyển động mô hình 3D và phạm vi teleoperation

> Cập nhật 2026-12-08 · WEB-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED visual replay · VR SOURCE CODE NOT FOUND

**English technical abstract.** The browser records observed joint positions and RPY as a timed visualization clip. Clip replay updates the 3D display and has no actuator command path in the inspected hook.

## Bài toán và kiến trúc

Timeline giúp review chuyển động đã thấy, cô lập khớp và trao đổi clip giữa developer. `PosePage` và `PoseViewer3D` chuyển dữ liệu sống hoặc từ clip qua hook và renderer. Đây là đường quan sát. Tuyến điều khiển arm/locomotion qua API/SDK có contract và quyền tách riêng. Nguồn VR, motion retargeting human-to-G1 và file trajectory bench cho VR chưa được tìm thấy trong các path ứng dụng tracked đã khảo sát. Mã hoặc repository ngoài workspace cần developer xác nhận.

## Walkthrough và dữ liệu

| Điểm nguồn | Trạng thái và dữ liệu | Ảnh hưởng |
| --- | --- | --- |
| `usePoseClip` | Quản lý refs cho thời điểm bắt đầu, sample, hash, array frame, replay mode và timer | Clip dùng thời gian `performance.now()` tương đối của browser |
| `startRecording` và effect record | Reset bộ đệm, lưu tối đa 29 giá trị joint và 3 RPY mỗi frame hợp lệ. Gate mẫu kê khai 50 ms và hash hỗ trợ loại trùng | `sampleHz=20` là nhãn danh định. FPS, mẫu sau mạng và browser scheduling có thể thấp hơn |
| `stopRecording` | Từ array frame dựng clip, chọn frame index 0, bật view replay | Không serialize quyền/phản hồi motor đủ cho trajectory |
| `parseRecordingFile` | Đòi array frames và ít nhất 29 `pos`; chuẩn hóa số, có fallback timestamp và RPY | Có thể thay field xấu bằng zero. Không dùng parser này như safety validator kiện motion |
| Playback effect | Dùng chênh `t` giữa hai frame, giới hạn delay tối thiểu 16 ms, set frameIndex | Không resample trajectory. Timer bị ảnh hưởng main thread/browser |
| Export | Blob JSON cục bộ, `version=1`, `robot=G1-29dof`, metadata và clip | Quản lý quyền clip vì có dữ liệu robot |

[Nguồn hook](../../web_dashboard/frontend/src/features/pose/hooks/usePoseClip.js) · [Schema](../../web_dashboard/frontend/src/features/pose/constants/poseRecordingFormat.js) · [Fixture](../../web_dashboard/frontend/src/features/pose/constants/__tests__/poseRecordingFormat.test.js).

## Kiểm chứng, lỗi và bảo trì

Xác minh offline với tệp mẫu qua schema, số phần tử, tính đơn điệu timestamp, frame count thật trong `frames`, đơn vị và rule normalize. UI counter không thay thế số mẫu xuất. `flushFrames` đang cộng kích thước buffer tích lũy vào counter, vì vậy khi ghi qua nhiều lần flush phải đối chiếu length thật. Báo technical debt nếu counter cao hơn clip. Không dùng file preview để điều khiển vật lý. Một path retarget trong tương lai cần calibration tracker/world, map human joints, target-limit controller, quyền owner, watchdog và trial có giám sát.

## Đoạn dùng trong báo cáo

Công cụ ghi clip lưu trạng thái joint và orientation quan sát với timestamp tương đối trên trình duyệt. Cơ chế playback hỗ trợ review mô hình 3D và tái hiện trực quan những bước đã quan sát. Việc lấy mẫu ở phía giao diện và các bước normalize chỉ phù hợp mục đích phân tích hiển thị. Để dùng cho điều khiển hoặc đo định lượng phải có đường thu nguồn độc lập và hợp đồng an toàn riêng.
