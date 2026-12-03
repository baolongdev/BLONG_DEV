#include <stdexcept>
#include "g1_nav_collision/collision.hpp"
#include "nav2_costmap_2d/inflation_layer.hpp"
#include "nav2_mppi_controller/critic_function.hpp"
#include "nav2_mppi_controller/tools/utils.hpp"
#include "pluginlib/class_list_macros.hpp"

namespace g1_nav_collision
{
// Composition, deliberately not inheritance from InflationLayer: Smac's
// inflation-based shortcut is invalid after truncating its cost field. Smac
// sees no standard inflation plugin and falls back to footprint checking.
class HardInflationLayer : public nav2_costmap_2d::Layer
{
public:
  void onInitialize() override
  {
    declareParameter("minimum_cost", rclcpp::ParameterValue(200));
    const auto node = node_.lock();
    const auto value = node->get_parameter(name_ + ".minimum_cost").as_int();
    if (value < 1 || value > 253) {throw std::runtime_error("minimum_cost must be 1..253");}
    minimum_ = static_cast<unsigned char>(value);
    inner_.initialize(layered_costmap_, name_, tf_, node_, callback_group_);
    enabled_ = true; current_ = true;
  }
  void updateBounds(double x, double y, double yaw, double * x0, double * y0,
    double * x1, double * y1) override
  {inner_.updateBounds(x, y, yaw, x0, y0, x1, y1);}
  void updateCosts(nav2_costmap_2d::Costmap2D & map, int x0, int y0, int x1, int y1) override
  {
    inner_.updateCosts(map, x0, y0, x1, y1);
    trimSoftCosts(map, x0, y0, x1, y1, minimum_);
    // Humble returns before restoring current_ when disabled OR when the
    // inflation radius is zero. After footprint/profile map refreshes this
    // otherwise makes the planner wait forever despite fresh obstacle data.
    current_ = bypassesInflation() || inner_.isCurrent();
  }
  void matchSize() override {inner_.matchSize();}
  void onFootprintChanged() override
  {static_cast<nav2_costmap_2d::Layer &>(inner_).onFootprintChanged();}
  void reset() override {inner_.reset(); current_ = bypassesInflation();}
  bool isClearable() override {return false;}
  void activate() override {inner_.activate();}
  void deactivate() override {inner_.deactivate();}
private:
  bool bypassesInflation() const
  {
    if (!inner_.isEnabled()) {return true;}
    const auto node = node_.lock();
    return node && node->get_parameter(name_ + ".inflation_radius").as_double() == 0.0;
  }
  nav2_costmap_2d::InflationLayer inner_;
  unsigned char minimum_{200};
};
}  // namespace g1_nav_collision

namespace mppi::critics
{
class FootprintSafetyCritic : public CriticFunction
{
public:
  void initialize() override
  {
    // Preserve the existing CostCritic parameter API used by dashboard helpers.
    // This replaces that critic instead of adding duplicate obstacle penalties.
    auto get = parameters_handler_->getParamGetter(parent_name_ + ".CostCritic");
    get(collision_cost_, "collision_cost", 16000000.0f);
    get(critical_cost_, "critical_cost", 4800.0f);
    get(weight_, "cost_weight", 0.25f);
    get(near_goal_distance_, "near_goal_distance", 0.5f);
    get(power_, "cost_power", 1);
    if (!enabled_ || !validSettings()) {
      throw std::runtime_error("FootprintSafetyCritic requires positive, finite obstacle penalties");
    }
    RCLCPP_INFO(logger_, "Full footprint checks enabled, including free-center poses");
  }
  void score(CriticData & data) override
  {
    // No cost-at-center shortcut: an obstacle can intersect a foot or lie
    // entirely inside the polygon even when the center cell is free.
    const auto & footprint = costmap_ros_->getRobotFootprint();
    const bool allow_unknown = costmap_ros_->getLayeredCostmap()->isTrackingUnknown();
    if (!validSettings() || data.trajectories.x.shape(1) == 0) {
      data.fail_flag = true; return;
    }
    const bool near_goal = utils::withinPositionGoalTolerance(
      near_goal_distance_, data.state.pose.pose, data.path);
    bool all_collide = data.costs.shape(0) > 0;
    size_t first_collision_step = 0;
    float first_collision_x = 0, first_collision_y = 0, first_collision_yaw = 0;
    for (size_t i = 0; i < data.costs.shape(0); ++i) {
      bool collision = false;
      float raw_cost = 0;
      for (size_t j = 0; j < data.trajectories.x.shape(1); ++j) {
        if (g1_nav_collision::footprintCollides(*costmap_, footprint,
            data.trajectories.x(i, j), data.trajectories.y(i, j),
            data.trajectories.yaws(i, j), allow_unknown)) {
          if (i == 0) {
            first_collision_step = j;
            first_collision_x = data.trajectories.x(i, j);
            first_collision_y = data.trajectories.y(i, j);
            first_collision_yaw = data.trajectories.yaws(i, j);
          }
          collision = true; break;
        }
        unsigned mx, my;
        if (!costmap_->worldToMap(data.trajectories.x(i, j), data.trajectories.y(i, j), mx, my)) {
          collision = true; break;
        }
        const auto center = costmap_->getCost(mx, my);
        if (center == nav2_costmap_2d::INSCRIBED_INFLATED_OBSTACLE) {
          raw_cost += critical_cost_;
        } else if (center > 0 && center < 253 && !near_goal) {
          raw_cost += center;
        }
      }
      if (collision) {raw_cost = collision_cost_;} else {all_collide = false;}
      data.costs(i) += std::pow(weight_ * raw_cost /
        (254.0f * data.trajectories.x.shape(1)), power_);
    }
    if (all_collide) {
      RCLCPP_WARN(logger_,
        "All footprint trajectories blocked: pose=(%.3f,%.3f) first=(%.3f,%.3f,%.3f) step=%zu stationary_blocked=%d",
        data.state.pose.pose.position.x, data.state.pose.pose.position.y,
        first_collision_x, first_collision_y, first_collision_yaw, first_collision_step,
        g1_nav_collision::footprintCollides(*costmap_, footprint,
          data.state.pose.pose.position.x, data.state.pose.pose.position.y,
          tf2::getYaw(data.state.pose.pose.orientation), allow_unknown));
    }
    data.fail_flag = data.fail_flag || all_collide;
  }
private:
  bool validSettings() const
  {
    return std::isfinite(collision_cost_) && collision_cost_ > 0 &&
           std::isfinite(critical_cost_) && critical_cost_ > 0 &&
           std::isfinite(weight_) && weight_ > 0 && power_ > 0;
  }
  float collision_cost_{16000000.0f}, critical_cost_{4800.0f}, weight_{0.25f};
  float near_goal_distance_{0.5f};
  unsigned power_{1};
};
}  // namespace mppi::critics

PLUGINLIB_EXPORT_CLASS(g1_nav_collision::HardInflationLayer, nav2_costmap_2d::Layer)
PLUGINLIB_EXPORT_CLASS(mppi::critics::FootprintSafetyCritic, mppi::critics::CriticFunction)
