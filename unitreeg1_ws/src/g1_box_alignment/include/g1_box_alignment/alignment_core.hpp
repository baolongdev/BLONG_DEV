#pragma once

#include <Eigen/Geometry>
#include <array>
#include <optional>
#include <string>
#include <vector>

namespace g1_box_alignment
{

struct PoseObservation
{
  double source_stamp{0.0};
  Eigen::Isometry3d camera_t_object{Eigen::Isometry3d::Identity()};
};

struct StatusObservation
{
  double source_stamp{0.0};
  bool pose_valid{false};
  std::string session_state;
  std::string tracking_state;
};

struct GeometryConfig
{
  Eigen::Vector3d base_t_camera{0.0536635, 0.01753, 1.26073};
  double camera_roll{0.0};
  double camera_pitch{0.8307767239493009};
  double camera_yaw{0.0};
  double object_z_correction{1.5707963267948966};
  double target_center_distance{0.35};
  double minimum_center_distance{0.35};
  double minimum_face_score{0.50};
  double face_ambiguity_margin{0.05};
  double maximum_side_vertical_component{0.65};
};

struct FaceCandidate
{
  std::string name;
  Eigen::Vector3d object_normal;
  Eigen::Vector3d base_normal;
  double score{-1.0};
};

struct AlignmentGeometry
{
  Eigen::Isometry3d base_t_object{Eigen::Isometry3d::Identity()};
  FaceCandidate face;
  Eigen::Vector2d target_translation{Eigen::Vector2d::Zero()};
  double object_distance{0.0};
  double distance_error{0.0};
  double lateral_error{0.0};
  double yaw_error{0.0};
};

struct Command
{
  double vx{0.0};
  double vy{0.0};
  double wz{0.0};
};

struct AxisCommand
{
  std::string axis;
  Command command;
  double absolute_error{0.0};
};

struct PlanarPose
{
  double x{0.0};
  double y{0.0};
  double yaw{0.0};
};

struct PlanarDelta
{
  double x_body{0.0};
  double y_body{0.0};
  double yaw{0.0};
  double translation{0.0};
};

struct ControlConfig
{
  double gain_x{0.8};
  double gain_y{1.0};
  double gain_yaw{1.2};
  double min_effective_vx{0.12};
  double min_effective_vy{0.12};
  double min_effective_wz{0.30};
  double max_vx{0.18};
  double max_vy{0.18};
  double max_wz{0.30};
  double orient_first_yaw{0.45};
  double linear_command_deadband{0.02};
  double angular_command_deadband{0.052};
  // 2026-08-25: bù bất đối xứng trái/phải thật của gait (đo được qua
  // locomotion.py's Drive Control: lệnh phải đi xa hơn lệnh trái cùng độ
  // lớn) — áp cho ĐÚNG trục vy của canh thùng, một đường publish Twist
  // hoàn toàn khác locomotion.py nên không tự động hưởng bù đã làm ở đó.
  // Nhân vào TRẦN (max_vy), không phải giá trị thô — sàn min_effective_vy
  // giữ nguyên (bảo đảm luôn có chuyển động thật), chỉ hạ trần bên MẠNH
  // hơn để khớp bên yếu, học sống từ odom mỗi pulse (xem alignment_node.cpp).
  double vy_ceiling_gain_pos{1.0};
  double vy_ceiling_gain_neg{1.0};
};

struct VyBalanceState
{
  double response_rate_pos{1.0};
  double response_rate_neg{1.0};
};

struct VyCeilingGains
{
  double pos{1.0};
  double neg{1.0};
};

Eigen::Matrix3d rpy(double roll, double pitch, double yaw);
Eigen::Matrix3d optical_to_robot_axes();
PoseObservation parse_pose_json(const std::string & text);
StatusObservation parse_status_json(const std::string & text);
Eigen::Isometry3d corrected_base_object(
  const PoseObservation & observation, const GeometryConfig & config);
std::vector<FaceCandidate> rank_faces(const Eigen::Isometry3d & base_t_object);
AlignmentGeometry compute_geometry(
  const Eigen::Isometry3d & base_t_object, const GeometryConfig & config,
  const std::optional<std::string> & locked_face = std::nullopt);
Command compute_command(const AlignmentGeometry & geometry, const ControlConfig & config);
AxisCommand select_single_axis(
  const AlignmentGeometry & geometry, const Command & proposed,
  double distance_tolerance, double lateral_tolerance, double yaw_tolerance);
double wrap_angle(double angle);
double rotation_distance(const Eigen::Matrix3d & first, const Eigen::Matrix3d & second);
double median(std::vector<double> values);
PlanarDelta planar_delta(const PlanarPose & start, const PlanarPose & finish);
bool response_is_opposite(double command, double response, double threshold);

// Cân bằng bất đối xứng trái/phải thật của vy — học sống từ mỗi pulse CÙNG
// HƯỚNG (nơi gọi phải tự lọc opposite-direction TRƯỚC bằng response_is_opposite()
// — hàm này không tự kiểm tra lại). commanded_vy/measured_body_y CÙNG DẤU;
// measured lấy trị tuyệt đối vì chỉ cần ĐỘ LỚN phản hồi so lệnh. Trả STATE
// MỚI (không tác dụng phụ) — tách khỏi alignment_node.cpp's ROS/member-state
// glue để test được không cần dựng node (xem test_alignment_core.cpp; trước
// đây logic này sống thẳng trong alignment_node.cpp và KHÔNG có test nào,
// nêu ra ở audit luồng căn thùng phiên này).
VyBalanceState update_vy_balance(
  const VyBalanceState & state, double commanded_vy, double measured_body_y,
  double learning_rate, double rate_min, double rate_max);

// Trần vy theo dấu, suy TRỰC TIẾP từ state hiện tại (không có state riêng
// nào khác ảnh hưởng) — bên yếu hơn giữ gain 1.0, bên mạnh hơn bị hạ xuống
// <1.0 để khớp bên yếu. LUÔN <=1.0 cho cả hai dấu — KHÔNG BAO GIỜ khuếch đại
// quá nominal max_vy, bất kể response_rate đo được là bao nhiêu.
VyCeilingGains vy_ceiling_gains(const VyBalanceState & state);

}  // namespace g1_box_alignment
