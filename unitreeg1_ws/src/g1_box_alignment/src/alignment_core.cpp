#include "g1_box_alignment/alignment_core.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace g1_box_alignment
{
namespace
{
using Json = nlohmann::json;

double finite_number(const Json & value, const char * label)
{
  if (!value.is_number()) throw std::runtime_error(std::string(label) + " is not numeric");
  const double result = value.get<double>();
  if (!std::isfinite(result)) throw std::runtime_error(std::string(label) + " is non-finite");
  return result;
}

double effective_linear_command(double raw, double error, double deadband,
  double minimum, double maximum)
{
  if (std::abs(error) <= deadband) return 0.0;
  const double magnitude = std::clamp(std::abs(raw), minimum, maximum);
  return std::copysign(magnitude, raw == 0.0 ? error : raw);
}

double effective_angular_command(double raw, double error, double deadband,
  double minimum, double maximum)
{
  if (std::abs(error) <= deadband) return 0.0;
  const double magnitude = std::clamp(std::abs(raw), minimum, maximum);
  return std::copysign(magnitude, raw == 0.0 ? error : raw);
}

std::string optional_string(const Json & root, const char * key)
{
  const auto it = root.find(key);
  return it == root.end() || it->is_null() ? std::string() : it->get<std::string>();
}
}  // namespace

Eigen::Matrix3d rpy(double roll, double pitch, double yaw)
{
  return (Eigen::AngleAxisd(yaw, Eigen::Vector3d::UnitZ()) *
    Eigen::AngleAxisd(pitch, Eigen::Vector3d::UnitY()) *
    Eigen::AngleAxisd(roll, Eigen::Vector3d::UnitX())).toRotationMatrix();
}

Eigen::Matrix3d optical_to_robot_axes()
{
  Eigen::Matrix3d result;
  result << 0, 0, 1, -1, 0, 0, 0, -1, 0;
  return result;
}

PoseObservation parse_pose_json(const std::string & text)
{
  const Json root = Json::parse(text);
  if (!root.value("valid", false)) throw std::runtime_error("pose is not valid");
  if (root.value("transform", std::string()) != "camera_T_object") {
    throw std::runtime_error("unexpected pose transform contract");
  }
  const auto & matrix = root.at("matrix");
  if (!matrix.is_array() || matrix.size() != 4) throw std::runtime_error("pose matrix is not 4x4");
  Eigen::Matrix4d m;
  for (int row = 0; row < 4; ++row) {
    if (!matrix.at(row).is_array() || matrix.at(row).size() != 4) {
      throw std::runtime_error("pose matrix is not 4x4");
    }
    for (int col = 0; col < 4; ++col) {
      m(row, col) = finite_number(matrix.at(row).at(col), "pose matrix value");
    }
  }
  if ((m.row(3) - Eigen::RowVector4d(0, 0, 0, 1)).norm() > 1e-5) {
    throw std::runtime_error("pose matrix bottom row is invalid");
  }
  const Eigen::Matrix3d rotation = m.block<3, 3>(0, 0);
  if ((rotation.transpose() * rotation - Eigen::Matrix3d::Identity()).norm() > 0.05 ||
    std::abs(rotation.determinant() - 1.0) > 0.05)
  {
    throw std::runtime_error("pose rotation is not orthonormal");
  }
  PoseObservation result;
  result.source_stamp = finite_number(root.at("timestamp"), "pose timestamp");
  result.camera_t_object.linear() = rotation;
  result.camera_t_object.translation() = m.block<3, 1>(0, 3);
  return result;
}

StatusObservation parse_status_json(const std::string & text)
{
  const Json root = Json::parse(text);
  StatusObservation result;
  result.source_stamp = finite_number(root.at("timestamp"), "status timestamp");
  result.pose_valid = root.value("pose_valid", false);
  result.session_state = optional_string(root, "session_state");
  result.tracking_state = optional_string(root, "tracking_state");
   return result;
}

Eigen::Isometry3d corrected_base_object(
  const PoseObservation & observation, const GeometryConfig & config)
{
  Eigen::Isometry3d base_t_camera = Eigen::Isometry3d::Identity();
  base_t_camera.translation() = config.base_t_camera;
  base_t_camera.linear() = rpy(config.camera_roll, config.camera_pitch, config.camera_yaw) *
    optical_to_robot_axes();
  Eigen::Isometry3d correction = Eigen::Isometry3d::Identity();
  correction.linear() = Eigen::AngleAxisd(
    config.object_z_correction, Eigen::Vector3d::UnitZ()).toRotationMatrix();
  return base_t_camera * observation.camera_t_object * correction;
}

std::vector<FaceCandidate> rank_faces(const Eigen::Isometry3d & transform)
{
  const Eigen::Vector2d object_xy = transform.translation().head<2>();
  if (object_xy.norm() < 1e-6) throw std::runtime_error("object is at robot center");
  const Eigen::Vector2d object_to_robot = -object_xy.normalized();
  const std::array<std::pair<const char *, Eigen::Vector3d>, 4> definitions{{
    {"+X", Eigen::Vector3d::UnitX()}, {"-X", -Eigen::Vector3d::UnitX()},
    {"+Y", Eigen::Vector3d::UnitY()}, {"-Y", -Eigen::Vector3d::UnitY()}}};
  std::vector<FaceCandidate> result;
  for (const auto & definition : definitions) {
    FaceCandidate face;
    face.name = definition.first;
    face.object_normal = definition.second;
    face.base_normal = transform.linear() * face.object_normal;
    const Eigen::Vector2d horizontal = face.base_normal.head<2>();
    face.score = horizontal.norm() > 1e-6 ? horizontal.normalized().dot(object_to_robot) : -1.0;
    result.push_back(face);
  }
  std::sort(result.begin(), result.end(), [](const auto & a, const auto & b) {return a.score > b.score;});
  return result;
}

AlignmentGeometry compute_geometry(
  const Eigen::Isometry3d & transform, const GeometryConfig & config,
  const std::optional<std::string> & locked_face)
{
  if (config.target_center_distance < config.minimum_center_distance) {
    throw std::runtime_error("target center distance is below hard minimum");
  }
  const auto ranked = rank_faces(transform);
  FaceCandidate selected;
  if (locked_face) {
    const auto it = std::find_if(ranked.begin(), ranked.end(), [&](const auto & f) {return f.name == *locked_face;});
    if (it == ranked.end()) throw std::runtime_error("locked face is invalid");
    selected = *it;
  } else {
    if (ranked[0].score < config.minimum_face_score) throw std::runtime_error("no face points toward robot");
    if (ranked[0].score - ranked[1].score < config.face_ambiguity_margin) {
      throw std::runtime_error("box face selection is ambiguous");
    }
    selected = ranked[0];
  }
  if (std::abs(selected.base_normal.z()) > config.maximum_side_vertical_component) {
    throw std::runtime_error("selected side face is too vertical in floor projection");
  }
  Eigen::Vector2d normal = selected.base_normal.head<2>().normalized();
  const Eigen::Vector2d object = transform.translation().head<2>();
  AlignmentGeometry result;
  result.base_t_object = transform;
  result.face = selected;
  result.object_distance = object.norm();
  result.distance_error = result.object_distance - config.target_center_distance;
  result.target_translation = object + normal * config.target_center_distance;
  const Eigen::Vector2d tangent(-normal.y(), normal.x());
  result.lateral_error = object.dot(tangent);
  result.yaw_error = wrap_angle(std::atan2(-normal.y(), -normal.x()));
  return result;
}

Command compute_command(const AlignmentGeometry & geometry, const ControlConfig & config)
{
  Command result;
  result.wz = effective_angular_command(
    config.gain_yaw * geometry.yaw_error, geometry.yaw_error,
    config.angular_command_deadband, config.min_effective_wz, config.max_wz);
  if (std::abs(geometry.yaw_error) >= config.orient_first_yaw) return result;
  const double scale = std::max(0.0, std::cos(geometry.yaw_error));
  result.vx = effective_linear_command(
    config.gain_x * geometry.target_translation.x() * scale,
    geometry.target_translation.x(), config.linear_command_deadband,
    config.min_effective_vx, config.max_vx);
  // Trần vy riêng theo dấu — xem comment ở khai báo vy_ceiling_gain_pos/neg.
  // max(min_effective_vy, ...) để trần không bao giờ tụt dưới sàn (std::clamp
  // với min>max là hành vi không xác định).
  const double vy_ceiling_gain = geometry.target_translation.y() >= 0.0 ?
    config.vy_ceiling_gain_pos : config.vy_ceiling_gain_neg;
  const double vy_max = std::max(config.min_effective_vy, config.max_vy * vy_ceiling_gain);
  result.vy = effective_linear_command(
    config.gain_y * geometry.target_translation.y() * scale,
    geometry.target_translation.y(), config.linear_command_deadband,
    config.min_effective_vy, vy_max);
  return result;
}

AxisCommand select_single_axis(
  const AlignmentGeometry & geometry, const Command & proposed,
  double distance_tolerance, double lateral_tolerance, double yaw_tolerance)
{
  if (std::abs(geometry.yaw_error) > yaw_tolerance) {
    return {"yaw", Command{0.0, 0.0, proposed.wz}, std::abs(geometry.yaw_error)};
  }
  if (std::abs(geometry.lateral_error) > lateral_tolerance) {
    return {"lateral", Command{0.0, proposed.vy, 0.0}, std::abs(geometry.lateral_error)};
  }
  if (std::abs(geometry.distance_error) > distance_tolerance) {
    return {"distance", Command{proposed.vx, 0.0, 0.0}, std::abs(geometry.distance_error)};
  }
  return {};
}

double wrap_angle(double angle)
{
  return std::atan2(std::sin(angle), std::cos(angle));
}

double rotation_distance(const Eigen::Matrix3d & first, const Eigen::Matrix3d & second)
{
  const Eigen::Matrix3d delta = first.transpose() * second;
  return std::acos(std::clamp((delta.trace() - 1.0) * 0.5, -1.0, 1.0));
}

double median(std::vector<double> values)
{
  if (values.empty()) throw std::invalid_argument("median requires at least one value");
  if (!std::all_of(values.begin(), values.end(), [](double value) {return std::isfinite(value);})) {
    throw std::invalid_argument("median values must be finite");
  }
  const auto middle = values.begin() + static_cast<std::ptrdiff_t>(values.size() / 2);
  std::nth_element(values.begin(), middle, values.end());
  if (values.size() % 2 != 0) return *middle;
  const double upper = *middle;
  const double lower = *std::max_element(values.begin(), middle);
  return 0.5 * (lower + upper);
}

PlanarDelta planar_delta(const PlanarPose & start, const PlanarPose & finish)
{
  const double dx_world = finish.x - start.x;
  const double dy_world = finish.y - start.y;
  const double c = std::cos(start.yaw);
  const double s = std::sin(start.yaw);
  PlanarDelta result;
  result.x_body = c * dx_world + s * dy_world;
  result.y_body = -s * dx_world + c * dy_world;
  result.yaw = wrap_angle(finish.yaw - start.yaw);
  result.translation = std::hypot(dx_world, dy_world);
  return result;
}

bool response_is_opposite(double command, double response, double threshold)
{
  if (!std::isfinite(command) || !std::isfinite(response) ||
    !std::isfinite(threshold) || threshold <= 0.0)
  {
    throw std::invalid_argument("response direction inputs must be finite with positive threshold");
  }
  return command * response < 0.0 && std::abs(response) >= threshold;
}

VyBalanceState update_vy_balance(
  const VyBalanceState & state, double commanded_vy, double measured_body_y,
  double learning_rate, double rate_min, double rate_max)
{
  if (std::abs(commanded_vy) < 1.0e-6) return state;
  const double rate = std::clamp(
    std::abs(measured_body_y) / std::abs(commanded_vy), rate_min, rate_max);
  VyBalanceState next = state;
  double & target = commanded_vy > 0.0 ? next.response_rate_pos : next.response_rate_neg;
  target = (1.0 - learning_rate) * target + learning_rate * rate;
  return next;
}

VyCeilingGains vy_ceiling_gains(const VyBalanceState & state)
{
  const double weaker = std::min(state.response_rate_pos, state.response_rate_neg);
  VyCeilingGains gains;
  gains.pos = std::min(1.0, weaker / std::max(state.response_rate_pos, 1.0e-3));
  gains.neg = std::min(1.0, weaker / std::max(state.response_rate_neg, 1.0e-3));
  return gains;
}
}  // namespace g1_box_alignment
