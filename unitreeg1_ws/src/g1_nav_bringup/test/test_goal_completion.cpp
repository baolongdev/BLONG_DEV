#include <cmath>
#include <gtest/gtest.h>
#include <nav2_controller/plugins/simple_goal_checker.hpp>

TEST(GoalCompletion, RechecksCurrentPositionAfterFinalYawCorrection)
{
  rclcpp::init(0, nullptr);
  {
    rclcpp::NodeOptions options;
    options.parameter_overrides({
      rclcpp::Parameter("goal_checker.stateful", false),
      rclcpp::Parameter("goal_checker.xy_goal_tolerance", .05),
      rclcpp::Parameter("goal_checker.yaw_goal_tolerance", .12)});
    auto node = std::make_shared<rclcpp_lifecycle::LifecycleNode>("goal_completion_test", options);
    nav2_controller::SimpleGoalChecker checker;
    checker.initialize(node, "goal_checker", nullptr);
    geometry_msgs::msg::Pose goal, pose;
    geometry_msgs::msg::Twist velocity;
    goal.orientation.w = 1.;
    pose.position.x = .01;
    pose.orientation.z = std::sin(.5 / 2);
    pose.orientation.w = std::cos(.5 / 2);
    EXPECT_FALSE(checker.isGoalReached(pose, goal, velocity));
    // During the yaw correction the robot drifts 15 cm right. A previous
    // visit to XY must not let this new pose be reported as succeeded.
    pose.position.y = -.15;
    pose.orientation.z = 0.; pose.orientation.w = 1.;
    EXPECT_FALSE(checker.isGoalReached(pose, goal, velocity));
    pose.position.y = .01;
    EXPECT_TRUE(checker.isGoalReached(pose, goal, velocity));
    checker.reset();
    pose.position.x = .04; pose.position.y = 0.;
    EXPECT_TRUE(checker.isGoalReached(pose, goal, velocity));
    checker.reset();
    pose.position.x = .06;
    EXPECT_FALSE(checker.isGoalReached(pose, goal, velocity));
  }
  rclcpp::shutdown();
}
