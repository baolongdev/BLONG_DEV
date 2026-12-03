#pragma once

#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <string>

#include <rclcpp/rclcpp.hpp>
#include <unitree_api/msg/request.hpp>
#include <unitree_api/msg/response.hpp>

namespace g1_robot_interface
{

constexpr int kRpcTimeout = 3104;

class RpcError : public std::runtime_error
{
public:
  RpcError(const std::string & message, int code = -1)
  : std::runtime_error(message), code(code) {}
  int code;
};

struct RpcResult
{
  int code;
  std::string data;
};

class RpcClient
{
public:
  RpcClient(
    rclcpp::Node * node, const std::string & request_topic,
    const std::string & response_topic, const rclcpp::CallbackGroup::SharedPtr & callback_group);

  RpcResult call(int api_id, const std::string & parameter, double timeout_s);

private:
  struct Pending
  {
    std::condition_variable condition;
    bool complete{false};
    unitree_api::msg::Response response;
  };

  void on_response(const unitree_api::msg::Response::SharedPtr message);
  int64_t next_id();

  rclcpp::Publisher<unitree_api::msg::Request>::SharedPtr publisher_;
  rclcpp::Subscription<unitree_api::msg::Response>::SharedPtr subscription_;
  std::mutex mutex_;
  std::map<int64_t, std::shared_ptr<Pending>> pending_;
  int64_t last_id_{0};
};

}  // namespace g1_robot_interface
