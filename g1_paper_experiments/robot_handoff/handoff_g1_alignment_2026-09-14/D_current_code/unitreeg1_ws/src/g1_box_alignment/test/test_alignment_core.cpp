#include "g1_box_alignment/alignment_core.hpp"

#include <gtest/gtest.h>
#include <Eigen/Geometry>
#include <cmath>
#include <limits>
#include <stdexcept>

using namespace g1_box_alignment;

namespace
{
Eigen::Isometry3d pose(double x, double y, double yaw = 0.0)
{
  Eigen::Isometry3d result = Eigen::Isometry3d::Identity();
  result.translation() = Eigen::Vector3d(x, y, 0.5);
  result.linear() = Eigen::AngleAxisd(yaw, Eigen::Vector3d::UnitZ()).toRotationMatrix();
  return result;
}

GeometryConfig config()
{
  GeometryConfig result;
  result.target_center_distance = 0.35;
  result.minimum_center_distance = 0.35;
  return result;
}
}  // namespace

TEST(ParsePose, AcceptsFoundationPoseContract)
{
  const auto parsed = parse_pose_json(R"({
    "timestamp":12.5,"valid":true,"transform":"camera_T_object",
    "matrix":[[1,0,0,0.1],[0,1,0,-0.2],[0,0,1,0.9],[0,0,0,1]]})");
  EXPECT_DOUBLE_EQ(parsed.source_stamp, 12.5);
  EXPECT_NEAR(parsed.camera_t_object.translation().x(), 0.1, 1e-12);
  EXPECT_NEAR(parsed.camera_t_object.translation().y(), -0.2, 1e-12);
  EXPECT_NEAR(parsed.camera_t_object.translation().z(), 0.9, 1e-12);
}

TEST(ParsePose, RejectsInvalidMalformedNonFiniteAndNonRigidPoses)
{
  EXPECT_THROW(parse_pose_json(R"({"valid":false})"), std::exception);
  EXPECT_THROW(parse_pose_json(R"({"timestamp":1,"valid":true,"transform":"wrong","matrix":[]})"), std::exception);
  EXPECT_THROW(parse_pose_json(R"({"timestamp":1,"valid":true,"transform":"camera_T_object","matrix":[[2,0,0,0],[0,1,0,0],[0,0,1,1],[0,0,0,1]]})"), std::exception);
  EXPECT_THROW(parse_pose_json(R"({"timestamp":1,"valid":true,"transform":"camera_T_object","matrix":[[1,0,0,0],[0,1,0,0],[0,0,1,1],[0,0,1,1]]})"), std::exception);
}

TEST(ParseStatus, CapturesValidityAndStates)
{
  const auto parsed = parse_status_json(
    R"({"timestamp":3.0,"pose_valid":true,"session_state":"tracking","tracking_state":"tracking"})");
  EXPECT_TRUE(parsed.pose_valid);
  EXPECT_EQ(parsed.session_state, "tracking");
  EXPECT_EQ(parsed.tracking_state, "tracking");
}

TEST(ParseStatus, AcceptsNullableFoundationPoseDiagnostics)
{
  const auto parsed = parse_status_json(
    R"({"timestamp":3.0,"pose_valid":false,"session_state":"warm_idle","tracking_state":null})");
  EXPECT_FALSE(parsed.pose_valid);
  EXPECT_EQ(parsed.session_state, "warm_idle");
  EXPECT_TRUE(parsed.tracking_state.empty());
}

TEST(Transforms, OpticalAxesMatchDashboardConvention)
{
  const Eigen::Matrix3d rotation = optical_to_robot_axes();
  EXPECT_TRUE((rotation * Eigen::Vector3d::UnitX() - Eigen::Vector3d(0, -1, 0)).norm() < 1e-12);
  EXPECT_TRUE((rotation * Eigen::Vector3d::UnitY() - Eigen::Vector3d(0, 0, -1)).norm() < 1e-12);
  EXPECT_TRUE((rotation * Eigen::Vector3d::UnitZ() - Eigen::Vector3d(1, 0, 0)).norm() < 1e-12);
  EXPECT_NEAR(rotation.determinant(), 1.0, 1e-12);
}

