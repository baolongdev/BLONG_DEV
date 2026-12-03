#pragma once

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <deque>
#include <limits>
#include <string>
#include <stdexcept>
#include <unordered_map>
#include <vector>
#include <optional>

#include <builtin_interfaces/msg/time.hpp>
#include <g1_nav_interfaces/msg/safety_status.hpp>
#include <rclcpp/rclcpp.hpp>

#include "g1_nav_safety/geometry_contract.hpp"

namespace g1_nav_safety
{

constexpr const char * kGeometryContractVersion = PolygonFootprintV1::version;

enum ReasonCode : uint16_t
{
  kStartup = 1,
  kHealthy = 2,
  kStale = 3,
  kBadFrame = 4,
  kClockUnstable = 5,
  kMalformed = 6,
  kTransformUnavailable = 7,
  kOwnerMismatch = 8,
  kFsmMismatch = 9,
  kCommandStale = 10,
  kLateralRejected = 11,
  kNonFiniteCommand = 12,
  kDisabled = 13,
  kFault = 14
};

using SteadyPoint = std::chrono::steady_clock::time_point;

inline double age_seconds(const SteadyPoint & point, const SteadyPoint & now)
{
  return std::chrono::duration<double>(now - point).count();
}

inline rclcpp::QoS health_qos()
{
  return rclcpp::QoS(rclcpp::KeepLast(1)).reliable().durability_volatile();
}

inline g1_nav_interfaces::msg::SafetyStatus make_status(
  rclcpp::Node * node, const std::string & component, bool ready, uint16_t code,
  const std::string & reason, const std::string & geometry = kGeometryContractVersion)
{
  g1_nav_interfaces::msg::SafetyStatus status;
  const int64_t nanoseconds = node->get_clock()->now().nanoseconds();
  status.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
  status.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
  status.component_name = component;
  status.ready = ready;
  status.reason_code = code;
  status.reason = reason;
  status.geometry_contract_version = geometry;
  return status;
}

class ClockOffsetWindow
{
public:
  ClockOffsetWindow(std::size_t required_samples, double max_jitter_s)
  : required_samples_(required_samples), max_jitter_s_(max_jitter_s)
  {
    if (required_samples_ < 2U || !std::isfinite(max_jitter_s_) || max_jitter_s_ <= 0.0) {
      throw std::invalid_argument("invalid clock offset window");
    }
  }

  bool add(double offset_s)
  {
    if (!std::isfinite(offset_s)) {
      offsets_.clear();
      return false;
    }
    offsets_.push_back(offset_s);
    while (offsets_.size() > required_samples_) {
      offsets_.pop_front();
    }
    return healthy();
  }

  bool healthy() const
  {
    if (offsets_.size() != required_samples_) {
      return false;
    }
    const auto result = std::minmax_element(offsets_.begin(), offsets_.end());
    return (*result.second - *result.first) <= max_jitter_s_;
  }

private:
  std::size_t required_samples_;
  double max_jitter_s_;
  std::deque<double> offsets_;
};

struct ReceivedStatus
{
  g1_nav_interfaces::msg::SafetyStatus message;
  SteadyPoint received_at;
};

class StatusLedger
{
public:
  void update(const g1_nav_interfaces::msg::SafetyStatus & message, const SteadyPoint & now)
  {
    entries_[message.component_name] = ReceivedStatus{message, now};
  }

  bool ready(
    const std::vector<std::string> & required, double timeout_s,
    const std::string & geometry, std::string * reason) const
  {
    const auto now = std::chrono::steady_clock::now();
    for (const auto & component : required) {
      const auto found = entries_.find(component);
      if (found == entries_.end()) {
        if (reason) *reason = "missing health: " + component;
        return false;
      }
      const auto & entry = found->second;
      if (age_seconds(entry.received_at, now) > timeout_s) {
        if (reason) *reason = "stale health: " + component;
        return false;
      }
      if (!entry.message.ready) {
        if (reason) *reason = component + ": " + entry.message.reason;
        return false;
      }
      if (entry.message.geometry_contract_version != geometry) {
        if (reason) *reason = "geometry contract mismatch: " + component;
        return false;
      }
    }
    return true;
  }

private:
  std::unordered_map<std::string, ReceivedStatus> entries_;
};

}  // namespace g1_nav_safety
