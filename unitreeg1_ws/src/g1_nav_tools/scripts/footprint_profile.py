#!/usr/bin/env python3
"""Apply one validated footprint profile to both active Nav2 costmaps.

The local footprint topic is also the g1_cloud_filter's dynamic polygon input,
so publishing global first and local last makes the local controller and sensor
self-mask switch together after the global planner is ready.
"""

import argparse
import json
import signal
import time

import rclpy
from geometry_msgs.msg import Point32, Polygon
from lifecycle_msgs.srv import GetState
from lifecycle_msgs.msg import State
from nav2_msgs.msg import Costmap
from nav2_msgs.srv import ClearEntireCostmap
from rcl_interfaces.srv import SetParameters, SetParametersAtomically
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile, ReliabilityPolicy


PROFILES = {
    "robot": (
        (0.25, 0.275),
        (-0.25, 0.275),
        (-0.25, -0.275),
        (0.25, -0.275),
    ),
    "carrying": (
        # Held-box returns reached x=0.45 m. Use that measured front edge
        # for close-clearance testing, removing the previous 5 cm margin.
        # Keep the full lateral envelope of the hands and payload.
        (0.45, 0.30),
        (-0.25, 0.30),
        (-0.25, -0.30),
        (0.45, -0.30),
    ),
    # Final box-pick approach only. The G1 body is about 0.20 m thick, while
    # the normal 0.50 m walking envelope deliberately includes foot swing.
    # A 0.10 m front edge lets Nav2 reach a box whose center target is 0.30 m
    # away (box half-length 0.1775 m) without disabling collision checking.
    # Keep the 0.50 m width of the operator's pre-approach live footprint.
    # Using the normal 0.55 m envelope here widened it during approach and
    # falsely blocked the start beside the right/rear obstacle at ~0.30 m.
    "alignment": (
        (0.10, 0.25),
        (-0.25, 0.25),
        (-0.25, -0.25),
        (0.10, -0.25),
    ),
}


# Match the planner model and downstream command limits when payload mode changes.
# +Y is left; preserve the operator-requested gentler rightward movement.
MOTION_PROFILES = {
    "robot": {
        "controller": {"FollowPath.vx_max": 0.40, "FollowPath.vx_min": -0.40,
                       "FollowPath.vy_max": 0.18, "FollowPath.wz_max": 0.80},
        "smoother": {"max_velocity": [0.40, 0.18, 0.80],
                     "min_velocity": [-0.40, -0.05, -0.80],
                     "max_accel": [0.60, 0.30, 2.50],
                     "max_decel": [-0.60, -0.30, -2.50]},
    },

}
# Roll back payload-specific speed tuning after attended trials stalled.
# Keep geometry changes independent from gait-speed calibration.
MOTION_PROFILES["carrying"] = MOTION_PROFILES["robot"]


def polygon_message(profile: str) -> Polygon:
    message = Polygon()
    message.points = [Point32(x=float(x), y=float(y), z=0.0)
                      for x, y in PROFILES[profile]]
    return message


