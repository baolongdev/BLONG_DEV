```bash

source scripts/env.sh

ros2 launch g1_nav_bringup robot_nav.launch.py \
  launch_collision_monitor:=false \
  allow_state_changes:=true \
  enable_velocity_commands:=true \
  autostart:=false

ros2 service call /g1/robot/start_mapping \
  g1_nav_interfaces/srv/SlamTrigger '{}'

source scripts/env.sh
ros2 service call /lifecycle_manager_navigation/manage_nodes \
  nav2_msgs/srv/ManageLifecycleNodes '{command: 0}'

ros2 service call /g1/robot/prepare_locomotion \
  g1_nav_interfaces/srv/PrepareLocomotion '{}'

ros2 service call /g1/robot/get_control_state \
  g1_nav_interfaces/srv/GetControlState '{}'

ros2 service call /g1/velocity_mux/set_source \
  g1_nav_interfaces/srv/SetVelocitySource \
  '{source: "navigation"}'

ros2 action send_goal /navigate_to_pose \
  nav2_msgs/action/NavigateToPose \
  '{
    pose: {
      header: {frame_id: "map"},
      pose: {
        position: {x: 0.5, y: 0.0, z: 0.0},
        orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
      }
    }
  }' \
  --feedback

ros2 launch g1_box_alignment alignment_standalone.launch.py \
  enable_motion_output:=true \
  distance:=0.4 \
  max_duration:=6.0

ros2 launch g1_box_alignment alignment_continuous.launch.py \
  enable_motion_output:=true

ros2 run g1_box_alignment alignment_commission \
  --distance 0.35 \
  --max-duration 18.0

ros2 service call /g1/robot/prepare_locomotion \
  g1_nav_interfaces/srv/PrepareLocomotion '{}'

ros2 service call /g1/velocity_mux/set_source \
  g1_nav_interfaces/srv/SetVelocitySource \
  '{source: "navigation"}'

ros2 action send_goal /navigate_to_pose \
  nav2_msgs/action/NavigateToPose \
  '{
    pose: {
      header: {frame_id: "map"},
      pose: {
        position: {x: 1.8, y: 0.5, z: 0.0},
        orientation: {x: 0.0, y: 0.0, z: 0.0, w: 1.0}
      }
    }
  }' \
  --feedback




ros2 service call /g1/robot/get_control_state \
  g1_nav_interfaces/srv/GetControlState '{}'

ros2 service call /g1/robot/stop_motion \
  g1_nav_interfaces/srv/StopMotion '{}'

ros2 service call /navigate_to_pose/_action/cancel_goal \
  action_msgs/srv/CancelGoal '{}'

ros2 service call /g1/robot/close_slam \
  g1_nav_interfaces/srv/SlamTrigger '{}'

ros2 service call /g1/robot/zero_torque \
  g1_nav_interfaces/srv/ZeroTorque '{}'

ros2 topic pub -r 10 /cmd_vel_nav geometry_msgs/msg/Twist \
  '{linear: {x: 0.15}, angular: {z: 0.0}}'

ros2 topic pub -r 10 /cmd_vel_nav geometry_msgs/msg/Twist \
  '{linear: {y: 0.15}, angular: {z: 0.0}}'
  
```

sudo systemctl restart g1-nav-controller.service
sudo systemctl restart foundationpose.service


journalctl -u foundationpose.service -f


.venvs/foundationpose-jp5/bin/python \
  scripts/foundationposectl.py status


.venvs/foundationpose-jp5/bin/python \
  scripts/foundationposectl.py start

.venvs/foundationpose-jp5/bin/python scripts/foundationposectl.py reset

ros2 run tf2_ros tf2_echo map base_footprint



ros2 service call /g1/robot/close_slam \
  g1_nav_interfaces/srv/SlamTrigger '{}'


ros2 run g1_nav_tools g1_nav_goal --help

ros2 topic echo /navigate_to_pose/_action/status

  - 1: accepted
  - 2: executing
  - 3: canceling
  - 4: succeeded
  - 5: canceled
  - 6: aborted