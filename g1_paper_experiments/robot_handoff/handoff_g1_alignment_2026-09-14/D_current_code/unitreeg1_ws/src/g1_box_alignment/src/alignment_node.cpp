#include "g1_box_alignment/alignment_core.hpp"

#include <geometry_msgs/msg/pose_stamped.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <g1_nav_interfaces/action/align_to_box.hpp>
#include <g1_nav_interfaces/msg/box_alignment_state.hpp>
#include <g1_nav_interfaces/msg/safety_status.hpp>
#include <g1_nav_interfaces/msg/velocity_mux_state.hpp>
#include <g1_nav_interfaces/srv/get_control_state.hpp>
#include <g1_nav_interfaces/srv/prepare_locomotion.hpp>
#include <g1_nav_interfaces/srv/set_velocity_source.hpp>
#include <g1_nav_interfaces/srv/stop_motion.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <rclcpp/rclcpp.hpp>
#include <rclcpp_action/rclcpp_action.hpp>
#include <std_msgs/msg/string.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <vector>


namespace g1_box_alignment
{
class AlignmentNode final : public rclcpp::Node
{
public:
  using AlignToBox = g1_nav_interfaces::action::AlignToBox;
  using GoalHandle = rclcpp_action::ServerGoalHandle<AlignToBox>;
  using PrepareLocomotion = g1_nav_interfaces::srv::PrepareLocomotion;

