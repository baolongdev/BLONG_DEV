#include "g1_robot_interface/rpc.hpp"

#include <algorithm>
#include <functional>
#include <thread>

namespace g1_robot_interface
{

RpcClient::RpcClient(
  rclcpp::Node * node, const std::string & request_topic,
  const std::string & response_topic, const rclcpp::CallbackGroup::SharedPtr & callback_group)
{
  const auto request_qos = rclcpp::QoS(10).reliable().durability_volatile();
  const auto response_qos = rclcpp::QoS(10).best_effort().durability_volatile();
  publisher_ = node->create_publisher<unitree_api::msg::Request>(request_topic, request_qos);
  rclcpp::SubscriptionOptions options;
  options.callback_group = callback_group;
  subscription_ = node->create_subscription<unitree_api::msg::Response>(
    response_topic, response_qos,
    std::bind(&RpcClient::on_response, this, std::placeholders::_1), options);
}

RpcResult RpcClient::call(int api_id, const std::string & parameter, double timeout_s)
{
  const int64_t request_id = next_id();
  auto pending = std::make_shared<Pending>();
  {
    std::lock_guard<std::mutex> lock(mutex_);
    pending_[request_id] = pending;
  }
  unitree_api::msg::Request request;
  request.header.identity.id = request_id;
  request.header.identity.api_id = api_id;
  request.header.lease.id = 0;
  request.header.policy.priority = 0;
  request.header.policy.noreply = false;
  request.parameter = parameter;
  request.binary.clear();
  publisher_->publish(request);

  std::unique_lock<std::mutex> lock(mutex_);
  const bool completed = pending->condition.wait_for(
    lock, std::chrono::duration<double>(timeout_s), [&pending]() { return pending->complete; });
  if (!completed) {
    pending_.erase(request_id);
    throw RpcError("Unitree RPC timed out after " + std::to_string(timeout_s) + "s", kRpcTimeout);
  }
  const auto response = pending->response;
  pending_.erase(request_id);
  lock.unlock();
  if (response.header.identity.api_id != api_id) {
    throw RpcError("Unitree RPC response API mismatch", -1);
  }
  return {response.header.status.code, response.data};
}

int64_t RpcClient::next_id()
{
  const auto candidate = static_cast<int64_t>(
    std::chrono::steady_clock::now().time_since_epoch().count());
  std::lock_guard<std::mutex> lock(mutex_);
  last_id_ = std::max(last_id_ + 1, candidate);
  return last_id_;
}

void RpcClient::on_response(const unitree_api::msg::Response::SharedPtr message)
{
  std::lock_guard<std::mutex> lock(mutex_);
  const auto found = pending_.find(message->header.identity.id);
  if (found == pending_.end()) return;
  found->second->response = *message;
  found->second->complete = true;
  found->second->condition.notify_one();
}

}  // namespace g1_robot_interface
