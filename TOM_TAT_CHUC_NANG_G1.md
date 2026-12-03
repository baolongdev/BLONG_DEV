# Tổng quan các chức năng đang phát triển trên Unitree G1

> Tài liệu đầu vào cho ChatGPT làm slide · Cập nhật ngày 19/11/2026 từ mã nguồn, cấu hình, giao diện và tài liệu trong workspace BLONG_DEV, gồm cả thay đổi chưa commit. Ưu tiên triển khai hiện tại khi README/báo cáo phase cũ chưa cập nhật. “Đã triển khai” nghĩa là có phần mềm tương ứng, không đồng nghĩa mọi chức năng đã được kiểm chứng hoàn chỉnh trên robot thật. Đây không phải báo cáo trạng thái robot đang chạy tại thời điểm đọc.

## 1. Mục tiêu và nền tảng

Xây dựng hệ thống điều khiển tập trung cho robot hình người **Unitree G1 EDU 29 bậc tự do**, phục vụ giám sát, tương tác, di chuyển và nghiên cứu thao tác với thùng carton. Hệ thống tích hợp **Jetson, Unitree SDK/DDS, ROS 2 Humble/Nav2, LiDAR Livox Mid-360, camera RealSense D435i, bàn tay Inspire và cơ cấu hút mở rộng**.

## 2. Các nhóm chức năng

