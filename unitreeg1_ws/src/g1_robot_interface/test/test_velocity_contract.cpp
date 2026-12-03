#include <algorithm>
#include <cmath>

#include <gtest/gtest.h>

TEST(VelocityContract, FiniteAndBoundedValues)
{
  const double x = std::clamp(0.55, -0.30, 0.30);
  const double y = std::clamp(-0.55, -0.30, 0.30);
  const double yaw = std::clamp(1.5, -1.0, 1.0);
  EXPECT_DOUBLE_EQ(x, 0.30);
  EXPECT_DOUBLE_EQ(y, -0.30);
  EXPECT_DOUBLE_EQ(yaw, 1.0);
  EXPECT_TRUE(std::isfinite(x));
}

#include "g1_robot_interface/velocity_rpc_pacer.hpp"

using Pacer = g1_robot_interface::VelocityRpcPacer;

TEST(VelocityRpcPacer, JitterIsHeldAndLeaseIsRefreshedBeforeExpiry)
{
  Pacer pacer(1.0);
  const auto start = Pacer::Clock::time_point{};
  const Pacer::Command moving{0.25, 0.05, 0.10};
  ASSERT_TRUE(pacer.due(moving, start));
  pacer.sent(moving, start);
  for (int i = 1; i < 6; ++i) {
    EXPECT_FALSE(pacer.due({0.26, 0.055, 0.13}, start + std::chrono::milliseconds(100 * i)));
  }
  EXPECT_TRUE(pacer.due(moving, start + std::chrono::milliseconds(600)));
}

TEST(VelocityRpcPacer, MeaningfulUpdatesArePacedButZeroAndRestartAreImmediate)
{
  Pacer pacer(1.0);
  const auto start = Pacer::Clock::time_point{};
  pacer.sent({0.25, 0.05, 0.1}, start);
  EXPECT_FALSE(pacer.due({0.35, 0.05, 0.1}, start + std::chrono::milliseconds(100)));
  EXPECT_TRUE(pacer.due({0.35, 0.05, 0.1}, start + std::chrono::milliseconds(250)));
  EXPECT_TRUE(pacer.due({0, 0, 0}, start + std::chrono::milliseconds(1)));
  pacer.sent({0, 0, 0}, start + std::chrono::milliseconds(1));
  EXPECT_TRUE(pacer.due({0.25, 0.05, 0.1}, start + std::chrono::milliseconds(2)));
}

TEST(VelocityRpcPacer, ShortFirmwareLeaseIsNeverOutlasted)
{
  Pacer pacer(0.2);
  const auto start = Pacer::Clock::time_point{};
  const Pacer::Command moving{0.25, 0, 0};
  pacer.sent(moving, start);
  EXPECT_FALSE(pacer.due(moving, start + std::chrono::milliseconds(100)));
  EXPECT_TRUE(pacer.due(moving, start + std::chrono::milliseconds(120)));
  EXPECT_THROW(Pacer(0), std::invalid_argument);
}
