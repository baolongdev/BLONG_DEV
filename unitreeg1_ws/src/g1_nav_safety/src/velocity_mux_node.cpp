#include "g1_nav_safety/velocity_mux_logic.hpp"
#include "g1_nav_safety/navigation_goal_latch.hpp"

#include <geometry_msgs/msg/twist.hpp>
#include <g1_nav_interfaces/msg/velocity_mux_state.hpp>
#include <g1_nav_interfaces/srv/set_velocity_source.hpp>
#include <rclcpp/rclcpp.hpp>

#include <chrono>
#include <memory>
#include <mutex>
#include <optional>
#include <string>

namespace
{
using Clock = std::chrono::steady_clock;
using SetVelocitySource = g1_nav_interfaces::srv::SetVelocitySource;

class VelocityMuxNode final : public rclcpp::Node
{
public:
  VelocityMuxNode() : Node("g1_velocity_mux")
  {
    const auto navigation_topic = declare_parameter("navigation_topic", "/cmd_vel_nav_smoothed");
    const auto alignment_topic = declare_parameter("alignment_topic", "/cmd_vel_alignment");
    const auto output_topic = declare_parameter("output_topic", "/cmd_vel_selected");
    requested_source_ = declare_parameter("initial_source", "navigation");
    if (!g1_nav_safety::valid_velocity_source(requested_source_))
      throw std::invalid_argument("invalid initial velocity source");
    active_source_ = requested_source_;
    source_timeout_s_ = positive("source_timeout_s", 0.25);
    switch_zero_s_ = positive("switch_zero_s", 0.30);
    const double output_rate_hz = positive("output_rate_hz", 30.0);
    const auto qos = rclcpp::QoS(1).reliable();
    navigation_subscription_ = create_subscription<geometry_msgs::msg::Twist>(
      navigation_topic, qos, [this](const geometry_msgs::msg::Twist::SharedPtr message) {
        receive(message, navigation_);
      });
    alignment_subscription_ = create_subscription<geometry_msgs::msg::Twist>(
      alignment_topic, qos, [this](const geometry_msgs::msg::Twist::SharedPtr message) {
        receive(message, alignment_);
      });
    output_publisher_ = create_publisher<geometry_msgs::msg::Twist>(output_topic, qos);
    state_publisher_ = create_publisher<g1_nav_interfaces::msg::VelocityMuxState>(
      "/g1/velocity_mux/state", rclcpp::QoS(1).reliable().transient_local());
    service_ = create_service<SetVelocitySource>(
      "/g1/velocity_mux/set_source",
      [this](const std::shared_ptr<SetVelocitySource::Request> request,
        const std::shared_ptr<SetVelocitySource::Response> response) {
        set_source(request, response);
      });
    const auto goal_status_topic = declare_parameter(
      "navigation_goal_status_topic", "/navigate_to_pose/_action/status");
    goal_status_subscription_ = create_subscription<action_msgs::msg::GoalStatusArray>(
      goal_status_topic, rclcpp::QoS(10).reliable().transient_local(),
      [this](const action_msgs::msg::GoalStatusArray::SharedPtr message) {
        {
          std::lock_guard<std::mutex> lock(mutex_);
          if (navigation_goal_.update(*message)) {
            navigation_ = Input{};  // A new goal cannot reuse the previous command.
          }
        }
        tick();  // Publish zero immediately on terminal status, not after a timer tick.
      });
    timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / output_rate_hz)), [this]() {tick();});
  }