| Nhóm | Chức năng đang có / đang làm |
|---|---|
| **Dashboard điều hành** | Giao diện web tập trung; các trang giám sát, mô hình robot, mapping, Arm IK, giọng nói và Xiaozhi; bố trí panel và lưu cấu hình sử dụng. |
| **Giám sát thời gian thực** | Đọc trạng thái khớp/motor, IMU, pin/BMS, odometry, kết nối DDS và sức khỏe hệ thống; biểu đồ, cảnh báo và cập nhật dữ liệu liên tục. |
| **Mô hình robot 3D** | Hiển thị URDF/mesh và bộ khung động học; cập nhật tư thế theo feedback thực; hỗ trợ quan sát khớp và xem trước tư thế. |
| **Camera và cảm nhận môi trường** | Xem RGB/depth; dịch vụ RGB-D đồng bộ, căn chỉnh depth theo ảnh màu và chia sẻ qua DDS; hiển thị point cloud LiDAR, occupancy map, phát hiện vật cản và các mô-đun phân đoạn. |
| **Điều khiển thân và di chuyển thủ công** | Tiến/lùi, đi ngang, xoay, chỉnh tốc độ, dừng; quản lý FSM như damp/ngồi/đứng/sẵn sàng đi; điều khiển qua dashboard hoặc CLI/TUI. |
| **Cánh tay và cử chỉ** | Gọi hành động có sẵn như vẫy tay; chỉnh khớp hai tay, chọn trái/phải/cả hai; lưu và phát pose/chuỗi pose, nội suy chuyển động, undo và nhả điều khiển; hỗ trợ vừa đi vừa giữ pose tay. |
| **Động học nghịch (IK)** | Đặt mục tiêu XYZ hoặc pose 6D, giải IK tay trái/phải, xem nghiệm trên mô hình 3D; có đường áp dụng nghiệm xuống arm SDK sau kiểm tra. Tích hợp giải mục tiêu hai tay từ pose thùng đang được theo dõi. |
| **Bàn tay Inspire** | Điều khiển mở/đóng, preset và thông số từng kênh chấp hành; đọc feedback; hỗ trợ hai tay, chuyển động mượt, CLI/TUI/Python API và khối lệnh trong kịch bản. |
| **Tay hút mở rộng** | Panel đọc trạng thái và bật/tắt hệ thống qua Tasmota; khối lệnh ON/OFF trong kịch bản, đợi xác nhận và dừng kịch bản khi lỗi. |
| **SLAM và bản đồ** | Khởi động/dừng mapping, xem bản đồ 2D/3D, vị trí robot và đường đi; lưu/nạp bản đồ, chẩn đoán và khôi phục localization. |
| **Dẫn đường Nav2** | Chọn đích và hướng trên bản đồ; gửi/hủy goal, xem robot, đường đi và costmap cùng hệ tọa độ; Smac State Lattice + MPPI Omni, làm mượt vận tốc, mux và guard trước Unitree SDK; tự thử lập lại đường có giới hạn, kiểm tra vị trí/hướng khi hoàn thành và khóa nguồn lệnh khi goal kết thúc. |
| **Nhận diện và theo dõi thùng** | YOLOE hỗ trợ tìm vùng vật thể; FoundationPose ước lượng/theo dõi pose 6D từ RGB-D và mô hình CAD; hiển thị kết quả, trạng thái tracking và các chỉ số chất lượng. Có công cụ AprilTag và ORB image marker phục vụ nhận diện/tham chiếu/thử nghiệm. |
| **Tiếp cận và căn chỉnh thùng** | State machine lấy pose → hiệu chỉnh từng trục bằng goal Nav2 → dừng và lấy cụm pose ổn định → đo lại → xác nhận đạt khoảng cách/lệch ngang/góc; cập nhật tạm footprint/inflation rồi khôi phục sau phiên. Có thêm mô-đun grasp-stance alignment độc lập để dry-run và thử primitive có giới hạn. |
| **Cấu hình khi mang thùng** | Khi thực thi pose `box_grasp_pose`, tự chuyển footprint sang chế độ mang thùng, cập nhật costmap và chặn goal khi chưa sẵn sàng; có thao tác xác nhận đã bỏ thùng để trở về footprint robot. Đây là trạng thái theo lệnh, chưa phải cảm biến xác nhận đã gắp được thùng. |
| **Lập trình kịch bản trực quan** | Kéo thả khối kiểu Scratch, lưu/nạp/đổi tên/xóa và chạy/dừng kịch bản; kết hợp đi đến điểm, căn thùng, pose/IK, tay Inspire, tay hút, âm thanh, camera và tracking; hỗ trợ chờ, điều kiện, vòng lặp và biến. |
| **Âm thanh và lời nói** | Đọc microphone G1, truyền PCM và hiển thị waveform; chỉnh âm lượng, phát/dừng WAV và TTS trên loa robot; upload/đổi tên/xóa thư viện, cảnh báo theo sự kiện, phát microphone trình duyệt ra robot; dùng âm thanh trong kịch bản. |
| **Hội thoại AI Xiaozhi** | Quản lý thiết bị/profile, OTA, kích hoạt và kết nối một nút; đường âm thanh trực tiếp microphone G1 → server STT–LLM–TTS → loa G1, đồng thời có gateway trình duyệt; đánh thức cục bộ “Alex”, hội thoại tiếp nối, lọc nhiễu/phiên nhận dạng bất thường, trạng thái và chẩn đoán. MCP cung cấp telemetry và tra cứu tri thức ở chế độ chỉ đọc. |
| **Trợ lý thương hiệu Heineken** | Kho tri thức Markdown và công cụ tìm kiếm cho Xiaozhi; nội dung thương hiệu, sản phẩm, chiến dịch, FAQ và bối cảnh hợp tác; định hướng trả lời tiếng Anh với persona Alex. Phần này là ứng dụng tương tác/trình diễn, chưa chứng minh triển khai nghiệp vụ tại nhà máy. |
| **Quản lý quyền và bảo vệ lệnh** | Đăng nhập operator, phiên điều khiển theo tab, CSRF và bí mật phía backend; kiểm soát quyền phát lệnh, watchdog, giới hạn vận tốc, stop latch/dừng khẩn và chặn khi dữ liệu hoặc điều kiện cần thiết không hợp lệ. |
| **Ghi dữ liệu và nghiên cứu** | Thu rosbag/CSV/JSON, đồng bộ theo timestamp, hiệu chuẩn camera–robot và reference AprilTag; phân tích tracking, sai số pose và timing; tạo bảng/biểu đồ, manifest/checksum và gói bằng chứng cho báo cáo/paper. |

## 3. Những bổ sung và cải tiến nổi bật cần đưa vào slide

### 3.1. Xiaozhi: hội thoại trực tiếp trên robot

