const PROFILE_FIELDS = [
  "name", "device_id", "websocket_url", "ota_url", "mode",
  "protocol_version", "token", "auto_reconnect", "virtual_model", "app_version",
];

// MCP has its own config endpoint. A stale profile form must never overwrite
// a newer MCP selection when the operator saves ordinary profile settings.
export function profilePayload(form) {
  const body = Object.fromEntries(PROFILE_FIELDS
    .filter((key) => form[key] !== undefined)
    .map((key) => [key, form[key]]));
  if (!body.token) delete body.token;
  return body;
}