class ProfilePublisher(Node):
    def __init__(self, global_topic: str, local_topic: str):
        super().__init__("g1_footprint_profile")
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE)
        self.global_publisher = self.create_publisher(Polygon, global_topic, qos)
        self.local_publisher = self.create_publisher(Polygon, local_topic, qos)

    def wait_for_motion_nodes(self, timeout_s: float) -> tuple[bool, str]:
        # Humble installs smoother dynamic callbacks on activation. Updating
        # an inactive node can change the parameter value without changing its
        # cached runtime limits, so a successful parameter reply is not enough.
        for name in ("/velocity_smoother", "/controller_server"):
            client = self.create_client(GetState, name + "/get_state")
            try:
                deadline = time.monotonic() + timeout_s
                if not client.wait_for_service(timeout_sec=timeout_s):
                    return False, name + " lifecycle service unavailable"
                active = False
                while time.monotonic() < deadline:
                    future = client.call_async(GetState.Request())
                    rclpy.spin_until_future_complete(
                        self, future, timeout_sec=max(0.0, deadline - time.monotonic()))
                    if not future.done() or future.result() is None:
                        break
                    if future.result().current_state.id == State.PRIMARY_STATE_ACTIVE:
                        active = True
                        break
                    rclpy.spin_once(self, timeout_sec=0.05)
                if not active:
                    return False, name + " is not active; motion limits not applied"
            finally:
                self.destroy_client(client)
        return True, ""

    def apply_motion_profile(self, profile: str, timeout_s: float) -> tuple[bool, str]:
        # Alignment keeps the profile it entered with. Applying robot on exit
        # restores normal navigation. Carrying uses the same restored limits.
        settings = MOTION_PROFILES.get(profile)
        if settings is None:
            return True, ""
        for group, node_name in (("smoother", "/velocity_smoother"),
                                 ("controller", "/controller_server")):
            client = self.create_client(SetParametersAtomically,
                                        node_name + "/set_parameters_atomically")
            try:
                if not client.wait_for_service(timeout_sec=timeout_s):
                    return False, node_name + " motion parameter service unavailable"
                request = SetParametersAtomically.Request()
                request.parameters = [Parameter(name, value=value).to_parameter_msg()
                                      for name, value in settings[group].items()]
                future = client.call_async(request)
                rclpy.spin_until_future_complete(self, future, timeout_sec=timeout_s)
                if not future.done() or future.result() is None:
                    return False, node_name + " motion profile update timed out"
                result = future.result().result
                if not result.successful:
                    return False, node_name + " rejected motion profile: " + result.reason
            finally:
                self.destroy_client(client)
        return True, ""

    def set_double_param(self, node_names: tuple[str, ...], param_name: str,
                         value: float, timeout_s: float) -> tuple[bool, str]:
        """Set one double parameter on each node in node_names — shared by
        the costmap inflation_layer params (2 nodes) and the controller_server
        MPPI critic params (1 node) below."""
        parameter = Parameter(
            param_name, Parameter.Type.DOUBLE, float(value),
        ).to_parameter_msg()
        for node_name in node_names:
            client = self.create_client(SetParameters, f"{node_name}/set_parameters")
            if not client.wait_for_service(timeout_sec=timeout_s):
                return False, f"{node_name} parameter service unavailable"
            request = SetParameters.Request()
            request.parameters = [parameter]
            future = client.call_async(request)
            rclpy.spin_until_future_complete(self, future, timeout_sec=timeout_s)
            if not future.done() or future.result() is None:
                return False, f"{node_name} {param_name} update timed out"
            results = future.result().results
            if not results or not results[0].successful:
                reason = results[0].reason if results else "empty parameter response"
                return False, f"{node_name} rejected {param_name}: {reason}"
        return True, ""

    def wait_for_consumers(self, timeout_s: float) -> tuple[bool, str]:
        deadline = time.monotonic() + timeout_s
        while rclpy.ok() and time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
            if (self.global_publisher.get_subscription_count() > 0 and
                    self.local_publisher.get_subscription_count() >= 2):
                return True, ""
        missing = []
        if self.global_publisher.get_subscription_count() == 0:
            missing.append("global costmap is not active")
        local_count = self.local_publisher.get_subscription_count()
        if local_count == 0:
            missing.append("local costmap and cloud filter are unavailable")
        elif local_count < 2:
            missing.append("local costmap is not active")
        return False, "; ".join(missing)

    def apply(self, profile: str) -> None:
        message = polygon_message(profile)
        # Repeat briefly to tolerate endpoint discovery immediately after a
        # lifecycle transition. Reliable DDS handles acknowledgement/delivery.
        for _ in range(3):
            self.global_publisher.publish(message)
            rclpy.spin_once(self, timeout_sec=0.05)
            self.local_publisher.publish(message)
            rclpy.spin_once(self, timeout_sec=0.10)

    def refresh_costmaps(self, timeout_s: float) -> tuple[bool, str]:
        """Clear stale payload marks, then wait for two fresh updates per map."""
        for kind in ("global", "local"):
            client = self.create_client(
                ClearEntireCostmap, f"/{kind}_costmap/clear_entirely_{kind}_costmap")
            if not client.wait_for_service(timeout_sec=timeout_s):
                return False, f"{kind} costmap clear service unavailable"
            future = client.call_async(ClearEntireCostmap.Request())
            rclpy.spin_until_future_complete(self, future, timeout_sec=timeout_s)
            if not future.done() or future.result() is None:
                return False, f"{kind} costmap refresh timed out"
        samples = {"global": 0, "local": 0}
        subscriptions = []
        for kind in samples:
            def received(_message, key=kind):
                samples[key] += 1
            subscriptions.append(self.create_subscription(
                Costmap, f"/{kind}_costmap/costmap_raw", received, 10))
        try:
            deadline = time.monotonic() + timeout_s
            while rclpy.ok() and time.monotonic() < deadline:
                rclpy.spin_once(self, timeout_sec=0.05)
                if all(count >= 2 for count in samples.values()):
                    return True, ""
            return False, "fresh local/global costmap updates unavailable after profile change"
        finally:
            for subscription in subscriptions:
                self.destroy_subscription(subscription)

    def sync_footprint_parameters(self, profile: str, timeout_s: float) -> tuple[bool, str]:
        parameter = Parameter("footprint", value=json.dumps(PROFILES[profile])).to_parameter_msg()
        for kind in ("global", "local"):
            name = f"/{kind}_costmap/{kind}_costmap"
            client = self.create_client(SetParameters, name + "/set_parameters")
            if not client.wait_for_service(timeout_sec=timeout_s):
                return False, name + " parameter service unavailable"
            request = SetParameters.Request(); request.parameters = [parameter]
            future = client.call_async(request)
            rclpy.spin_until_future_complete(self, future, timeout_sec=timeout_s)
            if not future.done() or future.result() is None:
                return False, name + " footprint parameter update timed out"
            results = future.result().results
            if not results or not results[0].successful:
                return False, name + " rejected footprint parameter update"
        return True, ""


