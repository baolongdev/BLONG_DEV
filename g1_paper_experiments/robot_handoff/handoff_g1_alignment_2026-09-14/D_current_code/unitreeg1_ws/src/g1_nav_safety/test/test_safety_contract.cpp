#include <algorithm>
#include <chrono>
#include <limits>
#include <string>
#include <vector>

#include <gtest/gtest.h>

#include "g1_nav_safety/health.hpp"
#include "g1_nav_safety/guard_logic.hpp"
#include "g1_nav_safety/velocity_mux_logic.hpp"

TEST(VelocityMux, AcceptsOnlyKnownSources)
{
  EXPECT_TRUE(g1_nav_safety::valid_velocity_source("navigation"));
  EXPECT_TRUE(g1_nav_safety::valid_velocity_source("alignment"));
  EXPECT_TRUE(g1_nav_safety::valid_velocity_source("stopped"));
  EXPECT_FALSE(g1_nav_safety::valid_velocity_source("anything_else"));
}

TEST(VelocityMux, SwitchingStoppedAndStaleSourcesAlwaysProduceZero)
{
  const g1_nav_safety::VelocityCommand nav{0.2, 0.0, 0.0};
  const g1_nav_safety::VelocityCommand alignment{0.0, -0.12, 0.1};
  EXPECT_EQ(g1_nav_safety::select_velocity(
    "navigation", true, nav, true, alignment, true), g1_nav_safety::VelocityCommand{});
  EXPECT_EQ(g1_nav_safety::select_velocity(
    "stopped", false, nav, true, alignment, true), g1_nav_safety::VelocityCommand{});
  EXPECT_EQ(g1_nav_safety::select_velocity(
    "alignment", false, nav, true, alignment, false), g1_nav_safety::VelocityCommand{});
}

TEST(VelocityMux, ForwardsOnlySelectedFreshSource)
{
  const g1_nav_safety::VelocityCommand nav{0.2, 0.0, 0.0};
  const g1_nav_safety::VelocityCommand alignment{0.0, -0.12, 0.1};
  EXPECT_EQ(g1_nav_safety::select_velocity(
    "navigation", false, nav, true, alignment, true), nav);
  EXPECT_EQ(g1_nav_safety::select_velocity(
    "alignment", false, nav, true, alignment, true), alignment);
}

TEST(GeometryContract, ExactAsymmetricSelfMaskBoundary)
{
  using Geometry = g1_nav_safety::BareLocomotionV1;
  EXPECT_TRUE(Geometry::is_self_return(0.0, 0.0));
  EXPECT_TRUE(Geometry::is_self_return(0.40, 0.0));
  EXPECT_TRUE(Geometry::is_self_return(0.0, 0.40));
  EXPECT_TRUE(Geometry::is_self_return(0.0, -0.40));
  EXPECT_TRUE(Geometry::is_self_return(-0.20, 0.0));
  EXPECT_TRUE(Geometry::is_self_return(-0.12, 0.16));
  EXPECT_FALSE(Geometry::is_self_return(-0.200001, 0.0));
  EXPECT_FALSE(Geometry::is_self_return(-1.0e-12, 0.200001));
  EXPECT_FALSE(Geometry::is_self_return(0.400001, 0.0));
  EXPECT_FALSE(Geometry::is_self_return(0.30, 0.30));
  EXPECT_FALSE(Geometry::is_self_return(
    std::numeric_limits<double>::quiet_NaN(), 0.0));
}

TEST(GeometryContract, PolygonFootprintIncludesBoundaryAndPadding)
{
  using Geometry = g1_nav_safety::PolygonFootprintV1;
  const std::vector<Geometry::Point> polygon{
    {0.25, 0.275}, {-0.25, 0.275}, {-0.25, -0.275}, {0.25, -0.275}};
  EXPECT_STREQ(Geometry::version, "polygon_footprint_v1");
  EXPECT_TRUE(Geometry::valid(polygon));
  EXPECT_TRUE(Geometry::contains(0.0, 0.0, polygon));
  EXPECT_TRUE(Geometry::contains(0.25, 0.275, polygon));
  EXPECT_FALSE(Geometry::contains(0.265, 0.0, polygon, 0.01));
  EXPECT_TRUE(Geometry::contains(0.259, 0.0, polygon, 0.01));
  EXPECT_FALSE(Geometry::valid({{0.0, 0.0}, {0.01, 0.0}, {0.0, 0.01}}));
  EXPECT_FALSE(Geometry::contains(
    std::numeric_limits<double>::quiet_NaN(), 0.0, polygon));
}

