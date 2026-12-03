#include <chrono>
#include <iostream>
#include "gtest/gtest.h"
#include "g1_nav_collision/collision.hpp"
#include "pluginlib/class_loader.hpp"
#include "nav2_costmap_2d/inflation_layer.hpp"
#include "nav2_mppi_controller/critic_function.hpp"

using g1_nav_collision::Footprint;
using g1_nav_collision::footprintCollides;

Footprint rectangle()
{
  Footprint p(4);
  p[0].x = .11; p[0].y = .285;
  p[1].x = -.26; p[1].y = .285;
  p[2].x = -.26; p[2].y = -.285;
  p[3].x = .11; p[3].y = -.285;
  return p;
}

TEST(HardInflation, RemovesOuterCostsAndPreservesYellowHardAndUnknown)
{
  nav2_costmap_2d::Costmap2D map(8, 1, .05, 0, 0, 0);
  const unsigned char input[] = {0, 1, 128, 199, 200, 252, 253, 254};
  for (unsigned i = 0; i < 8; ++i) {map.setCost(i, 0, input[i]);}
  g1_nav_collision::trimSoftCosts(map, 0, 0, 8, 1, 200);
  for (unsigned i = 0; i < 4; ++i) {EXPECT_EQ(map.getCost(i, 0), 0);}
  for (unsigned i = 4; i < 8; ++i) {EXPECT_EQ(map.getCost(i, 0), input[i]);}
  map.setCost(0, 0, 255);
  g1_nav_collision::trimSoftCosts(map, -1, -1, 9, 2, 200);
  EXPECT_EQ(map.getCost(0, 0), 255);
}

TEST(FootprintSafety, DetectsObstacleAtFrontWithFreeCenter)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 0);
  unsigned mx, my;
  ASSERT_TRUE(map.worldToMap(.10, .20, mx, my));
  map.setCost(mx, my, 254);
  EXPECT_EQ(map.getCost(40, 40), 0);
  EXPECT_TRUE(footprintCollides(map, rectangle(), 0, 0, 0));
  EXPECT_FALSE(footprintCollides(map, rectangle(), -.5, 0, 0));
}

TEST(FootprintSafety, DetectsObstacleEntirelyInsidePolygon)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 0);
  unsigned mx, my;
  ASSERT_TRUE(map.worldToMap(-.15, .10, mx, my));
  map.setCost(mx, my, 254);
  EXPECT_EQ(map.getCost(40, 40), 0);
  EXPECT_TRUE(footprintCollides(map, rectangle(), 0, 0, 0));
}

TEST(FootprintSafety, ChecksRotationAndRasterBoundaryCells)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 0);
  unsigned mx, my;
  ASSERT_TRUE(map.worldToMap(.25, 0, mx, my));
  map.setCost(mx, my, 254);
  EXPECT_FALSE(footprintCollides(map, rectangle(), 0, 0, 0));
  EXPECT_TRUE(footprintCollides(map, rectangle(), 0, 0, M_PI / 2));
  map.resetMap(0, 0, 80, 80);
  ASSERT_TRUE(map.worldToMap(.10, 0, mx, my));
  map.setCost(mx, my, 254); // cell center .125 > front .11; cell still intersects
  EXPECT_TRUE(footprintCollides(map, rectangle(), 0, 0, 0));
}

TEST(FootprintSafety, DoesNotDilateOccupiedCellsPastNav2RasterAtRotatedCorner)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 0);
  Footprint body(4);
  body[0].x = .51; body[0].y = .31;
  body[1].x = -.26; body[1].y = .31;
  body[2].x = -.26; body[2].y = -.31;
  body[3].x = .51; body[3].y = -.31;
  // This cell's corner overlaps the continuous rectangle, but neither its
  // occupied representative center nor Nav2's raster perimeter is inside.
  // The previous whole-cell SAT test declared every stationary sample blocked.
  map.setCost(39, 33, 254);
  EXPECT_FALSE(footprintCollides(map, body, .013, .027, .2));
  map.setCost(40, 40, 254);
  EXPECT_TRUE(footprintCollides(map, body, .013, .027, .2));
}

