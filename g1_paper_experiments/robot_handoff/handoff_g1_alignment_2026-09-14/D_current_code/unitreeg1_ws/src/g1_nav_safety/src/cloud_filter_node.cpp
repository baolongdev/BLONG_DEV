#include "g1_nav_safety/health.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <memory>
#include <mutex>
#include <string>
#include <utility>
#include <vector>

#include <geometry_msgs/msg/polygon.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/point_cloud2.hpp>
#include <sensor_msgs/msg/point_field.hpp>
#include <tf2/LinearMath/Matrix3x3.h>
#include <tf2/LinearMath/Quaternion.h>
#include <tf2/LinearMath/Vector3.h>
#include <tf2/time.hpp>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>

namespace
{
using PointCloud2 = sensor_msgs::msg::PointCloud2;
using PointField = sensor_msgs::msg::PointField;

struct FieldOffsets
{
  uint32_t x;
  uint32_t y;
  uint32_t z;
};

float read_float(const std::vector<uint8_t> & data, std::size_t offset)
{
  float value = 0.0F;
  std::memcpy(&value, data.data() + offset, sizeof(float));
  return value;
}

void write_float(std::vector<uint8_t> & data, std::size_t offset, float value)
{
  std::memcpy(data.data() + offset, &value, sizeof(float));
}

void find_field(const PointCloud2 & cloud, const std::string & name, uint32_t * offset)
{
  for (const auto & field : cloud.fields) {
    if (field.name == name) {
      if (field.datatype != PointField::FLOAT32 || field.count != 1U) {
        throw std::runtime_error("PointCloud2 field " + name + " is not float32");
      }
      *offset = field.offset;
      return;
    }
  }
  throw std::runtime_error("PointCloud2 lacks " + name + " field");
}
}  // namespace

class CloudFilterNode final : public rclcpp::Node
{
public:
  explicit CloudFilterNode(const rclcpp::NodeOptions & options = rclcpp::NodeOptions())
  : Node("g1_cloud_filter", options)
  {
    declare_parameter("raw_cloud_topic", "/utlidar/cloud_livox_mid360");
    declare_parameter("normalized_cloud_topic", "/g1/safety/livox_points");
    declare_parameter("health_topic", "/g1/safety/status");
    declare_parameter("base_frame", "base_footprint");
    declare_parameter("sensor_frame", "livox_frame");
    declare_parameter("cloud_timeout_s", 0.25);
    declare_parameter("required_cloud_samples", 5);
    declare_parameter("max_clock_jitter_s", 0.10);
    declare_parameter("min_sensor_range", 0.10);
    declare_parameter("footprint_topic", "/local_costmap/footprint");
    declare_parameter<std::vector<double>>(
      "self_mask_footprint", {0.25, 0.275, -0.25, 0.275, -0.25, -0.275, 0.25, -0.275});
    declare_parameter("self_mask_padding_m", 0.01);
    declare_parameter("health_rate_hz", 20.0);

    raw_cloud_topic_ = get_parameter("raw_cloud_topic").as_string();
    normalized_cloud_topic_ = get_parameter("normalized_cloud_topic").as_string();
    base_frame_ = get_parameter("base_frame").as_string();
    sensor_frame_ = get_parameter("sensor_frame").as_string();
    cloud_timeout_s_ = get_parameter("cloud_timeout_s").as_double();
    min_sensor_range_ = get_parameter("min_sensor_range").as_double();
    footprint_topic_ = get_parameter("footprint_topic").as_string();
    self_mask_padding_m_ = get_parameter("self_mask_padding_m").as_double();
    const auto footprint_values = get_parameter("self_mask_footprint").as_double_array();
    if (footprint_values.size() % 2U != 0U) {
      throw std::invalid_argument("self_mask_footprint must contain x/y pairs");
    }
    for (std::size_t i = 0; i < footprint_values.size(); i += 2U) {
      self_mask_footprint_.emplace_back(footprint_values[i], footprint_values[i + 1U]);
    }
    const auto required_samples = get_parameter("required_cloud_samples").as_int();
    const auto max_jitter = get_parameter("max_clock_jitter_s").as_double();
    const auto health_rate = get_parameter("health_rate_hz").as_double();
    if (cloud_timeout_s_ <= 0.0 || health_rate <= 0.0 ||
      !std::isfinite(self_mask_padding_m_) || self_mask_padding_m_ < 0.0 ||
      !g1_nav_safety::PolygonFootprintV1::valid(self_mask_footprint_))
    {
      throw std::invalid_argument(
              "cloud timing or polygon self-mask parameters are invalid");
    }
    clock_offsets_ = std::make_unique<g1_nav_safety::ClockOffsetWindow>(
      static_cast<std::size_t>(required_samples), max_jitter);

    cloud_publisher_ = create_publisher<PointCloud2>(
      normalized_cloud_topic_, rclcpp::SensorDataQoS());
    health_publisher_ = create_publisher<g1_nav_interfaces::msg::SafetyStatus>(
      get_parameter("health_topic").as_string(), g1_nav_safety::health_qos());
    cloud_subscription_ = create_subscription<PointCloud2>(
      raw_cloud_topic_, rclcpp::SensorDataQoS(),
      std::bind(&CloudFilterNode::on_cloud, this, std::placeholders::_1));
    footprint_subscription_ = create_subscription<geometry_msgs::msg::Polygon>(
      footprint_topic_, rclcpp::QoS(1).reliable().durability_volatile(),
      std::bind(&CloudFilterNode::on_footprint, this, std::placeholders::_1));
    tf_buffer_ = std::make_unique<tf2_ros::Buffer>(get_clock());
    tf_listener_ = std::make_shared<tf2_ros::TransformListener>(*tf_buffer_);
    health_timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / health_rate)),
      std::bind(&CloudFilterNode::publish_health, this));
    RCLCPP_INFO(
      get_logger(),
      "polygon self mask in %s: %zu vertices, %.3f m padding; updates from %s",
      base_frame_.c_str(), self_mask_footprint_.size(), self_mask_padding_m_,
      footprint_topic_.c_str());
    publish_health();
  }

