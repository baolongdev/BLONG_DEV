#include "g1_nav_safety/health.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <deque>
#include <memory>
#include <optional>
#include <string>

#include <geometry_msgs/msg/transform_stamped.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <rcl_interfaces/msg/set_parameters_result.hpp>
#include <rclcpp/rclcpp.hpp>
#include <tf2/LinearMath/Quaternion.h>
#include <tf2/LinearMath/Matrix3x3.h>
#include <tf2/LinearMath/Vector3.h>
#include <tf2_ros/transform_broadcaster.h>

namespace
{
struct Pose2
{
  double x{0.0};
  double y{0.0};
  double yaw{0.0};
};

double normalize_angle(double angle)
{
  while (angle >= M_PI) angle -= 2.0 * M_PI;
  while (angle < -M_PI) angle += 2.0 * M_PI;
  return angle;
}

Pose2 compose(const Pose2 & left, const Pose2 & right)
{
  return {
    left.x + std::cos(left.yaw) * right.x - std::sin(left.yaw) * right.y,
    left.y + std::sin(left.yaw) * right.x + std::cos(left.yaw) * right.y,
    normalize_angle(left.yaw + right.yaw)};
}

Pose2 inverse(const Pose2 & pose)
{
  return {
    -std::cos(pose.yaw) * pose.x - std::sin(pose.yaw) * pose.y,
    std::sin(pose.yaw) * pose.x - std::cos(pose.yaw) * pose.y,
    normalize_angle(-pose.yaw)};
}

Pose2 correction(const Pose2 & map_to_tracking, const Pose2 & odom_to_tracking)
{
  return compose(map_to_tracking, inverse(odom_to_tracking));
}

Pose2 planar_pose(const nav_msgs::msg::Odometry & message)
{
  const auto & p = message.pose.pose.position;
  if (!std::isfinite(p.x) || !std::isfinite(p.y)) {
    throw std::runtime_error("odometry position is not finite");
  }
  const auto & o = message.pose.pose.orientation;
  tf2::Quaternion q(o.x, o.y, o.z, o.w);
  if (!std::isfinite(q.length2()) || q.length2() < 1.0e-12) {
    throw std::runtime_error("odometry quaternion is invalid");
  }
  q.normalize();
  double roll = 0.0;
  double pitch = 0.0;
  double yaw = 0.0;
  tf2::Matrix3x3(q).getRPY(roll, pitch, yaw);
  return {p.x, p.y, yaw};
}
}  // namespace

