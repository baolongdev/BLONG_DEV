#!/usr/bin/env python3
"""Read-only, phase-aware health report for the guarded G1 Nav2 chain."""

import argparse
import json
import math
import subprocess
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient
from action_msgs.msg import GoalStatus, GoalStatusArray
from g1_nav_interfaces.msg import SafetyStatus, VelocityMuxState
from g1_nav_interfaces.srv import GetControlState
from lifecycle_msgs.srv import GetState
from nav2_msgs.msg import Costmap
from nav2_msgs.action import NavigateToPose
from nav2_msgs.srv import ManageLifecycleNodes
from nav_msgs.msg import Odometry, Path
from tf2_msgs.msg import TFMessage


REQUIRED_SAFETY = ("cloud_filter", "body_tf", "localization_adapter", "robot_interface", "velocity_guard")
ACTIVE_GOAL_STATES = (GoalStatus.STATUS_ACCEPTED, GoalStatus.STATUS_EXECUTING, GoalStatus.STATUS_CANCELING)
GOAL_NAMES = {
    GoalStatus.STATUS_UNKNOWN: "UNKNOWN", GoalStatus.STATUS_ACCEPTED: "ACCEPTED",
    GoalStatus.STATUS_EXECUTING: "EXECUTING", GoalStatus.STATUS_CANCELING: "CANCELING",
    GoalStatus.STATUS_SUCCEEDED: "SUCCEEDED", GoalStatus.STATUS_CANCELED: "CANCELED",
    GoalStatus.STATUS_ABORTED: "ABORTED",
}


def classify(report):
    blockers = []
    warnings = []
    if report.get("systemd") != "active":
        blockers.append(f"g1-nav-controller.service is {report.get('systemd', 'unknown')}")
    if not report.get("navigate_to_pose_server"):
        blockers.append("NavigateToPose action server unavailable")
    control = report.get("control_state")
    if not control:
        blockers.append("robot control state unavailable")
    else:
        if not control["ready"]:
            blockers.append("robot interface reports ready=false")
        if control["owner"] != "ai":
            blockers.append(f"motion owner is {control['owner']!r}, expected 'ai'")
        if control["fsm_id"] != 500:
            blockers.append(f"FSM is {control['fsm_id']}, expected 500")
        if control["fault"]:
            blockers.append(f"robot interface fault: {control['fault']}")
    for name in REQUIRED_SAFETY:
        item = report.get("safety", {}).get(name)
        if not item:
            blockers.append(f"safety status missing: {name}")
        elif item.get("age_s", 999) > .75:
            blockers.append(f"safety status stale: {name} ({item['age_s']:.2f}s)")
        elif not item["ready"]:
            blockers.append(f"{name}: {item['reason']}")
    for name, state in report.get("lifecycle", {}).items():
        if state != "active":
            blockers.append(f"{name} lifecycle is {state}")
    if not report.get("tf", {}).get("map_to_odom_fresh"):
        blockers.append("map→odom transform is unavailable or stale")
    if not report.get("tf", {}).get("odom_to_base_fresh"):
        blockers.append("odom→base_footprint transform is unavailable or stale")
    mux = report.get("mux")
    goal_active = report.get("goal", {}).get("active", False)
    if not mux:
        blockers.append("velocity mux state unavailable")
    elif mux.get("age_s", 999) > .75:
        blockers.append(f"velocity mux state stale ({mux['age_s']:.2f}s)")
    elif mux["active_source"] != "navigation":
        blockers.append(f"velocity mux source is {mux['active_source']!r}, expected 'navigation'")
    elif goal_active and not mux["source_fresh"]:
        blockers.append("navigation goal is active but the selected velocity source is stale")
    elif not goal_active and not mux["source_fresh"]:
        warnings.append("navigation source is stale while idle (normal until a goal produces commands)")
    for name in ("local", "global"):
        cm = report.get("costmaps", {}).get(name)
        if not cm:
            blockers.append(f"{name} costmap unavailable")
        elif cm.get("age_s", 999) > 1.5:
            blockers.append(f"{name} costmap stale ({cm['age_s']:.2f}s)")
    if report.get("robot_cost", {}).get("lethal"):
        blockers.append("robot center lies in a lethal local-costmap cell")
    if report.get("goal_cost", {}).get("lethal"):
        blockers.append("requested goal lies in lethal global-costmap space")
    report["blockers"] = blockers
    report["warnings"] = warnings
    report["ready"] = not blockers
    return report


