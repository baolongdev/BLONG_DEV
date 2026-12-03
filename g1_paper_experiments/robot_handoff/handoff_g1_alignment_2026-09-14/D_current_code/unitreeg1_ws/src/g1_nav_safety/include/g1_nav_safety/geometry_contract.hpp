#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <utility>
#include <vector>

namespace g1_nav_safety
{
struct PolygonFootprintV1
{
  static constexpr const char * version = "polygon_footprint_v1";
  static constexpr std::size_t min_vertices = 3U;
  static constexpr std::size_t max_vertices = 16U;
  static constexpr double min_area_m2 = 0.01;
  static constexpr double max_vertex_radius_m = 1.0;

  using Point = std::pair<double, double>;

  static double signed_area(const std::vector<Point> & polygon)
  {
    double twice_area = 0.0;
    for (std::size_t i = 0; i < polygon.size(); ++i) {
      const auto & a = polygon[i];
      const auto & b = polygon[(i + 1U) % polygon.size()];
      twice_area += a.first * b.second - b.first * a.second;
    }
    return 0.5 * twice_area;
  }

  static bool valid(const std::vector<Point> & polygon)
  {
    if (polygon.size() < min_vertices || polygon.size() > max_vertices) {
      return false;
    }
    for (const auto & point : polygon) {
      if (!std::isfinite(point.first) || !std::isfinite(point.second) ||
        std::hypot(point.first, point.second) > max_vertex_radius_m)
      {
        return false;
      }
    }
    return std::abs(signed_area(polygon)) >= min_area_m2;
  }

  static double segment_distance_squared(
    double x, double y, const Point & a, const Point & b)
  {
    const double dx = b.first - a.first;
    const double dy = b.second - a.second;
    const double length_squared = dx * dx + dy * dy;
    if (length_squared <= 1.0e-18) {
      const double ex = x - a.first;
      const double ey = y - a.second;
      return ex * ex + ey * ey;
    }
    const double projection = std::clamp(
      ((x - a.first) * dx + (y - a.second) * dy) / length_squared, 0.0, 1.0);
    const double ex = x - (a.first + projection * dx);
    const double ey = y - (a.second + projection * dy);
    return ex * ex + ey * ey;
  }

  static bool contains(
    double x, double y, const std::vector<Point> & polygon, double padding_m = 0.0)
  {
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(padding_m) ||
      padding_m < 0.0 || !valid(polygon))
    {
      return false;
    }
    const double padding_squared = padding_m * padding_m;
    bool inside = false;
    for (std::size_t i = 0, j = polygon.size() - 1U; i < polygon.size(); j = i++) {
      const auto & a = polygon[j];
      const auto & b = polygon[i];
      if (segment_distance_squared(x, y, a, b) <= padding_squared + 1.0e-18) {
        return true;
      }
      const bool crosses = ((a.second > y) != (b.second > y)) &&
        (x < (b.first - a.first) * (y - a.second) /
        (b.second - a.second) + a.first);
      if (crosses) {
        inside = !inside;
      }
    }
    return inside;
  }
};

struct BareLocomotionV1
{
  static constexpr const char * version = "bare_locomotion_v1";
  static constexpr double forward_self_mask_radius_m = 0.40;
  static constexpr double rear_self_mask_radius_m = 0.20;
  static constexpr double self_mask_radius_m = forward_self_mask_radius_m;
  static constexpr double footprint_radius_m = 0.20;

  static bool is_self_return(double x, double y)
  {
    if (!std::isfinite(x) || !std::isfinite(y)) {
      return false;
    }
    const double radius_squared = x * x + y * y;
    const double radius = x >= 0.0 ?
      forward_self_mask_radius_m : rear_self_mask_radius_m;
    return radius_squared <= radius * radius;
  }

  static bool protective_radius_is_valid(double radius)
  {
    return std::isfinite(radius) && radius > self_mask_radius_m;
  }
};

struct CarryingBoxV1
{
  static constexpr const char * version = "carrying_box_v1";
  static constexpr double core_self_mask_radius_m = 0.25;
  static constexpr double footprint_radius_m = 0.20;

  // Measured in base_footprint from 35 stationary Mid-360 scans, with
  // approximately 2-3 cm padding around the persistent payload returns.
  static constexpr double box_min_x_m = -0.09;
  static constexpr double box_max_x_m = 0.37;
  static constexpr double box_min_y_m = -0.21;
  static constexpr double box_max_y_m = 0.21;
  static constexpr double box_min_z_m = 0.95;
  static constexpr double box_max_z_m = 1.21;

  static bool is_self_return(double x, double y, double z)
  {
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z)) {
      return false;
    }
    const bool in_core = x * x + y * y <=
      core_self_mask_radius_m * core_self_mask_radius_m;
    const bool in_payload =
      x >= box_min_x_m && x <= box_max_x_m &&
      y >= box_min_y_m && y <= box_max_y_m &&
      z >= box_min_z_m && z <= box_max_z_m;
    return in_core || in_payload;
  }
};

struct ForwardSectorV1
{
  static constexpr const char * version = "forward_sector_v1";
  static constexpr double min_radius_m = 0.0;
  static constexpr double max_radius_m = 0.50;
  static constexpr double min_azimuth_rad = -1.5707963267948966;
  static constexpr double max_azimuth_rad = 1.5707963267948966;
  static constexpr double footprint_radius_m = 0.30;
  static constexpr double two_pi = 6.283185307179586;

  static double positive_angle(double angle)
  {
    angle = std::fmod(angle, two_pi);
    return angle < 0.0 ? angle + two_pi : angle;
  }

  static bool valid_parameters(
    double min_radius, double max_radius,
    double min_azimuth, double max_azimuth)
  {
    if (!std::isfinite(min_radius) || !std::isfinite(max_radius) ||
      !std::isfinite(min_azimuth) || !std::isfinite(max_azimuth) ||
      min_radius < 0.0 || max_radius <= min_radius)
    {
      return false;
    }
    const double span = max_azimuth - min_azimuth;
    return std::abs(span) > 1.0e-12 && std::abs(span) <= two_pi;
  }

  static bool is_self_return(
    double x, double y, double z,
    double min_radius = min_radius_m,
    double max_radius = max_radius_m,
    double min_azimuth = min_azimuth_rad,
    double max_azimuth = max_azimuth_rad)
  {
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z) ||
      !valid_parameters(min_radius, max_radius, min_azimuth, max_azimuth))
    {
      return false;
    }
    const double radius_squared = x * x + y * y;
    if (radius_squared < min_radius * min_radius ||
      radius_squared > max_radius * max_radius)
    {
      return false;
    }
    const double configured_span = max_azimuth - min_azimuth;
    if (std::abs(configured_span) >= two_pi - 1.0e-12) {
      return true;
    }
    const double span = positive_angle(configured_span);
    const double relative = positive_angle(std::atan2(y, x) - min_azimuth);
    return relative <= span + 1.0e-12;
  }
};

}  // namespace g1_nav_safety