private:
  struct Input
  {
    std::optional<g1_nav_safety::VelocityCommand> command;
    std::optional<Clock::time_point> received;
  };

  double positive(const std::string & name, double fallback)
  {
    const double value = declare_parameter(name, fallback);
    if (!std::isfinite(value) || value <= 0.0)
      throw std::invalid_argument(name + " must be positive");
    return value;
  }

  void receive(const geometry_msgs::msg::Twist::SharedPtr message, Input & input)
  {
    const g1_nav_safety::VelocityCommand command{
      message->linear.x, message->linear.y, message->angular.z};
    std::lock_guard<std::mutex> lock(mutex_);
    input.received = Clock::now();
    input.command = std::abs(message->linear.z) <= 1.0e-6 &&
      std::abs(message->angular.x) <= 1.0e-6 &&
      std::abs(message->angular.y) <= 1.0e-6 &&
      g1_nav_safety::valid_velocity_command(command) ?
      std::optional<g1_nav_safety::VelocityCommand>(command) : std::nullopt;
  }

  void set_source(
    const std::shared_ptr<SetVelocitySource::Request> request,
    const std::shared_ptr<SetVelocitySource::Response> response)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!g1_nav_safety::valid_velocity_source(request->source)) {
      response->success = false;
      response->active_source = active_source_;
      response->message = "source must be navigation, alignment, or stopped";
      return;
    }
    requested_source_ = request->source;
    if (requested_source_ == "stopped") {
      active_source_ = "stopped";
      switching_until_.reset();
      response->message = "velocity output stopped";
    } else if (requested_source_ != active_source_) {
      active_source_ = "stopped";
      switching_until_ = Clock::now() + std::chrono::duration_cast<Clock::duration>(
        std::chrono::duration<double>(switch_zero_s_));
      response->message = "zero-before-switch interval started";
    } else {
      response->message = "source already active";
    }
    response->success = true;
    response->active_source = active_source_;
  }

  static bool fresh(const Input & input, const Clock::time_point now, double timeout)
  {
    return input.command && input.received &&
      std::chrono::duration<double>(now - *input.received).count() <= timeout;
  }

  void tick()
  {
    geometry_msgs::msg::Twist output;
    g1_nav_interfaces::msg::VelocityMuxState state;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      const auto now = Clock::now();
      bool switching = switching_until_.has_value();
      if (switching && now >= *switching_until_) {
        active_source_ = requested_source_;
        switching_until_.reset();
        switching = false;
      }
      const bool navigation_permitted = navigation_goal_.permits_navigation();
      const bool nav_fresh = navigation_permitted && fresh(navigation_, now, source_timeout_s_);
      const bool alignment_fresh = fresh(alignment_, now, source_timeout_s_);
      const auto selected = g1_nav_safety::select_velocity(
        active_source_, switching, navigation_.command, nav_fresh,
        alignment_.command, alignment_fresh);
      output.linear.x = selected[0]; output.linear.y = selected[1]; output.angular.z = selected[2];
      const bool selected_fresh = active_source_ == "navigation" ? nav_fresh :
        active_source_ == "alignment" ? alignment_fresh : false;
      state.stamp = get_clock()->now();
      state.requested_source = requested_source_;
      state.active_source = active_source_;
      state.source_fresh = selected_fresh;
      state.output_zero = selected[0] == 0.0 && selected[1] == 0.0 && selected[2] == 0.0;
      state.message = switching ? "zero-before-switch" : active_source_ == "stopped" ?
        "stopped" : active_source_ == "navigation" && !navigation_permitted ?
        "navigation goal inactive or finished; output zero" :
        selected_fresh ? "selected source fresh" : "selected source stale; output zero";
    }
    output_publisher_->publish(output);
    state_publisher_->publish(state);
  }

  std::mutex mutex_;
  std::string requested_source_, active_source_;
  double source_timeout_s_{0.25}, switch_zero_s_{0.30};
  Input navigation_, alignment_;
  g1_nav_safety::NavigationGoalLatch navigation_goal_;
  rclcpp::Subscription<action_msgs::msg::GoalStatusArray>::SharedPtr goal_status_subscription_;
  std::optional<Clock::time_point> switching_until_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr navigation_subscription_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr alignment_subscription_;
  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr output_publisher_;
  rclcpp::Publisher<g1_nav_interfaces::msg::VelocityMuxState>::SharedPtr state_publisher_;
  rclcpp::Service<SetVelocitySource>::SharedPtr service_;
  rclcpp::TimerBase::SharedPtr timer_;
};
}  // namespace

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<VelocityMuxNode>());
  rclcpp::shutdown();
  return 0;
}