- **Thiết bị hội thoại G1:** dùng microphone robot nhận PCM, mã hóa Opus gửi server; giải mã phản hồi và phát qua loa G1. Dashboard theo dõi trạng thái nghe/nói, transcript, sự kiện và chỉ số audio.
- **Kết nối đơn giản:** tạo/chọn profile, provision OTA, hiển thị và kiểm tra kích hoạt, xác minh WebSocket/hello; giữ Device-ID/Client-ID ổn định, quản lý token phía server và cơ chế reconnect theo cấu hình.
- **Đánh thức “Alex” tại robot:** PocketSphinx chạy cục bộ, có cách phát âm tiếng Anh và “A-lếch”; ở chế độ chờ cục bộ, âm nền không phải liên tục gửi lên server hội thoại. Có chẩn đoán tín hiệu mic, detector và số frame bị bỏ lỡ; báo không khả dụng nếu thiếu thư viện/model.
- **Quản lý lượt nói:** tín hiệu beep khi nghe/kết thúc, phát hết câu trả lời rồi mới mở microphone; cho phép hỏi tiếp trong cửa sổ mặc định **20 giây** mà không gọi lại Alex; hết thời gian thì trở về chờ đánh thức.
- **Tăng ổn định trong môi trường robot:** lọc thông cao giảm nhiễu tần số thấp, ngưỡng phát hiện tiếng nói và im lặng, giới hạn độ dài lượt nói; chặn một số transcript ảo/bất thường và ngăn âm loa bị thu lại thành câu hỏi. Đây là xử lý lượt và giảm hồi tiếp, chưa phải bằng chứng có khử vọng hoàn chỉnh.
- **Ổn định phát loa:** gom/flush frame PCM theo thứ tự, xử lý backlog và đợi âm thanh phát xong; tách RPC âm thanh sang worker riêng để giảm ảnh hưởng từ telemetry. Kiểm tra request-ID, timeout và mã lỗi; không tự gửi lại gói âm thanh đã timeout vì có thể gây phát lặp.
- **MCP + tri thức:** 8 công cụ đọc trạng thái robot/pin/khớp/camera/kết nối/health/cảnh báo/năng lực, thêm `self.heineken.search_knowledge`; cấu hình allowlist, thử công cụ và xem lịch sử. Kho tri thức địa phương hướng trả lời tiếng Anh theo persona Alex; MCP hiện không có công cụ ra lệnh chuyển động.

### 3.2. Nav: điều hướng, đến đích và dừng lệnh

- **Chuỗi điều khiển tập trung:** goal → lập đường Smac → MPPI Omni → smoother → phân xử nguồn vận tốc/mux → guard → robot interface → Unitree RPC. Collision Monitor là tầng tùy chọn theo launch; không mô tả là luôn bật.
- **Tự lập lại đường sau lỗi tạm thời:** goal dashboard thông thường dùng BT `navigate_to_pose_replan.xml`; khi planning/tracking lỗi thì dừng, đợi **1 giây**, tính lại đường tới cùng goal, tối đa **3 lần thử lại**. Vật cản kéo dài vẫn trả thất bại; không tự xóa vật cản, lùi hay xoay phục hồi. Căn thùng dùng BT riêng.
- **Xác nhận tới đích chặt hơn:** goal thường kiểm tra đồng thời sai số XY **5 cm** và yaw **0,12 rad**; alignment có checker riêng chặt hơn. Mux chặn nguồn Nav khi goal thành công, hủy hoặc thất bại, kể cả lệnh trễ từ smoother; cần goal active mới để mở lại nguồn Nav.
- **Sửa nhất quán bản đồ:** robot, costmap, plan và goal dùng cùng map frame; không lấy odometry Livox khác frame làm fallback để chọn đích. Giao diện nêu lý do chưa thể gửi goal và hiển thị mục tiêu đang chạy.
- **Giới hạn chuyển động đã điều chỉnh:** smoother giới hạn đi ngang trái **0,18 m/s**, phải **0,05 m/s**; tiến/lùi **0,40 m/s**, yaw **0,80 rad/s**. Đây là giới hạn lệnh cấu hình, không phải tốc độ thực đo hay hiệu chuẩn chân. Profile mang thùng đã trở về giới hạn thường sau các thử nghiệm chậm không tiến triển.
- **Giảm rung lệnh RPC:** giãn các cập nhật vận tốc có ý nghĩa tối thiểu **0,25 giây**, refresh lease **0,60 giây**; lệnh zero đi ngay, watchdog đầu vào độc lập **0,25 giây**. Move hiện dùng duration **1 giây**, nên khi bridge chết firmware có thể giữ lệnh cuối tới 1 giây; thay đổi này còn cần thử vật lý khi mang tải.
- **Footprint và LiDAR đồng bộ:** mã cloud filter hiện dùng polygon footprint và padding, nhận footprint động cùng phía costmap; hỗ trợ robot thường, căn chỉnh và mang thùng. Không dùng mô tả sector phía trước trong đoạn README cũ để đại diện cho mã hiện tại.
- **Căn thùng theo phản hồi:** hiệu chỉnh từng trục bằng NavigateToPose, đứng yên và gom pose ổn định trước quyết định tiếp theo/đảo chiều; có timeout, hủy và phản hồi tiến độ. Trong phiên căn, hệ thống đổi footprint/inflation và có đường khôi phục sau kết thúc.

