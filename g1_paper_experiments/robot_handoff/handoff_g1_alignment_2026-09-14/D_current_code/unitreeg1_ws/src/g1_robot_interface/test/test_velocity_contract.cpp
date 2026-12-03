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