TEST(FootprintSafety, SoftHaloDoesNotImmobilizeAnOtherwiseClearFootprint)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 199);
  EXPECT_FALSE(footprintCollides(map, rectangle(), 0, 0, 0));
  g1_nav_collision::trimSoftCosts(map, 0, 0, 80, 80, 200);
  EXPECT_FALSE(footprintCollides(map, rectangle(), 0, 0, 0));
  EXPECT_EQ(map.getCost(40, 40), 0);
}

TEST(FootprintSafety, RejectsUnknownOutOfBoundsAndInvalidGeometry)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 255);
  EXPECT_TRUE(footprintCollides(map, rectangle(), 0, 0, 0));
  EXPECT_FALSE(footprintCollides(map, rectangle(), 0, 0, 0, true));
  EXPECT_TRUE(footprintCollides(map, rectangle(), 1.95, 0, 0, true));
  EXPECT_TRUE(footprintCollides(map, {}, 0, 0, 0));
  EXPECT_TRUE(footprintCollides(map, rectangle(), NAN, 0, 0));
}

TEST(FootprintSafety, MeasuresDefaultMppiBatch)
{
  nav2_costmap_2d::Costmap2D map(80, 80, .05, -2, -2, 0);
  const auto body = rectangle();
  const auto start = std::chrono::steady_clock::now();
  unsigned collisions = 0;
  for (unsigned i = 0; i < 20000; ++i) {
    collisions += footprintCollides(map, body, .001 * (i % 500), 0, .001 * (i % 1000));
  }
  EXPECT_EQ(collisions, 0u);
  std::cout << "20000 full footprint poses: " <<
    std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count() <<
    " ms\n";
}

TEST(Plugins, RealInflationDropsHaloAndDisablesSmacShortcut)
{
  rclcpp::init(0, nullptr);
  {
    auto node = std::make_shared<nav2_util::LifecycleNode>("hard_inflation_test");
    tf2_ros::Buffer tf(node->get_clock());
    nav2_costmap_2d::LayeredCostmap layered("map", false, false);
    layered.resizeMap(80, 80, .05, -2, -2);
    pluginlib::ClassLoader<nav2_costmap_2d::Layer> loader("nav2_costmap_2d", "nav2_costmap_2d::Layer");
    auto layer = loader.createSharedInstance("g1_nav_collision::HardInflationLayer");
    layer->initialize(&layered, "inflation_layer", &tf, node,
      node->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive));
    layered.getPlugins()->push_back(layer);
    layered.setFootprint(rectangle());
    EXPECT_EQ(std::dynamic_pointer_cast<nav2_costmap_2d::InflationLayer>(layer), nullptr);
    auto & map = *layered.getCostmap();
    map.setCost(40, 40, 254);
    double x0 = -2, y0 = -2, x1 = 2, y1 = 2;
    layer->updateBounds(0, 0, 0, &x0, &y0, &x1, &y1);
    layer->updateCosts(map, 0, 0, 80, 80);
    unsigned high = 0, low = 0;
    for (unsigned y = 0; y < 80; ++y) {
      for (unsigned x = 0; x < 80; ++x) {
        const auto c = map.getCost(x, y);
        high += c >= 200 && c <= 253;
        low += c > 0 && c < 200;
      }
    }
    EXPECT_EQ(map.getCost(40, 40), 254);
    EXPECT_GT(high, 0u);
    EXPECT_EQ(low, 0u);
    EXPECT_TRUE(node->set_parameter(rclcpp::Parameter("inflation_layer.enabled", false)).successful);
    map.resetMap(0, 0, 80, 80);
    map.setCost(40, 40, 254);
    layer->reset();
    EXPECT_TRUE(layer->isCurrent());
    layer->updateBounds(0, 0, 0, &x0, &y0, &x1, &y1);
    layer->updateCosts(map, 0, 0, 80, 80);
    EXPECT_TRUE(layer->isCurrent());
    EXPECT_TRUE(layered.isCurrent());
    EXPECT_EQ(map.getCost(40, 40), 254);
    for (unsigned y = 0; y < 80; ++y) {
      for (unsigned x = 0; x < 80; ++x) {
        const auto cost = map.getCost(x, y);
        EXPECT_FALSE(cost > 0 && cost < 254);
      }
    }
    pluginlib::ClassLoader<mppi::critics::CriticFunction> critics(
      "nav2_mppi_controller", "mppi::critics::CriticFunction");
    EXPECT_NE(critics.createSharedInstance("mppi::critics::FootprintSafetyCritic"), nullptr);
    // Exercise the actual loaded critic, not only its geometric helper.
    auto costmap_ros = std::make_shared<nav2_costmap_2d::Costmap2DROS>("critic_test_costmap");
    costmap_ros->set_parameter(rclcpp::Parameter("plugins", std::vector<std::string>{}));
    costmap_ros->configure();
    costmap_ros->getLayeredCostmap()->resizeMap(80, 80, .05, -2, -2);
    costmap_ros->setRobotFootprint(rectangle());
    auto & critic_map = *costmap_ros->getCostmap();
    unsigned mx, my;
    ASSERT_TRUE(critic_map.worldToMap(.10, .20, mx, my));
    critic_map.setCost(mx, my, 254);
    mppi::ParametersHandler params(node);
    auto critic = critics.createSharedInstance("mppi::critics::FootprintSafetyCritic");
    critic->on_configure(node, "FollowPath", "FollowPath.FootprintSafetyCritic", costmap_ros, &params);
    mppi::models::State state;
    mppi::models::Trajectories trajectories; trajectories.reset(2, 1);
    trajectories.x(1, 0) = -.6;
    mppi::models::Path path; path.reset(1); path.x(0) = 1;
    xt::xtensor<float, 1> scores = xt::zeros<float>({2});
    float dt = .1;
    mppi::CriticData data{state, trajectories, path, scores, dt, false,
      nullptr, nullptr, std::nullopt, std::nullopt};
    critic->score(data);
    EXPECT_GT(scores(0), scores(1));
    EXPECT_FALSE(data.fail_flag);
    trajectories.x(1, 0) = 0;
    critic->score(data);
    EXPECT_TRUE(data.fail_flag);
    critic.reset();
    costmap_ros->cleanup();
    costmap_ros.reset();
    layered.getPlugins()->clear();
    layer.reset();
  }
  rclcpp::shutdown();
}