  AlignmentNode() : Node("g1_box_alignment")
  {
    dry_run_ = declare_parameter("dry_run", true);
    motion_output_enabled_ = declare_parameter("enable_motion_output", false);
    control_mode_ = declare_parameter("control_mode", "pulsed");
    if (control_mode_ != "pulsed" && control_mode_ != "continuous")
      throw std::runtime_error("control_mode must be pulsed or continuous");
    if (!dry_run_ && !motion_output_enabled_)
      throw std::runtime_error("active mode requires enable_motion_output=true");
    if (dry_run_ && motion_output_enabled_)
      throw std::runtime_error("enable_motion_output is invalid while dry_run=true");
    // Nạp gain học được từ lượt chạy TRƯỚC (nếu có) — xem docstring
    // vy_balance_ ở khai báo member: không có bước này thì mỗi lần node
    // rebuild/restart (khá thường xuyên) sẽ về lại {1.0,1.0} và "học" chưa
    // bao giờ tích lũy qua nhiều lượt chạy, chỉ trong đúng một tiến trình
    // đang sống — nêu ra ở audit luồng căn thùng phiên này.
    vy_balance_state_path_ = declare_parameter(
      "vy_balance_state_path",
      std::string(std::getenv("HOME") ? std::getenv("HOME") : "/tmp")
        + "/.g1_box_alignment_vy_balance.state");
    vy_balance_ = load_vy_balance_state(vy_balance_state_path_);
    {
      const auto gains = vy_ceiling_gains(vy_balance_);
      control_config_.vy_ceiling_gain_pos = gains.pos;
      control_config_.vy_ceiling_gain_neg = gains.neg;
    }
    const auto pose_topic = declare_parameter("pose_topic", "/foundationpose/pose");
    const auto status_topic = declare_parameter("status_topic", "/foundationpose/status");
    control_rate_hz_ = positive("control_rate_hz", 20.0);
    pose_timeout_ = positive("pose_timeout_s", 0.50);
    status_timeout_ = positive("status_timeout_s", 0.75);
    required_valid_samples_ = declare_parameter("required_valid_samples", 5);
    max_translation_jump_ = positive("max_translation_jump_m", 0.15);
    max_rotation_jump_ = positive("max_rotation_jump_rad", 0.50);
    default_max_duration_ = positive("default_max_duration_s", 30.0);
    distance_tolerance_ = positive("distance_tolerance_m", 0.025);
    lateral_tolerance_ = positive("lateral_tolerance_m", 0.020);
    yaw_tolerance_ = positive("yaw_tolerance_rad", 0.052);
    settle_time_ = positive("settle_time_s", 1.0);
    pulse_duration_ = positive("pulse_duration_s", 0.25);
    post_pulse_settle_ = positive("post_pulse_settle_s", 0.45);
    observation_samples_required_ = declare_parameter("observation_samples", 3);
    observation_timeout_ = positive("observation_timeout_s", 2.00);
    odom_timeout_ = positive("odom_timeout_s", 0.25);
    guard_status_timeout_ = positive("guard_status_timeout_s", 0.30);
    safe_command_match_tolerance_ = positive("safe_command_match_tolerance", 0.005);
    minimum_odom_translation_response_ =
      positive("minimum_odom_translation_response_m", 0.010);
    minimum_odom_yaw_response_ = positive("minimum_odom_yaw_response_rad", 0.010);
    opposite_direction_odom_threshold_translation_ =
      positive("opposite_direction_odom_threshold_m", 0.015);
    opposite_direction_odom_threshold_yaw_ =
      positive("opposite_direction_odom_threshold_rad", 0.020);
    control_state_timeout_ = positive("control_state_timeout_s", 0.50);
    mux_state_timeout_ = positive("mux_state_timeout_s", 0.50);
    max_total_translation_ = positive("max_total_translation_m", 0.10);
    max_total_rotation_ = positive("max_total_rotation_rad", 0.35);
    maximum_error_regression_ = positive("maximum_error_regression", 0.03);
    minimum_translation_progress_ = positive("minimum_translation_progress_m", 0.010);
    minimum_yaw_progress_ = positive("minimum_yaw_progress_rad", 0.015);
    max_pulses_ = declare_parameter("max_pulses", 6);
    max_nonprogress_pulses_ = declare_parameter("max_nonprogress_pulses", 2);
    max_no_odom_response_pulses_ = declare_parameter("max_no_odom_response_pulses", 2);
    allowed_motion_axis_ = declare_parameter("allowed_motion_axis", "auto");
    if (max_pulses_ < 1 || max_nonprogress_pulses_ < 1 ||
      max_no_odom_response_pulses_ < 1 || observation_samples_required_ < 1)
      throw std::invalid_argument("pulse limits must be positive");
    if (allowed_motion_axis_ != "auto" && allowed_motion_axis_ != "yaw" &&
      allowed_motion_axis_ != "lateral" && allowed_motion_axis_ != "distance")
    {
      throw std::invalid_argument("allowed_motion_axis must be auto, yaw, lateral, or distance");
    }
    if (post_pulse_settle_ >= observation_timeout_)
      throw std::invalid_argument("post-pulse settle time must be shorter than observation timeout");
    if (required_valid_samples_ < 1) throw std::invalid_argument("required_valid_samples must be positive");

    geometry_config_.target_center_distance = positive("target_center_distance_m", 0.35);
    geometry_config_.minimum_center_distance = positive("minimum_center_distance_m", 0.35);
    geometry_config_.minimum_face_score = declare_parameter("minimum_face_score", 0.50);
    geometry_config_.face_ambiguity_margin = declare_parameter("face_ambiguity_margin", 0.05);
    geometry_config_.maximum_side_vertical_component =
      declare_parameter("maximum_side_vertical_component", 0.65);
    const auto xyz = declare_parameter<std::vector<double>>(
      "base_to_camera_xyz", {0.0536635, 0.01753, 1.26073});
    const auto angles = declare_parameter<std::vector<double>>(
      "base_to_camera_rpy", {0.0, 0.8307767239493009, 0.0});
    if (xyz.size() != 3 || angles.size() != 3) throw std::invalid_argument("camera xyz/rpy must have 3 values");
    geometry_config_.base_t_camera = Eigen::Vector3d(xyz[0], xyz[1], xyz[2]);
    geometry_config_.camera_roll = angles[0];
    geometry_config_.camera_pitch = angles[1];
    geometry_config_.camera_yaw = angles[2];
    geometry_config_.object_z_correction =
      declare_parameter("object_z_correction_rad", 1.5707963267948966);

    control_config_.gain_x = positive("gain_x", 0.8);
    control_config_.gain_y = positive("gain_y", 1.0);
    control_config_.gain_yaw = positive("gain_yaw", 1.2);
    control_config_.min_effective_vx = positive("min_effective_vx", 0.12);
    control_config_.min_effective_vy = positive("min_effective_vy", 0.12);
    control_config_.min_effective_wz = positive("min_effective_wz", 0.30);
    control_config_.max_vx = positive("max_vx", 0.18);
    control_config_.max_vy = positive("max_vy", 0.18);
    control_config_.max_wz = positive("max_wz", 0.30);
    control_config_.orient_first_yaw = positive("orient_first_yaw_rad", 0.45);
    control_config_.linear_command_deadband = positive("linear_command_deadband_m", 0.02);
    control_config_.angular_command_deadband = positive("angular_command_deadband_rad", 0.052);
    if (control_config_.min_effective_vx > control_config_.max_vx ||
      control_config_.min_effective_vy > control_config_.max_vy ||
      control_config_.min_effective_wz > control_config_.max_wz)
    {
      throw std::invalid_argument("minimum effective velocity exceeds maximum velocity");
    }

    const auto qos = rclcpp::QoS(1).reliable();
    pose_subscription_ = create_subscription<std_msgs::msg::String>(
      pose_topic, qos, [this](const std_msgs::msg::String::SharedPtr message) {on_pose(message->data);});
    status_subscription_ = create_subscription<std_msgs::msg::String>(
      status_topic, qos, [this](const std_msgs::msg::String::SharedPtr message) {on_status(message->data);});
    const auto odom_topic = declare_parameter("odom_topic", "/odom");
    odom_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      odom_topic, rclcpp::SensorDataQoS(),
      [this](const nav_msgs::msg::Odometry::SharedPtr message) {on_odom(*message);});
    guard_status_subscription_ =
      create_subscription<g1_nav_interfaces::msg::SafetyStatus>(
      "/g1/safety/status", rclcpp::QoS(1).reliable(),
      [this](const g1_nav_interfaces::msg::SafetyStatus::SharedPtr message) {
        if (message->component_name != "velocity_guard") return;
        std::lock_guard<std::mutex> lock(mutex_);
        guard_status_ = *message;
        guard_status_received_ = std::chrono::steady_clock::now();
      });
    state_publisher_ = create_publisher<g1_nav_interfaces::msg::BoxAlignmentState>(
      "/g1/box_alignment/state", rclcpp::QoS(1).reliable().transient_local());
    object_publisher_ = create_publisher<geometry_msgs::msg::PoseStamped>(
      "/g1/box_alignment/object_pose", 1);
    goal_publisher_ = create_publisher<geometry_msgs::msg::PoseStamped>(
      "/g1/box_alignment/target_pose", 1);
    mux_state_subscription_ = create_subscription<g1_nav_interfaces::msg::VelocityMuxState>(
      "/g1/velocity_mux/state", rclcpp::QoS(1).reliable().transient_local(),
      [this](const g1_nav_interfaces::msg::VelocityMuxState::SharedPtr message) {
        std::lock_guard<std::mutex> lock(mutex_);
        mux_state_ = *message;
        mux_state_received_ = std::chrono::steady_clock::now();
      });
    control_state_client_ = create_client<g1_nav_interfaces::srv::GetControlState>(
      "/g1/robot/get_control_state");
    prepare_client_ = create_client<PrepareLocomotion>(
      "/g1/robot/prepare_locomotion");
    mux_client_ = create_client<g1_nav_interfaces::srv::SetVelocitySource>(
      "/g1/velocity_mux/set_source");
    stop_client_ = create_client<g1_nav_interfaces::srv::StopMotion>(
      "/g1/robot/stop_motion");
    if (!dry_run_) {
      command_publisher_ = create_publisher<geometry_msgs::msg::Twist>(
        "/cmd_vel_alignment", rclcpp::QoS(1).reliable());
      safe_command_subscription_ = create_subscription<geometry_msgs::msg::Twist>(
        "/cmd_vel_safe", rclcpp::QoS(1).reliable(),
        [this](const geometry_msgs::msg::Twist::SharedPtr message) {
          std::lock_guard<std::mutex> lock(mutex_);
          if (!pulse_active_) return;
          const bool matches =
            std::abs(message->linear.x - pulse_command_.vx) <= safe_command_match_tolerance_ &&
            std::abs(message->linear.y - pulse_command_.vy) <= safe_command_match_tolerance_ &&
            std::abs(message->angular.z - pulse_command_.wz) <= safe_command_match_tolerance_;
          safe_pulse_observed_ = safe_pulse_observed_ || matches;
        });
    }