TEST(GeometryContract, ProtectiveBoundaryMustBeOutsideMask)
{
  using Geometry = g1_nav_safety::BareLocomotionV1;
  EXPECT_DOUBLE_EQ(Geometry::forward_self_mask_radius_m, 0.40);
  EXPECT_DOUBLE_EQ(Geometry::rear_self_mask_radius_m, 0.20);
  EXPECT_FALSE(Geometry::protective_radius_is_valid(0.40));
  EXPECT_TRUE(Geometry::protective_radius_is_valid(0.45));
  EXPECT_STREQ(Geometry::version, "bare_locomotion_v1");
}

TEST(GeometryContract, CarryingBoxProfileUsesCoreAndMeasuredPayload)
{
  using Geometry = g1_nav_safety::CarryingBoxV1;
  EXPECT_STREQ(Geometry::version, "carrying_box_v1");
  EXPECT_TRUE(Geometry::is_self_return(0.25, 0.0, 0.2));
  EXPECT_FALSE(Geometry::is_self_return(0.250001, 0.0, 0.2));
  EXPECT_TRUE(Geometry::is_self_return(-0.09, -0.21, 0.95));
  EXPECT_TRUE(Geometry::is_self_return(0.37, 0.21, 1.21));
  EXPECT_FALSE(Geometry::is_self_return(0.38, 0.0, 1.08));
  EXPECT_FALSE(Geometry::is_self_return(0.30, 0.0, 1.22));
}

TEST(GeometryContract, ForwardSectorProfileUsesPlanarAnnularBounds)
{
  using Geometry = g1_nav_safety::ForwardSectorV1;
  EXPECT_STREQ(Geometry::version, "forward_sector_v1");
  EXPECT_TRUE(Geometry::is_self_return(0.0, 0.0, 0.0));
  EXPECT_TRUE(Geometry::is_self_return(0.50, 0.0, 1.2));
  EXPECT_TRUE(Geometry::is_self_return(0.0, 0.50, 0.8));
  EXPECT_TRUE(Geometry::is_self_return(0.0, -0.50, 0.8));
  EXPECT_FALSE(Geometry::is_self_return(-0.000001, 0.0, 0.8));
  EXPECT_FALSE(Geometry::is_self_return(0.500001, 0.0, 0.8));
  EXPECT_FALSE(Geometry::is_self_return(-0.30, 0.30, 0.8));
  EXPECT_FALSE(Geometry::is_self_return(0.05, 0.0, 0.8, 0.10, 0.50));
  EXPECT_TRUE(Geometry::is_self_return(0.10, 0.0, 0.8, 0.10, 0.50));
  EXPECT_TRUE(Geometry::is_self_return(
    -0.49, 0.0, 0.8, 0.0, 0.50, 2.8, -2.8));
  EXPECT_FALSE(Geometry::is_self_return(
    0.49, 0.0, 0.8, 0.0, 0.50, 2.8, -2.8));
  EXPECT_FALSE(Geometry::is_self_return(
    0.0, 0.0, std::numeric_limits<double>::quiet_NaN()));
}

TEST(SafetyContract, ClockWindowRequiresStableSamples)
{
  g1_nav_safety::ClockOffsetWindow window(3, 0.10);
  EXPECT_FALSE(window.add(10.65));
  EXPECT_FALSE(window.add(10.66));
  EXPECT_TRUE(window.add(10.64));
  EXPECT_TRUE(window.healthy());
}

TEST(SafetyContract, LedgerRejectsMissingAndStaleHealth)
{
  g1_nav_safety::StatusLedger ledger;
  const auto now = std::chrono::steady_clock::now();
  g1_nav_interfaces::msg::SafetyStatus status;
  status.component_name = "cloud_filter";
  status.ready = true;
  status.geometry_contract_version = g1_nav_safety::kGeometryContractVersion;
  ledger.update(status, now);
  std::string reason;
  EXPECT_FALSE(ledger.ready(
    {"cloud_filter", "body_tf"}, 1.0,
    g1_nav_safety::kGeometryContractVersion, &reason));
  EXPECT_NE(reason.find("body_tf"), std::string::npos);

  g1_nav_safety::StatusLedger stale_ledger;
  stale_ledger.update(status, now - std::chrono::seconds(2));
  EXPECT_FALSE(stale_ledger.ready(
    {"cloud_filter"}, 1.0,
    g1_nav_safety::kGeometryContractVersion, &reason));
  EXPECT_NE(reason.find("stale"), std::string::npos);
}