TEST(Plugins, ZeroRadiusRemainsCurrentAfterCostmapRefresh)
{
  rclcpp::init(0, nullptr);
  {
    auto node = std::make_shared<nav2_util::LifecycleNode>("zero_radius_refresh_test");
    tf2_ros::Buffer tf(node->get_clock());
    nav2_costmap_2d::LayeredCostmap layered("map", false, false);
    layered.resizeMap(80, 80, .05, -2, -2);
    pluginlib::ClassLoader<nav2_costmap_2d::Layer> loader(
      "nav2_costmap_2d", "nav2_costmap_2d::Layer");
    auto layer = loader.createSharedInstance("g1_nav_collision::HardInflationLayer");
    layer->initialize(&layered, "inflation_layer", &tf, node,
      node->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive));
    layered.getPlugins()->push_back(layer);
    layered.setFootprint(rectangle());
    EXPECT_TRUE(node->set_parameter(
      rclcpp::Parameter("inflation_layer.inflation_radius", 0.0)).successful);
    auto & map = *layered.getCostmap();
    for (int refresh = 0; refresh < 2; ++refresh) {
      map.resetMap(0, 0, 80, 80);
      map.setCost(40, 40, 254);
      layer->reset();
      double x0 = -2, y0 = -2, x1 = 2, y1 = 2;
      layer->updateBounds(0, 0, 0, &x0, &y0, &x1, &y1);
      layer->updateCosts(map, 0, 0, 80, 80);
      EXPECT_TRUE(layer->isCurrent());
      EXPECT_TRUE(layered.isCurrent());
      EXPECT_EQ(map.getCost(40, 40), 254);
      EXPECT_TRUE(footprintCollides(map, rectangle(), 0, 0, 0));
    }
    layered.getPlugins()->clear();
    layer.reset();
  }
  rclcpp::shutdown();
}
