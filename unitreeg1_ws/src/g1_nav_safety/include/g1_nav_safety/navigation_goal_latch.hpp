#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <action_msgs/msg/goal_status_array.hpp>

namespace g1_nav_safety
{
// A terminal NavigateToPose goal must not be followed by smoothed command
// tails. Only a newer goal can reopen the navigation source; out-of-order
// status messages for a completed goal cannot re-arm it.
class NavigationGoalLatch
{
public:
  bool update(const action_msgs::msg::GoalStatusArray & message)
  {
    if (message.status_list.empty()) {return false;}
    const auto latest = std::max_element(
      message.status_list.begin(), message.status_list.end(),
      [](const auto & a, const auto & b) {return stamp(a) < stamp(b);});
    const auto timestamp = stamp(*latest);
    if (seen_ && timestamp < latest_stamp_) {return false;}
    const bool new_goal = !seen_ ||
      (timestamp > latest_stamp_ && latest->goal_info.goal_id.uuid != goal_id_);
    if (!new_goal && latest->goal_info.goal_id.uuid != goal_id_) {return false;}
    if (new_goal) {
      seen_ = true;
      goal_id_ = latest->goal_info.goal_id.uuid;
      latest_stamp_ = timestamp;
      terminal_ = false;
    }
    using Status = action_msgs::msg::GoalStatus;
    if (latest->status != Status::STATUS_ACCEPTED &&
      latest->status != Status::STATUS_EXECUTING)
    {
      terminal_ = true;
    }
    return new_goal;
  }

  bool permits_navigation() const {return seen_ && !terminal_;}

private:
  static int64_t stamp(const action_msgs::msg::GoalStatus & status)
  {
    return int64_t(status.goal_info.stamp.sec) * 1000000000LL +
           status.goal_info.stamp.nanosec;
  }
  bool seen_{false}, terminal_{false};
  int64_t latest_stamp_{0};
  std::array<uint8_t, 16> goal_id_{};
};
}  // namespace g1_nav_safety