### 3.3. Mang tải, tay hút và kịch bản

- **Tự chuẩn bị Nav khi chạy `box_grasp_pose`:** hủy goal đang quản lý → hoàn tất pose tay → áp dụng footprint mang thùng cho hai costmap và cloud filter → làm mới costmap, đợi dữ liệu mới → cho phép goal tiếp theo. Lỗi hoặc đang chuẩn bị thì chặn goal.
- **Xác nhận bỏ tải:** nút “Đã bỏ thùng · Đi không thùng” chuyển về footprint robot và làm mới bản đồ; đổi pose khác/nhả SDK không tự chứng minh đã bỏ tải. Trạng thái mang tải hiện dựa vào luồng lệnh, chưa phải cảm biến xác nhận gắp thành công.
- **Tay hút mở rộng:** đọc Power2 và bật/tắt qua Tasmota, hiển thị Unknown khi mất kết nối; khối ON/OFF dùng chung driver, đợi xác nhận, lỗi thì dừng kịch bản. Không tự phát lại trạng thái mong muốn sau reconnect.
- **Kịch bản phối hợp nhiều hệ:** đi tới điểm, căn thùng, chọn footprint, cử chỉ, pose/IK theo thùng, Inspire, hút, âm thanh, mute/unmute cảnh báo, bật/tắt camera/tracking/xử lý LiDAR; điều kiện, lặp có giới hạn, biến và chờ. Lưu/nạp/đổi tên/xóa, xem tiến độ và dừng thực thi.

## 4. Các luồng ứng dụng

**Thao tác với vật thể:** quan sát → định vị/bản đồ → đi đến mục tiêu → nhận diện và theo dõi thùng → căn chỉnh thân → pose/IK hai tay → bàn tay hoặc hút → cấu hình mang tải → di chuyển → đặt và xác nhận bỏ tải.

Các mô-đun đã có đường tích hợp và kịch bản tương ứng. Chưa dùng sự hiện diện của mã để khẳng định toàn bộ chu trình gắp–nâng–vận chuyển–đặt đã tự động thành công.

**Tương tác AI:** gọi “Alex” → phát hiện cục bộ → nhận câu hỏi bằng microphone G1 → server Xiaozhi xử lý → có thể gọi MCP đọc telemetry/tra cứu Heineken → trả lời qua loa G1 → nhận câu hỏi tiếp hoặc về standby. Gateway âm thanh trình duyệt vẫn là một đường sử dụng bổ sung.

## 5. Trạng thái phát triển và giới hạn bằng chứng

