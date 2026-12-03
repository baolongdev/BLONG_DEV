#include "g1_nav_tools/probe_contract.hpp"

#include <atomic>
#include <chrono>
#include <csignal>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <string>
#include <thread>

#include <geometry_msgs/msg/twist.hpp>
#include <g1_nav_interfaces/srv/get_control_state.hpp>
#include <g1_nav_interfaces/srv/stop_motion.hpp>
#include <g1_nav_interfaces/msg/safety_status.hpp>
#include <nav_msgs/msg/odometry.hpp>
#include <rclcpp/rclcpp.hpp>
#include <tf2_msgs/msg/tf_message.hpp>

namespace
{
std::atomic_bool stop_requested{false};
void request_stop(int) {stop_requested.store(true);}
}

class SteppingProbe final : public rclcpp::Node
{
public:
  SteppingProbe()
  : Node("stepping_probe"), started_(std::chrono::steady_clock::now())
  {
    declare_parameter("linear_x", 0.0);
    declare_parameter("linear_y", 0.0);
    declare_parameter("angular_z", 0.0);
    declare_parameter("duration_s", 1.0);
    declare_parameter("rest_s", 2.0);
    declare_parameter("repetitions", 3);
    declare_parameter("publish_rate_hz", 10.0);
    declare_parameter("output_path", "/tmp/g1_stepping_probe.csv");
    command_ = {get_parameter("linear_x").as_double(),
      get_parameter("linear_y").as_double(), get_parameter("angular_z").as_double()};
    duration_s_ = get_parameter("duration_s").as_double();
    rest_s_ = get_parameter("rest_s").as_double();
    repetitions_ = static_cast<int>(get_parameter("repetitions").as_int());
    rate_hz_ = get_parameter("publish_rate_hz").as_double();
    g1_nav_tools::validate_probe_command(command_, duration_s_, repetitions_);
    if (!std::isfinite(rest_s_) || rest_s_ < 1.0 || !std::isfinite(rate_hz_) || rate_hz_ < 5.0) {
      throw std::invalid_argument("probe rest and rate are out of bounds");
    }
    output_.open(get_parameter("output_path").as_string(), std::ios::trunc);
    if (!output_) throw std::runtime_error("cannot open probe report");
    output_ << "elapsed_s,phase,repetition,cmd_x,cmd_y,cmd_yaw,odom_vx,odom_vy,odom_yaw,"
      "slam_x,slam_y,tf_messages,health_component,health_ready,health_code\n";
    publisher_ = create_publisher<geometry_msgs::msg::Twist>("/cmd_vel_nav", 1);
    state_client_ = create_client<g1_nav_interfaces::srv::GetControlState>(
      "/g1/robot/get_control_state");
    stop_client_ = create_client<g1_nav_interfaces::srv::StopMotion>("/g1/robot/stop_motion");
    odom_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      "/odom", 10, [this](nav_msgs::msg::Odometry::SharedPtr message) {last_odom_ = *message;});
    slam_subscription_ = create_subscription<nav_msgs::msg::Odometry>(
      "/unitree/slam_mapping/odom", rclcpp::SensorDataQoS(),
      [this](nav_msgs::msg::Odometry::SharedPtr message) {last_slam_ = *message;});
    health_subscription_ = create_subscription<g1_nav_interfaces::msg::SafetyStatus>(
      "/g1/safety/status", rclcpp::QoS(1).reliable(),
      [this](g1_nav_interfaces::msg::SafetyStatus::SharedPtr message) {last_health_ = *message;});
    tf_subscription_ = create_subscription<tf2_msgs::msg::TFMessage>(
      "/tf", 10, [this](tf2_msgs::msg::TFMessage::SharedPtr) {++tf_messages_;});
  }

  bool run()
  {
    if (!control_ready()) {
      RCLCPP_ERROR(get_logger(), "refusing probe: robot interface is not ready");
      cleanup();
      return false;
    }
    for (int repetition = 1; repetition <= repetitions_ && !stop_requested.load(); ++repetition) {
      std::cout << "Probe " << repetition << "/" << repetitions_
                << " command [" << command_.x << ", " << command_.y << ", " << command_.yaw
                << "]. Type MOVE to continue: " << std::flush;
      std::string confirmation;
      if (!std::getline(std::cin, confirmation) || confirmation != "MOVE") {
        RCLCPP_WARN(get_logger(), "operator did not confirm; stopping probe");
        break;
      }
      publish_for("command", repetition, command_, duration_s_);
      publish_for("rest", repetition, {}, rest_s_);
    }
    cleanup();
    return !stop_requested.load();
  }

