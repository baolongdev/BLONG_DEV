#include "g1_robot_interface/rpc.hpp"
#include "g1_robot_interface/velocity_rpc_pacer.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <typeinfo>
#include <vector>

#include <nlohmann/json.hpp>

#include <geometry_msgs/msg/twist.hpp>
#include <g1_nav_interfaces/msg/safety_status.hpp>
#include <g1_nav_interfaces/srv/get_control_state.hpp>
#include <g1_nav_interfaces/srv/load_map.hpp>
#include <g1_nav_interfaces/srv/prepare_locomotion.hpp>
#include <g1_nav_interfaces/srv/prepare_stand.hpp>
#include <g1_nav_interfaces/srv/save_map.hpp>
#include <g1_nav_interfaces/srv/slam_trigger.hpp>
#include <g1_nav_interfaces/srv/stop_motion.hpp>
#include <g1_nav_interfaces/srv/zero_torque.hpp>
#include <rclcpp/rclcpp.hpp>
#include <unitree_hg/msg/sport_mode_state.hpp>

namespace
{
using Json = nlohmann::json;
using SteadyPoint = std::chrono::steady_clock::time_point;

constexpr int kApiCheckMode = 1001;
constexpr int kApiSelectMode = 1002;
constexpr int kApiStartMapping = 1801;
constexpr int kApiEndMapping = 1802;
constexpr int kApiInitializePose = 1804;
constexpr int kApiCloseSlam = 1901;
constexpr int kApiGetFsmId = 7001;
constexpr int kApiSetFsmId = 7101;
constexpr int kApiSetVelocity = 7105;

constexpr int kFsmZeroTorque = 0;
constexpr int kFsmDamping = 1;
constexpr int kFsmStand = 4;
constexpr int kFsmLocomotion = 500;

// The interface and downstream guard must report the same geometry contract.
constexpr char kGeometryContractVersion[] = "polygon_footprint_v1";
constexpr uint16_t kHealthy = 2;
constexpr uint16_t kOwnerMismatch = 8;
constexpr uint16_t kFsmMismatch = 9;
constexpr uint16_t kDisabled = 13;
constexpr uint16_t kFault = 14;

rclcpp::QoS health_qos()
{
  return rclcpp::QoS(rclcpp::KeepLast(1)).reliable().durability_volatile();
}

std::string compact_json(const Json & value)
{
  return value.dump();
}

Json parse_json(const std::string & value, const std::string & context)
{
  try {
    return Json::parse(value);
  } catch (const std::exception & error) {
    throw std::runtime_error("invalid JSON in " + context + ": " + error.what());
  }
}

int decode_fsm(const std::string & value)
{
  const Json payload = parse_json(value, "GetFsmId response");
  const auto & data = payload.at("data");
  return data.is_string() ? std::stoi(data.get<std::string>()) : data.get<int>();
}

std::string decode_owner(const std::string & value)
{
  const Json payload = parse_json(value, "CheckMode response");
  if (!payload.is_object() || !payload.contains("name") || payload["name"].is_null()) {
    return "";
  }
  return payload.at("name").get<std::string>();
}

std::vector<int> prepare_plan(int current, int target)
{
  if (target == kFsmStand) {
    switch (current) {
      case kFsmZeroTorque: return {kFsmDamping, kFsmStand};
      case kFsmDamping: return {kFsmStand};
      case kFsmStand:
      case kFsmLocomotion: return {};
      default: break;
    }
  }
  if (target == kFsmLocomotion) {
    switch (current) {
      case kFsmZeroTorque: return {kFsmDamping, kFsmStand, kFsmLocomotion};
      case kFsmDamping: return {kFsmStand, kFsmLocomotion};
      case kFsmStand: return {kFsmLocomotion};
      case kFsmLocomotion: return {};
      default: break;
    }
  }
  throw std::runtime_error("refusing transition from unverified FSM " + std::to_string(current));
}

std::vector<int> zero_torque_plan(int current)
{
  switch (current) {
    case kFsmZeroTorque: return {};
    case kFsmDamping: return {kFsmZeroTorque};
    case kFsmStand: return {kFsmDamping, kFsmZeroTorque};
    case kFsmLocomotion: return {kFsmDamping, kFsmZeroTorque};
    default: throw std::runtime_error("refusing zero torque from unverified FSM");
  }
}

std::filesystem::path resolve_map_path(
  const std::filesystem::path & root_path, const std::string & filename)
{
  const auto root = std::filesystem::absolute(root_path).lexically_normal();
  auto candidate = std::filesystem::path(filename);
  if (!candidate.is_absolute()) candidate = root / candidate;
  candidate = std::filesystem::absolute(candidate).lexically_normal();
  if (candidate.extension() != ".pcd") {
    throw std::runtime_error("map filename must end in .pcd");
  }
  const auto root_text = root.string();
  const auto candidate_text = candidate.string();
  if (candidate_text != root_text && candidate_text.rfind(root_text + "/", 0) != 0) {
    throw std::runtime_error("map path must remain under " + root.string());
  }
  return candidate;
}

bool is_zero(const std::array<double, 3> & command)
{
  return std::abs(command[0]) <= 1.0e-6 && std::abs(command[1]) <= 1.0e-6 &&
    std::abs(command[2]) <= 1.0e-6;
}

g1_nav_interfaces::msg::SafetyStatus make_health(
  rclcpp::Node * node, bool ready, uint16_t code, const std::string & reason)
{
  g1_nav_interfaces::msg::SafetyStatus status;
  const int64_t nanoseconds = node->get_clock()->now().nanoseconds();
  status.stamp.sec = static_cast<int32_t>(nanoseconds / 1000000000LL);
  status.stamp.nanosec = static_cast<uint32_t>(nanoseconds % 1000000000LL);
  status.component_name = "robot_interface";
  status.ready = ready;
  status.reason_code = code;
  status.reason = reason;
  status.geometry_contract_version = kGeometryContractVersion;
  return status;
}
}  // namespace

