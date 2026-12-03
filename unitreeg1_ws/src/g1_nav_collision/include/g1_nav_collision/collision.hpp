#pragma once

#include <algorithm>
#include <cmath>
#include <limits>
#include <vector>
#include "nav2_costmap_2d/costmap_2d.hpp"
#include "nav2_costmap_2d/cost_values.hpp"
#include "nav2_util/line_iterator.hpp"
#include "geometry_msgs/msg/point.hpp"

namespace g1_nav_collision
{
using Footprint = std::vector<geometry_msgs::msg::Point>;

inline void trimSoftCosts(nav2_costmap_2d::Costmap2D & map, int x0, int y0,
  int x1, int y1, unsigned char minimum)
{
  for (int y = std::max(0, y0); y < std::min(y1, int(map.getSizeInCellsY())); ++y) {
    for (int x = std::max(0, x0); x < std::min(x1, int(map.getSizeInCellsX())); ++x) {
      const auto cost = map.getCost(x, y);
      if (cost > 0 && cost < minimum) {map.setCost(x, y, 0);}
    }
  }
}

inline bool pointInsideFootprint(const Footprint & polygon, double x, double y)
{
  bool inside = false;
  for (size_t i = 0; i < polygon.size(); ++i) {
    const auto & a = polygon[i]; const auto & b = polygon[(i + 1) % polygon.size()];
    if ((a.y > y) != (b.y > y) &&
      x < (b.x - a.x) * (y - a.y) / (b.y - a.y) + a.x) {inside = !inside;}
  }
  return inside;
}

inline bool footprintCollides(const nav2_costmap_2d::Costmap2D & map,
  const Footprint & body, double x, double y, double yaw, bool allow_unknown = false)
{
  if (body.size() < 3 || !std::isfinite(x) || !std::isfinite(y) || !std::isfinite(yaw)) {
    return true;
  }
  Footprint world; world.reserve(body.size());
  double xmin = std::numeric_limits<double>::infinity(), ymin = xmin;
  double xmax = -xmin, ymax = -xmin;
  const double c = std::cos(yaw), s = std::sin(yaw);
  for (const auto & p : body) {
    geometry_msgs::msg::Point q;
    q.x = x + c * p.x - s * p.y; q.y = y + s * p.x + c * p.y;
    if (!std::isfinite(q.x) || !std::isfinite(q.y)) {return true;}
    xmin = std::min(xmin, q.x); xmax = std::max(xmax, q.x);
    ymin = std::min(ymin, q.y); ymax = std::max(ymax, q.y);
    world.push_back(q);
  }
  const double resolution = map.getResolution();
  const double ox = map.getOriginX(), oy = map.getOriginY();
  if (xmin < ox || ymin < oy || xmax >= ox + map.getSizeInCellsX() * resolution ||
    ymax >= oy + map.getSizeInCellsY() * resolution) {return true;}
  // Include the cell just outside an exactly aligned boundary: contact counts.
  const int ix0 = std::max(0, int(std::floor((xmin - ox - 1e-9) / resolution)));
  const int iy0 = std::max(0, int(std::floor((ymin - oy - 1e-9) / resolution)));
  const int ix1 = int(std::floor((xmax - ox) / resolution));
  const int iy1 = int(std::floor((ymax - oy) / resolution));
  bool blocked_cell_in_bounds = false;
  auto blocked = [&](unsigned char cost) {
      return cost == nav2_costmap_2d::LETHAL_OBSTACLE ||
             (cost == nav2_costmap_2d::NO_INFORMATION && !allow_unknown);
    };
  for (int iy = iy0; iy <= iy1; ++iy) {
    for (int ix = ix0; ix <= ix1; ++ix) {
      if (!blocked(map.getCost(ix, iy))) {continue;}
      blocked_cell_in_bounds = true;
      // Check enclosed obstacles too; the standard perimeter-only checker
      // can miss a small obstacle entirely inside a free-center footprint.
      if (pointInsideFootprint(world, ox + (ix + .5) * resolution,
        oy + (iy + .5) * resolution)) {
        return true;
      }
    }
  }
  if (!blocked_cell_in_bounds) {return false;}
  // Match Nav2's own perimeter rasterization. Treating the WHOLE area of
  // every occupied cell as an additional obstacle dilation falsely rejected
  // corners which the global planner and its footprint checker accepted.
  // This runs even when the robot's center cell is free.
  for (size_t i = 0; i < world.size(); ++i) {
    const auto & a = world[i]; const auto & b = world[(i + 1) % world.size()];
    unsigned ax, ay, bx, by;
    if (!map.worldToMap(a.x, a.y, ax, ay) || !map.worldToMap(b.x, b.y, bx, by)) {
      return true;
    }
    for (nav2_util::LineIterator line(ax, ay, bx, by); line.isValid(); line.advance()) {
      if (blocked(map.getCost(line.getX(), line.getY()))) {return true;}
    }
  }
  return false;
}
}  // namespace g1_nav_collision