private:
  bool control_ready()
  {
    if (!state_client_->wait_for_service(std::chrono::seconds(2))) return false;
    auto future = state_client_->async_send_request(
      std::make_shared<g1_nav_interfaces::srv::GetControlState::Request>());
    if (rclcpp::spin_until_future_complete(shared_from_this(), future, std::chrono::seconds(3)) !=
      rclcpp::FutureReturnCode::SUCCESS) return false;
    const auto response = future.get();
    return response->ready && response->owner == "ai" && response->fsm_id == 500 &&
      response->fault.empty();
  }

  void publish_for(
    const std::string & phase, int repetition, const g1_nav_tools::ProbeCommand & command,
    double seconds)
  {
    const auto period = std::chrono::duration<double>(1.0 / rate_hz_);
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::duration<double>(seconds);
    while (!stop_requested.load() && std::chrono::steady_clock::now() < deadline) {
      geometry_msgs::msg::Twist message;
      message.linear.x = command.x;
      message.linear.y = command.y;
      message.angular.z = command.yaw;
      publisher_->publish(message);
      rclcpp::spin_some(shared_from_this());
      write_sample(phase, repetition, command);
      std::this_thread::sleep_for(period);
    }
  }

  void write_sample(
    const std::string & phase, int repetition, const g1_nav_tools::ProbeCommand & command)
  {
    const double elapsed = std::chrono::duration<double>(
      std::chrono::steady_clock::now() - started_).count();
    output_ << std::fixed << std::setprecision(6) << elapsed << ',' << phase << ',' << repetition
            << ',' << command.x << ',' << command.y << ',' << command.yaw << ','
            << last_odom_.twist.twist.linear.x << ',' << last_odom_.twist.twist.linear.y << ','
            << last_odom_.twist.twist.angular.z << ',' << last_slam_.pose.pose.position.x << ','
            << last_slam_.pose.pose.position.y << ',' << tf_messages_ << ','
            << last_health_.component_name << ',' << (last_health_.ready ? 1 : 0) << ','
            << last_health_.reason_code << '\n';
  }

  void cleanup()
  {
    geometry_msgs::msg::Twist zero;
    for (int i = 0; i < 5; ++i) {
      publisher_->publish(zero);
      rclcpp::spin_some(shared_from_this());
      std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    if (stop_client_->wait_for_service(std::chrono::seconds(1))) {
      auto future = stop_client_->async_send_request(
        std::make_shared<g1_nav_interfaces::srv::StopMotion::Request>());
      if (rclcpp::spin_until_future_complete(shared_from_this(), future, std::chrono::seconds(3)) ==
        rclcpp::FutureReturnCode::SUCCESS)
      {
        const auto response = future.get();
        RCLCPP_INFO(get_logger(), "stop acknowledgement: %s", response->message.c_str());
      } else {
        RCLCPP_ERROR(get_logger(), "stop service did not acknowledge");
      }
    } else {
      RCLCPP_ERROR(get_logger(), "stop service unavailable; watchdog zero remains active");
    }
    output_.flush();
  }

  g1_nav_tools::ProbeCommand command_;
  double duration_s_{1.0};
  double rest_s_{2.0};
  int repetitions_{3};
  double rate_hz_{10.0};
  std::chrono::steady_clock::time_point started_;
  std::ofstream output_;
  nav_msgs::msg::Odometry last_odom_;
  nav_msgs::msg::Odometry last_slam_;
  g1_nav_interfaces::msg::SafetyStatus last_health_;
  std::size_t tf_messages_{0};
  rclcpp::Publisher<geometry_msgs::msg::Twist>::SharedPtr publisher_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr odom_subscription_;
  rclcpp::Subscription<nav_msgs::msg::Odometry>::SharedPtr slam_subscription_;
  rclcpp::Subscription<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_subscription_;
  rclcpp::Subscription<tf2_msgs::msg::TFMessage>::SharedPtr tf_subscription_;
  rclcpp::Client<g1_nav_interfaces::srv::GetControlState>::SharedPtr state_client_;
  rclcpp::Client<g1_nav_interfaces::srv::StopMotion>::SharedPtr stop_client_;
};

int main(int argc, char ** argv)
{
  rclcpp::InitOptions options;
  rclcpp::init(argc, argv, options, rclcpp::SignalHandlerOptions::None);
  std::signal(SIGINT, request_stop);
  std::signal(SIGTERM, request_stop);
  auto node = std::make_shared<SteppingProbe>();
  const bool completed = node->run();
  rclcpp::shutdown();
  return completed ? 0 : 2;
}
