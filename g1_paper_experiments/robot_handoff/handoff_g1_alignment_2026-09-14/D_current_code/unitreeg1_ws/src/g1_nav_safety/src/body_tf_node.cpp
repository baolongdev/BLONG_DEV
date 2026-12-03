#include "g1_nav_safety/health.hpp"

#include <chrono>
#include <cmath>
#include <memory>
#include <string>

#include <geometry_msgs/msg/transform_stamped.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <rclcpp/rclcpp.hpp>
#include <tf2/LinearMath/Quaternion.h>
#include <tf2/LinearMath/Matrix3x3.h>
#include <tf2_ros/static_transform_broadcaster.h>
#include <tf2_ros/transform_broadcaster.h>

class BodyTfNode final : public rclcpp::Node
{
public:
  explicit BodyTfNode(const rclcpp::NodeOptions & options = rclcpp::NodeOptions())
  : Node("g1_body_tf", options)
  {
    declare_parameter("odom_topic", "/dog_odom");
    declare_parameter("source_parent_frame", "odom");
    declare_parameter("source_child_frame", "robot_center");
    declare_parameter("odom_frame", "odom");
    declare_parameter("base_footprint_frame", "base_footprint");
    declare_parameter("body_frame", "robot_center");
    declare_parameter("lidar_frame", "livox_frame");
    declare_parameter("required_odom_samples", 5);
    declare_parameter("max_clock_jitter_s", 0.10);
    declare_parameter("odom_timeout_s", 0.25);
    declare_parameter("min_body_height", 0.40);
    declare_parameter("max_body_height", 1.10);
    declare_parameter("lidar_x", 0.0);
    declare_parameter("lidar_y", 0.0);
    declare_parameter("lidar_z", 0.47618);
    declare_parameter("lidar_roll", M_PI);
    declare_parameter("lidar_pitch", 2.3 * M_PI / 180.0);
    declare_parameter("lidar_yaw", 0.0);
    declare_parameter("health_topic", "/g1/safety/status");
    declare_parameter("health_rate_hz", 20.0);

    source_parent_ = get_parameter("source_parent_frame").as_string();
    source_child_ = get_parameter("source_child_frame").as_string();
    odom_frame_ = get_parameter("odom_frame").as_string();
    footprint_frame_ = get_parameter("base_footprint_frame").as_string();
    body_frame_ = get_parameter("body_frame").as_string();
    lidar_frame_ = get_parameter("lidar_frame").as_string();
    min_body_height_ = get_parameter("min_body_height").as_double();
    max_body_height_ = get_parameter("max_body_height").as_double();
    odom_timeout_s_ = get_parameter("odom_timeout_s").as_double();
    clock_offsets_ = std::make_unique<g1_nav_safety::ClockOffsetWindow>(
      static_cast<std::size_t>(get_parameter("required_odom_samples").as_int()),
      get_parameter("max_clock_jitter_s").as_double());
    const double health_rate = get_parameter("health_rate_hz").as_double();
    if (odom_timeout_s_ <= 0.0 || health_rate <= 0.0) {
      throw std::invalid_argument("odom timeout and health rate must be positive");
    }

    dynamic_broadcaster_ = std::make_unique<tf2_ros::TransformBroadcaster>(*this);
    static_broadcaster_ = std::make_unique<tf2_ros::StaticTransformBroadcaster>(*this);
    publish_lidar_mount();
    health_publisher_ = create_publisher<g1_nav_interfaces::msg::SafetyStatus>(
      get_parameter("health_topic").as_string(), g1_nav_safety::health_qos());
    odom_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      get_parameter("odom_topic").as_string(), rclcpp::SensorDataQoS(),
      std::bind(&BodyTfNode::on_odom, this, std::placeholders::_1));
    health_timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / health_rate)),
      std::bind(&BodyTfNode::publish_health, this));
    publish_health();
  }

