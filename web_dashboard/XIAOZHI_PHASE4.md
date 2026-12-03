# Xiaozhi Phase 4 — Read-only MCP

The dashboard now embeds a small MCP server in the existing Xiaozhi WebSocket
connection. MCP is disabled by default per profile. When enabled, the client
hello advertises `features.mcp=true`; otherwise it remains false.

The explicit allowlist contains only:

```text
self.g1.get_robot_status
self.g1.get_battery_status
self.g1.get_joint_states
self.g1.get_camera_status
self.g1.get_connectivity_status
self.g1.get_system_health
self.g1.get_active_alerts
self.g1.get_capabilities
```

There is no generic REST executor, shell tool, motion tool, reboot tool,
script tool, emergency-stop reset or image upload tool. Every result contains
availability, source, observation timestamp, age and stale metadata. Missing
telemetry is returned as unavailable rather than as invented zero values.

MCP profile settings are server-side and require a reconnect before the next
Xiaozhi hello applies them. Dashboard test calls use the same dispatcher as
remote calls and are bounded by timeout/output limits.