class RobotInterfaceNode final : public rclcpp::Node
{
public:
  using GetControlState = g1_nav_interfaces::srv::GetControlState;
  using LoadMap = g1_nav_interfaces::srv::LoadMap;
  using PrepareLocomotion = g1_nav_interfaces::srv::PrepareLocomotion;
  using PrepareStand = g1_nav_interfaces::srv::PrepareStand;
  using SaveMap = g1_nav_interfaces::srv::SaveMap;
  using SlamTrigger = g1_nav_interfaces::srv::SlamTrigger;
  using StopMotion = g1_nav_interfaces::srv::StopMotion;
  using ZeroTorque = g1_nav_interfaces::srv::ZeroTorque;

  RobotInterfaceNode()
  : Node("g1_robot_interface")
  {
    declare_parameter("allow_state_changes", false);
    declare_parameter("enable_velocity_commands", false);
    declare_parameter("expected_owner", "ai");
    declare_parameter("cmd_vel_safe_topic", "/cmd_vel_safe");
    declare_parameter("health_topic", "/g1/safety/status");
    declare_parameter("sport_request_topic", "/api/sport/request");
    declare_parameter("sport_response_topic", "/api/sport/response");
    declare_parameter("motion_switcher_request_topic", "/api/motion_switcher/request");
    declare_parameter("motion_switcher_response_topic", "/api/motion_switcher/response");
    declare_parameter("slam_request_topic", "/api/slam_operate/request");
    declare_parameter("slam_response_topic", "/api/slam_operate/response");
    declare_parameter("map_directory", "/home/unitree/maps");
    declare_parameter("rpc_timeout_s", 3.0);
    declare_parameter("fsm_timeout_s", 15.0);
    declare_parameter("poll_interval_s", 0.25);
    declare_parameter("zero_command_attempts", 5);
    declare_parameter("command_timeout_s", 0.25);
    declare_parameter("command_duration_s", 0.20);
    declare_parameter("command_rate_hz", 10.0);
    declare_parameter("state_check_period_s", 0.50);
    declare_parameter("state_validity_s", 1.0);
    declare_parameter("fsm_state_timeout_s", 0.25);
    declare_parameter("sport_state_topic", "/sportmodestate");
    declare_parameter("velocity_rpc_timeout_s", 0.20);
    declare_parameter("stop_refresh_count", 5);
    declare_parameter("health_rate_hz", 20.0);
    declare_parameter("max_velocity_x", 0.30);
    declare_parameter("max_velocity_y", 0.30);
    declare_parameter("max_velocity_yaw", 1.00);

    allow_state_changes_ = get_parameter("allow_state_changes").as_bool();
    enable_velocity_commands_ = get_parameter("enable_velocity_commands").as_bool();
    expected_owner_ = get_parameter("expected_owner").as_string();
    map_root_ = get_parameter("map_directory").as_string();
    rpc_timeout_s_ = get_parameter("rpc_timeout_s").as_double();
    fsm_timeout_s_ = get_parameter("fsm_timeout_s").as_double();
    poll_interval_s_ = get_parameter("poll_interval_s").as_double();
    zero_command_attempts_ = get_parameter("zero_command_attempts").as_int();
    command_timeout_s_ = get_parameter("command_timeout_s").as_double();
    command_duration_s_ = get_parameter("command_duration_s").as_double();
    command_rate_hz_ = get_parameter("command_rate_hz").as_double();
    state_check_period_s_ = get_parameter("state_check_period_s").as_double();
    state_validity_s_ = get_parameter("state_validity_s").as_double();
    fsm_state_timeout_s_ = get_parameter("fsm_state_timeout_s").as_double();
    velocity_rpc_timeout_s_ = get_parameter("velocity_rpc_timeout_s").as_double();
    stop_refresh_count_ = get_parameter("stop_refresh_count").as_int();
    max_velocity_x_ = get_parameter("max_velocity_x").as_double();
    max_velocity_y_ = get_parameter("max_velocity_y").as_double();
    max_velocity_yaw_ = get_parameter("max_velocity_yaw").as_double();
    if (rpc_timeout_s_ <= 0.0 || fsm_timeout_s_ <= 0.0 || poll_interval_s_ <= 0.0 ||
      command_timeout_s_ <= 0.0 || command_duration_s_ <= 0.0 || command_rate_hz_ <= 0.0 ||
      state_check_period_s_ <= 0.0 || state_validity_s_ <= 0.0 ||
      fsm_state_timeout_s_ <= 0.0 || velocity_rpc_timeout_s_ <= 0.0 || stop_refresh_count_ < 1)
    {
      throw std::invalid_argument("robot interface timing parameters are invalid");
    }

    velocity_pacer_ = g1_robot_interface::VelocityRpcPacer(command_duration_s_);

    service_group_ = create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive);
    response_group_ = create_callback_group(rclcpp::CallbackGroupType::Reentrant);
    velocity_group_ = create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive);
    state_group_ = create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive);
    sport_ = std::make_unique<g1_robot_interface::RpcClient>(
      this, get_parameter("sport_request_topic").as_string(),
      get_parameter("sport_response_topic").as_string(), response_group_);
    switcher_ = std::make_unique<g1_robot_interface::RpcClient>(
      this, get_parameter("motion_switcher_request_topic").as_string(),
      get_parameter("motion_switcher_response_topic").as_string(), response_group_);
    slam_ = std::make_unique<g1_robot_interface::RpcClient>(
      this, get_parameter("slam_request_topic").as_string(),
      get_parameter("slam_response_topic").as_string(), response_group_);

    health_publisher_ = create_publisher<g1_nav_interfaces::msg::SafetyStatus>(
      get_parameter("health_topic").as_string(), health_qos());
    const auto command_qos = rclcpp::QoS(1).reliable();
    rclcpp::SubscriptionOptions velocity_options;
    velocity_options.callback_group = velocity_group_;
    command_subscription_ = create_subscription<geometry_msgs::msg::Twist>(
      get_parameter("cmd_vel_safe_topic").as_string(), command_qos,
      std::bind(&RobotInterfaceNode::on_safe_velocity, this, std::placeholders::_1),
      velocity_options);
    rclcpp::SubscriptionOptions state_options;
    state_options.callback_group = response_group_;
    fsm_subscription_ = create_subscription<unitree_hg::msg::SportModeState>(
      get_parameter("sport_state_topic").as_string(), rclcpp::SensorDataQoS(),
      std::bind(&RobotInterfaceNode::on_fsm_state, this, std::placeholders::_1), state_options);

    create_services();
    velocity_timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / command_rate_hz_)),
      std::bind(&RobotInterfaceNode::velocity_tick, this), velocity_group_);
    state_timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(state_check_period_s_)),
      std::bind(&RobotInterfaceNode::state_tick, this), state_group_);
    health_timer_ = create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::duration<double>(1.0 / get_parameter("health_rate_hz").as_double())),
      std::bind(&RobotInterfaceNode::publish_health, this));
    publish_health();
    RCLCPP_WARN(get_logger(), "C++ robot interface state changes are %s; velocity bridge is %s",
      allow_state_changes_ ? "ENABLED" : "DISABLED",
      velocity_configuration_enabled() ? "CONFIGURED" : "DISABLED");
  }