TEST(Transforms, AppliesCameraTranslationAndObjectCorrection)
{
  PoseObservation observation;
  observation.camera_t_object.translation() = Eigen::Vector3d(0, 0, 1);
  GeometryConfig cfg;
  cfg.base_t_camera = Eigen::Vector3d(0.1, 0.2, 0.3);
  cfg.camera_pitch = 0.0;
  const auto transformed = corrected_base_object(observation, cfg);
  EXPECT_TRUE((transformed.translation() - Eigen::Vector3d(1.1, 0.2, 0.3)).norm() < 1e-12);
  const Eigen::Vector3d corrected_x = transformed.linear() * Eigen::Vector3d::UnitX();
  EXPECT_TRUE((corrected_x - Eigen::Vector3d(0, 0, -1)).norm() < 1e-12);
}

TEST(FaceSelection, IdentityBoxAheadSelectsMinusXAndTargetAtPoint35)
{
  const auto geometry = compute_geometry(pose(1.0, 0.0), config());
  EXPECT_EQ(geometry.face.name, "-X");
  EXPECT_NEAR(geometry.object_distance, 1.0, 1e-12);
  EXPECT_NEAR(geometry.distance_error, 0.65, 1e-12);
  EXPECT_NEAR(geometry.target_translation.x(), 0.65, 1e-12);
  EXPECT_NEAR(geometry.target_translation.y(), 0.0, 1e-12);
  EXPECT_NEAR(geometry.yaw_error, 0.0, 1e-12);
}

TEST(FaceSelection, HandlesPiOverTwoPiAndArbitraryYaw)
{
  EXPECT_EQ(compute_geometry(pose(1, 0, M_PI_2), config()).face.name, "+Y");
  EXPECT_EQ(compute_geometry(pose(1, 0, M_PI), config()).face.name, "+X");
  const auto arbitrary = compute_geometry(pose(1, 0, 35.0 * M_PI / 180.0), config());
  EXPECT_EQ(arbitrary.face.name, "-X");
  EXPECT_NEAR(arbitrary.yaw_error, 35.0 * M_PI / 180.0, 1e-12);
}

TEST(FaceSelection, RejectsCornerAmbiguity)
{
  EXPECT_THROW(compute_geometry(pose(1, 1), config()), std::runtime_error);
}

TEST(FaceSelection, LockPreventsReselectionAndRejectsInvalidLock)
{
  auto initial = compute_geometry(pose(1, 0), config());
  auto moved = compute_geometry(pose(1, 0.4), config(), initial.face.name);
  EXPECT_EQ(moved.face.name, "-X");
  EXPECT_THROW(compute_geometry(pose(1, 0), config(), "+Z"), std::runtime_error);
}

TEST(FaceSelection, RejectsExcessivelyTiltedSide)
{
  auto tilted = pose(1, 0);
  tilted.linear() = Eigen::AngleAxisd(M_PI_2, Eigen::Vector3d::UnitY()).toRotationMatrix();
  EXPECT_THROW(compute_geometry(tilted, config(), std::string("-X")), std::runtime_error);
}

TEST(Distance, EnforcesHardMinimum)
{
  auto cfg = config();
  cfg.target_center_distance = 0.349;
  EXPECT_THROW(compute_geometry(pose(1, 0), cfg), std::runtime_error);
}

TEST(Control, RotatesFirstAndNeverExceedsLimits)
{
  auto geometry = compute_geometry(pose(1, 0, 0.6), config());
  ControlConfig controls;
  auto command = compute_command(geometry, controls);
  EXPECT_DOUBLE_EQ(command.vx, 0.0);
  EXPECT_DOUBLE_EQ(command.vy, 0.0);
  EXPECT_NEAR(command.wz, controls.max_wz, 1e-12);

  geometry = compute_geometry(pose(2, 0), config());
  command = compute_command(geometry, controls);
  EXPECT_LE(std::abs(command.vx), controls.max_vx);
  EXPECT_LE(std::abs(command.vy), controls.max_vy);
  EXPECT_LE(std::abs(command.wz), controls.max_wz);
}

TEST(Control, CompensatesLinearGaitDeadbandAndZerosInsidePositionBand)
{
  ControlConfig controls;
  auto outside = compute_geometry(pose(0.40, 0.03), config(), std::string("-X"));
  auto command = compute_command(outside, controls);
  EXPECT_NEAR(command.vx, controls.min_effective_vx, 1e-12);
  EXPECT_NEAR(std::abs(command.vy), controls.min_effective_vy, 1e-12);

  auto inside = compute_geometry(pose(0.36, 0.01), config(), std::string("-X"));
  command = compute_command(inside, controls);
  EXPECT_DOUBLE_EQ(command.vx, 0.0);
  EXPECT_DOUBLE_EQ(command.vy, 0.0);
}

