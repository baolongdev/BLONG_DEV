#include "g1_nav_safety/health.hpp"
#include "g1_nav_safety/guard_logic.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include <geometry_msgs/msg/twist.hpp>
#include <g1_nav_interfaces/msg/safety_status.hpp>
#include <g1_nav_interfaces/msg/velocity_mux_state.hpp>
#include <rclcpp/rclcpp.hpp>

class VelocityGuardNode final : public rclcpp::Node
{
public:
  VelocityGuardNode()
  : Node("g1_velocity_guard")
  {
    declare_parameter("input_topic", "/cmd_vel_collision_filtered");
    declare_parameter("output_topic", "/cmd_vel_safe");
    declare_parameter("health_topic", "/g1/safety/status");
    declare_parameter("mode", "manual");
    declare_parameter("navigation_required_components", std::vector<std::string>{
      "cloud_filter", "body_tf", "localization_adapter", "robot_interface"});
    declare_parameter("alignment_required_components", std::vector<std::string>{
      "cloud_filter", "body_tf", "robot_interface"});
    declare_parameter("mux_state_topic", "/g1/velocity_mux/state");
    declare_parameter("mux_state_timeout_s", 0.30);
    declare_parameter("status_timeout_s", 0.30);
    declare_parameter("command_timeout_s", 0.25);
    declare_parameter("max_velocity_x", 0.30);
    declare_parameter("max_velocity_y", 0.30);
    declare_parameter("max_velocity_yaw", 1.00);
    declare_parameter("health_rate_hz", 20.0);
    declare_parameter("zero_epsilon", 1.0e-6);

    input_topic_ = get_parameter("input_topic").as_string();
    output_topic_ = get_parameter("output_topic").as_string();
    health_topic_ = get_parameter("health_topic").as_string();
    mode_ = get_parameter("mode").as_string();
    navigation_required_components_ =
      get_parameter("navigation_required_components").as_string_array();
    alignment_required_components_ =
      get_parameter("alignment_required_components").as_string_array();
    const auto mux_state_topic = get_parameter("mux_state_topic").as_string();
    mux_state_timeout_s_ = get_parameter("mux_state_timeout_s").as_double();
    status_timeout_s_ = get_parameter("status_timeout_s").as_double();
    command_timeout_s_ = get_parameter("command_timeout_s").as_double();
    max_x_ = get_parameter("max_velocity_x").as_double();
    max_y_ = get_parameter("max_velocity_y").as_double();
    max_yaw_ = get_parameter("max_velocity_yaw").as_double();
    zero_epsilon_ = get_parameter("zero_epsilon").as_double();
    const double health_rate = get_parameter("health_rate_hz").as_double();
    if (mode_ != "manual" && mode_ != "navigation") {
      throw std::invalid_argument("guard mode must be manual or navigation");
    }
    if (status_timeout_s_ <= 0.0 || mux_state_timeout_s_ <= 0.0 ||
      command_timeout_s_ <= 0.0 || health_rate <= 0.0 ||
      max_x_ <= 0.0 || max_y_ <= 0.0 || max_yaw_ <= 0.0)
    {
      throw std::invalid_argument("guard limits and timing must be positive");
    }

    command_publisher_ = create_publisher<geometry_msgs::msg::Twist>(
      output_topic_, rclcpp::QoS(1).reliable());
    health_publisher_ = create_publisher<g1_nav_interfaces::msg::SafetyStatus>(
      health_topic_, g1_nav_safety::health_qos());
    command_subscription_ = create_subscription<geometry_msgs::msg::Twist>(
      input_topic_, rclcpp::QoS(1).reliable(),
      std::bind(&VelocityGuardNode::on_command, this, std::placeholders::_1));
    health_subscription_ = create_subscription<g1_nav_interfaces::msg::SafetyStatus>(
      health_topic_, g1_nav_safety::health_qos(),
      std::bind(&VelocityGuardNode::on_health, this, std::placeholders::_1));
    mux_state_subscription_ =
      create_subscription<g1_nav_interfaces::msg::VelocityMuxState>(
      mux_state_topic, rclcpp::QoS(1).reliable().transient_local(),
      std::bind(&VelocityGuardNode::on_mux_state, this, std::placeholders::_1));
    timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / health_rate)),
      std::bind(&VelocityGuardNode::tick, this));
    tick();
  }

private:
  void on_health(const g1_nav_interfaces::msg::SafetyStatus::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    ledger_.update(*message, std::chrono::steady_clock::now());
  }

  void on_command(const geometry_msgs::msg::Twist::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    latest_command_ = *message;
    command_received_at_ = std::chrono::steady_clock::now();
    command_fault_ = false;
  }

  void on_mux_state(const g1_nav_interfaces::msg::VelocityMuxState::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    mux_state_ = *message;
    mux_state_received_at_ = std::chrono::steady_clock::now();
  }

  void tick()
  {
    std::string health_reason;
    bool health_ready = false;
    geometry_msgs::msg::Twist incoming;
    std::optional<g1_nav_safety::SteadyPoint> command_received;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      const auto now = std::chrono::steady_clock::now();
      if (!mux_state_ || !mux_state_received_at_ ||
        g1_nav_safety::age_seconds(*mux_state_received_at_, now) > mux_state_timeout_s_)
      {
        health_reason = "velocity mux state is missing or stale";
      } else {
        const auto required = g1_nav_safety::required_health_for_source(
          mux_state_->active_source, navigation_required_components_,
          alignment_required_components_);
        if (!required) {
          health_reason = "velocity mux is stopped";
        } else {
          health_ready = ledger_.ready(
            *required, status_timeout_s_,
            g1_nav_safety::kGeometryContractVersion, &health_reason);
        }
      }
      incoming = latest_command_;
      command_received = command_received_at_;
    }

    const bool command_fresh = command_received &&
      g1_nav_safety::age_seconds(*command_received, std::chrono::steady_clock::now()) <= command_timeout_s_;
    const auto decision = g1_nav_safety::evaluate_command(
      incoming, health_ready, health_reason, command_fresh, mode_,
      g1_nav_safety::GuardLimits{max_x_, max_y_, max_yaw_, zero_epsilon_});
    command_publisher_->publish(decision.output);
    health_publisher_->publish(g1_nav_safety::make_status(
      this, "velocity_guard", decision.ready, decision.reason_code, decision.reason));
  }

  std::string input_topic_;
  std::string output_topic_;
  std::string health_topic_;
  std::string mode_;
  std::vector<std::string> navigation_required_components_;
  std::vector<std::string> alignment_required_components_;
  double status_timeout_s_{0.30}, mux_state_timeout_s_{0.30};
  double command_timeout_s_{0.25};
  double max_x_{0.30};
  double max_y_{0.30};
  double max_yaw_{1.00};
  double zero_epsilon_{1.0e-6};
  std::mutex mutex_;
  g1_nav_safety::StatusLedger ledger_;
  geometry_msgs::msg::Twist latest_command_;
  std::optional<g1_nav_safety::SteadyPoint> command_received_at_;
  std::optional<g1_nav_interfaces::msg::VelocityMuxState> mux_state_;
  std::optional<g1_nav_safety::SteadyPoint> mux_state_received_at_;
  bool command_fault_{false};
  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr command_publisher_;
  rclcpp::Publisher<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_publisher_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr command_subscription_;
  rclcpp::Subscription<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_subscription_;
  rclcpp::Subscription<g1_nav_interfaces::msg::VelocityMuxState>::SharedPtr
    mux_state_subscription_;
  rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<VelocityGuardNode>());
  rclcpp::shutdown();
  return 0;
}
