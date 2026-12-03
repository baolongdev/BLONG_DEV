#!/usr/bin/env python3
"""Read-only, optionally filtered ROS graph snapshot."""

import json
from pathlib import Path
from typing import Dict, Iterable, List

import rclpy
from rclpy.action import get_action_names_and_types
from rclpy.node import Node
from rclpy.parameter import Parameter


def selected_entries(
    discovered: Dict[str, List[str]], requested: Iterable[str]
) -> List[dict]:
    """Return stable graph entries; requested-but-missing names remain visible."""

    names = sorted(set(requested))
    if not names:
        names = sorted(discovered)
    return [
        {
            "name": name,
            "types": sorted(discovered.get(name, [])),
            "present": name in discovered,
        }
        for name in names
    ]


class GraphInspector(Node):
    def __init__(self) -> None:
        super().__init__("g1_graph_inspector")
        self.declare_parameter("duration_s", 30.0)
        self.declare_parameter("output_path", "/tmp/g1_ros2_inspection.json")
        self.declare_parameter("topics", Parameter.Type.STRING_ARRAY)
        self.declare_parameter("services", Parameter.Type.STRING_ARRAY)
        self.declare_parameter("actions", Parameter.Type.STRING_ARRAY)

        self._duration_s = self.get_parameter("duration_s").value
        self._output_path = Path(self.get_parameter("output_path").value)
        def string_array(name: str) -> List[str]:
            fallback = Parameter(name, Parameter.Type.STRING_ARRAY, [])
            return self.get_parameter_or(name, fallback).value

        self._topics = string_array("topics")
        self._services = string_array("services")
        self._actions = string_array("actions")
        if self._duration_s <= 0.0:
            raise ValueError("duration_s must be positive")
        if not str(self._output_path):
            raise ValueError("output_path must not be empty")

        self.complete = False
        self.failed = False
        self._timer = self.create_timer(self._duration_s, self._write_report)

    def _write_report(self) -> None:
        topics = dict(self.get_topic_names_and_types())
        services = dict(self.get_service_names_and_types())
        actions = dict(get_action_names_and_types(self))
        report = {
            "node": self.get_name(),
            "topics": selected_entries(topics, self._topics),
            "services": selected_entries(services, self._services),
            "actions": selected_entries(actions, self._actions),
        }
        try:
            with self._output_path.open("w", encoding="utf-8") as output:
                json.dump(report, output, indent=2, sort_keys=True)
                output.write("\n")
        except OSError as error:
            self.get_logger().error(f"cannot write inspection report: {error}")
            self.failed = True
            self.complete = True
            self._timer.cancel()
            return

        self.get_logger().info(f"wrote graph inspection report to {self._output_path}")
        self._timer.cancel()
        self.complete = True


def main() -> None:
    rclpy.init()
    node = GraphInspector()
    try:
        while rclpy.ok() and not node.complete:
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    if node.failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