private:
  void on_footprint(const geometry_msgs::msg::Polygon::SharedPtr message)
  {
    std::vector<g1_nav_safety::PolygonFootprintV1::Point> candidate;
    candidate.reserve(message->points.size());
    for (const auto & point : message->points) {
      candidate.emplace_back(point.x, point.y);
    }
    if (!g1_nav_safety::PolygonFootprintV1::valid(candidate)) {
      RCLCPP_WARN(get_logger(), "rejected invalid dynamic footprint with %zu vertices",
        candidate.size());
      return;
    }
    {
      std::lock_guard<std::mutex> lock(footprint_mutex_);
      self_mask_footprint_ = std::move(candidate);
    }
    RCLCPP_INFO(get_logger(), "accepted dynamic footprint with %zu vertices",
      message->points.size());
  }

  void on_cloud(const PointCloud2::SharedPtr message)
  {
    const auto receipt = std::chrono::steady_clock::now();
    try {
      if (message->header.frame_id != sensor_frame_) {
        set_fault(g1_nav_safety::kBadFrame,
          "unexpected cloud frame " + message->header.frame_id);
        return;
      }
      const double offset = get_clock()->now().seconds() -
        rclcpp::Time(message->header.stamp).seconds();
      if (!clock_offsets_->add(offset)) {
        set_fault(g1_nav_safety::kClockUnstable, "LiDAR clock offset is not stable");
        return;
      }
      PointCloud2 filtered = filter_cloud(*message);
      const int64_t nanoseconds = get_clock()->now().nanoseconds();
      filtered.header.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
      filtered.header.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
      cloud_publisher_->publish(filtered);
      last_valid_cloud_ = receipt;
      fault_code_ = g1_nav_safety::kHealthy;
      fault_reason_ = "healthy";
    } catch (const std::exception & error) {
      set_fault(g1_nav_safety::kMalformed, std::string("cloud filter failed: ") + error.what());
    }
  }

  PointCloud2 filter_cloud(const PointCloud2 & input)
  {
    if (input.is_bigendian || input.point_step < sizeof(float) * 3U) {
      throw std::runtime_error("unsupported PointCloud2 byte order or point size");
    }
    if (input.width == 0U || input.height == 0U || input.row_step == 0U) {
      throw std::runtime_error("PointCloud2 has empty or invalid dimensions");
    }
    FieldOffsets offsets{};
    find_field(input, "x", &offsets.x);
    find_field(input, "y", &offsets.y);
    find_field(input, "z", &offsets.z);
    if (offsets.x + sizeof(float) > input.point_step ||
      offsets.y + sizeof(float) > input.point_step ||
      offsets.z + sizeof(float) > input.point_step)
    {
      throw std::runtime_error("PointCloud2 field extends beyond point_step");
    }
    geometry_msgs::msg::TransformStamped transform;
    try {
      transform = tf_buffer_->lookupTransform(base_frame_, sensor_frame_, tf2::TimePointZero);
    } catch (const std::exception & error) {
      set_fault(g1_nav_safety::kTransformUnavailable, std::string("LiDAR TF unavailable: ") + error.what());
      throw;
    }
    const auto & t = transform.transform.translation;
    const auto & qmsg = transform.transform.rotation;
    if (!std::isfinite(t.x) || !std::isfinite(t.y) || !std::isfinite(t.z)) {
      throw std::runtime_error("LiDAR TF translation is invalid");
    }
    tf2::Quaternion quaternion(qmsg.x, qmsg.y, qmsg.z, qmsg.w);
    if (!std::isfinite(quaternion.length2()) || quaternion.length2() < 1.0e-12) {
      throw std::runtime_error("LiDAR TF quaternion is invalid");
    }
    quaternion.normalize();
    const tf2::Matrix3x3 rotation(quaternion);
    const tf2::Vector3 translation(t.x, t.y, t.z);
    std::vector<g1_nav_safety::PolygonFootprintV1::Point> footprint;
    {
      std::lock_guard<std::mutex> lock(footprint_mutex_);
      footprint = self_mask_footprint_;
    }

    PointCloud2 output = input;
    output.data.clear();
    const std::size_t count = static_cast<std::size_t>(input.width) * input.height;
    output.data.reserve(count * input.point_step);
    for (std::size_t index = 0; index < count; ++index) {
      const std::size_t row = index / input.width;
      const std::size_t column = index % input.width;
      const std::size_t base = row * input.row_step + column * input.point_step;
      if (base + input.point_step > input.data.size()) {
        throw std::runtime_error("PointCloud2 data is shorter than its metadata");
      }
      const float x = read_float(input.data, base + offsets.x);
      const float y = read_float(input.data, base + offsets.y);
      const float z = read_float(input.data, base + offsets.z);
      if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z)) {
        continue;
      }
      const double range = std::hypot(std::hypot(x, y), z);
      if (range < min_sensor_range_) {
        continue;
      }
      const tf2::Vector3 point = rotation * tf2::Vector3(x, y, z) + translation;
      const bool self_return = g1_nav_safety::PolygonFootprintV1::contains(
        point.x(), point.y(), footprint, self_mask_padding_m_);
      if (!self_return) {
        const std::size_t output_base = output.data.size();
        output.data.insert(output.data.end(), input.data.begin() + base,
          input.data.begin() + base + input.point_step);
        write_float(output.data, output_base + offsets.x, static_cast<float>(point.x()));
        write_float(output.data, output_base + offsets.y, static_cast<float>(point.y()));
        write_float(output.data, output_base + offsets.z, static_cast<float>(point.z()));
      }
    }
    output.header.frame_id = base_frame_;
    output.height = 1;
    output.width = static_cast<uint32_t>(output.data.size() / input.point_step);
    output.row_step = output.width * output.point_step;
    output.is_dense = true;
    return output;
  }

  void set_fault(uint16_t code, const std::string & reason)
  {
    fault_code_ = code;
    fault_reason_ = reason;
  }

  void publish_health()
  {
    bool ready = false;
    uint16_t code = fault_code_;
    std::string reason = fault_reason_;
    if (last_valid_cloud_) {
      const double age = g1_nav_safety::age_seconds(
        *last_valid_cloud_, std::chrono::steady_clock::now());
      if (age > cloud_timeout_s_) {
        ready = false;
        code = g1_nav_safety::kStale;
        reason = "LiDAR receive age is " + std::to_string(age) + "s";
      } else {
        ready = clock_offsets_->healthy();
        if (!ready) {
          code = g1_nav_safety::kClockUnstable;
          reason = "LiDAR clock offset is not stable";
        } else {
          code = g1_nav_safety::kHealthy;
          reason = "healthy";
        }
      }
    }
    health_publisher_->publish(g1_nav_safety::make_status(
      this, "cloud_filter", ready, code, reason));
  }

  std::string raw_cloud_topic_;
  std::string normalized_cloud_topic_;
  std::string base_frame_;
  std::string sensor_frame_;
  std::string footprint_topic_;
  double cloud_timeout_s_{0.25};
  double min_sensor_range_{0.10};
  double self_mask_padding_m_{0.01};
  std::mutex footprint_mutex_;
  std::vector<g1_nav_safety::PolygonFootprintV1::Point> self_mask_footprint_;
  std::unique_ptr<g1_nav_safety::ClockOffsetWindow> clock_offsets_;
  std::optional<g1_nav_safety::SteadyPoint> last_valid_cloud_;
  uint16_t fault_code_{g1_nav_safety::kStartup};
  std::string fault_reason_{"startup"};
  rclcpp::Publisher<PointCloud2>::SharedPtr cloud_publisher_;
  rclcpp::Publisher<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_publisher_;
  rclcpp::Subscription<PointCloud2>::SharedPtr cloud_subscription_;
  rclcpp::Subscription<geometry_msgs::msg::Polygon>::SharedPtr footprint_subscription_;
  rclcpp::TimerBase::SharedPtr health_timer_;
  std::unique_ptr<tf2_ros::Buffer> tf_buffer_;
  std::shared_ptr<tf2_ros::TransformListener> tf_listener_;
};

#ifdef G1_NAV_SAFETY_BUILD_COMPONENTS
#include <rclcpp_components/register_node_macro.hpp>
RCLCPP_COMPONENTS_REGISTER_NODE(CloudFilterNode)
#else
int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<CloudFilterNode>());
  rclcpp::shutdown();
  return 0;
}
#endif
