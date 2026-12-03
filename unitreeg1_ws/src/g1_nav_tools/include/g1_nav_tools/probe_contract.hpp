#pragma once

#include <cmath>
#include <stdexcept>

namespace g1_nav_tools
{
struct ProbeCommand
{
  double x{0.0};
  double y{0.0};
  double yaw{0.0};
};

inline void validate_probe_command(const ProbeCommand & command, double duration, int repetitions)
{
  if (!std::isfinite(command.x) || !std::isfinite(command.y) ||
    !std::isfinite(command.yaw) || !std::isfinite(duration))
  {
    throw std::invalid_argument("probe command must be finite");
  }
  if (std::abs(command.x) > 0.30 || std::abs(command.y) > 0.20 ||
    std::abs(command.yaw) > 0.30)
  {
    throw std::invalid_argument("probe command exceeds commissioning bounds");
  }
  if (command.x == 0.0 && command.y == 0.0 && command.yaw == 0.0) {
    throw std::invalid_argument("probe command must be nonzero");
  }
  if (duration <= 0.0 || duration > 2.0 || repetitions < 1 || repetitions > 10) {
    throw std::invalid_argument("probe duration or repetitions are out of bounds");
  }
}
}  // namespace g1_nav_tools
