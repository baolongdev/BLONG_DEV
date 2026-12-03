#pragma once

#include <algorithm>
#include <cmath>
#include <optional>
#include <string>
#include <vector>

#include <geometry_msgs/msg/twist.hpp>

#include "g1_nav_safety/health.hpp"

namespace g1_nav_safety
{

struct GuardLimits
{
  double x{0.30};
  double y{0.30};
  double yaw{1.00};
  double epsilon{1.0e-6};
};

struct GuardDecision
{
  geometry_msgs::msg::Twist output;
  bool ready{false};
  uint16_t reason_code{kStartup};
  std::string reason{"startup"};
};

inline std::optional<std::vector<std::string>> required_health_for_source(
  const std::string & source,
  const std::vector<std::string> & navigation_required,
  const std::vector<std::string> & alignment_required)
{
  if (source == "navigation") return navigation_required;
  if (source == "alignment") return alignment_required;
  return std::nullopt;
}

inline bool nonzero(double value, double epsilon)
{
  return std::abs(value) > epsilon;
}

inline GuardDecision evaluate_command(
  const geometry_msgs::msg::Twist & input, bool health_ready,
  const std::string & health_reason, bool command_fresh,
  const std::string & /* mode */, const GuardLimits & limits)
{
  GuardDecision decision;
  if (!health_ready) {
    decision.reason_code = kStale;
    decision.reason = health_reason;
    return decision;
  }
  if (!command_fresh) {
    decision.reason_code = kCommandStale;
    decision.reason = "command is missing or stale";
    return decision;
  }
  const auto finite = [](double value) { return std::isfinite(value); };
  if (!finite(input.linear.x) || !finite(input.linear.y) || !finite(input.linear.z) ||
    !finite(input.angular.x) || !finite(input.angular.y) || !finite(input.angular.z))
  {
    decision.reason_code = kNonFiniteCommand;
    decision.reason = "command contains a non-finite value";
    return decision;
  }
  if (nonzero(input.linear.z, limits.epsilon) || nonzero(input.angular.x, limits.epsilon) ||
    nonzero(input.angular.y, limits.epsilon))
  {
    decision.reason_code = kMalformed;
    decision.reason = "non-planar command component is nonzero";
    return decision;
  }
  // Both supported modes accept planar holonomic commands.  Navigation policy
  // (for example preferring forward motion) belongs in the controller critics;
  // this final guard remains responsible for health gating and hard limits.
  decision.output.linear.x = std::clamp(input.linear.x, -limits.x, limits.x);
  decision.output.linear.y = std::clamp(input.linear.y, -limits.y, limits.y);
  decision.output.angular.z = std::clamp(input.angular.z, -limits.yaw, limits.yaw);
  decision.ready = true;
  decision.reason_code = kHealthy;
  decision.reason = "healthy";
  return decision;
}

}  // namespace g1_nav_safety