    action_server_ = rclcpp_action::create_server<AlignToBox>(
      this, "/g1/box_alignment/align",
      [this](const auto &, const auto goal) {return on_goal(goal);},
      [this](const auto goal_handle) {return on_cancel(goal_handle);},
      [this](const auto goal_handle) {on_accepted(goal_handle);});
    timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / control_rate_hz_)),
      [this]() {tick();});
    publish_state("IDLE", false, dry_run_ ?
      "dry-run controller ready; no Twist publisher exists" :
      "commissioning controller ready; motion requires action, readiness, and mux ownership");
    if (dry_run_)
      RCLCPP_WARN(get_logger(), "FoundationPose alignment is DRY RUN ONLY; no robot velocity publisher exists");
    else if (control_mode_ == "continuous")
      RCLCPP_WARN(get_logger(), "ACTIVE CONTINUOUS PURSUIT MODE: attended operation only");
    else
      RCLCPP_WARN(get_logger(), "ACTIVE COMMISSIONING MODE: attended low-travel trials only");
  }

  ~AlignmentNode() override
  {
    if (command_publisher_) {
      geometry_msgs::msg::Twist zero;
      for (int i = 0; i < 5; ++i) command_publisher_->publish(zero);
    }
  }

private:
  struct OdomObservation
  {
    double x{0.0};
    double y{0.0};
    double yaw{0.0};
    std::uint64_t sequence{0};
    std::chrono::steady_clock::time_point received{};
  };

  double positive(const std::string & name, double fallback)
  {
    const double value = declare_parameter(name, fallback);
    if (!std::isfinite(value) || value <= 0.0) throw std::invalid_argument(name + " must be positive");
    return value;
  }

  void on_pose(const std::string & text)
  {
    try {
      auto parsed = parse_pose_json(text);
      std::lock_guard<std::mutex> lock(mutex_);
      if (active_goal_ && pose_) {
        const double translation_jump =
          (parsed.camera_t_object.translation() - pose_->camera_t_object.translation()).norm();
        const double rotation_jump = rotation_distance(
          pose_->camera_t_object.linear(), parsed.camera_t_object.linear());
        if (translation_jump > max_translation_jump_ || rotation_jump > max_rotation_jump_) {
          throw std::runtime_error("FoundationPose update jumped beyond alignment limits");
        }
      }
      pose_ = parsed;
      pose_received_ = std::chrono::steady_clock::now();
      ++pose_sequence_;
      pose_error_.clear();
    } catch (const std::exception & error) {
      std::lock_guard<std::mutex> lock(mutex_);
      pose_.reset();
      pose_error_ = error.what();
      valid_samples_ = 0;
    }
  }

  void on_status(const std::string & text)
  {
    try {
      auto parsed = parse_status_json(text);
      std::lock_guard<std::mutex> lock(mutex_);
      status_ = parsed;
      status_received_ = std::chrono::steady_clock::now();
      status_error_.clear();
    } catch (const std::exception & error) {
      std::lock_guard<std::mutex> lock(mutex_);
      status_.reset();
      status_error_ = error.what();
      valid_samples_ = 0;
    }
  }

  void on_odom(const nav_msgs::msg::Odometry & message)
  {
    const auto & position = message.pose.pose.position;
    const auto & q = message.pose.pose.orientation;
    const double norm = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
    if (message.header.frame_id != "odom" || message.child_frame_id != "base_footprint" ||
      !std::isfinite(position.x) || !std::isfinite(position.y) ||
      !std::isfinite(norm) || norm < 0.95 || norm > 1.05)
    {
      std::lock_guard<std::mutex> lock(mutex_);
      odom_.reset();
      odom_error_ = "odometry must be finite odom -> base_footprint";
      return;
    }
    OdomObservation observation;
    observation.x = position.x;
    observation.y = position.y;
    observation.yaw = std::atan2(
      2.0 * (q.w * q.z + q.x * q.y),
      1.0 - 2.0 * (q.y * q.y + q.z * q.z));
    observation.received = std::chrono::steady_clock::now();
    std::lock_guard<std::mutex> lock(mutex_);
    observation.sequence = ++odom_sequence_;
    odom_ = observation;
    odom_error_.clear();
  }

  rclcpp_action::GoalResponse on_goal(const std::shared_ptr<const AlignToBox::Goal> goal)
  {
    if (!std::isfinite(goal->object_center_distance_m) ||
      goal->object_center_distance_m < geometry_config_.minimum_center_distance ||
      goal->object_center_distance_m > 1.0 || !std::isfinite(goal->max_duration_s) ||
      goal->max_duration_s < 0.0 || goal->max_duration_s > 120.0)
    {
      return rclcpp_action::GoalResponse::REJECT;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    if (active_goal_) return rclcpp_action::GoalResponse::REJECT;
    if (!dry_run_ && (!control_state_client_->service_is_ready() ||
      !prepare_client_->service_is_ready() || !mux_client_->service_is_ready() ||
      !stop_client_->service_is_ready()))
    {
      RCLCPP_ERROR(get_logger(), "rejecting active alignment: required control services unavailable");
      return rclcpp_action::GoalResponse::REJECT;
    }
    return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
  }

  rclcpp_action::CancelResponse on_cancel(const std::shared_ptr<GoalHandle> goal_handle)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (active_goal_ != goal_handle) return rclcpp_action::CancelResponse::REJECT;
    cancel_requested_ = true;
    return rclcpp_action::CancelResponse::ACCEPT;
  }

  void on_accepted(const std::shared_ptr<GoalHandle> goal_handle)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    active_goal_ = goal_handle;
    active_target_distance_ = goal_handle->get_goal()->object_center_distance_m;
    active_max_duration_ = goal_handle->get_goal()->max_duration_s > 0.0 ?
      goal_handle->get_goal()->max_duration_s : default_max_duration_;
    operation_started_ = std::chrono::steady_clock::now();
    valid_samples_ = 0;
    locked_face_.reset();
    settle_started_.reset();
    cancel_requested_ = false;
    pulse_active_ = false;
    braking_ = false;
    awaiting_observation_ = false;
    pulse_count_ = 0;
    nonprogress_pulses_ = 0;
    no_odom_response_pulses_ = 0;
    total_translation_ = 0.0;
    total_rotation_ = 0.0;
    pulse_axis_.clear();
    observation_errors_.clear();
    pulse_start_odom_.reset();
    safe_pulse_observed_ = false;
    motion_started_ = false;
    last_geometry_.reset();
    last_command_ = {};
    output_command_ = {};
    state_ = "ACQUIRE";
    prepare_pending_ = false;
    prepare_complete_ = dry_run_;
    prepare_error_.clear();
    if (!dry_run_) {
      request_mux_source("alignment");
      request_prepare_locomotion();
    }
  }

  void request_prepare_locomotion()
  {
    if (!prepare_client_ || !prepare_client_->service_is_ready()) {
      prepare_error_ = "prepare_locomotion service is unavailable";
      return;
    }
    prepare_pending_ = true;
    prepare_client_->async_send_request(
      std::make_shared<PrepareLocomotion::Request>(),
      [this](rclcpp::Client<PrepareLocomotion>::SharedFuture future) {
        std::lock_guard<std::mutex> lock(mutex_);
        prepare_pending_ = false;
        try {
          const auto response = future.get();
          if (response->success) {
            prepare_complete_ = true;
            prepare_error_.clear();
          } else {
            prepare_error_ = "prepare_locomotion failed: " + response->message;
          }
        } catch (const std::exception & error) {
          prepare_error_ = "prepare_locomotion request failed: " + std::string(error.what());
        }
      });
  }

  void request_mux_source(const std::string & source)
  {
    if (!mux_client_ || !mux_client_->service_is_ready()) return;
    auto request = std::make_shared<g1_nav_interfaces::srv::SetVelocitySource::Request>();
    request->source = source;
    mux_client_->async_send_request(request);
  }

  void request_stop_motion()
  {
    if (!stop_client_ || !stop_client_->service_is_ready()) return;
    stop_client_->async_send_request(
      std::make_shared<g1_nav_interfaces::srv::StopMotion::Request>());
  }

  void poll_control_state(const std::chrono::steady_clock::time_point now)
  {
    if (dry_run_ || control_request_pending_ || !control_state_client_->service_is_ready()) return;
    if (last_control_request_ &&
      std::chrono::duration<double>(now - *last_control_request_).count() < 0.20) return;
    control_request_pending_ = true;
    last_control_request_ = now;
    control_state_client_->async_send_request(
      std::make_shared<g1_nav_interfaces::srv::GetControlState::Request>(),
      [this](rclcpp::Client<g1_nav_interfaces::srv::GetControlState>::SharedFuture future) {
        std::lock_guard<std::mutex> lock(mutex_);
        try {
          control_state_ = *future.get();
          control_state_received_ = std::chrono::steady_clock::now();
        } catch (const std::exception & error) {
          control_state_.reset();
          RCLCPP_ERROR(get_logger(), "control-state request failed: %s", error.what());
        }
        control_request_pending_ = false;
      });
  }

  bool active_motion_ready(const std::chrono::steady_clock::time_point now, std::string * reason) const
  {
    if (!control_state_ || !control_state_received_ ||
      std::chrono::duration<double>(now - *control_state_received_).count() > control_state_timeout_)
    {
      if (reason) *reason = "robot control state unavailable or stale";
      return false;
    }
    if (!control_state_->ready || control_state_->owner != "ai" ||
      control_state_->fsm_id != 500 || !control_state_->fault.empty())
    {
      if (reason) *reason = "robot is not ready (requires ready=true, owner=ai, FSM=500, no fault)";
      return false;
    }
    if (!mux_state_ || !mux_state_received_ ||
      std::chrono::duration<double>(now - *mux_state_received_).count() > mux_state_timeout_ ||
      mux_state_->active_source != "alignment" || !mux_state_->source_fresh)
    {
      if (reason) *reason = "alignment velocity source is not exclusively active and fresh";
      return false;
    }
    if (!odom_ || std::chrono::duration<double>(now - odom_->received).count() > odom_timeout_) {
      if (reason) *reason = odom_error_.empty() ? "odometry unavailable or stale" : odom_error_;
      return false;
    }
    if (!guard_status_ || !guard_status_received_ ||
      std::chrono::duration<double>(now - *guard_status_received_).count() > guard_status_timeout_ ||
      !guard_status_->ready)
    {
      if (reason) {
        *reason = !guard_status_ ? "final velocity guard status unavailable" :
          "final velocity guard is not ready: " + guard_status_->reason;
      }
      return false;
    }
    return true;
  }

  bool observations_fresh(const std::chrono::steady_clock::time_point now) const
  {
    return pose_ && status_ && status_->pose_valid &&
      std::chrono::duration<double>(now - pose_received_).count() <= pose_timeout_ &&
      std::chrono::duration<double>(now - status_received_).count() <= status_timeout_;
  }

  void publish_command_locked(const Command & command)
  {
    output_command_ = command;
    if (!command_publisher_) return;
    geometry_msgs::msg::Twist message;
    message.linear.x = command.vx;
    message.linear.y = command.vy;
    message.angular.z = command.wz;
    command_publisher_->publish(message);
  }

  static double axis_error(const AlignmentGeometry & geometry, const std::string & axis)
  {
    if (axis == "yaw") return std::abs(geometry.yaw_error);
    if (axis == "lateral") return std::abs(geometry.lateral_error);
    return std::abs(geometry.distance_error);
  }

  void tick()
  {
    std::lock_guard<std::mutex> lock(mutex_);
    const auto now = std::chrono::steady_clock::now();
    poll_control_state(now);
    if (!active_goal_) {
      if (!dry_run_) publish_command_locked({});
      publish_state_locked("IDLE", false, pose_error_.empty() ? status_error_ : pose_error_);
      return;
    }
    if (cancel_requested_) {
      publish_command_locked({});
      finish_locked(false, "CANCELED", "alignment canceled", true);
      return;
    }
    if (std::chrono::duration<double>(now - operation_started_).count() > active_max_duration_) {
      finish_locked(false, "FAULT", "alignment operation timed out", false);
      return;
    }
    if (!dry_run_ && !prepare_error_.empty()) {
      finish_locked(false, "FAULT", prepare_error_, false);
      return;
    }
    if (!dry_run_ && (prepare_pending_ || !prepare_complete_)) {
      publish_command_locked({});
      state_ = "PREPARE";
      publish_feedback_locked("preparing locomotion and clearing any previous stop latch");
      return;
    }
    if (!observations_fresh(now)) {
      publish_command_locked({});
      if (!dry_run_ &&
        (motion_started_ || pulse_active_ || braking_ || awaiting_observation_))
      {
        finish_locked(false, "FAULT", "FoundationPose became stale during motion", false);
        return;
      }
      valid_samples_ = 0;
      locked_face_.reset();
      state_ = "ACQUIRE";
      last_geometry_.reset();
      last_command_ = {};
      publish_feedback_locked("waiting for fresh valid FoundationPose status and pose");
      return;
    }
    if (pose_sequence_ != last_counted_pose_sequence_) {
      ++valid_samples_;
      last_counted_pose_sequence_ = pose_sequence_;
    }
    if (valid_samples_ < required_valid_samples_) {
      state_ = "ACQUIRE";
      publish_feedback_locked("confirming consecutive valid samples");
      return;
    }
    try {
      GeometryConfig config = geometry_config_;
      config.target_center_distance = active_target_distance_;
      const auto transform = corrected_base_object(*pose_, config);
      auto geometry = compute_geometry(transform, config, locked_face_);
      if (!locked_face_) locked_face_ = geometry.face.name;
      last_geometry_ = geometry;
      last_command_ = compute_command(geometry, control_config_);
      publish_debug_poses(transform, geometry);

      if (std::abs(geometry.yaw_error) >= control_config_.orient_first_yaw) state_ = "ORIENT";
      else if (std::abs(geometry.lateral_error) > lateral_tolerance_) state_ = "CENTER";
      else if (std::abs(geometry.distance_error) > distance_tolerance_) state_ = "APPROACH";
      else if (std::abs(geometry.yaw_error) > yaw_tolerance_) state_ = "ORIENT";
      else state_ = "SETTLE";

      const bool within = std::abs(geometry.distance_error) <= distance_tolerance_ &&
        std::abs(geometry.lateral_error) <= lateral_tolerance_ &&
        std::abs(geometry.yaw_error) <= yaw_tolerance_;
      if (within) {
        publish_command_locked({});
        if (dry_run_ || (!pulse_active_ && !braking_ && !awaiting_observation_)) {
          if (!settle_started_) settle_started_ = now;
          if (std::chrono::duration<double>(now - *settle_started_).count() >= settle_time_) {
            finish_locked(true, "ALIGNED", dry_run_ ?
              "dry-run alignment geometry converged" : "alignment converged", false);
            return;
          }
        } else {
          // A pulse must still pass settled multi-sample and odometry checks
          // before the action is allowed to report success.
          settle_started_.reset();
        }
      } else {
        settle_started_.reset();
      }
      if (dry_run_) {
        publish_feedback_locked("dry-run command calculated but not published as Twist");
        return;
      }

      std::string readiness_reason;
      if (!active_motion_ready(now, &readiness_reason)) {
        publish_command_locked({});
        if (motion_started_ || pulse_active_ || braking_ || awaiting_observation_) {
          finish_locked(false, "FAULT", readiness_reason + " during motion sequence", false);
          return;
        }
        state_ = "ACQUIRE";
        publish_feedback_locked(readiness_reason);
        return;
      }

      if (control_mode_ == "continuous") {
        if (within) {
          publish_command_locked({});
          state_ = "SETTLE";
          publish_feedback_locked("continuous pursuit within tolerance; settling at zero");
        } else {
          publish_command_locked(last_command_);
          motion_started_ = motion_started_ ||
            std::abs(last_command_.vx) > 1.0e-6 ||
            std::abs(last_command_.vy) > 1.0e-6 ||
            std::abs(last_command_.wz) > 1.0e-6;
          state_ = "PURSUIT";
          publish_feedback_locked("continuous bounded FoundationPose pursuit active");
        }
        return;
      }

      if (awaiting_observation_) {
        publish_command_locked({});
        state_ = "OBSERVE";
        const double observation_age =
          std::chrono::duration<double>(now - observe_started_).count();
        if (observation_age > observation_timeout_) {
          finish_locked(false, "FAULT", "insufficient settled FoundationPose samples after motion pulse", false);
          return;
        }
        if (observation_age < post_pulse_settle_) {
          publish_feedback_locked("zero command; allowing robot and estimator to settle");
          return;
        }
        if (pose_sequence_ > observation_last_pose_sequence_) {
          observation_errors_.push_back(axis_error(geometry, pulse_axis_));
          observation_last_pose_sequence_ = pose_sequence_;
        }
        if (static_cast<int>(observation_errors_.size()) < observation_samples_required_) {
          publish_feedback_locked(
            "zero command; collecting settled FoundationPose samples " +
            std::to_string(observation_errors_.size()) + "/" +
            std::to_string(observation_samples_required_));
          return;
        }
        {
          const double after = median(observation_errors_);
          const auto & start_odom = *pulse_start_odom_;
          const auto odom_delta = planar_delta(
            {start_odom.x, start_odom.y, start_odom.yaw},
            {odom_->x, odom_->y, odom_->yaw});
          const bool yaw_axis = pulse_axis_ == "yaw";
          const double odom_response = yaw_axis ?
            std::abs(odom_delta.yaw) : odom_delta.translation;
          const double minimum_odom_response = yaw_axis ?
            minimum_odom_yaw_response_ : minimum_odom_translation_response_;
          const double signed_axis_response = yaw_axis ? odom_delta.yaw :
            (pulse_axis_ == "lateral" ? odom_delta.y_body : odom_delta.x_body);
          const double commanded_axis = yaw_axis ? pulse_command_.wz :
            (pulse_axis_ == "lateral" ? pulse_command_.vy : pulse_command_.vx);
          const double opposite_threshold = yaw_axis ?
            opposite_direction_odom_threshold_yaw_ :
            opposite_direction_odom_threshold_translation_;
          RCLCPP_INFO(
            get_logger(),
            "pulse %d axis=%s FP error %.4f -> median %.4f; odom body=(%.4f, %.4f, %.4f)",
            pulse_count_, pulse_axis_.c_str(), pulse_error_before_, after,
            odom_delta.x_body, odom_delta.y_body, odom_delta.yaw);
          if (response_is_opposite(commanded_axis, signed_axis_response, opposite_threshold))
          {
            finish_locked(false, "FAULT", "odometry response was opposite the commanded direction", false);
            return;
          }
          // Chỉ học từ pulse ĐI ĐÚNG HƯỚNG (đã qua kiểm tra opposite trên) —
          // một pulse đi ngược là bất thường/fault riêng, không phải mẫu tốt
          // để đo "yếu bao nhiêu".
          if (pulse_axis_ == "lateral") {
            update_vy_balance(commanded_axis, signed_axis_response);
          }
          no_odom_response_pulses_ = odom_response < minimum_odom_response ?
            no_odom_response_pulses_ + 1 : 0;
          if (no_odom_response_pulses_ >= max_no_odom_response_pulses_) {
            finish_locked(false, "FAULT", "no odometry-confirmed motion after command pulses", false);
            return;
          }
          if (after > pulse_error_before_ + maximum_error_regression_) {
            finish_locked(false, "FAULT", "alignment error regressed after motion pulse", false);
            return;
          }
          const double minimum_progress = yaw_axis ?
            minimum_yaw_progress_ : minimum_translation_progress_;
          nonprogress_pulses_ = pulse_error_before_ - after < minimum_progress ?
            nonprogress_pulses_ + 1 : 0;
          if (nonprogress_pulses_ >= max_nonprogress_pulses_) {
            finish_locked(false, "FAULT", "no measurable progress after motion pulses", false);
            return;
          }
          awaiting_observation_ = false;
          observation_errors_.clear();
        }
      }

      if (braking_) {
        publish_command_locked({});
        braking_ = false;
        awaiting_observation_ = true;
        pulse_end_pose_sequence_ = pose_sequence_;
        observation_last_pose_sequence_ = pulse_end_pose_sequence_;
        observation_errors_.clear();
        observe_started_ = now;
        state_ = "OBSERVE";
        publish_feedback_locked("motion pulse complete; commanding zero");
        return;
      }

      if (pulse_active_) {
        if (std::chrono::duration<double>(now - pulse_started_).count() < pulse_duration_) {
          publish_command_locked(pulse_command_);
          state_ = "PULSE_" + pulse_axis_;
          publish_feedback_locked("attended commissioning motion pulse active");
          return;
        }
        pulse_active_ = false;
        if (!safe_pulse_observed_) {
          publish_command_locked({});
          finish_locked(
            false, "FAULT", "motion pulse was not observed at final guarded output", false);
          return;
        }
        braking_ = true;
        publish_command_locked({});
        state_ = "BRAKE";
        publish_feedback_locked("motion pulse ended; zero command issued");
        return;
      }

      if (pulse_count_ >= max_pulses_) {
        finish_locked(false, "FAULT", "maximum pulse count reached", false);
        return;
      }
      const AxisCommand selected = select_single_axis(
        geometry, last_command_, distance_tolerance_, lateral_tolerance_, yaw_tolerance_);
      if (allowed_motion_axis_ != "auto" && selected.axis != allowed_motion_axis_) {
        finish_locked(
          false, "FAULT", "next required axis is " + selected.axis +
          "; commissioning is restricted to " + allowed_motion_axis_, false);
        return;
      }
      const Command command = selected.command;
      const double planned_translation = pulse_duration_ *
        (std::abs(command.vx) + std::abs(command.vy));
      const double planned_rotation = pulse_duration_ * std::abs(command.wz);
      if (total_translation_ + planned_translation > max_total_translation_ ||
        total_rotation_ + planned_rotation > max_total_rotation_)
      {
        finish_locked(false, "FAULT", "commissioning maximum travel limit would be exceeded", false);
        return;
      }
      pulse_axis_ = selected.axis;
      pulse_command_ = command;
      if (!odom_) {
        finish_locked(false, "FAULT", "odometry unavailable before motion pulse", false);
        return;
      }
      pulse_start_odom_ = odom_;
      pulse_error_before_ = selected.absolute_error;
      total_translation_ += planned_translation;
      total_rotation_ += planned_rotation;
      ++pulse_count_;
      pulse_started_ = now;
      safe_pulse_observed_ = false;
      pulse_active_ = true;
      publish_command_locked(pulse_command_);
      state_ = "PULSE_" + pulse_axis_;
      publish_feedback_locked("starting attended commissioning motion pulse");
    } catch (const std::exception & error) {
      publish_command_locked({});
      last_geometry_.reset();
      last_command_ = {};
      finish_locked(false, "FAULT", error.what(), false);
    }
  }

  void publish_debug_poses(const Eigen::Isometry3d & transform, const AlignmentGeometry & geometry)
  {
    auto object = to_pose(transform.translation(), Eigen::Quaterniond(transform.linear()));
    object_publisher_->publish(object);
    Eigen::Vector3d target(geometry.target_translation.x(), geometry.target_translation.y(), 0.0);
    Eigen::Quaterniond orientation(Eigen::AngleAxisd(geometry.yaw_error, Eigen::Vector3d::UnitZ()));
    goal_publisher_->publish(to_pose(target, orientation));
  }

  geometry_msgs::msg::PoseStamped to_pose(const Eigen::Vector3d & p, const Eigen::Quaterniond & q)
  {
    geometry_msgs::msg::PoseStamped message;
    message.header.stamp = now();
    message.header.frame_id = "base_footprint";
    message.pose.position.x = p.x(); message.pose.position.y = p.y(); message.pose.position.z = p.z();
    message.pose.orientation.x = q.x(); message.pose.orientation.y = q.y();
    message.pose.orientation.z = q.z(); message.pose.orientation.w = q.w();
    return message;
  }

  void publish_feedback_locked(const std::string & message)
  {
    publish_state_locked(state_, true, message);
    auto feedback = std::make_shared<AlignToBox::Feedback>();
    fill_feedback(*feedback);
    active_goal_->publish_feedback(feedback);
  }

  void fill_feedback(AlignToBox::Feedback & feedback) const
  {
    feedback.state = state_;
    feedback.selected_face = locked_face_.value_or("");
    if (last_geometry_) {
      feedback.object_distance_m = last_geometry_->object_distance;
      feedback.distance_error_m = last_geometry_->distance_error;
      feedback.lateral_error_m = last_geometry_->lateral_error;
      feedback.yaw_error_rad = last_geometry_->yaw_error;
    }
    const auto & reported = dry_run_ ? last_command_ : output_command_;
    feedback.command_vx = reported.vx;
    feedback.command_vy = reported.vy;
    feedback.command_wz = reported.wz;
  }

  // Cân bằng bất đối xứng trái/phải thật của vy — xem comment ở khai báo
  // vy_balance_ và ControlConfig::vy_ceiling_gain_pos/neg. commanded_vy/
  // measured_body_y CÙNG DẤU (đã lọc opposite-direction ở nơi gọi) —
  // measured lấy trị tuyệt đối vì chỉ cần ĐỘ LỚN phản hồi so lệnh. Toán học
  // thật sống ở alignment_core.hpp's update_vy_balance()/vy_ceiling_gains()
  // (pure, test được — xem test_alignment_core.cpp); hàm này chỉ còn là glue
  // ROS: gọi toán pure, ghi lại state member, LƯU RA ĐĨA (persistence qua
  // restart, xem vy_balance_state_path_), rồi log.
  void update_vy_balance(double commanded_vy, double measured_body_y)
  {
    vy_balance_ = g1_box_alignment::update_vy_balance(
      vy_balance_, commanded_vy, measured_body_y,
      kVyRateLearningRate, kVyRateMin, kVyRateMax);
    const auto gains = vy_ceiling_gains(vy_balance_);
    control_config_.vy_ceiling_gain_pos = gains.pos;
    control_config_.vy_ceiling_gain_neg = gains.neg;
    save_vy_balance_state(vy_balance_state_path_, vy_balance_);
    RCLCPP_INFO(
      get_logger(),
      "vy balance: rate(vy>0)=%.3f rate(vy<0)=%.3f -> ceiling_gain(vy>0)=%.3f ceiling_gain(vy<0)=%.3f",
      vy_balance_.response_rate_pos, vy_balance_.response_rate_neg,
      control_config_.vy_ceiling_gain_pos, control_config_.vy_ceiling_gain_neg);
  }

  // Đọc/ghi vy_balance_ dạng text đơn giản ("pos neg") — không phải hot-path
  // (chỉ chạy mỗi pulse lateral thật trong lúc commissioning), nên I/O đồng
  // bộ ở đây không đáng lo. Lỗi (file thiếu/hỏng) → im lặng trả về mặc định
  // trung tính {1.0,1.0}, KHÔNG throw — một file state hỏng không được phép
  // chặn node khởi động.
  static VyBalanceState load_vy_balance_state(const std::string & path)
  {
    VyBalanceState state{};
    std::ifstream in(path);
    double pos = 0.0, neg = 0.0;
    if (in && (in >> pos >> neg) && std::isfinite(pos) && std::isfinite(neg)
      && pos > 0.0 && neg > 0.0)
    {
      state.response_rate_pos = pos;
      state.response_rate_neg = neg;
    }
    return state;
  }

  static void save_vy_balance_state(const std::string & path, const VyBalanceState & state)
  {
    std::ofstream out(path, std::ios::trunc);
    if (out) out << state.response_rate_pos << ' ' << state.response_rate_neg << '\n';
  }

  void finish_locked(bool success, const std::string & final_state,
    const std::string & message, bool canceled)
  {
    if (!dry_run_) {
      publish_command_locked({});
      request_mux_source("stopped");
      if (!success) request_stop_motion();
    }
    state_ = final_state;
    last_command_ = {};
    auto result = std::make_shared<AlignToBox::Result>();
    result->success = success;
    result->final_state = final_state;
    result->message = message;
    if (last_geometry_) {
      result->final_distance_error_m = last_geometry_->distance_error;
      result->final_lateral_error_m = last_geometry_->lateral_error;
      result->final_yaw_error_rad = last_geometry_->yaw_error;
    }
    if (canceled) active_goal_->canceled(result);
    else if (success) active_goal_->succeed(result);
    else active_goal_->abort(result);
    publish_state_locked(final_state, false, message);
    active_goal_.reset();
    locked_face_.reset();
    settle_started_.reset();
  }

  void publish_state(const std::string & state, bool pose_valid, const std::string & message)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    state_ = state;
    publish_state_locked(state, pose_valid, message);
  }

  void publish_state_locked(const std::string & state, bool pose_valid, const std::string & message)
  {
    g1_nav_interfaces::msg::BoxAlignmentState output;
    output.stamp = now(); output.state = state; output.dry_run = dry_run_;
    output.pose_valid = pose_valid; output.selected_face = locked_face_.value_or("");
    if (last_geometry_) {
      output.object_distance_m = last_geometry_->object_distance;
      output.distance_error_m = last_geometry_->distance_error;
      output.lateral_error_m = last_geometry_->lateral_error;
      output.yaw_error_rad = last_geometry_->yaw_error;
    }
    const auto & reported = dry_run_ ? last_command_ : output_command_;
    output.command_vx = reported.vx; output.command_vy = reported.vy;
    output.command_wz = reported.wz; output.message = message;
    state_publisher_->publish(output);
  }

  std::mutex mutex_;
  bool dry_run_{true}, motion_output_enabled_{false};
  std::string control_mode_{"pulsed"};
  double control_rate_hz_, pose_timeout_, status_timeout_, default_max_duration_;
  double max_translation_jump_, max_rotation_jump_;
  double distance_tolerance_, lateral_tolerance_, yaw_tolerance_, settle_time_;
  double pulse_duration_, post_pulse_settle_, observation_timeout_;
  double odom_timeout_, guard_status_timeout_, safe_command_match_tolerance_;
  double control_state_timeout_, mux_state_timeout_;
  double minimum_odom_translation_response_, minimum_odom_yaw_response_;
  double opposite_direction_odom_threshold_translation_, opposite_direction_odom_threshold_yaw_;
  double max_total_translation_, max_total_rotation_;
  double maximum_error_regression_, minimum_translation_progress_, minimum_yaw_progress_;
  int required_valid_samples_{5}, valid_samples_{0};
  int observation_samples_required_{3};
  int max_pulses_{6}, max_nonprogress_pulses_{2}, max_no_odom_response_pulses_{2};
  int pulse_count_{0}, nonprogress_pulses_{0}, no_odom_response_pulses_{0};
  std::uint64_t pose_sequence_{0}, last_counted_pose_sequence_{0};
  std::uint64_t pulse_end_pose_sequence_{0}, observation_last_pose_sequence_{0};
  std::uint64_t odom_sequence_{0};
  GeometryConfig geometry_config_; ControlConfig control_config_;
  // 2026-08-25: EMA |đạt được/lệnh| của vy mỗi dấu, học sống qua các pulse
  // lateral thật (odom_delta.y_body so pulse_command_.vy) — dùng để cập nhật
  // control_config_.vy_ceiling_gain_pos/neg mỗi lần, xem update_vy_balance().
  // Sống theo NODE (không reset giữa các lần AlignToBox gọi lại), vì bất
  // đối xứng là tính chất phần cứng cố định, không phải riêng một lượt canh
  // — TRỪ lúc node tự khởi động lại (rebuild/crash-restart), lúc đó về lại
  // {1.0,1.0} vì trạng thái này không được lưu ra đĩa (xem load/save ở
  // vy_balance_state_path_ trong constructor/update_vy_balance()).
  // Toán học thật (EMA + suy ra ceiling gain) đã tách ra alignment_core.hpp's
  // update_vy_balance()/vy_ceiling_gains() (pure, test được không cần node —
  // xem test_alignment_core.cpp) — hai hằng số learning-rate/rate clamp
  // cũng chuyển theo đó làm default param ở lời gọi dưới.
  VyBalanceState vy_balance_{};
  static constexpr double kVyRateLearningRate = 0.3;
  static constexpr double kVyRateMin = 0.05, kVyRateMax = 2.0;
  std::string vy_balance_state_path_;
  std::optional<PoseObservation> pose_; std::optional<StatusObservation> status_;
  std::chrono::steady_clock::time_point pose_received_{}, status_received_{}, operation_started_{};
  std::optional<std::chrono::steady_clock::time_point> settle_started_;
  std::chrono::steady_clock::time_point pulse_started_{}, observe_started_{};
  std::string pose_error_, status_error_, odom_error_, state_{"IDLE"};
  std::string prepare_error_;
  std::string pulse_axis_, allowed_motion_axis_{"auto"};
  std::optional<std::string> locked_face_;
  std::optional<AlignmentGeometry> last_geometry_; Command last_command_, output_command_, pulse_command_;
  std::optional<OdomObservation> odom_, pulse_start_odom_;
  std::vector<double> observation_errors_;
  bool pulse_active_{false}, braking_{false}, awaiting_observation_{false};
  bool safe_pulse_observed_{false};
  bool motion_started_{false};
  bool prepare_pending_{false}, prepare_complete_{false};
  double pulse_error_before_{0.0}, total_translation_{0.0}, total_rotation_{0.0};
  std::shared_ptr<GoalHandle> active_goal_; bool cancel_requested_{false};
  double active_target_distance_{0.35}, active_max_duration_{30.0};
  rclcpp::Subscription<std_msgs::msg::String>::SharedPtr pose_subscription_, status_subscription_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr odom_subscription_;
  rclcpp::Subscription<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr
    guard_status_subscription_;
  rclcpp::Subscription<g1_nav_interfaces::msg::VelocityMuxState>::SharedPtr mux_state_subscription_;
  rclcpp::Publisher<g1_nav_interfaces::msg::BoxAlignmentState>::SharedPtr state_publisher_;
  rclcpp::Publisher<geometry_msgs::msg::PoseStamped>::SharedPtr object_publisher_, goal_publisher_;
  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr command_publisher_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr safe_command_subscription_;
  rclcpp::Client<g1_nav_interfaces::srv::GetControlState>::SharedPtr control_state_client_;
  rclcpp::Client<PrepareLocomotion>::SharedPtr prepare_client_;
  rclcpp::Client<g1_nav_interfaces::srv::SetVelocitySource>::SharedPtr mux_client_;
  rclcpp::Client<g1_nav_interfaces::srv::StopMotion>::SharedPtr stop_client_;
  std::optional<g1_nav_interfaces::srv::GetControlState::Response> control_state_;
  std::optional<g1_nav_interfaces::msg::VelocityMuxState> mux_state_;
  std::optional<g1_nav_interfaces::msg::SafetyStatus> guard_status_;
  std::optional<std::chrono::steady_clock::time_point> control_state_received_, mux_state_received_;
  std::optional<std::chrono::steady_clock::time_point> guard_status_received_;
  std::optional<std::chrono::steady_clock::time_point> last_control_request_;
  bool control_request_pending_{false};
  rclcpp_action::Server<AlignToBox>::SharedPtr action_server_;
  rclcpp::TimerBase::SharedPtr timer_;
};
}  // namespace g1_box_alignment

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  int result = 0;
  try {rclcpp::spin(std::make_shared<g1_box_alignment::AlignmentNode>());}
  catch (const std::exception & error) {
    fprintf(stderr, "g1_box_alignment: %s\n", error.what());
    result = 1;
  }
  rclcpp::shutdown();
  return result;
}
