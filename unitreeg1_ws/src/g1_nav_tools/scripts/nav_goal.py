#!/usr/bin/env python3
"""Managed NavigateToPose client with readiness/mux setup and Ctrl+C cancel."""

import argparse, json, math, signal, time
from pathlib import Path
from ament_index_python.packages import get_package_share_directory, PackageNotFoundError
import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node
from nav2_msgs.action import NavigateToPose
from g1_nav_interfaces.msg import SafetyStatus, VelocityMuxState
from g1_nav_interfaces.srv import GetControlState, PrepareLocomotion, SetVelocitySource

NAV_SAFETY_COMPONENTS = {
    "cloud_filter", "body_tf", "localization_adapter", "robot_interface",
    "velocity_guard",
}

class Client(Node):
    def __init__(self):
        super().__init__("g1_managed_nav_goal")
        self.client=ActionClient(self,NavigateToPose,"/navigate_to_pose")
        self.control=self.create_client(GetControlState,"/g1/robot/get_control_state")
        self.prepare=self.create_client(PrepareLocomotion,"/g1/robot/prepare_locomotion")
        self.mux=self.create_client(SetVelocitySource,"/g1/velocity_mux/set_source")
        self.mux_state=None; self.safety={}
        qos=rclpy.qos.QoSProfile(depth=1,reliability=rclpy.qos.ReliabilityPolicy.RELIABLE,durability=rclpy.qos.DurabilityPolicy.TRANSIENT_LOCAL)
        self.mux_subscription=self.create_subscription(VelocityMuxState,"/g1/velocity_mux/state",self.on_mux,qos)
        self.safety_subscription=self.create_subscription(SafetyStatus,"/g1/safety/status",self.on_safety,20)
        self.interrupted=False
    def emit(self,event,**kw): print(json.dumps({"event":event,**kw}),flush=True)
    def spin_future(self,f,timeout):
        end=time.monotonic()+timeout
        while rclpy.ok() and not f.done() and time.monotonic()<end:
            rclpy.spin_once(self,timeout_sec=.05)
        return f.done()
    def feedback(self,m):
        f=m.feedback
        self.emit("feedback",distance_remaining=float(f.distance_remaining),recoveries=int(f.number_of_recoveries))
    def on_mux(self,m): self.mux_state=m
    def on_safety(self,m): self.safety[m.component_name]=(bool(m.ready),m.reason,time.monotonic())
    def call(self,client,request,wait=1.0,timeout=5.0):
        if not client.wait_for_service(timeout_sec=wait): return None
        future=client.call_async(request)
        return future.result() if self.spin_future(future,timeout) else None
    def set_source(self,source):
        request=SetVelocitySource.Request(); request.source=source
        response=self.call(self.mux,request)
        if not response or not response.success:
            return False, getattr(response,"message","velocity mux service unavailable")
        deadline=time.monotonic()+2.5
        while rclpy.ok() and time.monotonic()<deadline:
            rclpy.spin_once(self,timeout_sec=.05)
            if self.mux_state and self.mux_state.active_source==source: return True,response.message
        return False,f"mux did not confirm source {source}"
    def preflight(self, require_ready=False):
        # Gather transient-local state before judging the safety contract.
        deadline=time.monotonic()+1.0
        while rclpy.ok() and time.monotonic()<deadline:rclpy.spin_once(self,timeout_sec=.05)
        def problems(allow_stop_latch=False):
            now=time.monotonic(); out=[]
            for name in sorted(NAV_SAFETY_COMPONENTS):
                item=self.safety.get(name)
                if not item: out.append(f"{name}=missing")
                elif now-item[2]>.75: out.append(f"{name}=stale")
                elif not item[0] and allow_stop_latch and (
                    (name=="robot_interface" and "stop_latched" in item[1]) or
                    (name=="velocity_guard" and "stop_latched" in item[1])
                ): continue
                elif not item[0]: out.append(f"{name}={item[1]}")
            return out
        hard=problems(allow_stop_latch=True)
        if hard: return False,"; ".join(hard)
        state=self.call(self.control,GetControlState.Request(),timeout=3.5)
        ready=bool(state and state.ready and state.owner=="ai" and state.fsm_id==500 and not state.fault)
        if not ready:
            if require_ready:
                return False,"robot is not already ready for navigation"
            response=self.call(self.prepare,PrepareLocomotion.Request(),timeout=8.0)
            if not response or not response.success:
                return False,getattr(response,"message","prepare_locomotion unavailable")
        deadline=time.monotonic()+3.0; full=problems()
        while full and rclpy.ok() and time.monotonic()<deadline:
            rclpy.spin_once(self,timeout_sec=.05); full=problems()
        if full: return False,"; ".join(full)
        return self.set_source("navigation")