def emit(event: str, **values) -> None:
    print(json.dumps({"event": event, **values}), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True, choices=sorted(PROFILES))
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--global-topic", default="/global_costmap/footprint")
    parser.add_argument("--local-topic", default="/local_costmap/footprint")
    parser.add_argument("--inflation-radius", type=float, default=None)
    parser.add_argument("--refresh-costmaps", action="store_true",
                        help="clear stale payload cells and wait for fresh costmap updates")
    parser.add_argument("--cost-scaling-factor", type=float, default=None)
    parser.add_argument("--cost-weight", type=float, default=None,
                        help="MPPI FollowPath.CostCritic.cost_weight (controller_server)")
    parser.add_argument("--critical-cost", type=float, default=None,
                        help="MPPI FollowPath.CostCritic.critical_cost (controller_server)")
    args = parser.parse_args()
    if not 0.1 <= args.timeout <= 30.0:
        parser.error("--timeout must be between 0.1 and 30 seconds")
    if args.inflation_radius is not None and not 0.0 <= args.inflation_radius <= 4.0:
        parser.error("--inflation-radius must be between 0.0 and 4.0")
    if args.cost_scaling_factor is not None and not 0.1 <= args.cost_scaling_factor <= 20.0:
        parser.error("--cost-scaling-factor must be between 0.1 and 20.0")
    if args.cost_weight is not None and not 0.1 <= args.cost_weight <= 50.0:
        parser.error("--cost-weight must be between 0.1 and 50.0")
    if args.critical_cost is not None and not 1.0 <= args.critical_cost <= 100000.0:
        parser.error("--critical-cost must be between 1.0 and 100000.0")

    rclpy.init()
    node = ProfilePublisher(args.global_topic, args.local_topic)
    interrupted = False

    def stop(*_):
        nonlocal interrupted
        interrupted = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        ready, missing = node.wait_for_consumers(args.timeout)
        if interrupted:
            emit("cancelled", message="footprint change cancelled")
            return 130
        if not ready:
            emit("blocked", message=f"footprint consumers unavailable: {missing}")
            return 3
        if args.profile in MOTION_PROFILES:
            active, detail = node.wait_for_motion_nodes(args.timeout)
            if not active:
                emit("blocked", message=detail)
                return 3
        motion_ready, detail = node.apply_motion_profile(args.profile, args.timeout)
        if not motion_ready:
            emit("blocked", message=detail)
            return 3
        costmap_nodes = ("/local_costmap/local_costmap", "/global_costmap/global_costmap")
        if args.inflation_radius is not None:
            updated, detail = node.set_double_param(
                costmap_nodes, "inflation_layer.inflation_radius",
                args.inflation_radius, args.timeout)
            if not updated:
                emit("blocked", message=detail)
                return 3
        if args.cost_scaling_factor is not None:
            updated, detail = node.set_double_param(
                costmap_nodes, "inflation_layer.cost_scaling_factor",
                args.cost_scaling_factor, args.timeout)
            if not updated:
                emit("blocked", message=detail)
                return 3
        if args.cost_weight is not None:
            updated, detail = node.set_double_param(
                ("/controller_server",), "FollowPath.CostCritic.cost_weight",
                args.cost_weight, args.timeout)
            if not updated:
                emit("blocked", message=detail)
                return 3
        if args.critical_cost is not None:
            updated, detail = node.set_double_param(
                ("/controller_server",), "FollowPath.CostCritic.critical_cost",
                args.critical_cost, args.timeout)
            if not updated:
                emit("blocked", message=detail)
                return 3
        if args.refresh_costmaps:
            synced, detail = node.sync_footprint_parameters(args.profile, args.timeout)
            if not synced:
                emit("blocked", message=detail)
                return 3
        node.apply(args.profile)
        if args.refresh_costmaps:
            refreshed, detail = node.refresh_costmaps(args.timeout)
            if not refreshed:
                emit("blocked", message=detail)
                return 3
        emit("result", success=True, profile=args.profile,
             costmaps_refreshed=args.refresh_costmaps,
             motion_profile=MOTION_PROFILES.get(args.profile),
             inflation_radius=args.inflation_radius,
             cost_scaling_factor=args.cost_scaling_factor,
             cost_weight=args.cost_weight,
             critical_cost=args.critical_cost,
             points=[list(point) for point in PROFILES[args.profile]])
        return 0
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
