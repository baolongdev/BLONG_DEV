#include <librealsense2/rs.hpp>
#include <librealsense2/rsutil.h>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>

#include <diagnostic_msgs/msg/diagnostic_array.hpp>
#include <diagnostic_msgs/msg/diagnostic_status.hpp>
#include <diagnostic_msgs/msg/key_value.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/camera_info.hpp>
#include <sensor_msgs/msg/compressed_image.hpp>
#include <sensor_msgs/msg/image.hpp>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <memory>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace
{
using namespace std::chrono_literals;

constexpr char kOpticalFrame[] = "camera_color_optical_frame";

diagnostic_msgs::msg::KeyValue key_value(const std::string & key, const std::string & value)
{
  diagnostic_msgs::msg::KeyValue item;
  item.key = key;
  item.value = value;
  return item;
}
}  // namespace

class RealsenseRgbdService final : public rclcpp::Node
{
public:
  RealsenseRgbdService()
  : Node("realsense_rgbd_service"), context_()
  {
    serial_ = declare_parameter<std::string>("serial", "242322075905");
    // 424x240 exists for the RGB sensor but not for the D435i depth sensor.
    // Use the smallest common native profile so pipeline.start() succeeds.
    width_ = declare_parameter<int>("width", 640);
    height_ = declare_parameter<int>("height", 480);
    fps_ = declare_parameter<int>("fps", 15);
    jpeg_quality_ = declare_parameter<int>("jpeg_quality", 88);
    warmup_frames_ = declare_parameter<int>("warmup_frames", 30);
    poll_seconds_ = declare_parameter<double>("poll_seconds", 2.0);
    idle_timeout_seconds_ = declare_parameter<double>("idle_timeout_seconds", 8.0);
    hold_camera_open_ = declare_parameter<bool>("hold_camera_open", true);
    stream_without_subscribers_ =
      declare_parameter<bool>("stream_without_subscribers", false);

    if (width_ <= 0 || height_ <= 0 || fps_ <= 0 || warmup_frames_ < 0 ||
      poll_seconds_ <= 0.0 || idle_timeout_seconds_ < 0.0 ||
      jpeg_quality_ < 1 || jpeg_quality_ > 100)
    {
      throw std::invalid_argument("invalid RGB-D service parameter");
    }

    const auto image_qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().durability_volatile();
    const auto info_qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().transient_local();
    const auto status_qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().transient_local();
    compressed_rgb_publisher_ = create_publisher<sensor_msgs::msg::CompressedImage>(
      "/camera/aligned/color/compressed", image_qos);
    raw_rgb_publisher_ = create_publisher<sensor_msgs::msg::Image>(
      "/camera/aligned/color/image_raw", image_qos);
    depth_publisher_ = create_publisher<sensor_msgs::msg::Image>(
      "/camera/aligned/depth/image_raw", image_qos);
    info_publisher_ = create_publisher<sensor_msgs::msg::CameraInfo>(
      "/camera/aligned/camera_info", info_qos);
    status_publisher_ = create_publisher<diagnostic_msgs::msg::DiagnosticArray>(
      "/camera/aligned/status", status_qos);

    last_demand_ = std::chrono::steady_clock::now();
    next_device_probe_ = last_demand_;
    next_start_attempt_ = last_demand_;
    next_periodic_status_ = last_demand_;
    publish_status(
      diagnostic_msgs::msg::DiagnosticStatus::STALE,
      hold_camera_open_ ? "acquiring permanent camera ownership" : "waiting for subscribers");
    worker_ = std::thread(&RealsenseRgbdService::capture_loop, this);
  }

  ~RealsenseRgbdService() override
  {
    stopping_.store(true);
    if (worker_.joinable()) {
      worker_.join();
    }
    stop_camera("node shutdown");
  }

private:
  std::size_t compressed_rgb_subscribers() const
  {
    return compressed_rgb_publisher_->get_subscription_count();
  }