class LocalizationAdapterNode final : public rclcpp::Node
{
public:
  explicit LocalizationAdapterNode(const rclcpp::NodeOptions & options = rclcpp::NodeOptions())
  : Node("g1_localization_adapter", options)
  {
    declare_parameter("local_odom_topic", "/dog_odom");
    declare_parameter("slam_odom_topic", "/unitree/slam_mapping/odom");
    declare_parameter("slam_relocation_odom_topic", "/unitree/slam_relocation/odom");
    declare_parameter("output_odom_topic", "/odom");
    declare_parameter("local_source_parent_frame", "odom");
    declare_parameter("local_source_child_frame", "robot_center");
    declare_parameter("slam_source_parent_frame", "map");
    declare_parameter("slam_source_child_frame", "livox_frame");
    declare_parameter("map_frame", "map");
    declare_parameter("odom_frame", "odom");
    declare_parameter("base_footprint_frame", "base_footprint");
    declare_parameter("publish_tf", true);
    declare_parameter("local_buffer_size", 100);
    declare_parameter("required_clock_samples", 5);
    declare_parameter("max_clock_jitter_s", 0.10);
    declare_parameter("maximum_pairing_skew_s", 0.05);
    declare_parameter("maximum_translation_jump_m", 0.25);
    declare_parameter("maximum_yaw_jump_rad", 0.35);
    declare_parameter("required_jump_confirm_s", 0.5);
    declare_parameter("localization_timeout_s", 0.50);
    declare_parameter("tracking_x", 0.0);
    declare_parameter("tracking_y", 0.0);
    declare_parameter("tracking_z", 0.47618);
    declare_parameter("tracking_roll", M_PI);
    declare_parameter("tracking_pitch", 2.3 * M_PI / 180.0);
    declare_parameter("tracking_yaw", 0.0);
    declare_parameter("health_topic", "/g1/safety/status");
    declare_parameter("health_rate_hz", 20.0);

    local_parent_ = get_parameter("local_source_parent_frame").as_string();
    local_child_ = get_parameter("local_source_child_frame").as_string();
    slam_parent_ = get_parameter("slam_source_parent_frame").as_string();
    slam_child_ = get_parameter("slam_source_child_frame").as_string();
    map_frame_ = get_parameter("map_frame").as_string();
    odom_frame_ = get_parameter("odom_frame").as_string();
    base_frame_ = get_parameter("base_footprint_frame").as_string();
    publish_tf_ = get_parameter("publish_tf").as_bool();
    parameter_callback_handle_ = add_on_set_parameters_callback(
      [this](const std::vector<rclcpp::Parameter> & parameters) {
        rcl_interfaces::msg::SetParametersResult result;
        result.successful = true;
        for (const auto & parameter : parameters) {
          if (parameter.get_name() != "publish_tf") continue;
          if (parameter.get_type() != rclcpp::ParameterType::PARAMETER_BOOL) {
            result.successful = false;
            result.reason = "publish_tf must be a boolean";
            return result;
          }
          publish_tf_ = parameter.as_bool();
          RCLCPP_INFO(
            get_logger(), "map-to-odom publication %s by operator parameter",
            publish_tf_ ? "enabled" : "disabled");
        }
        return result;
      });
    max_skew_s_ = get_parameter("maximum_pairing_skew_s").as_double();
    max_jump_m_ = get_parameter("maximum_translation_jump_m").as_double();
    max_jump_yaw_ = get_parameter("maximum_yaw_jump_rad").as_double();
    required_jump_confirm_s_ = std::max(
      0.0, get_parameter("required_jump_confirm_s").as_double());
    localization_timeout_s_ = get_parameter("localization_timeout_s").as_double();
    tracking_ = {
      get_parameter("tracking_x").as_double(),
      get_parameter("tracking_y").as_double(),
      get_parameter("tracking_z").as_double()};
    tracking_rotation_.setRPY(
      get_parameter("tracking_roll").as_double(),
      get_parameter("tracking_pitch").as_double(),
      get_parameter("tracking_yaw").as_double());
    const auto required = static_cast<std::size_t>(
      get_parameter("required_clock_samples").as_int());
    const auto jitter = get_parameter("max_clock_jitter_s").as_double();
    local_clock_ = std::make_unique<g1_nav_safety::ClockOffsetWindow>(required, jitter);
    slam_clock_ = std::make_unique<g1_nav_safety::ClockOffsetWindow>(required, jitter);
    const double health_rate = get_parameter("health_rate_hz").as_double();
    if (max_skew_s_ <= 0.0 || localization_timeout_s_ <= 0.0 || health_rate <= 0.0) {
      throw std::invalid_argument("localization timing parameters must be positive");
    }

    odom_publisher_ = create_publisher<nav_msgs::msg::Odometry>(
      get_parameter("output_odom_topic").as_string(), rclcpp::QoS(10));
    health_publisher_ = create_publisher<g1_nav_interfaces::msg::SafetyStatus>(
      get_parameter("health_topic").as_string(), g1_nav_safety::health_qos());
    local_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      get_parameter("local_odom_topic").as_string(), rclcpp::SensorDataQoS(),
      std::bind(&LocalizationAdapterNode::on_local_odom, this, std::placeholders::_1));
    slam_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      get_parameter("slam_odom_topic").as_string(), rclcpp::SensorDataQoS(),
      std::bind(&LocalizationAdapterNode::on_slam_odom, this, std::placeholders::_1));
    // Unitree publishes mapping odometry while building a map, then switches
    // to relocation odometry after loading a saved map. Feed both mutually
    // exclusive sources through the same validated correction path so normal
    // point navigation does not lose map->odom when the robot changes mode.
    slam_relocation_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      get_parameter("slam_relocation_odom_topic").as_string(), rclcpp::SensorDataQoS(),
      std::bind(&LocalizationAdapterNode::on_slam_odom, this, std::placeholders::_1));
    tf_broadcaster_ = std::make_unique<tf2_ros::TransformBroadcaster>(*this);
    health_timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / health_rate)),
      std::bind(&LocalizationAdapterNode::publish_health, this));
    publish_health();
  }

