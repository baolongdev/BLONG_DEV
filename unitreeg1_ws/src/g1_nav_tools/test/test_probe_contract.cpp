#include <limits>

#include <gtest/gtest.h>

#include "g1_nav_tools/probe_contract.hpp"

TEST(ProbeContract, AcceptsBoundedAxisAndCoupledCommands)
{
  EXPECT_NO_THROW(g1_nav_tools::validate_probe_command({0.05, 0.0, 0.0}, 1.0, 3));
  EXPECT_NO_THROW(g1_nav_tools::validate_probe_command({0.20, 0.0, 0.20}, 2.0, 10));
}

TEST(ProbeContract, RejectsZeroNonfiniteAndUnboundedCommands)
{
  EXPECT_THROW(g1_nav_tools::validate_probe_command({}, 1.0, 3), std::invalid_argument);
  EXPECT_THROW(g1_nav_tools::validate_probe_command({0.31, 0.0, 0.0}, 1.0, 3), std::invalid_argument);
  EXPECT_THROW(g1_nav_tools::validate_probe_command({0.0, 0.21, 0.0}, 1.0, 3), std::invalid_argument);
  EXPECT_THROW(g1_nav_tools::validate_probe_command(
    {std::numeric_limits<double>::quiet_NaN(), 0.0, 0.0}, 1.0, 3), std::invalid_argument);
}

TEST(ProbeContract, RejectsUnboundedDurationAndRepetitions)
{
  EXPECT_THROW(g1_nav_tools::validate_probe_command({0.1, 0.0, 0.0}, 2.01, 3), std::invalid_argument);
  EXPECT_THROW(g1_nav_tools::validate_probe_command({0.1, 0.0, 0.0}, 1.0, 0), std::invalid_argument);
}