  std::size_t raw_rgb_subscribers() const
  {
    return raw_rgb_publisher_->get_subscription_count();
  }

  std::size_t rgb_subscribers() const
  {
    return compressed_rgb_subscribers() + raw_rgb_subscribers();
  }

  std::size_t depth_subscribers() const
  {
    return depth_publisher_->get_subscription_count();
  }

  bool has_image_demand() const
  {
    return stream_without_subscribers_ || rgb_subscribers() > 0 || depth_subscribers() > 0;
  }

  void capture_loop()
  {
    while (!stopping_.load() && rclcpp::ok()) {
      const auto now = std::chrono::steady_clock::now();
      const bool demand = has_image_demand();
      if (demand) {
        last_demand_ = now;
      }

      if (!hold_camera_open_ && !demand) {
        if (camera_active_ &&
          std::chrono::duration<double>(now - last_demand_).count() >= idle_timeout_seconds_)
        {
          stop_camera("idle: no image subscribers");
        }
        if (now >= next_device_probe_) {
          probe_device_presence();
          next_device_probe_ = now + std::chrono::duration_cast<std::chrono::steady_clock::duration>(
            std::chrono::duration<double>(poll_seconds_));
        }
        std::this_thread::sleep_for(100ms);
        continue;
      }

      if (!camera_active_) {
        if (now >= next_start_attempt_) {
          if (!start_camera()) {
            next_start_attempt_ = now +
              std::chrono::duration_cast<std::chrono::steady_clock::duration>(
              std::chrono::duration<double>(poll_seconds_));
          }
        }
        std::this_thread::sleep_for(100ms);
        continue;
      }

      try {
        auto frames = pipeline_->wait_for_frames(1500);
        auto depth = frames.get_depth_frame();
        auto color = frames.get_color_frame();
        if (!depth || !color) {
          throw std::runtime_error("incomplete YUYV/Z16 frameset");
        }
        native_timestamp_domains_match_ =
          depth.get_frame_timestamp_domain() == color.get_frame_timestamp_domain();
        native_color_minus_depth_ms_ = native_timestamp_domains_match_ ?
          color.get_timestamp() - depth.get_timestamp() :
          std::numeric_limits<double>::quiet_NaN();
        ++native_frame_count_;
        if (remaining_warmup_frames_ > 0) {
          --remaining_warmup_frames_;
          continue;
        }
        if (demand) {
          publish_frames(depth, color);
        } else {
          ++discarded_frame_count_;
          const auto status_now = std::chrono::steady_clock::now();
          if (status_now >= next_periodic_status_) {
            publish_status(
              diagnostic_msgs::msg::DiagnosticStatus::OK,
              "camera held exclusively; idle native frames discarded");
            next_periodic_status_ = status_now + 2s;
          }
        }
      } catch (const std::exception & error) {
        publish_status(
          diagnostic_msgs::msg::DiagnosticStatus::ERROR,
          std::string("camera stream lost: ") + error.what());
        stop_camera("stream error");
        next_start_attempt_ = std::chrono::steady_clock::now() +
          std::chrono::duration_cast<std::chrono::steady_clock::duration>(
          std::chrono::duration<double>(poll_seconds_));
      }
    }
  }

  bool choose_device(rs2::device_list devices, rs2::device & selected)
  {
    for (auto && device : devices) {
      const std::string candidate = device.get_info(RS2_CAMERA_INFO_SERIAL_NUMBER);
      if (serial_.empty() || candidate == serial_) {
        selected = device;
        return true;
      }
    }
    return false;
  }

  void probe_device_presence()
  {
    try {
      rs2::device selected;
      const bool present = choose_device(context_.query_devices(), selected);
      if (present != last_presence_) {
        last_presence_ = present;
        publish_status(
          present ? diagnostic_msgs::msg::DiagnosticStatus::STALE :
          diagnostic_msgs::msg::DiagnosticStatus::WARN,
          present ? "camera present; waiting for subscribers" : "camera absent");
      }
    } catch (const std::exception & error) {
      publish_status(
        diagnostic_msgs::msg::DiagnosticStatus::WARN,
        std::string("device probe failed: ") + error.what());
    }
  }