private:
  bool clock_ready(
    g1_nav_safety::ClockOffsetWindow * window,
    const std_msgs::msg::Header & header)
  {
    const double offset = get_clock()->now().seconds() - rclcpp::Time(header.stamp).seconds();
    return window->add(offset);
  }

  Pose2 body_to_tracking(const nav_msgs::msg::Odometry & message)
  {
    const auto & p = message.pose.pose.position;
    const auto & o = message.pose.pose.orientation;
    tf2::Quaternion body(o.x, o.y, o.z, o.w);
    body.normalize();
    const tf2::Vector3 lever = tf2::Matrix3x3(body) *
      tf2::Vector3(tracking_[0], tracking_[1], tracking_[2]);
    const tf2::Quaternion tracking_rotation = body * tracking_rotation_;
    double roll = 0.0;
    double pitch = 0.0;
    double yaw = 0.0;
    tf2::Matrix3x3(tracking_rotation).getRPY(roll, pitch, yaw);
    return {p.x + lever.x(), p.y + lever.y(), yaw};
  }

  void on_local_odom(const nav_msgs::msg::Odometry::SharedPtr message)
  {
    try {
      if (message->header.frame_id != local_parent_ || message->child_frame_id != local_child_) {
        set_fault(g1_nav_safety::kBadFrame, "unexpected local odometry frame pair");
        return;
      }
      if (!clock_ready(local_clock_.get(), message->header)) {
        set_fault(g1_nav_safety::kClockUnstable, "local odometry clock offset is not stable");
        return;
      }
      const Pose2 body_pose = planar_pose(*message);
      const Pose2 tracking_pose = body_to_tracking(*message);
      const double stamp = rclcpp::Time(message->header.stamp).seconds();
      const auto receipt = std::chrono::steady_clock::now();
      local_samples_.push_back({stamp, tracking_pose});
      const auto max_size = static_cast<std::size_t>(get_parameter("local_buffer_size").as_int());
      while (local_samples_.size() > max_size) local_samples_.pop_front();

      nav_msgs::msg::Odometry output;
      const int64_t nanoseconds = get_clock()->now().nanoseconds();
      output.header.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
      output.header.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
      output.header.frame_id = odom_frame_;
      output.child_frame_id = base_frame_;
      output.pose = message->pose;
      output.pose.pose.position.x = body_pose.x;
      output.pose.pose.position.y = body_pose.y;
      output.pose.pose.position.z = 0.0;
      tf2::Quaternion yaw;
      yaw.setRPY(0.0, 0.0, body_pose.yaw);
      output.pose.pose.orientation.x = yaw.x();
      output.pose.pose.orientation.y = yaw.y();
      output.pose.pose.orientation.z = yaw.z();
      output.pose.pose.orientation.w = yaw.w();
      output.twist = message->twist;
      odom_publisher_->publish(output);
      last_local_ = receipt;
      fault_code_ = g1_nav_safety::kHealthy;
      fault_reason_ = "waiting for SLAM localization";
    } catch (const std::exception & error) {
      set_fault(g1_nav_safety::kMalformed, error.what());
    }
  }

  void on_slam_odom(const nav_msgs::msg::Odometry::SharedPtr message)
  {
    try {
      if (message->header.frame_id != slam_parent_ || message->child_frame_id != slam_child_) {
        set_fault(g1_nav_safety::kBadFrame, "unexpected SLAM odometry frame pair");
        return;
      }
      if (!clock_ready(slam_clock_.get(), message->header) || local_samples_.empty()) {
        set_fault(g1_nav_safety::kClockUnstable, "SLAM clock offset or local pairing is not ready");
        return;
      }
      const double stamp = rclcpp::Time(message->header.stamp).seconds();
      const auto closest = std::min_element(
        local_samples_.begin(), local_samples_.end(),
        [stamp](const auto & left, const auto & right) {
          return std::abs(left.first - stamp) < std::abs(right.first - stamp);
        });
      const double skew = std::abs(closest->first - stamp);
      if (skew > max_skew_s_) {
        set_fault(g1_nav_safety::kStale, "SLAM/local odometry pairing skew is too large");
        return;
      }
      const Pose2 map_to_tracking = planar_pose(*message);
      const Pose2 next = correction(map_to_tracking, closest->second);
      if (last_correction_) {
        const double dx = next.x - last_correction_->x;
        const double dy = next.y - last_correction_->y;
        const double dyaw = normalize_angle(next.yaw - last_correction_->yaw);
        const bool jumped = std::hypot(dx, dy) > max_jump_m_ || std::abs(dyaw) > max_jump_yaw_;
        if (jumped) {
          // A jump vs. the accepted baseline could be one noisy sample, or a
          // genuine SLAM relocalization/loop-closure correction. Rejecting it
          // outright used to leave last_correction_ pinned at the stale
          // baseline forever — every later sample (including a real,
          // legitimate correction) then kept failing the same check
          // indefinitely, requiring a node restart to recover.
          //
          // Require the deviation to PERSIST for a minimum WALL-CLOCK
          // duration (not a sample count) before accepting it as the new
          // baseline — matches odometry.py's JUMP_CONFIRM_S pattern for the
          // identical problem. A sample-count threshold is not robust: this
          // topic runs at ~10 Hz on the robot, so 3 samples is only ~300 ms —
          // well within a single gait cycle's correlated SLAM-correction
          // noise while walking, so a fixed count let ordinary walking
          // vibration get "confirmed" as a fake relocalization, rebasing
          // map->odom (and desyncing Nav2's costmap, which never reprojects
          // already-marked cells) during ordinary movement. A duration-based
          // gate is immune to the publish rate.
          const auto now_steady = std::chrono::steady_clock::now();
          bool agrees_with_pending = false;
          if (pending_correction_) {
            const double pdx = next.x - pending_correction_->x;
            const double pdy = next.y - pending_correction_->y;
            const double pdyaw = normalize_angle(next.yaw - pending_correction_->yaw);
            agrees_with_pending = std::hypot(pdx, pdy) <= max_jump_m_
              && std::abs(pdyaw) <= max_jump_yaw_;
          }
          pending_correction_ = next;
          if (!agrees_with_pending) {
            pending_jump_started_ = now_steady;
          }
          const double pending_duration_s = g1_nav_safety::age_seconds(
            pending_jump_started_, now_steady);
          if (pending_duration_s < required_jump_confirm_s_) {
            set_fault(g1_nav_safety::kFault, "discontinuous map-to-odom correction");
            return;
          }
          // Deviation persisted long enough — accept it as the new baseline.
        } else {
          pending_correction_.reset();
        }
      }
      pending_correction_.reset();
      last_correction_ = next;
      last_slam_ = std::chrono::steady_clock::now();
      if (publish_tf_) send_map_to_odom(next);
      fault_code_ = g1_nav_safety::kHealthy;
      fault_reason_ = "healthy";
    } catch (const std::exception & error) {
      set_fault(g1_nav_safety::kMalformed, error.what());
    }
  }

  void send_map_to_odom(const Pose2 & pose)
  {
    geometry_msgs::msg::TransformStamped transform;
    const int64_t nanoseconds = get_clock()->now().nanoseconds();
    transform.header.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
    transform.header.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
    transform.header.frame_id = map_frame_;
    transform.child_frame_id = odom_frame_;
    transform.transform.translation.x = pose.x;
    transform.transform.translation.y = pose.y;
    tf2::Quaternion yaw;
    yaw.setRPY(0.0, 0.0, pose.yaw);
    transform.transform.rotation.x = yaw.x();
    transform.transform.rotation.y = yaw.y();
    transform.transform.rotation.z = yaw.z();
    transform.transform.rotation.w = yaw.w();
    tf_broadcaster_->sendTransform(transform);
  }

  void set_fault(uint16_t code, const std::string & reason)
  {
    fault_code_ = code;
    fault_reason_ = reason;
  }

  void publish_health()
  {
    bool ready = false;
    auto code = fault_code_;
    auto reason = fault_reason_;
    if (!publish_tf_) {
      code = g1_nav_safety::kDisabled;
      reason = "map-to-odom publication is disabled";
    } else if (last_local_ && last_slam_ && last_correction_) {
      const auto now = std::chrono::steady_clock::now();
      if (g1_nav_safety::age_seconds(*last_local_, now) > localization_timeout_s_ ||
        g1_nav_safety::age_seconds(*last_slam_, now) > localization_timeout_s_)
      {
        code = g1_nav_safety::kStale;
        reason = "localization input is stale";
      } else if (local_clock_->healthy() && slam_clock_->healthy()) {
        ready = true;
        code = g1_nav_safety::kHealthy;
        reason = "healthy";
      }
    }
    health_publisher_->publish(g1_nav_safety::make_status(
      this, "localization_adapter", ready, code, reason));
  }

  std::string local_parent_;
  std::string local_child_;
  std::string slam_parent_;
  std::string slam_child_;
  std::string map_frame_;
  std::string odom_frame_;
  std::string base_frame_;
  bool publish_tf_{true};
  rclcpp::node_interfaces::OnSetParametersCallbackHandle::SharedPtr parameter_callback_handle_;
  double max_skew_s_{0.05};
  double max_jump_m_{0.25};
  double max_jump_yaw_{0.35};
  double required_jump_confirm_s_{0.5};
  double localization_timeout_s_{0.50};
  std::array<double, 3> tracking_{};
  tf2::Quaternion tracking_rotation_;
  std::unique_ptr<g1_nav_safety::ClockOffsetWindow> local_clock_;
  std::unique_ptr<g1_nav_safety::ClockOffsetWindow> slam_clock_;
  std::deque<std::pair<double, Pose2>> local_samples_;
  std::optional<g1_nav_safety::SteadyPoint> last_local_;
  std::optional<g1_nav_safety::SteadyPoint> last_slam_;
  std::optional<Pose2> last_correction_;
  std::optional<Pose2> pending_correction_;
  g1_nav_safety::SteadyPoint pending_jump_started_{};
  uint16_t fault_code_{g1_nav_safety::kStartup};
  std::string fault_reason_{"startup"};
  rclcpp::Publisher<nav_msgs::msg::Odometry>::SharedPtr odom_publisher_;
  rclcpp::Publisher<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_publisher_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr local_subscription_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr slam_subscription_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr slam_relocation_subscription_;
  std::unique_ptr<tf2_ros::TransformBroadcaster> tf_broadcaster_;
  rclcpp::TimerBase::SharedPtr health_timer_;
};

#ifdef G1_NAV_SAFETY_BUILD_COMPONENTS
#include <rclcpp_components/register_node_macro.hpp>
RCLCPP_COMPONENTS_REGISTER_NODE(LocalizationAdapterNode)
#else
int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<LocalizationAdapterNode>());
  rclcpp::shutdown();
  return 0;
}
#endif
