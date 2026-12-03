import { describe, expect, it } from "vitest";
import { profilePayload } from "./profilePayload";

describe("Xiaozhi profile save", () => {
  it("does not send stale MCP settings when saving ordinary profile fields", () => {
    expect(profilePayload({
      name: "G1", device_id: "02:00:00:00:20:26", mode: "ota",
      websocket_url: "wss://example.test/xiaozhi", auto_reconnect: false,
      mcp_enabled: false, mcp_tools: [], token: "", activation_status: "NOT_CONFIGURED",
    })).toEqual({
      name: "G1", device_id: "02:00:00:00:20:26", mode: "ota",
      websocket_url: "wss://example.test/xiaozhi", auto_reconnect: false,
    });
  });
});