  bool start_camera()
  {
    try {
      rs2::device selected;
      if (!choose_device(context_.query_devices(), selected)) {
        publish_status(diagnostic_msgs::msg::DiagnosticStatus::WARN, "camera absent");
        return false;
      }
      active_serial_ = selected.get_info(RS2_CAMERA_INFO_SERIAL_NUMBER);
      active_name_ = selected.get_info(RS2_CAMERA_INFO_NAME);

      rs2::config config;
      config.enable_device(active_serial_);
      config.enable_stream(RS2_STREAM_DEPTH, width_, height_, RS2_FORMAT_Z16, fps_);
      // Native YUYV bypasses this Jetson librealsense build's broken CUDA
      // synthetic RGB converter. OpenCV performs the conversion when needed.
      config.enable_stream(RS2_STREAM_COLOR, width_, height_, RS2_FORMAT_YUYV, fps_);
      pipeline_ = std::make_unique<rs2::pipeline>(context_);
      const auto profile = pipeline_->start(config);
      const auto depth_profile =
        profile.get_stream(RS2_STREAM_DEPTH).as<rs2::video_stream_profile>();
      const auto color_profile =
        profile.get_stream(RS2_STREAM_COLOR).as<rs2::video_stream_profile>();
      depth_intrinsics_ = depth_profile.get_intrinsics();
      color_intrinsics_ = color_profile.get_intrinsics();
      depth_to_color_ = depth_profile.get_extrinsics_to(color_profile);
      depth_scale_ = profile.get_device().first<rs2::depth_sensor>().get_depth_scale();
      remaining_warmup_frames_ = warmup_frames_;
      frame_count_ = 0;
      native_frame_count_ = 0;
      discarded_frame_count_ = 0;
      first_frame_time_ = std::chrono::steady_clock::time_point{};
      next_periodic_status_ = std::chrono::steady_clock::now() + 2s;
      camera_active_ = true;
      last_presence_ = true;
      publish_camera_info(get_clock()->now());
      publish_status(
        diagnostic_msgs::msg::DiagnosticStatus::OK,
        hold_camera_open_ ?
        "camera owned; warming up native YUYV/Z16 streams" :
        "camera opened; warming up native YUYV/Z16 streams");
      RCLCPP_INFO(
        get_logger(), "Opened %s serial %s at %dx%d@%d",
        active_name_.c_str(), active_serial_.c_str(), width_, height_, fps_);
      return true;
    } catch (const std::exception & error) {
      pipeline_.reset();
      camera_active_ = false;
      publish_status(
        diagnostic_msgs::msg::DiagnosticStatus::ERROR,
        std::string("camera open failed: ") + error.what());
      return false;
    }
  }

  void stop_camera(const std::string & reason)
  {
    if (pipeline_) {
      try {
        pipeline_->stop();
      } catch (const std::exception &) {
      }
      pipeline_.reset();
    }
    if (camera_active_) {
      RCLCPP_INFO(get_logger(), "Closed RealSense camera: %s", reason.c_str());
    }
    camera_active_ = false;
    publish_status(diagnostic_msgs::msg::DiagnosticStatus::STALE, reason);
  }

