#pragma once

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <optional>
#include <stdexcept>

namespace g1_robot_interface
{
// Suppress small controller/smoother jitter at the firmware RPC boundary.
// Source freshness is checked independently on every bridge tick. A full zero
// command always bypasses pacing; firmware leases are still finite/refreshed.
class VelocityRpcPacer
{
public:
  using Clock = std::chrono::steady_clock;
  using Command = std::array<double, 3>;
  explicit VelocityRpcPacer(double duration = 0.20)
  {
    if (!std::isfinite(duration) || duration <= 0.0) {
      throw std::invalid_argument("velocity RPC duration must be positive and finite");
    }
    minimum_interval_ = std::min(0.25, duration * 0.25);
    refresh_interval_ = std::min(0.60, duration * 0.60);
  }

  bool due(const Command & command, Clock::time_point now) const
  {
    if (zero(command) || !last_sent_ || zero(last_command_)) {return true;}
    const double elapsed = std::chrono::duration<double>(now - *last_sent_).count();
    if (elapsed >= refresh_interval_) {return true;}
    if (elapsed < minimum_interval_) {return false;}
    constexpr Command tolerance{0.04, 0.025, 0.12};
    for (std::size_t i = 0; i < command.size(); ++i) {
      if (std::abs(command[i] - last_command_[i]) >= tolerance[i]) {return true;}
    }
    return false;
  }

  void sent(const Command & command, Clock::time_point now)
  {
    last_command_ = command;
    last_sent_ = now;
  }

private:
  static bool zero(const Command & command)
  {
    return std::all_of(command.begin(), command.end(),
      [](double value) {return std::abs(value) <= 1e-6;});
  }
  double minimum_interval_;
  double refresh_interval_;
  Command last_command_{};
  std::optional<Clock::time_point> last_sent_;
};
}  // namespace g1_robot_interface