TEST(Control, CompensatesYawGaitDeadbandAndZerosInsideAngularBand)
{
  ControlConfig controls;
  AlignmentGeometry geometry;
  geometry.yaw_error = -0.10;
  auto command = compute_command(geometry, controls);
  EXPECT_DOUBLE_EQ(command.wz, -controls.min_effective_wz);

  geometry.yaw_error = 0.04;
  command = compute_command(geometry, controls);
  EXPECT_DOUBLE_EQ(command.wz, 0.0);
}

TEST(Control, ProducesCombinedBoundedCommandForContinuousPursuit)
{
  ControlConfig controls;
  AlignmentGeometry geometry;
  geometry.target_translation = Eigen::Vector2d(0.20, -0.10);
  geometry.yaw_error = 0.10;
  const auto command = compute_command(geometry, controls);
  EXPECT_GT(command.vx, 0.0);
  EXPECT_LT(command.vy, 0.0);
  EXPECT_GT(command.wz, 0.0);
  EXPECT_LE(std::abs(command.vx), controls.max_vx);
  EXPECT_LE(std::abs(command.vy), controls.max_vy);
  EXPECT_LE(std::abs(command.wz), controls.max_wz);
}

TEST(Control, CommissioningSelectsExactlyOneAxisInPriorityOrder)
{
  Command proposed{0.12, -0.12, 0.15};
  AlignmentGeometry geometry;
  geometry.distance_error = 0.10;
  geometry.lateral_error = -0.04;
  geometry.yaw_error = 0.20;
  auto selected = select_single_axis(geometry, proposed, 0.025, 0.020, 0.052);
  EXPECT_EQ(selected.axis, "yaw");
  EXPECT_DOUBLE_EQ(selected.command.vx, 0.0);
  EXPECT_DOUBLE_EQ(selected.command.vy, 0.0);
  EXPECT_DOUBLE_EQ(selected.command.wz, 0.15);

  geometry.yaw_error = 0.01;
  selected = select_single_axis(geometry, proposed, 0.025, 0.020, 0.052);
  EXPECT_EQ(selected.axis, "lateral");
  EXPECT_DOUBLE_EQ(selected.command.vx, 0.0);
  EXPECT_DOUBLE_EQ(selected.command.vy, -0.12);
  EXPECT_DOUBLE_EQ(selected.command.wz, 0.0);

  geometry.lateral_error = 0.01;
  selected = select_single_axis(geometry, proposed, 0.025, 0.020, 0.052);
  EXPECT_EQ(selected.axis, "distance");
  EXPECT_DOUBLE_EQ(selected.command.vx, 0.12);
  EXPECT_DOUBLE_EQ(selected.command.vy, 0.0);
  EXPECT_DOUBLE_EQ(selected.command.wz, 0.0);
}

TEST(Angles, WrapIsContinuousAcrossQuaternionEquivalentHeadings)
{
  EXPECT_NEAR(wrap_angle(2 * M_PI + 0.2), 0.2, 1e-12);
  EXPECT_NEAR(wrap_angle(-2 * M_PI - 0.2), -0.2, 1e-12);
}

TEST(Angles, RotationDistanceHandlesIdentityPiOverTwoAndPi)
{
  const Eigen::Matrix3d identity = Eigen::Matrix3d::Identity();
  EXPECT_NEAR(rotation_distance(identity, identity), 0.0, 1e-12);
  EXPECT_NEAR(rotation_distance(identity,
    Eigen::AngleAxisd(M_PI_2, Eigen::Vector3d::UnitZ()).toRotationMatrix()), M_PI_2, 1e-12);
  EXPECT_NEAR(rotation_distance(identity,
    Eigen::AngleAxisd(M_PI, Eigen::Vector3d::UnitZ()).toRotationMatrix()), M_PI, 1e-12);
}

TEST(Statistics, MedianHandlesOddEvenUnsortedAndRejectsInvalidInput)
{
  EXPECT_DOUBLE_EQ(median({3.0, 1.0, 2.0}), 2.0);
  EXPECT_DOUBLE_EQ(median({4.0, 1.0, 3.0, 2.0}), 2.5);
  EXPECT_THROW(median({}), std::invalid_argument);
  EXPECT_THROW(median({1.0, std::numeric_limits<double>::infinity()}), std::invalid_argument);
}