  std::vector<std::uint16_t> align_depth_to_color(const rs2::depth_frame & depth) const
  {
    const auto * raw = reinterpret_cast<const std::uint16_t *>(depth.get_data());
    std::vector<std::uint16_t> aligned(
      static_cast<std::size_t>(color_intrinsics_.width) * color_intrinsics_.height, 0);
    for (int v = 0; v < depth_intrinsics_.height; ++v) {
      for (int u = 0; u < depth_intrinsics_.width; ++u) {
        const std::uint16_t sample = raw[v * depth_intrinsics_.width + u];
        if (sample == 0) {
          continue;
        }
        const float depth_pixel[2] = {static_cast<float>(u), static_cast<float>(v)};
        float point_depth[3];
        float point_color[3];
        float color_pixel[2];
        rs2_deproject_pixel_to_point(
          point_depth, &depth_intrinsics_, depth_pixel, sample * depth_scale_);
        rs2_transform_point_to_point(point_color, &depth_to_color_, point_depth);
        if (!(point_color[2] > 0.0f) || !std::isfinite(point_color[2])) {
          continue;
        }
        rs2_project_point_to_pixel(color_pixel, &color_intrinsics_, point_color);
        const int base_u = static_cast<int>(std::floor(color_pixel[0]));
        const int base_v = static_cast<int>(std::floor(color_pixel[1]));
        const long millimetres = std::lround(point_color[2] * 1000.0f);
        if (millimetres <= 0 || millimetres > std::numeric_limits<std::uint16_t>::max()) {
          continue;
        }
        const auto value = static_cast<std::uint16_t>(millimetres);
        // A depth pixel covers roughly 1.4x1.4 RGB pixels for this profile.
        // Fill its conservative 2x2 footprint and retain the nearest surface.
        for (int dv = 0; dv <= 1; ++dv) {
          for (int du = 0; du <= 1; ++du) {
            const int target_u = base_u + du;
            const int target_v = base_v + dv;
            if (target_u < 0 || target_u >= color_intrinsics_.width ||
              target_v < 0 || target_v >= color_intrinsics_.height)
            {
              continue;
            }
            auto & target = aligned[target_v * color_intrinsics_.width + target_u];
            if (target == 0 || value < target) {
              target = value;
            }
          }
        }
      }
    }
    return aligned;
  }

  void publish_frames(const rs2::depth_frame & depth, const rs2::video_frame & color)
  {
    const auto stamp = get_clock()->now();
    const std::size_t compressed_rgb_count = compressed_rgb_subscribers();
    const std::size_t raw_rgb_count = raw_rgb_subscribers();
    const std::size_t depth_count = depth_subscribers();
    std::optional<sensor_msgs::msg::Image> raw_rgb_message;
    std::optional<sensor_msgs::msg::Image> depth_message;
    cv::Mat bgr;

    if (compressed_rgb_count > 0 || raw_rgb_count > 0 || stream_without_subscribers_) {
      cv::Mat yuyv(height_, width_, CV_8UC2, const_cast<void *>(color.get_data()));
      cv::cvtColor(yuyv, bgr, cv::COLOR_YUV2BGR_YUY2);

      if (raw_rgb_count > 0 || stream_without_subscribers_) {
        sensor_msgs::msg::Image message;
        message.header.stamp = stamp;
        message.header.frame_id = kOpticalFrame;
        message.height = static_cast<std::uint32_t>(bgr.rows);
        message.width = static_cast<std::uint32_t>(bgr.cols);
        message.encoding = "bgr8";
        message.is_bigendian = false;
        message.step = static_cast<std::uint32_t>(bgr.cols * bgr.elemSize());
        message.data.resize(static_cast<std::size_t>(message.step) * message.height);
        if (bgr.isContinuous()) {
          std::memcpy(message.data.data(), bgr.data, message.data.size());
        } else {
          for (int row = 0; row < bgr.rows; ++row) {
            std::memcpy(
              message.data.data() + static_cast<std::size_t>(row) * message.step,
              bgr.ptr(row), message.step);
          }
        }
        raw_rgb_message = std::move(message);
      }

    }

    if (depth_count > 0 || stream_without_subscribers_) {
      const auto aligned = align_depth_to_color(depth);
      sensor_msgs::msg::Image message;
      message.header.stamp = stamp;
      message.header.frame_id = kOpticalFrame;
      message.height = static_cast<std::uint32_t>(color_intrinsics_.height);
      message.width = static_cast<std::uint32_t>(color_intrinsics_.width);
      message.encoding = "16UC1";
      message.is_bigendian = false;
      message.step = message.width * sizeof(std::uint16_t);
      message.data.resize(aligned.size() * sizeof(std::uint16_t));
      std::memcpy(message.data.data(), aligned.data(), message.data.size());
      depth_message = std::move(message);
    }

    // Publish the inference path first. A simultaneous dashboard/JPEG
    // subscriber must not add imencode latency to raw RGB-D delivery.
    if (raw_rgb_message) {
      raw_rgb_publisher_->publish(std::move(*raw_rgb_message));
    }
    if (depth_message) {
      depth_publisher_->publish(std::move(*depth_message));
    }

    if (compressed_rgb_count > 0 || stream_without_subscribers_) {
      std::vector<std::uint8_t> jpeg;
      if (!cv::imencode(".jpg", bgr, jpeg, {cv::IMWRITE_JPEG_QUALITY, jpeg_quality_})) {
        throw std::runtime_error("OpenCV JPEG encoding failed");
      }
      sensor_msgs::msg::CompressedImage message;
      message.header.stamp = stamp;
      message.header.frame_id = kOpticalFrame;
      message.format = "jpeg";
      message.data = std::move(jpeg);
      compressed_rgb_publisher_->publish(std::move(message));
    }

    publish_camera_info(stamp);
    ++frame_count_;
    const auto now = std::chrono::steady_clock::now();
    if (first_frame_time_ == std::chrono::steady_clock::time_point{}) {
      first_frame_time_ = now;
    }
    if (now >= next_periodic_status_) {
      publish_status(diagnostic_msgs::msg::DiagnosticStatus::OK, "streaming aligned RGB-D");
      next_periodic_status_ = now + 2s;
    }
  }