- **Có triển khai trong workspace:** toàn bộ nhóm chức năng ở mục 2 và các cải tiến ở mục 3, kể cả đường microphone/loa vật lý, wake word và follow-up. Không tiếp tục dùng kết luận phase cũ “chỉ có browser audio” để mô tả năng lực mã hiện tại.
- **Bằng chứng thực nghiệm sẵn có:** feedback robot, pilot RGB-D/FoundationPose, hồi phục tracking, bringup/chẩn đoán, alignment dry-run, IK trên pose live và cập nhật footprint/costmap. README mới cũng ghi nhận các thử nghiệm mang tải có giám sát; điều này chưa tương đương kiểm chứng thành công trọn chu trình.
- **Cần kiểm chứng thêm:** độ tin cậy nhận “Alex” trong tiếng ồn, phiên STT–MCP–TTS trên server thật, độ trễ/chất lượng loa; chuyển động mang tải sau đổi duration RPC; hiệu chuẩn dừng/bao va chạm; camera extrinsic, trục vật thể, va chạm tay và grasp–lift. Tay hút có tài liệu đọc trạng thái thật; thao tác cơ cấu thật còn cần xác nhận.
- **Nav vẫn trong giai đoạn chạy thử có giám sát:** launch gốc và dashboard/service có đường khởi tạo khác nhau; không coi mặc định launch là trạng thái triển khai đang chạy. README còn ghi vấn đề timing MPPI/shutdown composition, chưa có căn cứ trong lần rà soát này để kết luận đã hết.
- **Nội dung và số liệu:** tri thức Heineken còn trạng thái phê duyệt thương hiệu; kết quả IK trên mô hình không phải sai số bàn tay vật lý. Không lấy số trial tổng hợp trong paper làm trial đã xác minh từng bản ghi.
- **Phạm vi lần cập nhật này:** rà soát tĩnh mã/config/UI/tài liệu và định nghĩa kiểm thử, không phát lệnh robot, không chạy lại thử nghiệm phần cứng hay toàn bộ test suite. Một số object Git của dashboard bị lỗi nên không dùng lịch sử diff để khẳng định chính xác từng tính năng được thêm sau ngày 09/11; mục 3 là các bổ sung/cải tiến cần làm rõ so với bản tổng hợp cũ.

## 6. Gợi ý bố cục 8 slide

1. **Mục tiêu và nền tảng G1:** robot hình người tích hợp cảm nhận, điều khiển và AI.
2. **Dashboard điều hành:** telemetry, mô hình 3D, camera, LiDAR và cảnh báo.
3. **Điều khiển và thao tác:** thân, hai tay, IK, Inspire và tay hút.
4. **Nav đã cải tiến:** chọn đích, replan, goal checker, chặn lệnh trễ và footprint động.
5. **Nhận diện và xử lý thùng:** FoundationPose, căn chỉnh, pose/IK và chuẩn bị mang tải.
6. **Tự động hóa trực quan:** ghép khối kịch bản phối hợp các hệ.
7. **Xiaozhi/Alex:** mic–loa G1, wake word cục bộ, hội thoại tiếp nối, MCP và Heineken.
8. **Kết quả và bước tiếp theo:** bằng chứng hiện có và các thử nghiệm còn cần hoàn thiện.

## 7. Nguồn nội bộ

| Phạm vi | Nguồn chính |
|---|---|
| Dashboard/API | `web_dashboard/frontend/app/`, `web_dashboard/frontend/src/features/`, `web_dashboard/backend/api/` |
| Xiaozhi/wake/hội thoại | `web_dashboard/backend/xiaozhi/{connection_manager,offline_wake,one_click}.py`, `alex.dict`, `mcp/`, `knowledge/heineken/` |
| Âm thanh robot | `web_dashboard/backend/drivers/{audio,audio_rpc_process,audio_rpc_worker,rpc_response_reader}.py` |
| Nav và cấu hình thực | `unitreeg1_ws/src/g1_nav_bringup/{config,behavior_trees}/`, `g1_nav_safety/`, `g1_robot_interface/`, `g1_nav_tools/` |
| Dashboard Nav/căn chỉnh | `web_dashboard/backend/drivers/{managed_motion,box_alignment}.py`, `frontend/src/features/mapping/nav2/Nav2Map2D.jsx` |
| Mang tải và tay hút | `web_dashboard/docs/BOX_GRASP_PAYLOAD_AUTOMATION.md`, `docs/backend/extended-vacuum-hand.md`, driver `joint_control.py` và `extended_vacuum_hand.py` |
| Điều khiển/cảm nhận hỗ trợ | `arm_ctrl/`, `hand_ctrl/`, `apriltag/`, `image-marker/`; `ip-camera-viewer/` có viewer RGB/Depth/IR, AprilTag và khảo sát thiết bị riêng |
| Dữ liệu nghiên cứu | `g1_paper_experiments/`: protocol, rosbag/CSV/JSON, hiệu chuẩn, pilot, phân tích, bảng/hình và gói bằng chứng |

**Gợi ý cho AI làm slide:** trình bày theo năng lực và giá trị sử dụng; dành điểm nhấn cho Xiaozhi trực tiếp trên robot và các sửa đổi Nav; tách rõ triển khai phần mềm, bằng chứng chạy thật và mục tiêu cần thử tiếp. Không tự thêm tỷ lệ thành công hoặc tuyên bố tự chủ hoàn toàn.