class NavDoctor(Node):
    def __init__(self, goal):
        super().__init__("g1_nav_doctor")
        self.goal = goal
        self.started = time.monotonic()
        self.data = {"safety": {}, "lifecycle": {}, "tf": {}, "costmaps": {}, "goal": {}}
        self.received = {}
        qos_latched = rclpy.qos.QoSProfile(depth=1, reliability=rclpy.qos.ReliabilityPolicy.RELIABLE,
            durability=rclpy.qos.DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(SafetyStatus, "/g1/safety/status", self.on_safety, 20)
        self.create_subscription(VelocityMuxState, "/g1/velocity_mux/state", self.on_mux, qos_latched)
        self.create_subscription(GoalStatusArray, "/navigate_to_pose/_action/status", self.on_goal, 10)
        self.create_subscription(Costmap, "/local_costmap/costmap_raw", lambda m: self.on_costmap("local", m), 10)
        self.create_subscription(Costmap, "/global_costmap/costmap_raw", lambda m: self.on_costmap("global", m), 10)
        self.create_subscription(Odometry, "/odom", self.on_odom, 20)
        self.create_subscription(Path, "/plan", lambda m: self.mark("plan", m), 10)
        self.create_subscription(TFMessage, "/tf", self.on_tf, 50)
        self.control = self.create_client(GetControlState, "/g1/robot/get_control_state")
        self.lifecycle_clients = {
            name: self.create_client(GetState, f"/{name}/get_state") for name in
            ("controller_server", "planner_server", "bt_navigator", "velocity_smoother")}
        self.nav_action = ActionClient(self, NavigateToPose, "/navigate_to_pose")
        self.nav_lifecycle_manager = self.create_client(
            ManageLifecycleNodes, "/lifecycle_manager_navigation/manage_nodes"
        )

    def stamp_age(self, stamp):
        seconds = float(stamp.sec) + float(stamp.nanosec) * 1e-9
        return max(0.0, self.get_clock().now().nanoseconds * 1e-9 - seconds)

    def mark(self, name, message):
        self.received[name] = (message, time.monotonic())

    def on_safety(self, m):
        self.data["safety"][m.component_name] = {"ready": bool(m.ready), "code": int(m.reason_code), "reason": m.reason,
            "age_s": self.stamp_age(m.stamp)}
        self.received[f"safety:{m.component_name}"] = (m, time.monotonic())

    def on_mux(self, m):
        self.data["mux"] = {"requested_source": m.requested_source, "active_source": m.active_source,
            "source_fresh": bool(m.source_fresh), "output_zero": bool(m.output_zero), "message": m.message,
            "age_s": self.stamp_age(m.stamp)}
        self.mark("mux", m)

    def on_goal(self, m):
        statuses = list(m.status_list)
        latest = statuses[-1] if statuses else None
        self.data["goal"] = {"active": any(s.status in ACTIVE_GOAL_STATES for s in statuses),
            "latest_status": GOAL_NAMES.get(latest.status, str(latest.status)) if latest else "NONE"}
        self.mark("goal", m)

    def on_costmap(self, name, m):
        self.received[f"costmap:{name}"] = (m, time.monotonic())

    def on_odom(self, m):
        self.mark("odom", m)

    def on_tf(self, m):
        now = time.monotonic()
        for t in m.transforms:
            if t.header.frame_id == "map" and t.child_frame_id == "odom": self.received["tf:map_odom"] = (t, now)
            if t.header.frame_id == "odom" and t.child_frame_id == "base_footprint": self.received["tf:odom_base"] = (t, now)

    def call(self, client, request, timeout=2.0):
        if not client.wait_for_service(timeout_sec=min(timeout, .8)): return None
        future = client.call_async(request)
        rclpy.spin_until_future_complete(self, future, timeout_sec=timeout)
        return future.result() if future.done() and not future.exception() else None

    def finish(self):
        self.data["navigate_to_pose_server"] = self.nav_action.wait_for_server(timeout_sec=.2)
        cs = self.call(self.control, GetControlState.Request(), 3.5)
        if cs:
            self.data["control_state"] = {"ready": bool(cs.ready), "armed": bool(cs.armed), "fsm_id": int(cs.fsm_id),
                "owner": cs.owner, "bridge_state": cs.bridge_state, "command_age_s": float(cs.command_age_s), "fault": cs.fault}
        for name, client in self.lifecycle_clients.items():
            st = self.call(client, GetState.Request(), 1.0)
            self.data["lifecycle"][name] = st.current_state.label if st else "unavailable"
        now = time.monotonic()
        self.data["tf"] = {
            "map_to_odom_fresh": "tf:map_odom" in self.received and now - self.received["tf:map_odom"][1] < .75,
            "odom_to_base_fresh": "tf:odom_base" in self.received and now - self.received["tf:odom_base"][1] < .75,
        }
        for name in ("local", "global"):
            item = self.received.get(f"costmap:{name}")
            if item:
                m, ts = item
                age = self.stamp_age(m.header.stamp) if (m.header.stamp.sec or m.header.stamp.nanosec) else now-ts
                self.data["costmaps"][name] = {"age_s": age, "resolution": float(m.metadata.resolution),
                    "width": int(m.metadata.size_x), "height": int(m.metadata.size_y)}
        self.compute_costs()
        try:
            active = subprocess.run(["systemctl", "is-active", "g1-nav-controller.service"],
                capture_output=True, text=True, timeout=1.0)
            self.data["systemd"] = active.stdout.strip() or "unknown"
        except Exception as exc:
            self.data["systemd"] = f"unavailable: {exc}"
        return classify(self.data)

    def activate_navigation_if_safe(self):
        """Explicitly activate Nav2 only after non-motion safety preflight.

        This changes lifecycle state but does not submit a navigation goal.
        Keeping activation opt-in preserves the launch profile's fail-closed
        autostart=false behavior.
        """
        report = self.finish()
        control = report.get("control_state")
        blockers = []
        if report.get("systemd") != "active":
            blockers.append("g1-nav-controller.service is not active")
        if not control:
            blockers.append("robot control state unavailable")
        else:
            if not control.get("ready"):
                blockers.append("robot interface reports ready=false")
            if control.get("owner") != "ai":
                blockers.append(f"motion owner is {control.get('owner')!r}, expected 'ai'")
            if control.get("fsm_id") != 500:
                blockers.append(f"FSM is {control.get('fsm_id')}, expected 500")
            if control.get("fault"):
                blockers.append(f"robot interface fault: {control['fault']}")
        for name in REQUIRED_SAFETY:
            item = report.get("safety", {}).get(name)
            if not item:
                blockers.append(f"safety status missing: {name}")
            elif item.get("age_s", 999) > .75 or not item.get("ready"):
                blockers.append(f"{name} not healthy/fresh: {item.get('reason', 'stale')}")
        if not report.get("tf", {}).get("map_to_odom_fresh"):
            blockers.append("map→odom transform is unavailable or stale")
        if not report.get("tf", {}).get("odom_to_base_fresh"):
            blockers.append("odom→base_footprint transform is unavailable or stale")
        if report.get("goal", {}).get("active"):
            blockers.append("a navigation goal is already active")
        mux = report.get("mux")
        if not mux or mux.get("age_s", 999) > .75:
            blockers.append("velocity mux state unavailable or stale")
        else:
            if mux.get("active_source") != "navigation":
                blockers.append("velocity mux is not on the navigation source")
            if not mux.get("output_zero"):
                blockers.append("velocity mux output is non-zero")
        if blockers:
            return False, "preflight blocked: " + "; ".join(blockers)
        if not self.nav_lifecycle_manager.wait_for_service(timeout_sec=1.0):
            return False, "navigation lifecycle manager service unavailable"

        request = ManageLifecycleNodes.Request()
        request.command = ManageLifecycleNodes.Request.STARTUP
        future = self.nav_lifecycle_manager.call_async(request)
        rclpy.spin_until_future_complete(self, future, timeout_sec=20.0)
        if not future.done() or future.exception():
            return False, "navigation lifecycle startup timed out or raised an error"
        response = future.result()
        if not response or not response.success:
            return False, "navigation lifecycle manager reported startup failure"
        return True, "Nav2 lifecycle startup succeeded; no navigation goal was sent"

    @staticmethod
    def cell_cost(m, x, y):
        md=m.metadata; r=float(md.resolution); ox=md.origin.position.x; oy=md.origin.position.y
        ix=math.floor((x-ox)/r); iy=math.floor((y-oy)/r)
        if ix < 0 or iy < 0 or ix >= md.size_x or iy >= md.size_y: return None
        return int(m.data[iy*md.size_x+ix])

    def compute_costs(self):
        odom = self.received.get("odom")
        local = self.received.get("costmap:local")
        if odom and local:
            p=odom[0].pose.pose.position; c=self.cell_cost(local[0],p.x,p.y)
            self.data["robot_cost"]={"center":c,"lethal":c is not None and c>=253}
        if self.goal and self.received.get("costmap:global"):
            c=self.cell_cost(self.received["costmap:global"][0],self.goal[0],self.goal[1])
            self.data["goal_cost"]={"x":self.goal[0],"y":self.goal[1],"center":c,
                "lethal":c is None or c>=253}


def print_human(r):
    print(f"NAV READY: {'YES' if r['ready'] else 'NO'}")
    print(f"systemd={r.get('systemd')} goal={r.get('goal',{}).get('latest_status','NONE')} mux={r.get('mux',{}).get('active_source','?')}")
    for text in r["blockers"]: print(f"BLOCK  {text}")
    for text in r["warnings"]: print(f"WARN   {text}")
    if r["ready"]: print("OK     all required navigation gates are healthy")


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--json",action="store_true")
    p.add_argument("--watch",action="store_true"); p.add_argument("--goal",nargs=3,type=float,metavar=("X","Y","YAW"),
        help="also inspect the global-costmap cell at a proposed map pose")
    p.add_argument("--sample-seconds",type=float,default=2.0)
    p.add_argument("--activate-navigation",action="store_true",
        help="explicitly run guarded Nav2 lifecycle startup after health preflight; sends no goal")
    args=p.parse_args()
    rclpy.init(); node=NavDoctor(args.goal)
    try:
        if args.activate_navigation:
            deadline=time.monotonic()+max(.5,args.sample_seconds)
            while time.monotonic()<deadline:rclpy.spin_once(node,timeout_sec=.05)
            ok, message=node.activate_navigation_if_safe()
            print(message,flush=True)
            if not ok:return 2
        while rclpy.ok():
            deadline=time.monotonic()+max(.5,args.sample_seconds)
            while time.monotonic()<deadline:rclpy.spin_once(node,timeout_sec=.05)
            report=node.finish()
            if args.json:
                print(json.dumps(report,indent=2,sort_keys=True),flush=True)
            else:
                print_human(report)
            if not args.watch:return 0 if report["ready"] else 2
            time.sleep(.5)
    except KeyboardInterrupt:return 130
    finally:
        node.destroy_node(); rclpy.shutdown()


if __name__ == "__main__": raise SystemExit(main())