  void publish_camera_info(const rclcpp::Time & stamp)
  {
    if (!camera_active_) {
      return;
    }
    sensor_msgs::msg::CameraInfo info;
    info.header.stamp = stamp;
    info.header.frame_id = kOpticalFrame;
    info.height = static_cast<std::uint32_t>(color_intrinsics_.height);
    info.width = static_cast<std::uint32_t>(color_intrinsics_.width);
    info.distortion_model = "plumb_bob";
    info.d.assign(
      color_intrinsics_.coeffs,
      color_intrinsics_.coeffs + sizeof(color_intrinsics_.coeffs) / sizeof(float));
    info.k = {
      color_intrinsics_.fx, 0.0, color_intrinsics_.ppx,
      0.0, color_intrinsics_.fy, color_intrinsics_.ppy,
      0.0, 0.0, 1.0};
    info.r = {1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0};
    info.p = {
      color_intrinsics_.fx, 0.0, color_intrinsics_.ppx, 0.0,
      0.0, color_intrinsics_.fy, color_intrinsics_.ppy, 0.0,
      0.0, 0.0, 1.0, 0.0};
    info_publisher_->publish(std::move(info));
  }

  double measured_fps() const
  {
    if (frame_count_ < 2 || first_frame_time_ == std::chrono::steady_clock::time_point{}) {
      return 0.0;
    }
    const double elapsed = std::chrono::duration<double>(
      std::chrono::steady_clock::now() - first_frame_time_).count();
    return elapsed > 0.0 ? static_cast<double>(frame_count_ - 1) / elapsed : 0.0;
  }