private:
  void create_services()
  {
    prepare_stand_service_ = create_service<PrepareStand>(
      "/g1/robot/prepare_stand",
      std::bind(&RobotInterfaceNode::prepare_stand, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    prepare_locomotion_service_ = create_service<PrepareLocomotion>(
      "/g1/robot/prepare_locomotion",
      std::bind(&RobotInterfaceNode::prepare_locomotion, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    stop_service_ = create_service<StopMotion>(
      "/g1/robot/stop_motion",
      std::bind(&RobotInterfaceNode::stop_motion, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    zero_torque_service_ = create_service<ZeroTorque>(
      "/g1/robot/zero_torque",
      std::bind(&RobotInterfaceNode::zero_torque, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    control_state_service_ = create_service<GetControlState>(
      "/g1/robot/get_control_state",
      std::bind(&RobotInterfaceNode::get_control_state, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    start_mapping_service_ = create_service<SlamTrigger>(
      "/g1/robot/start_mapping",
      std::bind(&RobotInterfaceNode::start_mapping, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    close_slam_service_ = create_service<SlamTrigger>(
      "/g1/robot/close_slam",
      std::bind(&RobotInterfaceNode::close_slam, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    save_map_service_ = create_service<SaveMap>(
      "/g1/robot/save_map",
      std::bind(&RobotInterfaceNode::save_map, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
    load_map_service_ = create_service<LoadMap>(
      "/g1/robot/load_map",
      std::bind(&RobotInterfaceNode::load_map, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, service_group_);
  }

  bool velocity_configuration_enabled() const
  {
    return allow_state_changes_ && enable_velocity_commands_;
  }

  void require_state_changes() const
  {
    if (!allow_state_changes_) {
      throw std::runtime_error(
        "state-changing services are disabled; launch with allow_state_changes:=true");
    }
  }

  g1_robot_interface::RpcResult rpc_ok(
    g1_robot_interface::RpcClient & client, int api, const std::string & parameter)
  {
    const auto result = client.call(api, parameter, rpc_timeout_s_);
    last_rpc_code_ = result.code;
    if (result.code != 0) {
      throw g1_robot_interface::RpcError(
        "Unitree RPC " + std::to_string(api) + " failed", result.code);
    }
    return result;
  }

  std::string query_owner()
  {
    return decode_owner(rpc_ok(*switcher_, kApiCheckMode, "{}").data);
  }

  int query_fsm()
  {
    return decode_fsm(rpc_ok(*sport_, kApiGetFsmId, "").data);
  }

  void ensure_expected_owner()
  {
    const std::string owner = query_owner();
    if (!owner.empty() && owner != expected_owner_) {
      throw std::runtime_error("refusing to steal motion ownership from " + owner);
    }
    if (owner == expected_owner_) return;
    Json payload;
    payload["name"] = expected_owner_;
    rpc_ok(*switcher_, kApiSelectMode, compact_json(payload));
    const auto deadline = std::chrono::steady_clock::now() +
      std::chrono::duration<double>(fsm_timeout_s_);
    while (std::chrono::steady_clock::now() < deadline) {
      if (query_owner() == expected_owner_) return;
      std::this_thread::sleep_for(std::chrono::duration<double>(poll_interval_s_));
    }
    throw std::runtime_error("motion owner did not become " + expected_owner_);
  }

  std::vector<int> execute_fsm_plan(const std::vector<int> & plan)
  {
    std::vector<int> observed;
    for (const int requested : plan) {
      Json payload;
      payload["data"] = requested;
      rpc_ok(*sport_, kApiSetFsmId, compact_json(payload));
      const std::set<int> accepted = requested == kFsmStand ?
        std::set<int>{kFsmStand, kFsmLocomotion} : std::set<int>{requested};
      const auto deadline = std::chrono::steady_clock::now() +
        std::chrono::duration<double>(fsm_timeout_s_);
      int last = -1;
      while (std::chrono::steady_clock::now() < deadline) {
        try {
          last = query_fsm();
          if (accepted.count(last) != 0U) {
            observed.push_back(last);
            break;
          }
        } catch (const std::exception &) {
        }
        std::this_thread::sleep_for(std::chrono::duration<double>(poll_interval_s_));
      }
      if (observed.empty() || observed.back() != last) {
        throw std::runtime_error("FSM did not reach requested state");
      }
    }
    return observed;
  }

  std::vector<int> send_zero_velocity()
  {
    std::vector<int> codes;
    Json payload;
    payload["velocity"] = {0.0, 0.0, 0.0};
    payload["duration"] = 1.0;
    for (int attempt = 0; attempt < zero_command_attempts_; ++attempt) {
      const auto result = sport_->call(kApiSetVelocity, compact_json(payload), velocity_rpc_timeout_s_);
      last_rpc_code_ = result.code;
      codes.push_back(result.code);
      if (result.code == 0) return codes;
      if (attempt + 1 < zero_command_attempts_) std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    throw g1_robot_interface::RpcError("zero velocity was not acknowledged", codes.back());
  }

  template<typename ServiceT>
  void run_transition(
    const std::shared_ptr<typename ServiceT::Request> &, const std::shared_ptr<typename ServiceT::Response> & response,
    int target, const std::string & label)
  {
    try {
      require_state_changes();
      if (target != kFsmLocomotion) invalidate_command("state transition");
      std::lock_guard<std::mutex> lock(rpc_mutex_);
      ensure_expected_owner();
      const int current = query_fsm();
      const auto transitions = execute_fsm_plan(prepare_plan(current, target));
      response->success = true;
      response->error_code = 0;
      response->resulting_fsm = query_fsm();
      response->transitions.assign(transitions.begin(), transitions.end());
      response->message = "robot is ready for " + label;
      last_fault_.clear();
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->resulting_fsm = -1;
      response->transitions.clear();
      response->message = error.what();
      remember_failure(error);
    }
  }

  void prepare_stand(
    const std::shared_ptr<PrepareStand::Request> & request,
    const std::shared_ptr<PrepareStand::Response> & response)
  {
    run_transition<PrepareStand>(request, response, kFsmStand, "standing");
  }

  // CHỈ KIỂM TRA — KHÔNG gửi bất kỳ RPC nào có thể làm robot cử động
  // (không gọi ensure_expected_owner()'s SelectMode để giành quyền, không
  // gọi execute_fsm_plan()'s SetFsmId để đổi FSM). Chỉ đọc owner hiện tại
  // (CheckMode, read-only) + FSM hiện tại (GetFsmId, read-only), tính trước
  // (không gửi) chuỗi bước SẼ cần nếu thật sự gọi transition, rồi báo cáo lại
  // qua response — không có tác dụng phụ nào lên robot.
  void prepare_locomotion(
    const std::shared_ptr<PrepareLocomotion::Request> &,
    const std::shared_ptr<PrepareLocomotion::Response> & response)
  {
    try {
      std::lock_guard<std::mutex> lock(rpc_mutex_);
      const std::string owner = query_owner();
      const int current = query_fsm();
      const bool owner_ok = owner.empty() || owner == expected_owner_;

      std::vector<int> would_be_plan;
      bool already_ready = false;
      std::string message;
      if (!owner_ok) {
        message = "check only, no command sent — robot NOT ready for locomotion: "
          "motion owned by \"" + owner + "\", not \"" + expected_owner_ + "\"";
      } else {
        try {
          would_be_plan = prepare_plan(current, kFsmLocomotion);
          already_ready = would_be_plan.empty();
          message = already_ready
            ? "check only, no command sent — already in locomotion (FSM " +
              std::to_string(current) + ")"
            : "check only, no command sent — robot NOT ready for locomotion: "
              "currently FSM " + std::to_string(current) +
              " (soft/lying/damping), needs " + std::to_string(would_be_plan.size()) +
              " FSM transition(s) via the FSM sidebar to stand up first";
        } catch (const std::exception & plan_error) {
          message = std::string(
            "check only, no command sent — robot NOT ready for locomotion: ") +
            plan_error.what();
        }
      }

      // success PHẢN ÁNH ĐÚNG trạng thái thật của robot — false bất cứ khi nào
      // robot CHƯA ở Locomotion (kể cả khi chính lệnh check này không có lỗi
      // gì) — để backend/dashboard phân biệt được "đã kiểm tra xong, nhưng
      // robot đang mềm/nằm" với "đã sẵn sàng", thay vì luôn báo success=true.
      response->success = already_ready;
      response->error_code = 0;
      response->resulting_fsm = current;  // FSM THẬT đọc được, không phải kết quả 1 lệnh vừa gửi
      response->transitions.assign(would_be_plan.begin(), would_be_plan.end());
      response->message = message;
      last_fault_.clear();

      // Mở lại chốt dừng (motion_stop_latched_, xem stop_motion()/zero_torque())
      // CHỈ KHI đã đọc được (không đoán) robot đang ở đúng FSM Locomotion với
      // đúng owner — tức velocity_tick() sẽ tự xác nhận lại qua state_tick()
      // trước khi thật sự cho cmd_vel đi qua, không có RPC nào bị gửi ở đây.
      // Nếu robot CHƯA ở Locomotion (would_be_plan không rỗng) thì KHÔNG mở
      // chốt — mở lúc đó sẽ cho cmd_vel "sẵn sàng" trong khi robot chưa thật
      // sự đứng ở chế độ đi lại, nguy hiểm hơn để chốt đóng.
      if (owner_ok && already_ready) {
        motion_stop_latched_ = false;
        velocity_ready_ = false;
        last_state_check_.reset();
        bridge_state_ = "validating";
      }
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->resulting_fsm = -1;
      response->transitions.clear();
      response->message = error.what();
      remember_failure(error);
    }
  }

  void stop_motion(
    const std::shared_ptr<StopMotion::Request> &, const std::shared_ptr<StopMotion::Response> & response)
  {
    try {
      require_state_changes();
      invalidate_command("stop service");
      std::lock_guard<std::mutex> lock(rpc_mutex_);
      ensure_expected_owner();
      const int current = query_fsm();
      const auto codes = send_zero_velocity();
      motion_stop_latched_ = true;
      velocity_ready_ = false;
      stop_refresh_remaining_ = stop_refresh_count_;
      response->success = true;
      response->error_code = 0;
      response->resulting_fsm = current;
      response->rpc_codes.assign(codes.begin(), codes.end());
      response->message = "zero velocity acknowledged; nonzero bridge latched off";
      last_fault_.clear();
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->resulting_fsm = -1;
      response->rpc_codes.clear();
      response->message = error.what();
      remember_failure(error);
    }
  }

  void zero_torque(
    const std::shared_ptr<ZeroTorque::Request> &, const std::shared_ptr<ZeroTorque::Response> & response)
  {
    try {
      require_state_changes();
      invalidate_command("zero torque service");
      std::lock_guard<std::mutex> lock(rpc_mutex_);
      ensure_expected_owner();
      const int current = query_fsm();
      if (current == kFsmLocomotion) send_zero_velocity();
      const auto transitions = execute_fsm_plan(zero_torque_plan(current));
      motion_stop_latched_ = true;
      response->success = true;
      response->error_code = 0;
      response->resulting_fsm = query_fsm();
      response->transitions.assign(transitions.begin(), transitions.end());
      response->message = "zero torque confirmed; physical support was assumed";
      last_fault_.clear();
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->resulting_fsm = -1;
      response->transitions.clear();
      response->message = error.what();
      remember_failure(error);
    }
  }

  void get_control_state(
    const std::shared_ptr<GetControlState::Request> &, const std::shared_ptr<GetControlState::Response> & response)
  {
    try {
      std::lock_guard<std::mutex> lock(rpc_mutex_);
      const std::string owner = query_owner();
      const int fsm = owner == expected_owner_ ? fresh_observed_fsm() : -1;
      response->ready = owner == expected_owner_ && fsm == kFsmLocomotion && velocity_ready_;
      response->armed = owner == expected_owner_ && fsm != kFsmZeroTorque;
      response->fsm_id = fsm;
      response->owner = owner;
      response->bridge_state = bridge_state_;
      response->command_age_s = command_age().value_or(-1.0);
      response->last_rpc_code = last_rpc_code_;
      response->fault = last_fault_;
    } catch (const std::exception & error) {
      response->ready = false;
      response->armed = false;
      response->fsm_id = -1;
      response->owner = "unknown";
      response->bridge_state = "fault";
      response->command_age_s = -1.0;
      response->last_rpc_code = last_rpc_code_;
      response->fault = error.what();
      remember_failure(error);
    }
  }

  void start_mapping(
    const std::shared_ptr<SlamTrigger::Request> &, const std::shared_ptr<SlamTrigger::Response> & response)
  {
    run_slam_trigger(response, kApiStartMapping, "mapping started", [] (Json & payload) {
      payload["data"]["slam_type"] = "indoor";
    });
  }

  void close_slam(
    const std::shared_ptr<SlamTrigger::Request> &, const std::shared_ptr<SlamTrigger::Response> & response)
  {
    run_slam_trigger(response, kApiCloseSlam, "SLAM closed", [] (Json &) {});
  }

  template<typename F>
  void run_slam_trigger(
    const std::shared_ptr<SlamTrigger::Response> & response, int api, const std::string & fallback, F fill)
  {
    try {
      require_state_changes();
      Json payload;
      fill(payload);
      const auto result = rpc_ok(*slam_, api, compact_json(payload));
      const Json decoded = parse_json(result.data, "SLAM response");
      const int code = decoded.value("errorCode", -1);
      if (!decoded.value("succeed", false) || code != 0) {
        throw g1_robot_interface::RpcError(decoded.value("info", fallback), code);
      }
      response->success = true;
      response->error_code = code;
      response->message = decoded.value("info", fallback);
      last_fault_.clear();
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->message = error.what();
      remember_failure(error);
    }
  }

  void save_map(
    const std::shared_ptr<SaveMap::Request> & request, const std::shared_ptr<SaveMap::Response> & response)
  {
    try {
      require_state_changes();
      const auto path = resolve_map_path(map_root_, request->filename);
      std::filesystem::create_directories(path.parent_path());
      Json payload;
      payload["data"]["address"] = path.string();
      const auto result = rpc_ok(*slam_, kApiEndMapping, compact_json(payload));
      const Json decoded = parse_json(result.data, "SLAM save response");
      const int code = decoded.value("errorCode", -1);
      if (!decoded.value("succeed", false) || code != 0) throw g1_robot_interface::RpcError("map save failed", code);
      response->success = true;
      response->error_code = code;
      response->resolved_path = path.string();
      response->message = decoded.value("info", "map saved");
      last_fault_.clear();
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->resolved_path.clear();
      response->message = error.what();
      remember_failure(error);
    }
  }

  void load_map(
    const std::shared_ptr<LoadMap::Request> & request, const std::shared_ptr<LoadMap::Response> & response)
  {
    try {
      require_state_changes();
      const auto path = resolve_map_path(map_root_, request->filename);
      if (!std::filesystem::is_regular_file(path)) throw std::runtime_error("map file does not exist");
      const auto & pose = request->initial_pose;
      const auto & p = pose.position;
      const auto & q = pose.orientation;
      const double norm = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
      if (!std::isfinite(norm) || std::abs(norm - 1.0) > 0.05 ||
        !std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.z))
      {
        throw std::runtime_error("initial pose is invalid");
      }
      Json payload;
      payload["data"] = {
        {"x", p.x}, {"y", p.y}, {"z", p.z},
        {"q_x", q.x}, {"q_y", q.y}, {"q_z", q.z}, {"q_w", q.w},
        {"address", path.string()}};
      const auto result = rpc_ok(*slam_, kApiInitializePose, compact_json(payload));
      const Json decoded = parse_json(result.data, "SLAM load response");
      const int code = decoded.value("errorCode", -1);
      if (!decoded.value("succeed", false) || code != 0) throw g1_robot_interface::RpcError("map load failed", code);
      response->success = true;
      response->error_code = code;
      response->resolved_path = path.string();
      response->message = decoded.value("info", "map loaded and pose initialized");
      last_fault_.clear();
    } catch (const std::exception & error) {
      response->success = false;
      response->error_code = error_code(error);
      response->resolved_path.clear();
      response->message = error.what();
      remember_failure(error);
    }
  }

  void on_safe_velocity(const geometry_msgs::msg::Twist::SharedPtr message)
  {
    const auto finite = [](double value) { return std::isfinite(value); };
    if (!finite(message->linear.x) || !finite(message->linear.y) ||
      !finite(message->linear.z) || !finite(message->angular.x) ||
      !finite(message->angular.y) || !finite(message->angular.z) ||
      std::abs(message->linear.z) > 1.0e-6 || std::abs(message->angular.x) > 1.0e-6 ||
      std::abs(message->angular.y) > 1.0e-6)
    {
      invalidate_command("non-finite or non-planar safe command");
      remember_failure(std::runtime_error("invalid safe velocity command"));
      return;
    }
    std::lock_guard<std::mutex> lock(command_mutex_);
    latest_command_ = {
      std::clamp(static_cast<double>(message->linear.x), -max_velocity_x_, max_velocity_x_),
      std::clamp(static_cast<double>(message->linear.y), -max_velocity_y_, max_velocity_y_),
      std::clamp(static_cast<double>(message->angular.z), -max_velocity_yaw_, max_velocity_yaw_)};
    last_command_ = std::chrono::steady_clock::now();
    if (!is_zero(latest_command_)) stop_refresh_remaining_ = stop_refresh_count_;
  }

  void on_fsm_state(const unitree_hg::msg::SportModeState::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(fsm_mutex_);
    observed_fsm_ = static_cast<int>(message->fsm_id);
    last_fsm_state_ = std::chrono::steady_clock::now();
  }

  int fresh_observed_fsm() const
  {
    std::lock_guard<std::mutex> lock(fsm_mutex_);
    if (!last_fsm_state_) throw std::runtime_error("no live FSM state received");
    const double age = std::chrono::duration<double>(
      std::chrono::steady_clock::now() - *last_fsm_state_).count();
    if (age > fsm_state_timeout_s_) throw std::runtime_error("live FSM state is stale");
    return observed_fsm_;
  }

  void state_tick()
  {
    if (!velocity_configuration_enabled() || motion_stop_latched_) {
      velocity_ready_ = false;
      bridge_state_ = velocity_configuration_enabled() ? "stop_latched" : "disabled";
      return;
    }
    try {
      std::lock_guard<std::mutex> lock(rpc_mutex_);
      velocity_owner_ = query_owner();
      velocity_fsm_ = velocity_owner_ == expected_owner_ ? fresh_observed_fsm() : -1;
      velocity_ready_ = velocity_owner_ == expected_owner_ && velocity_fsm_ == kFsmLocomotion;
      last_state_check_ = std::chrono::steady_clock::now();
      bridge_state_ = velocity_ready_ ? "ready" : "not_ready";
      if (velocity_ready_) {
        // A transient SetVelocity RPC timeout must not permanently poison the
        // navigation gate. Owner/FSM are revalidated here; once both are
        // healthy, allow the guard to accept the next command again.
        last_fault_.clear();
      } else {
        invalidate_command("owner/FSM validation failed");
      }
    } catch (const std::exception & error) {
      velocity_ready_ = false;
      bridge_state_ = "fault";
      remember_failure(error);
    }
  }

  void velocity_tick()
  {
    if (!velocity_configuration_enabled()) return;
    if (motion_stop_latched_) {
      refresh_latched_stop();
      return;
    }
    if (!state_is_fresh()) {
      invalidate_command("owner/FSM validation expired");
      bridge_state_ = "state_stale";
      return;
    }
    const auto now = std::chrono::steady_clock::now();
    std::array<double, 3> command{};
    std::optional<SteadyPoint> command_stamp;
    int stop_remaining = 0;
    bool nonzero_was_sent = false;
    {
      std::lock_guard<std::mutex> lock(command_mutex_);
      command = latest_command_;
      command_stamp = last_command_;
      stop_remaining = stop_refresh_remaining_;
      nonzero_was_sent = nonzero_was_sent_;
    }
    const bool fresh = command_stamp &&
      std::chrono::duration<double>(now - *command_stamp).count() <= command_timeout_s_;
    if (!fresh && !nonzero_was_sent && stop_remaining <= 0) {
      bridge_state_ = "idle";
      return;
    }
    const std::array<double, 3> outgoing = fresh ? command : std::array<double, 3>{0.0, 0.0, 0.0};
    if (!velocity_pacer_.due(outgoing, now)) return;
    if (!rpc_mutex_.try_lock()) return;
    try {
      Json payload;
      payload["velocity"] = {outgoing[0], outgoing[1], outgoing[2]};
      payload["duration"] = command_duration_s_;
      const auto result = sport_->call(kApiSetVelocity, compact_json(payload), velocity_rpc_timeout_s_);
      last_rpc_code_ = result.code;
      if (result.code != 0) throw g1_robot_interface::RpcError("Unitree velocity RPC failed", result.code);
      velocity_pacer_.sent(outgoing, now);
      if (is_zero(outgoing)) {
        std::lock_guard<std::mutex> lock(command_mutex_);
        nonzero_was_sent_ = false;
        if (!fresh) stop_refresh_remaining_ = std::max(0, stop_refresh_remaining_ - 1);
        bridge_state_ = fresh ? "stopped" : "stale_stopped";
      } else {
        std::lock_guard<std::mutex> lock(command_mutex_);
        nonzero_was_sent_ = true;
        bridge_state_ = "active";
        last_fault_.clear();
      }
    } catch (const std::exception & error) {
      bridge_state_ = "fault";
      remember_failure(error);
      invalidate_command("velocity RPC failed");
    }
    rpc_mutex_.unlock();
  }

  void refresh_latched_stop()
  {
    int remaining = 0;
    {
      std::lock_guard<std::mutex> lock(command_mutex_);
      remaining = stop_refresh_remaining_;
    }
    if (remaining <= 0 || !rpc_mutex_.try_lock()) return;
    try {
      Json payload;
      payload["velocity"] = {0.0, 0.0, 0.0};
      payload["duration"] = 1.0;
      const auto result = sport_->call(kApiSetVelocity, compact_json(payload), velocity_rpc_timeout_s_);
      last_rpc_code_ = result.code;
      if (result.code != 0) throw g1_robot_interface::RpcError("latched stop refresh failed", result.code);
      std::lock_guard<std::mutex> lock(command_mutex_);
      stop_refresh_remaining_ = std::max(0, stop_refresh_remaining_ - 1);
      bridge_state_ = "stop_latched";
    } catch (const std::exception & error) {
      bridge_state_ = "stop_fault";
      remember_failure(error);
    }
    rpc_mutex_.unlock();
  }

  bool state_is_fresh() const
  {
    return velocity_ready_ && last_state_check_ &&
      std::chrono::duration<double>(std::chrono::steady_clock::now() - *last_state_check_).count() <= state_validity_s_;
  }

  std::optional<double> command_age() const
  {
    std::lock_guard<std::mutex> lock(command_mutex_);
    if (!last_command_) return std::nullopt;
    return std::max(0.0, std::chrono::duration<double>(
      std::chrono::steady_clock::now() - *last_command_).count());
  }

  void invalidate_command(const std::string & reason)
  {
    std::lock_guard<std::mutex> lock(command_mutex_);
    const bool had_command = last_command_.has_value() || nonzero_was_sent_;
    latest_command_ = {0.0, 0.0, 0.0};
    last_command_.reset();
    if (nonzero_was_sent_) stop_refresh_remaining_ = stop_refresh_count_;
    if (had_command && velocity_configuration_enabled()) {
      RCLCPP_WARN_THROTTLE(get_logger(), *get_clock(), 2000, "velocity command invalidated: %s", reason.c_str());
    }
  }

  void publish_health()
  {
    bool ready = velocity_configuration_enabled() && !motion_stop_latched_ && velocity_ready_ &&
      velocity_owner_ == expected_owner_ && velocity_fsm_ == kFsmLocomotion && last_fault_.empty();
    uint16_t code = ready ? kHealthy : kDisabled;
    std::string reason = ready ? "healthy" : bridge_state_;
    if (velocity_configuration_enabled() && !ready) {
      code = velocity_owner_ != expected_owner_ ? kOwnerMismatch :
        (velocity_fsm_ != kFsmLocomotion ? kFsmMismatch : kFault);
      if (!last_fault_.empty()) reason = last_fault_;
    }
    health_publisher_->publish(make_health(this, ready, code, reason));
  }

  void remember_failure(const std::exception & error)
  {
    last_fault_ = std::string(typeid(error).name()) + ": " + error.what();
    if (const auto * rpc = dynamic_cast<const g1_robot_interface::RpcError *>(&error)) {
      last_rpc_code_ = rpc->code;
    }
  }

  static int error_code(const std::exception & error)
  {
    const auto * rpc = dynamic_cast<const g1_robot_interface::RpcError *>(&error);
    return rpc ? rpc->code : -1;
  }

  std::string expected_owner_;
  std::filesystem::path map_root_;
  bool allow_state_changes_{false};
  bool enable_velocity_commands_{false};
  double rpc_timeout_s_{3.0};
  double fsm_timeout_s_{15.0};
  double poll_interval_s_{0.25};
  int zero_command_attempts_{5};
  g1_robot_interface::VelocityRpcPacer velocity_pacer_;
  double command_timeout_s_{0.25};
  double command_duration_s_{0.20};
  double command_rate_hz_{10.0};
  double state_check_period_s_{0.50};
  double state_validity_s_{1.0};
  double fsm_state_timeout_s_{0.25};
  double velocity_rpc_timeout_s_{0.20};
  int stop_refresh_count_{5};
  double max_velocity_x_{0.30};
  double max_velocity_y_{0.30};
  double max_velocity_yaw_{1.0};
  int last_rpc_code_{0};
  std::string last_fault_;
  std::string bridge_state_{"disabled"};
  std::string velocity_owner_{"unknown"};
  int velocity_fsm_{-1};
  int observed_fsm_{-1};
  bool velocity_ready_{false};
  bool motion_stop_latched_{true};
  bool nonzero_was_sent_{false};
  int stop_refresh_remaining_{0};
  std::optional<SteadyPoint> last_command_;
  std::optional<SteadyPoint> last_state_check_;
  std::optional<SteadyPoint> last_fsm_state_;
  std::array<double, 3> latest_command_{0.0, 0.0, 0.0};
  mutable std::mutex rpc_mutex_;
  mutable std::mutex command_mutex_;
  mutable std::mutex fsm_mutex_;
  std::unique_ptr<g1_robot_interface::RpcClient> sport_;
  std::unique_ptr<g1_robot_interface::RpcClient> switcher_;
  std::unique_ptr<g1_robot_interface::RpcClient> slam_;
  rclcpp::CallbackGroup::SharedPtr service_group_;
  rclcpp::CallbackGroup::SharedPtr response_group_;
  rclcpp::CallbackGroup::SharedPtr velocity_group_;
  rclcpp::CallbackGroup::SharedPtr state_group_;
  rclcpp::Publisher<g1_nav_interfaces::msg::SafetyStatus>::SharedPtr health_publisher_;
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr command_subscription_;
  rclcpp::Subscription<unitree_hg::msg::SportModeState>::SharedPtr fsm_subscription_;
  rclcpp::TimerBase::SharedPtr velocity_timer_;
  rclcpp::TimerBase::SharedPtr state_timer_;
  rclcpp::TimerBase::SharedPtr health_timer_;
  rclcpp::Service<PrepareStand>::SharedPtr prepare_stand_service_;
  rclcpp::Service<PrepareLocomotion>::SharedPtr prepare_locomotion_service_;
  rclcpp::Service<StopMotion>::SharedPtr stop_service_;
  rclcpp::Service<ZeroTorque>::SharedPtr zero_torque_service_;
  rclcpp::Service<GetControlState>::SharedPtr control_state_service_;
  rclcpp::Service<SlamTrigger>::SharedPtr start_mapping_service_;
  rclcpp::Service<SlamTrigger>::SharedPtr close_slam_service_;
  rclcpp::Service<SaveMap>::SharedPtr save_map_service_;
  rclcpp::Service<LoadMap>::SharedPtr load_map_service_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::executors::MultiThreadedExecutor executor(rclcpp::ExecutorOptions(), 4);
  auto node = std::make_shared<RobotInterfaceNode>();
  executor.add_node(node);
  executor.spin();
  rclcpp::shutdown();
  return 0;
}