private:
  static tf2::Quaternion normalized(const geometry_msgs::msg::Quaternion & message)
  {
    tf2::Quaternion result(message.x, message.y, message.z, message.w);
    if (!std::isfinite(result.length2()) || result.length2() < 1.0e-12) {
      throw std::runtime_error("odometry quaternion is invalid");
    }
    result.normalize();
    return result;
  }

  void publish_lidar_mount()
  {
    geometry_msgs::msg::TransformStamped transform;
    const int64_t nanoseconds = get_clock()->now().nanoseconds();
    transform.header.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
    transform.header.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
    transform.header.frame_id = body_frame_;
    transform.child_frame_id = lidar_frame_;
    transform.transform.translation.x = get_parameter("lidar_x").as_double();
    transform.transform.translation.y = get_parameter("lidar_y").as_double();
    transform.transform.translation.z = get_parameter("lidar_z").as_double();
    tf2::Quaternion rotation;
    rotation.setRPY(
      get_parameter("lidar_roll").as_double(),
      get_parameter("lidar_pitch").as_double(),
      get_parameter("lidar_yaw").as_double());
    transform.transform.rotation.x = rotation.x();
    transform.transform.rotation.y = rotation.y();
    transform.transform.rotation.z = rotation.z();
    transform.transform.rotation.w = rotation.w();
    static_broadcaster_->sendTransform(transform);
  }

  void on_odom(const nav_msgs::msg::Odometry::SharedPtr message)
  {
    try {
      if (message->header.frame_id != source_parent_ ||
        message->child_frame_id != source_child_)
      {
        set_fault(g1_nav_safety::kBadFrame, "unexpected odometry frame pair");
        return;
      }
      const auto receipt = std::chrono::steady_clock::now();
      const double offset = get_clock()->now().seconds() -
        rclcpp::Time(message->header.stamp).seconds();
      if (!clock_offsets_->add(offset)) {
        set_fault(g1_nav_safety::kClockUnstable, "odometry clock offset is not stable");
        return;
      }
      const auto & position = message->pose.pose.position;
      if (!std::isfinite(position.x) || !std::isfinite(position.y) ||
        !std::isfinite(position.z) || position.z < min_body_height_ ||
        position.z > max_body_height_)
      {
        set_fault(g1_nav_safety::kMalformed, "odometry position or body height is invalid");
        return;
      }
      const tf2::Quaternion full = normalized(message->pose.pose.orientation);
      double roll = 0.0;
      double pitch = 0.0;
      double yaw = 0.0;
      tf2::Matrix3x3(full).getRPY(roll, pitch, yaw);
      tf2::Quaternion yaw_only;
      yaw_only.setRPY(0.0, 0.0, yaw);
      tf2::Quaternion tilt = yaw_only.inverse() * full;
      tilt.normalize();

      geometry_msgs::msg::TransformStamped footprint;
      const int64_t nanoseconds = get_clock()->now().nanoseconds();
      footprint.header.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
      footprint.header.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
      footprint.header.frame_id = odom_frame_;
      footprint.child_frame_id = footprint_frame_;
      footprint.transform.translation.x = position.x;
      footprint.transform.translation.y = position.y;
      footprint.transform.rotation.x = yaw_only.x();
      footprint.transform.rotation.y = yaw_only.y();
      footprint.transform.rotation.z = yaw_only.z();
      footprint.transform.rotation.w = yaw_only.w();

      geometry_msgs::msg::TransformStamped body;
      body.header = footprint.header;
      body.header.frame_id = footprint_frame_;
      body.child_frame_id = body_frame_;
      body.transform.translation.z = position.z;
      body.transform.rotation.x = tilt.x();
      body.transform.rotation.y = tilt.y();
      body.transform.rotation.z = tilt.z();
      body.transform.rotation.w = tilt.w();
      dynamic_broadcaster_->sendTransform(std::vector<geometry_msgs::msg::TransformStamped>{footprint, body});
      last_valid_ = receipt;
      fault_code_ = g1_nav_safety::kHealthy;
      fault_reason_ = "healthy";
    } catch (const std::exception & error) {
      set_fault(g1_nav_safety::kMalformed, error.what());
    }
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
    if (last_valid_) {
      const double age = g1_nav_safety::age_seconds(
        *last_valid_, std::chrono::steady_clock::now());
      if (age > odom_timeout_s_) {
        code = g1_nav_safety::kStale;
        reason = "odometry age is " + std::to_string(age) + "s";
      } else if (clock_offsets_->healthy()) {
        ready = true;
        code = g1_nav_safety::kHealthy;
        reason = "healthy";
      }
    }
    health_publisher_->publish(g1_nav_safety::make_status(
      this, "body_tf", ready, code, reason));
  }

  std::string source_parent_;
  std::string source_child_;
  std::string odom_frame_;
  std::string footprint_frame_;
  std::string body_frame_;
  std::string lidar_frame_;
  double min_body_height_{0.40};
  double max_body_height_{1.10};
  double odom_timeout_s_{0.25};
  std::unique_ptr<g1_nav_safety::ClockOffsetWindow> clock_offsets_;
  std::optional<g1_nav_safety::SteadyPoint> last_valid_;
  uint16_t fault_code_{g1_nav_safety::kStartup};
  std::string fault_reason_{"startup"};
  std::unique_ptr<tf2_ros::TransformBroadcaster> dynamic_broadcaster_;
  std::unique_ptr<tf2_ros::StaticTransformBroadcaster> static_broadcaster_;
  rclcpp::Publisher<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_publisher_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr odom_subscription_;
  rclcpp::TimerBase::SharedPtr health_timer_;
};

#ifdef G1_NAV_SAFETY_BUILD_COMPONENTS
#include <rclcpp_components/register_node_macro.hpp>
RCLCPP_COMPONENTS_REGISTER_NODE(BodyTfNode)
#else
int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<BodyTfNode>());
  rclcpp::shutdown();
  return 0;
}
#endif