TEST(SafetyContract, GuardFailsClosedForMissingHealth)
{
  geometry_msgs::msg::Twist command;
  command.linear.x = 0.2;
  const auto decision = g1_nav_safety::evaluate_command(
    command, false, "missing health: cloud_filter", true, "manual", {});
  EXPECT_FALSE(decision.ready);
  EXPECT_EQ(decision.reason_code, g1_nav_safety::kStale);
  EXPECT_DOUBLE_EQ(decision.output.linear.x, 0.0);
}

TEST(SafetyContract, GuardHealthRequirementsFollowExclusiveVelocitySource)
{
  const std::vector<std::string> navigation{
    "cloud_filter", "body_tf", "localization_adapter", "robot_interface"};
  const std::vector<std::string> alignment{
    "cloud_filter", "body_tf", "robot_interface"};
  const auto nav_required =
    g1_nav_safety::required_health_for_source("navigation", navigation, alignment);
  const auto alignment_required =
    g1_nav_safety::required_health_for_source("alignment", navigation, alignment);
  EXPECT_TRUE(nav_required.has_value());
  EXPECT_TRUE(alignment_required.has_value());
  EXPECT_NE(std::find(nav_required->begin(), nav_required->end(), "localization_adapter"),
    nav_required->end());
  EXPECT_EQ(std::find(
      alignment_required->begin(), alignment_required->end(), "localization_adapter"),
    alignment_required->end());
  EXPECT_FALSE(g1_nav_safety::required_health_for_source(
      "stopped", navigation, alignment).has_value());
  EXPECT_FALSE(g1_nav_safety::required_health_for_source(
      "invalid", navigation, alignment).has_value());
}

TEST(SafetyContract, NavigationAllowsBoundedHolonomicCommand)
{
  geometry_msgs::msg::Twist command;
  command.linear.x = -0.1;
  command.linear.y = -0.8;
  command.angular.z = 2.0;
  const auto decision = g1_nav_safety::evaluate_command(
    command, true, "healthy", true, "navigation", {});
  EXPECT_TRUE(decision.ready);
  EXPECT_EQ(decision.reason_code, g1_nav_safety::kHealthy);
  EXPECT_DOUBLE_EQ(decision.output.linear.x, -0.1);
  EXPECT_DOUBLE_EQ(decision.output.linear.y, -0.30);
  EXPECT_DOUBLE_EQ(decision.output.angular.z, 1.0);
}

TEST(SafetyContract, GuardClampsOnlyAllowedComponents)
{
  geometry_msgs::msg::Twist command;
  command.linear.x = 0.8;
  command.linear.y = -0.8;
  command.angular.z = 2.0;
  const auto decision = g1_nav_safety::evaluate_command(
    command, true, "healthy", true, "manual", {});
  EXPECT_TRUE(decision.ready);
  EXPECT_DOUBLE_EQ(decision.output.linear.x, 0.30);
  EXPECT_DOUBLE_EQ(decision.output.linear.y, -0.30);
  EXPECT_DOUBLE_EQ(decision.output.angular.z, 1.0);
}

TEST(SafetyContract, GuardRejectsStaleAndNonFiniteCommands)
{
  geometry_msgs::msg::Twist command;
  command.linear.x = 0.2;
  auto decision = g1_nav_safety::evaluate_command(
    command, true, "healthy", false, "manual", {});
  EXPECT_FALSE(decision.ready);
  EXPECT_EQ(decision.reason_code, g1_nav_safety::kCommandStale);

  command.linear.x = std::numeric_limits<double>::quiet_NaN();
  decision = g1_nav_safety::evaluate_command(
    command, true, "healthy", true, "manual", {});
  EXPECT_FALSE(decision.ready);
  EXPECT_EQ(decision.reason_code, g1_nav_safety::kNonFiniteCommand);
}