def main():
    p=argparse.ArgumentParser(); p.add_argument("--x",type=float,required=True); p.add_argument("--y",type=float,required=True)
    p.add_argument("--yaw",type=float,default=0.0); p.add_argument("--timeout",type=float,default=300.0)
    p.add_argument("--require-ready",action="store_true",help="reject instead of preparing locomotion")
    p.add_argument("--behavior-tree",default="",help="per-goal Nav2 behavior tree XML")
    p.add_argument("--frame",default="map",help="goal pose frame_id — 'map' for an absolute goal, or a TF frame such as base_footprint to send a robot-relative correction")
    a=p.parse_args()
    rclpy.init(); n=Client(); signal.signal(signal.SIGINT,lambda *_:setattr(n,"interrupted",True)); signal.signal(signal.SIGTERM,lambda *_:setattr(n,"interrupted",True))
    code=2; handle=None
    try:
        ready,detail=n.preflight(a.require_ready)
        if not ready: n.emit("blocked",message=detail); return 3
        n.emit("ready",message=detail)
        if not n.client.wait_for_server(timeout_sec=5): n.emit("error",message="NavigateToPose action unavailable"); return 3
        # Zero stamp (tf2's "use latest available transform" convention) — a
        # fixed now() stamp on a MOVING frame like base_footprint goes stale
        # the moment tf2's buffer rolls past it (its ring buffer only spans a
        # short recent window), and every ComputePathToPose retry after that
        # throws "Lookup would require extrapolation into the past" FOREVER,
        # since a RateController-wrapped retry keeps reusing the same stamped
        # goal. Confirmed live: one stuck align goal spammed that error for
        # ~14 minutes until the whole Nav2 service was restarted. Leaving the
        # default zero stamp costs nothing for frame="map" (static frame).
        # An explicit per-goal filename loads the new tree even when the
        # running navigator has cached its previous default XML. Preserve
        # caller-supplied trees, especially box alignment's no-recovery tree.
        behavior_tree = a.behavior_tree
        if not behavior_tree:
            try:
                candidate = Path(get_package_share_directory("g1_nav_bringup")) / "behavior_trees" / "navigate_to_pose_replan.xml"
                if candidate.is_file():
                    behavior_tree = str(candidate)
            except PackageNotFoundError:
                pass  # Standalone helper can use the server's default tree.
        g=NavigateToPose.Goal(); g.behavior_tree=behavior_tree; g.pose.header.frame_id=a.frame; g.pose.pose.position.x=a.x; g.pose.pose.position.y=a.y
        g.pose.pose.orientation.z=math.sin(a.yaw/2); g.pose.pose.orientation.w=math.cos(a.yaw/2)
        sent=n.client.send_goal_async(g,feedback_callback=n.feedback)
        if not n.spin_future(sent,5): n.emit("error",message="goal send timed out"); return 3
        handle=sent.result()
        if not handle.accepted: n.emit("rejected"); return 2
        n.emit("accepted"); result=handle.get_result_async(); end=time.monotonic()+max(0.1,a.timeout)
        while rclpy.ok() and not result.done() and not n.interrupted and time.monotonic()<end:rclpy.spin_once(n,timeout_sec=.05)
        if n.interrupted or not result.done():
            why="canceled" if n.interrupted else "timeout"; cancel=handle.cancel_goal_async(); n.spin_future(cancel,2); n.emit(why); return 130 if n.interrupted else 2
        wrapped=result.result(); status=int(wrapped.status); ok=status==4; n.emit("result",success=ok,status=status); code=0 if ok else 2
    finally:
        n.destroy_node(); rclpy.shutdown()
    return code

if __name__=="__main__": raise SystemExit(main())