  void publish_status(std::uint8_t level, const std::string & message)
  {
    diagnostic_msgs::msg::DiagnosticArray array;
    array.header.stamp = get_clock()->now();
    diagnostic_msgs::msg::DiagnosticStatus status;
    status.level = level;
    status.name = "realsense_rgbd_service";
    status.hardware_id = active_serial_.empty() ? serial_ : active_serial_;
    status.message = message;
    status.values.push_back(key_value("camera_active", camera_active_ ? "true" : "false"));
    status.values.push_back(key_value("hold_camera_open", hold_camera_open_ ? "true" : "false"));
    status.values.push_back(key_value("rgb_subscribers", std::to_string(rgb_subscribers())));
    status.values.push_back(key_value(
      "raw_rgb_subscribers", std::to_string(raw_rgb_subscribers())));
    status.values.push_back(key_value(
      "compressed_rgb_subscribers", std::to_string(compressed_rgb_subscribers())));
    status.values.push_back(key_value("depth_subscribers", std::to_string(depth_subscribers())));
    status.values.push_back(
      key_value("native_frames_received", std::to_string(native_frame_count_)));
    status.values.push_back(
      key_value("idle_frames_discarded", std::to_string(discarded_frame_count_)));
    status.values.push_back(key_value(
      "native_timestamp_domains_match", native_timestamp_domains_match_ ? "true" : "false"));
    status.values.push_back(key_value(
      "native_color_minus_depth_ms",
      std::isfinite(native_color_minus_depth_ms_) ?
      std::to_string(native_color_minus_depth_ms_) : "unavailable"));
    status.values.push_back(key_value("frames_published", std::to_string(frame_count_)));
    status.values.push_back(key_value("measured_fps", std::to_string(measured_fps())));
    status.values.push_back(key_value("resolution", std::to_string(width_) + "x" + std::to_string(height_)));
    array.status.push_back(std::move(status));
    status_publisher_->publish(std::move(array));
  }

  std::string serial_;
  int width_{424};
  int height_{240};
  int fps_{15};
  int jpeg_quality_{88};
  int warmup_frames_{30};
  double poll_seconds_{2.0};
  double idle_timeout_seconds_{8.0};
  bool hold_camera_open_{true};
  bool stream_without_subscribers_{false};

  rclcpp::Publisher<sensor_msgs::msg::CompressedImage>::SharedPtr compressed_rgb_publisher_;
  rclcpp::Publisher<sensor_msgs::msg::Image>::SharedPtr raw_rgb_publisher_;
  rclcpp::Publisher<sensor_msgs::msg::Image>::SharedPtr depth_publisher_;
  rclcpp::Publisher<sensor_msgs::msg::CameraInfo>::SharedPtr info_publisher_;
  rclcpp::Publisher<diagnostic_msgs::msg::DiagnosticArray>::SharedPtr status_publisher_;

  rs2::context context_;
  std::unique_ptr<rs2::pipeline> pipeline_;
  rs2_intrinsics depth_intrinsics_{};
  rs2_intrinsics color_intrinsics_{};
  rs2_extrinsics depth_to_color_{};
  float depth_scale_{0.001f};
  std::string active_serial_;
  std::string active_name_;
  bool camera_active_{false};
  bool last_presence_{false};
  int remaining_warmup_frames_{0};
  std::uint64_t frame_count_{0};
  std::uint64_t native_frame_count_{0};
  std::uint64_t discarded_frame_count_{0};
  bool native_timestamp_domains_match_{false};
  double native_color_minus_depth_ms_{std::numeric_limits<double>::quiet_NaN()};
  std::chrono::steady_clock::time_point first_frame_time_{};
  std::chrono::steady_clock::time_point last_demand_{};
  std::chrono::steady_clock::time_point next_device_probe_{};
  std::chrono::steady_clock::time_point next_start_attempt_{};
  std::chrono::steady_clock::time_point next_periodic_status_{};
  std::atomic<bool> stopping_{false};
  std::thread worker_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  try {
    auto node = std::make_shared<RealsenseRgbdService>();
    rclcpp::spin(node);
    node.reset();
  } catch (const std::exception & error) {
    std::cerr << "fatal: " << error.what() << std::endl;
    rclcpp::shutdown();
    return 2;
  }
  rclcpp::shutdown();
  return 0;
}