TEST(Odometry, ComputesBodyDeltaAcrossHeadingAndDetectsOppositeResponse)
{
  const auto delta = planar_delta({1.0, 2.0, M_PI_2}, {0.8, 2.3, M_PI_2 - 0.1});
  EXPECT_NEAR(delta.x_body, 0.3, 1e-12);
  EXPECT_NEAR(delta.y_body, 0.2, 1e-12);
  EXPECT_NEAR(delta.translation, std::hypot(0.2, 0.3), 1e-12);
  EXPECT_NEAR(delta.yaw, -0.1, 1e-12);
  EXPECT_TRUE(response_is_opposite(-0.3, 0.03, 0.02));
  EXPECT_FALSE(response_is_opposite(-0.3, 0.01, 0.02));
  EXPECT_FALSE(response_is_opposite(-0.3, -0.03, 0.02));
  EXPECT_THROW(response_is_opposite(0.3, 0.1, 0.0), std::invalid_argument);
}

// 2026-08-26: tests for the vy left/right balancing logic added the prior
// session — this had ZERO coverage until now (flagged in that session's
// box-alignment flow audit), even though it directly scales real robot
// velocity commands. kLearningRate/kRateMin/kRateMax below match
// AlignmentNode's kVyRateLearningRate/kVyRateMin/kVyRateMax.
namespace
{
constexpr double kLearningRate = 0.3;
constexpr double kRateMin = 0.05;
constexpr double kRateMax = 2.0;
}  // namespace

TEST(VyBalance, IgnoresNearZeroCommandedVelocity)
{
  const VyBalanceState state{1.0, 1.0};
  const auto next = update_vy_balance(state, 1.0e-9, 0.5, kLearningRate, kRateMin, kRateMax);
  EXPECT_EQ(next.response_rate_pos, state.response_rate_pos);
  EXPECT_EQ(next.response_rate_neg, state.response_rate_neg);
}

TEST(VyBalance, UpdatesOnlyTheMatchingSignAndMovesTowardMeasuredRate)
{
  const VyBalanceState state{1.0, 1.0};
  // vy>0, response is only 60% of commanded — pos rate should ease toward 0.6,
  // neg rate must stay untouched by a positive-direction pulse.
  const auto next = update_vy_balance(state, 0.15, 0.09, kLearningRate, kRateMin, kRateMax);
  EXPECT_NEAR(next.response_rate_pos, 0.7 * 1.0 + 0.3 * 0.6, 1e-12);
  EXPECT_EQ(next.response_rate_neg, 1.0);
}

TEST(VyBalance, ClampsExtremeRatiosToRateMinMax)
{
  const VyBalanceState state{1.0, 1.0};
  const auto strong = update_vy_balance(state, 0.10, 5.0, kLearningRate, kRateMin, kRateMax);
  EXPECT_NEAR(strong.response_rate_pos, 0.7 * 1.0 + 0.3 * kRateMax, 1e-12);
  const auto weak = update_vy_balance(state, 0.10, 0.0001, kLearningRate, kRateMin, kRateMax);
  EXPECT_NEAR(weak.response_rate_pos, 0.7 * 1.0 + 0.3 * kRateMin, 1e-12);
}

TEST(VyBalance, CeilingGainsNeverExceedOneAndWeakerSideKeepsFullGain)
{
  // Strong side (pos, rate 1.5) must be attenuated below the weak side
  // (neg, rate 0.5) — this is the actual "equalize toward the weaker side"
  // behavior the whole feature exists for.
  const VyBalanceState asymmetric{1.5, 0.5};
  const auto gains = vy_ceiling_gains(asymmetric);
  EXPECT_LE(gains.pos, 1.0);
  EXPECT_LE(gains.neg, 1.0);
  EXPECT_LT(gains.pos, gains.neg);
  EXPECT_NEAR(gains.neg, 1.0, 1e-12);         // weaker side: never throttled
  EXPECT_NEAR(gains.pos, 0.5 / 1.5, 1e-9);    // stronger side: shrunk to match

  // Never amplifies past nominal max_vy even for a very weak response rate
  // (this is the core safety property — see docstring in the .hpp).
  const VyBalanceState verySlow{0.05, 0.05};
  const auto slowGains = vy_ceiling_gains(verySlow);
  EXPECT_LE(slowGains.pos, 1.0);
  EXPECT_LE(slowGains.neg, 1.0);
}

TEST(VyBalance, SymmetricStateKeepsBothGainsAtOne)
{
  const VyBalanceState balanced{0.8, 0.8};
  const auto gains = vy_ceiling_gains(balanced);
  EXPECT_NEAR(gains.pos, 1.0, 1e-12);
  EXPECT_NEAR(gains.neg, 1.0, 1e-12);
}
