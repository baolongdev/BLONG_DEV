#pragma once

#include <array>
#include <cmath>
#include <optional>
#include <string>

namespace g1_nav_safety
{
using VelocityCommand = std::array<double, 3>;

inline bool valid_velocity_command(const VelocityCommand & command)
{
  return std::isfinite(command[0]) && std::isfinite(command[1]) && std::isfinite(command[2]);
}

inline bool valid_velocity_source(const std::string & source)
{
  return source == "navigation" || source == "alignment" || source == "stopped";
}

inline VelocityCommand select_velocity(
  const std::string & active_source, bool switching,
  const std::optional<VelocityCommand> & navigation, bool navigation_fresh,
  const std::optional<VelocityCommand> & alignment, bool alignment_fresh)
{
  if (switching || active_source == "stopped") return {};
  if (active_source == "navigation" && navigation && navigation_fresh &&
    valid_velocity_command(*navigation)) return *navigation;
  if (active_source == "alignment" && alignment && alignment_fresh &&
    valid_velocity_command(*alignment)) return *alignment;
  return {};
}
}  // namespace g1_nav_safety
