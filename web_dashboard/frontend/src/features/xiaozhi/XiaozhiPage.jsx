"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import AppShell from "@/components/common/AppShell";
import { apiRequest } from "@/lib/apiClient";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { profilePayload } from "./profilePayload";

const empty = { name: "Unitree G1 Xiaozhi", device_id: "", client_id: "", websocket_url: "", ota_url: "https://api.tenclass.net/xiaozhi/ota/", mode: "ota", virtual_model: "xiaozhi-virtual-device", app_version: "1.0.0", token: "", auto_reconnect: true };

function eventLabel(event) {
  if (event.type === "server_message") {
    return `${event.message_type || "message"}${event.mcp_method ? `/${event.mcp_method}` : ""}${event.mcp_tool ? `:${event.mcp_tool}` : ""}${event.text ? `: ${event.text}` : event.state ? ` (${event.state})` : ""}`;
  }
  if (event.type === "mic_packets_skipped") return `${event.type}: ${event.count || 0} gói bị bỏ qua`;
  if (event.type === "answer_finished_beep") return event.reason === "blocked_transcript"
    ? "Lượt nhận sai đã kết thúc" : "Lượt nói đã kết thúc";
  if (event.type === "answer_finished_beep_error") return "Không phát được tín hiệu kết thúc";
  if (event.type === "binary_frame") return "binary_frame";
  return event.type || "event";
}

function groupedEvents(items) {
  return items.reduce((groups, event) => {
    const label = eventLabel(event);
    const previous = groups[groups.length - 1];
    if (previous && previous.label === label) {
      previous.count += 1;
      previous.last = event;
    } else {
      groups.push({ label, first: event, last: event, count: 1 });
    }
    return groups;
  }, []);
}

function stateTone(state) {
  if (state === "READY") return "bg-emerald-500/15 font-semibold text-emerald-800";
  if (state === "DISCONNECTED") return "bg-rose-700 font-semibold text-white";
  if (state === "ERROR") return "bg-rose-500/15 font-semibold text-rose-800";
  if (["CONNECTING", "WAIT_SERVER_HELLO", "RECONNECTING", "PROVISIONING"].includes(state)) return "bg-amber-500/15 font-semibold text-amber-800";
  return "bg-muted font-semibold text-foreground";
}

function activationTone(state) {
  if (state === "NOT_REQUIRED") return "bg-emerald-700 font-semibold text-white";
  if (state === "ACTIVATED") return "bg-emerald-500/15 text-emerald-700";
  if (["ACTIVATION_FAILED", "UNSUPPORTED_HARDWARE_ACTIVATION"].includes(state)) return "bg-rose-500/15 text-rose-700";
  if (["WAITING_FOR_USER", "PROVISIONING", "VERIFYING"].includes(state)) return "bg-amber-500/15 text-amber-700";
  return "bg-muted text-muted-foreground";
}

function activationDescription(activation, profile) {
  if (activation?.message || profile.activation_message) return activation?.message || profile.activation_message;
  const state = activation?.status || profile.activation_status || "NOT_CONFIGURED";
  if (state === "NOT_REQUIRED") {
    return profile.mode === "ota"
      ? "Phản hồi OTA gần nhất không có mã hoặc challenge activation."
      : "Manual WebSocket không sử dụng bước OTA activation.";
  }
  return "Chưa có kết quả activation xác nhận từ server.";
}

export default function XiaozhiPage() {
  const [profiles, setProfiles] = useState([]);
  const [form, setForm] = useState(empty);
  const [deviceIdentity, setDeviceIdentity] = useState(null);
  const [selected, setSelected] = useState(null);
  const [status, setStatus] = useState(null);
  const [events, setEvents] = useState([]);
  const [message, setMessage] = useState(null);
  const [conversation, setConversation] = useState([]);
  const [audioStatus, setAudioStatus] = useState("IDLE");
  const [audioMetrics, setAudioMetrics] = useState(null);
  const [activation, setActivation] = useState(null);
  const [verification, setVerification] = useState(null);
  const [mcpInfo, setMcpInfo] = useState({ enabled: false, tools: [], active_tools: [], connection: false, registry_ready: false });
  const [mcpTools, setMcpTools] = useState([]);
  const [mcpHistory, setMcpHistory] = useState([]);
  const mcpSaveRef = useRef(Promise.resolve());
  const mcpPendingRef = useRef(0);
  const mcpInfoRef = useRef(mcpInfo);

  const load = useCallback(async () => {
    const result = await apiRequest("/api/xiaozhi/profiles");
    setProfiles(result.items || []);
    if (!selected && result.items?.[0]) {
      setSelected(result.items[0].id);
      setForm({ ...result.items[0], token: "" });
    }
  }, [selected]);

  useEffect(() => { load().catch((error) => setMessage(error.message)); }, [load]);

  useEffect(() => {
    let alive = true;
    apiRequest("/api/xiaozhi/identity/current").then((identity) => {
      if (!alive) return;
      setDeviceIdentity(identity);
      setForm((old) => ({ ...old, device_id: identity.device_id }));
    }).catch((error) => { if (alive) setMessage(`Không đọc được MAC thật của thiết bị: ${error.message}`); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!selected) return undefined;
    let alive = true;
    const poll = async () => {
      try {
        const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/status`);
        if (alive) {
          setStatus(result.status);
          setAudioStatus(result.status?.audio_state || "IDLE");
        }
      } catch (error) { if (alive) setMessage(error.message); }
    };
    poll();
    const timer = window.setInterval(poll, 1000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [selected]);

  useEffect(() => {
    if (!selected) return undefined;
    let alive = true;
    const loadMcp = async () => {
      try {
        const [mcp, tools, history] = await Promise.all([
          apiRequest(`/api/xiaozhi/profiles/${selected}/mcp/status`),
          apiRequest(`/api/xiaozhi/profiles/${selected}/mcp/tools`),
          apiRequest(`/api/xiaozhi/profiles/${selected}/mcp/history`),
        ]);
        if (alive) {
          if (mcpPendingRef.current === 0) {
            mcpInfoRef.current = mcp;
            setMcpInfo(mcp);
          }
          setMcpTools(tools.tools || []);
          setMcpHistory(history.items || []);
        }
      } catch { /* profile may be new or backend may be restarting */ }
    };
    loadMcp();
    const timer = window.setInterval(loadMcp, 2000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [selected]);

  useEffect(() => {
    if (!selected) return undefined;
    let alive = true;
    const poll = async () => {
      try {
        const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/audio/metrics`);
        if (alive) setAudioMetrics(result.metrics || null);
      } catch { /* status panel already shows connection errors */ }
    };
    poll();
    const timer = window.setInterval(poll, 1000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [selected]);

  useEffect(() => {
    if (!selected) return undefined;
    const source = new EventSource(`${resolveApiBase()}/api/xiaozhi/profiles/${selected}/events`, { withCredentials: true });
    source.onmessage = (event) => {
      try {
        const item = JSON.parse(event.data);
        setEvents((old) => [...old, item].slice(-40));
        if (item.type === "server_message" && item.text) {
          const role = item.message_type === "stt" ? "user" : item.message_type === "llm" || item.message_type === "tts" ? "assistant" : null;
          if (role) setConversation((old) => [...old, { role, text: item.text, at: item.timestamp, blocked: Boolean(item.blocked) }].slice(-30));
        }
      } catch { /* ignore malformed diagnostics */ }
    };
    return () => source.close();
  }, [selected]);

  const update = (key, value) => setForm((old) => ({ ...old, [key]: value }));
  const select = (id) => {
    const profile = profiles.find((item) => item.id === id);
    setSelected(id); setEvents([]); setStatus(null); setActivation(null); setVerification(null);
    if (profile) setForm({ ...empty, ...profile, token: "" });
  };
  const save = async () => {
    try {
      const body = profilePayload(form);
      if (deviceIdentity?.device_id) body.device_id = deviceIdentity.device_id;
      const result = selected
        ? await apiRequest(`/api/xiaozhi/profiles/${selected}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        : await apiRequest("/api/xiaozhi/profiles", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      setMessage("Profile đã lưu"); await load();
      if (!selected) { setSelected(result.profile.id); setForm({ ...result.profile, token: "" }); }
    } catch (error) { setMessage(error.message); }
  };
  const disconnect = async () => {
    try { const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/disconnect`, { method: "POST" }); setStatus(result.status); }
    catch (error) { setMessage(error.message); }
  };
  const generate = async () => {
    try {
      const result = await apiRequest("/api/xiaozhi/identity/current");
      setDeviceIdentity(result);
      update("device_id", result.device_id);
    }
    catch (error) { setMessage(error.message); }
  };
  const provision = async () => {
    if (!window.confirm("Gửi yêu cầu OTA mới? Nếu thiết bị chưa được xác nhận, máy chủ có thể cấp mã activation mới.")) return;
    try { const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/provision`, { method: "POST" }); setActivation(result.activation || result.provisioning); if (result.profile) setForm((old) => ({ ...old, ...result.profile, token: "" })); setMessage("Provisioning đã nhận phản hồi từ server"); await load(); }
    catch (error) { setMessage(error.message); }
  };
  const verifyConnection = async () => {
    try { setVerification(null); const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/connection/verify`, { method: "POST" }); setVerification(result); setMessage(result.ok ? "Connection verification đạt" : `Verification: ${result.status}`); }
    catch (error) { setMessage(error.message); }
  };
  const checkActivation = async () => {
    try { const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/activation`); setActivation(result.activation); }
    catch (error) { setMessage(error.message); }
  };
  const refreshOtaActivation = async () => {
    if (!window.confirm("Gửi yêu cầu OTA mới để kiểm tra sau khi bạn đã nhập mã? Máy chủ có thể cấp mã activation mới nếu thiết bị vẫn chưa được xác nhận.")) return;
    try {
      const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/provision`, { method: "POST" });
      setActivation(result.activation || result.provisioning || null);
      if (result.profile) setForm((old) => ({ ...old, ...result.profile, token: "" }));
      setMessage(result.activation?.status === "NOT_REQUIRED"
        ? "OTA xác nhận không còn yêu cầu activation."
        : "Đã nhận trạng thái activation mới từ OTA.");
    } catch (error) { setMessage(error.message); }
  };
  const oneClickConnect = async () => {
    try {
      setMessage("Đang tự động xử lý profile, OTA, activation và handshake...");
      const result = await apiRequest("/api/xiaozhi/connect", { method: "POST", body: JSON.stringify({ profile_id: selected || null }), headers: { "Content-Type": "application/json" } });
      if (result.profile) {
        setSelected(result.profile.id);
        setForm({ ...empty, ...result.profile, token: "" });
        setProfiles((old) => old.some((item) => item.id === result.profile.id) ? old.map((item) => item.id === result.profile.id ? result.profile : item) : [...old, result.profile]);
      }
      if (result.activation) setActivation(result.activation);
      const nextStatus = result.status && typeof result.status === "object"
        ? result.status
        : result.connection || null;
      setStatus(nextStatus);
      if (result.setup_required) setMessage(`Cần cấu hình bổ sung: ${(result.required || []).join(", ")}`);
      else if (result.workflow === "activation_required") setMessage(result.activation?.message || "Server yêu cầu activation trước khi kết nối");
      else if (nextStatus?.state === "READY") setMessage("Xiaozhi đã READY");
      else if (nextStatus?.last_error) setMessage(nextStatus.last_error);
    } catch (error) { setMessage(error.message); }
  };
  const applyMcp = async (enabled, tools) => {
    if (!selected) return;
    const normalized = [...new Set(tools)];
    // Update the control immediately, then serialize PATCH requests so rapid
    // checkbox clicks cannot let an older response overwrite a newer choice.
    mcpPendingRef.current += 1;
    mcpInfoRef.current = { ...mcpInfoRef.current, enabled: Boolean(enabled), tools: normalized };
    setMcpInfo(mcpInfoRef.current);
    mcpSaveRef.current = mcpSaveRef.current.catch(() => {}).then(async () => {
      try {
        const result = await apiRequest(`/api/xiaozhi/profiles/${selected}/mcp/config`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: Boolean(enabled), tools: normalized, policy: "read-only", timeout_ms: 2000, max_concurrency: 2 }) });
        const config = result.config || {};
        if (mcpPendingRef.current === 1) {
          mcpInfoRef.current = { ...mcpInfoRef.current, enabled: Boolean(config.mcp_enabled ?? enabled), tools: config.mcp_tools || normalized, policy: config.mcp_policy || "read-only" };
          setMcpInfo(mcpInfoRef.current);
        }
        setMessage(result.requires_reconnect ? "MCP đã lưu; hãy reconnect để cập nhật hello" : "MCP read-only đã cập nhật");
      } catch (error) { setMessage(error.message); }
      finally {
        mcpPendingRef.current -= 1;
        if (mcpPendingRef.current === 0) {
          try {
            const saved = await apiRequest(`/api/xiaozhi/profiles/${selected}/mcp/status`);
            if (mcpPendingRef.current === 0) {
              mcpInfoRef.current = saved;
              setMcpInfo(saved);
            }
          } catch { /* The next poll will restore server state. */ }
        }
      }
    });
    return mcpSaveRef.current;
  };
  const allMcpToolNames = mcpTools.map((tool) => tool.name);
  const setMcpSelection = (tools) => applyMcp(tools.length > 0, tools);
  const mcpConfigApplied = Boolean(mcpInfo.enabled) === Boolean(mcpInfo.connection)
    && [...(mcpInfo.tools || [])].sort().join("\n") === [...(mcpInfo.active_tools || [])].sort().join("\n");
  const canConnect = !["READY", "CONNECTING", "WAIT_SERVER_HELLO", "RECONNECTING", "PROVISIONING"].includes(status?.state);
  const wakeWord = status?.wake_word || "Alex";
  const wakeDetector = status?.wake_detector;
  const robotMic = status?.robot_mic;
  const audioStatusLabel = ({
    WAITING_FOR_WAKE_WORD: `Chờ “${wakeWord}” · ${wakeDetector?.source === "local_pocketsphinx" ? "mic G1 cục bộ" : "ASR G1"}`,
    WAKE_WORD_UNAVAILABLE: "Không nhận được mic G1",
    NO_MIC_SIGNAL: "Mic G1 đang gửi PCM rỗng · không thể nghe Alex",
    WAKE_WORD_ACCEPTED: "Đã nhận từ gọi · phát beep",
    DETECTING_WAKE_WORD: `Đang chờ “${wakeWord}” · STT Xiaozhi`,
    PROCESSING_WAKE_WORD: `Đang xác nhận “${wakeWord}”`,
    LISTENING: "Đang nghe câu hỏi",
    PROCESSING: "Đang xử lý câu hỏi",
    FOLLOWUP_LISTENING: "Đang chờ câu hỏi tiếp theo",
    SPEAKING: "Đang trả lời",
    RETURNING_TO_STANDBY: "Đang kết thúc lượt nói",
    RECONNECTING: "Đang nối lại Xiaozhi",
    READY: "Sẵn sàng",
    IDLE: "Chưa mở audio",
    DISCONNECTED: "Đã ngắt kết nối",
  })[audioStatus] || audioStatus;

  const sendAudioControl = async (type) => {
    if (!selected) return;
    try {
      const action = type === "stop" ? "stop" : "abort";
      await apiRequest(`/api/xiaozhi/profiles/${selected}/audio/${action}`, { method: "POST" });
      setAudioStatus(type === "stop" ? "PROCESSING" : "READY");
    } catch (error) { setMessage(error.message); }
  };

  const reconnectToApplyMcp = async () => {
    if (!selected) return;
    try {
      await apiRequest(`/api/xiaozhi/profiles/${selected}/disconnect`, { method: "POST" });
      setStatus({ state: "DISCONNECTED" });
      await oneClickConnect();
    } catch (error) { setMessage(`Không reconnect được để áp dụng MCP: ${error.message}`); }
  };

  return (
    <AppShell title="Xiaozhi AI" subtitle="Virtual Device" className="dashboard-minimal xiaozhi-page">
      <main className="mx-auto grid w-full max-w-6xl gap-4 p-4 lg:grid-cols-[1.1fr_0.9fr]">
        <section className="space-y-4 rounded-xl bg-muted/10 p-5">
          <div className="flex items-center justify-between gap-3">
            <div><h1 className="text-lg font-semibold">Xiaozhi Virtual Device</h1><p className="text-xs text-muted-foreground">Kết nối thật qua FastAPI backend</p></div>
            <span className={`rounded-full px-3 py-1 text-xs font-medium ${stateTone(status?.state || "DISCONNECTED")}`}>{status?.state || "DISCONNECTED"}</span>
          </div>
          <div className="rounded-lg border bg-muted/30 p-4"><div className="text-sm font-medium">Unitree G1 Voice Assistant</div><p className="mt-1 text-xs text-muted-foreground">{status?.state === "DISCONNECTED" && status?.wake_detector_ready ? "Đang chờ “Alex” trên mic robot. Gọi tên, chờ tiếng bíp rồi hỏi; không cần nhấn Connect." : "Connect sẽ tự xử lý profile, OTA, activation và handshake."}</p><Button className="mt-3 w-full sm:w-auto" onClick={status?.state === "READY" ? disconnect : oneClickConnect} disabled={!canConnect && status?.state !== "READY"}>{status?.state === "READY" ? "Disconnect" : ["CONNECTING", "WAIT_SERVER_HELLO", "RECONNECTING", "PROVISIONING"].includes(status?.state) ? "Connecting..." : "Connect"}</Button></div>
          <details className="rounded-lg bg-background/40 px-3 py-2">
            <summary className="cursor-pointer text-sm font-medium">Advanced Settings</summary>
            <div className="mt-3 flex flex-col gap-3">
              <label className="grid gap-1 text-xs">Profile<Select value={selected || "__new__"} onValueChange={(value) => value === "__new__" ? (setSelected(null), setForm(empty)) : select(value)}><SelectTrigger className="w-full"><SelectValue placeholder="Profile mới" /></SelectTrigger><SelectContent><SelectItem value="__new__">Profile mới</SelectItem>{profiles.map((item) => <SelectItem key={item.id} value={item.id}>{item.name}</SelectItem>)}</SelectContent></Select></label>
              <label className="grid gap-1 text-xs">Configuration mode<Select value={form.mode || "manual"} onValueChange={(value) => update("mode", value)}><SelectTrigger className="w-full"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="manual">Manual WebSocket</SelectItem><SelectItem value="ota">OTA Provisioning</SelectItem></SelectContent></Select></label>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Profile name" value={form.name} onChange={(v) => update("name", v)} />
                <Field label={`Device MAC thật · ${deviceIdentity?.interface || "eth0"}`} value={deviceIdentity?.device_id || form.device_id} onChange={() => {}} disabled={!deviceIdentity} suffix={<Button type="button" size="sm" variant="outline" onClick={generate}>Refresh</Button>} />
                <Field label="Client ID" value={form.client_id || "Tự tạo khi lưu"} onChange={() => {}} disabled />
                <Field label="WebSocket URL" value={form.websocket_url} onChange={(v) => update("websocket_url", v)} />
                <Field label="OTA URL" value={form.ota_url} onChange={(v) => update("ota_url", v)} />
                <Field label="Virtual model" value={form.virtual_model} onChange={(v) => update("virtual_model", v)} />
                <Field label="Application version" value={form.app_version} onChange={(v) => update("app_version", v)} />
              </div>
              <label className="grid gap-1 text-xs">Bearer token <input className="rounded-md border bg-background px-3 py-2 text-sm" type="password" placeholder={form.token_configured ? "Đã cấu hình · nhập mới nếu muốn thay" : "Chỉ lưu ở backend"} value={form.token} onChange={(e) => update("token", e.target.value)} /></label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={Boolean(form.auto_reconnect)} onChange={(e) => update("auto_reconnect", e.target.checked)} /> Auto reconnect</label>
              <div className="flex flex-wrap gap-2"><Button onClick={save}>Save profile</Button><Button variant="outline" disabled={!selected || form.mode !== "ota"} onClick={provision}>Provision OTA</Button><Button variant="outline" disabled={!selected} onClick={verifyConnection}>Verify connection</Button><Button variant="outline" disabled={!selected} onClick={disconnect}>Disconnect</Button></div>
            </div>
          </details>
          {message && <p className="text-xs text-muted-foreground">{message}</p>}
        </section>
        <section className="space-y-4 rounded-xl bg-muted/10 p-5">
          <h2 className="font-semibold">Connection diagnostics</h2>
          <div className="grid gap-2 text-sm"><Info label="Session" value={status?.session_id || "—"} /><Info label="Server audio" value={status?.server_audio_params ? JSON.stringify(status.server_audio_params) : "—"} /><Info label="Last error" value={status?.last_error || "—"} /><Info label="Reconnects" value={status?.reconnect_count ?? 0} /></div>
          <div className="rounded-md border p-3 text-xs"><div className="flex items-center justify-between"><span className="font-medium">Activation</span>{(() => { const value = activation?.status || form.activation_status || "NOT_CONFIGURED"; return <span className={`rounded-full px-2 py-1 ${activationTone(value)}`}>{value}</span>; })()}</div>{(activation?.code || form.activation_code) && <div className="mt-2 flex items-center justify-between gap-2"><span className="font-mono text-base tracking-widest">{activation?.code || form.activation_code}</span><Button size="sm" variant="outline" onClick={() => navigator.clipboard?.writeText(activation?.code || form.activation_code)}>Copy code</Button></div>}<p className="mt-2 text-muted-foreground">{activationDescription(activation, form)}</p>{(activation?.status || form.activation_status) === "UNSUPPORTED_HARDWARE_ACTIVATION" && <p className="mt-2 rounded-md bg-amber-500/10 p-2 text-amber-900 dark:text-amber-200">{activation?.explanation || "OTA gửi activation challenge cần serial number và khóa HMAC eFuse của thiết bị. Virtual Device không có khóa phần cứng này; không thể tạo giả bằng phần mềm. Cần server hỗ trợ đăng ký/activation cho virtual device."}</p>}<div className="mt-2 flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={!selected} onClick={checkActivation}>Check saved status</Button>{form.mode === "ota" && <Button size="sm" variant="outline" disabled={!selected} onClick={refreshOtaActivation}>Recheck OTA after activation</Button>}</div>{form.mode === "ota" && <p className="mt-2 text-muted-foreground">Recheck OTA sends a new provisioning request; the server may issue another code if activation is still pending.</p>}</div>
          {verification && <div className="rounded-md border p-3 text-xs"><div className="mb-2 font-medium">Connection verification · {verification.status}</div>{verification.steps?.map((step) => <div className="flex justify-between gap-2 border-b py-1" key={`${step.step}-${step.timestamp}`}><span>{step.step}</span><span className="font-mono">{step.state}</span></div>)}</div>}
          <details className="rounded-md bg-background/40 p-3 text-xs">
            <summary className="flex cursor-pointer items-center justify-between font-medium"><span>MCP Tools · read-only</span><span className="rounded-full bg-muted px-2 py-1">{mcpInfo.enabled ? "ENABLED" : "DISABLED"}</span></summary>
            <div className="mt-3"><div className="mb-2 rounded-md bg-muted/40 p-2">Cấu hình đã lưu: <b>{mcpInfo.enabled ? "bật" : "tắt"}</b> · phiên WebSocket hiện tại: <b>{mcpInfo.connection ? "đã quảng bá MCP" : "chưa quảng bá MCP"}</b>{mcpInfo.enabled && mcpInfo.tools?.includes("self.heineken.search_knowledge") && <div className="mt-1">Heineken RAG: {mcpInfo.active_tools?.includes("self.heineken.search_knowledge") ? "đang có trong handshake" : "chưa có trong handshake hiện tại"}</div>}</div><label className="mb-2 flex items-center gap-2"><input type="checkbox" checked={Boolean(mcpInfo.enabled)} onChange={(e) => applyMcp(e.target.checked, e.target.checked ? allMcpToolNames : [])} /> Enable MCP for next handshake</label><div className="mb-2 flex gap-2"><Button size="sm" variant="outline" disabled={!mcpTools.length} onClick={() => setMcpSelection(allMcpToolNames)}>Chọn tất cả</Button><Button size="sm" variant="outline" disabled={!mcpTools.length} onClick={() => setMcpSelection([])}>Bỏ chọn tất cả</Button></div><div className="grid gap-1">{mcpTools.map((tool) => <label className="flex items-center gap-2" key={tool.name}><input type="checkbox" checked={(mcpInfo.tools || []).includes(tool.name)} onChange={(e) => { const current = mcpInfoRef.current.tools || []; const next = e.target.checked ? [...new Set([...current, tool.name])] : current.filter((name) => name !== tool.name); applyMcp(next.length > 0, next); }} /> <span className="font-mono">{tool.name}</span></label>)}</div>{status?.state === "READY" && !mcpConfigApplied && <Button className="mt-2" size="sm" onClick={reconnectToApplyMcp}>Reconnect để áp dụng MCP</Button>}{status?.state !== "READY" && mcpInfo.enabled && <p className="mt-2 text-muted-foreground">MCP sẽ được gửi trong handshake ở lần Connect tiếp theo.</p>}<p className="mt-2 text-muted-foreground">Không có locomotion, arm, script, reboot hoặc generic command tool.</p><div className="mt-2 max-h-24 overflow-auto">{mcpHistory.slice(-5).map((item) => <div key={`${item.timestamp}-${item.tool}`} className="flex justify-between border-b py-1"><span>{item.tool}</span><span>{item.status} · {item.duration_ms}ms</span></div>)}</div></div>
          </details>
          <h3 className="pt-2 text-sm font-medium">Events</h3><div className="max-h-72 space-y-1 overflow-auto rounded-md bg-muted/40 p-3 text-xs">{events.length ? groupedEvents(events).map((group, index) => <div key={`${group.first.seq || group.first.timestamp}-${index}`}><span className="text-muted-foreground">{new Date(group.first.timestamp).toLocaleTimeString()}</span> · {group.label}{group.count > 1 ? ` × ${group.count}` : ""}</div>) : <span className="text-muted-foreground">Chưa có event</span>}</div>
          <div className="rounded-md border p-3 text-xs">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="font-medium">Voice conversation · G1 microphone</span>
              <span className="rounded-full bg-muted px-2 py-1">{audioStatusLabel}</span>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled>{status?.wake_word_mode ? `Nói “${wakeWord}” để gọi` : "Mic robot tự động"}</Button>
              <Button size="sm" variant="outline" onClick={() => sendAudioControl("stop")} disabled={audioStatus === "IDLE"}>Stop listening</Button>
              <Button size="sm" variant="outline" onClick={() => sendAudioControl("abort")} disabled={audioStatus === "IDLE"}>Interrupt</Button>
              <Button size="sm" variant="outline" onClick={() => sendAudioControl("abort")} disabled={audioStatus === "IDLE"}>Close audio</Button>
            </div>
            <div className="mt-3 grid gap-1 rounded-md bg-muted/40 p-2 text-foreground">
              <div>Mic G1 (PCM): <b>{robotMic?.receiving_pcm ? robotMic?.signal_present === false ? "đang nhận gói rỗng" : "đang nhận" : "không có tín hiệu"}</b>{robotMic?.last_packet_age_s != null ? ` · gói cuối ${robotMic.last_packet_age_s}s trước` : ""}</div>
              <div>Nhận từ gọi: <b>{wakeDetector?.source === "local_pocketsphinx" ? "Alex cục bộ" : wakeDetector?.source === "unitree_rt_audio_msg" ? "ASR G1" : wakeDetector?.source === "xiaozhi_server_stt" ? "STT Xiaozhi" : "chưa sẵn sàng"}</b></div>
              <div>Âm thanh lên Xiaozhi: <b>{robotMic?.uploading_speech ? "đang gửi lời nói" : "chưa gửi lời nói"}</b></div>
            </div>
            {status?.wake_detector_ready && ["DETECTING_WAKE_WORD", "WAITING_FOR_WAKE_WORD"].includes(audioStatus) && <p className="mt-2 text-muted-foreground">Nói “{wakeWord}”, chờ tiếng bíp rồi hỏi. {wakeDetector?.source === "local_pocketsphinx" ? "Mic G1 nhận từ gọi ngay cả khi Xiaozhi chưa kết nối." : wakeDetector?.source === "xiaozhi_server_stt" ? "Mic G1 đang dùng STT Xiaozhi để nhận từ gọi." : "Mic G1 đang dùng ASR G1 để nhận từ gọi."}</p>}
            {robotMic?.receiving_pcm === false && status?.state === "READY" && <p className="mt-1 text-destructive">Không có gói PCM từ G1. Kiểm tra multicast 239.168.123.161:5555 và interface mạng robot.</p>}
            {robotMic?.receiving_pcm && robotMic?.signal_present === false && <p className="mt-1 text-destructive">Robot đang gửi PCM toàn số 0. Kiểm tra mic hoặc dịch vụ âm thanh trên G1; gọi Alex sẽ không được nhận cho tới khi có tín hiệu thật.</p>}
            {status?.server_audio_params && <p className="mt-1 font-mono text-[11px]">Robot output: {status.server_audio_params.sample_rate} Hz · {status.server_audio_params.format}</p>}
          </div>
          <div className="rounded-md border p-3"><h3 className="mb-2 text-sm font-medium">Conversation · STT / TTS</h3><div className="max-h-48 space-y-2 overflow-auto text-sm">{conversation.length ? conversation.map((item, index) => <div key={`${item.at}-${index}`}><span className="mr-2 text-xs font-medium text-muted-foreground">{item.role === "user" ? "STT · Bạn" : "TTS · Xiaozhi"}</span>{item.text}{item.blocked && <span className="ml-2 text-xs font-semibold text-amber-700">bị bộ lọc chặn</span>}</div>) : <span className="text-xs text-muted-foreground">Chưa có transcript STT/TTS từ server</span>}</div></div>
          {audioMetrics && <div className="space-y-1 text-xs text-muted-foreground"><div>Audio packets: {audioMetrics.packets_sent || 0} gửi · {audioMetrics.packets_received || 0} nhận · lỗi {audioMetrics.audio_errors || 0}</div><div>Mic G1 · RMS {audioMetrics.mic_rms_last ?? "—"} · ngưỡng VAD {audioMetrics.mic_voice_threshold ?? "—"} · nền {audioMetrics.mic_noise_floor ?? "—"} · bỏ frame cũ {audioMetrics.mic_stale_frames_discarded || 0} · cổng tiếng nói {audioMetrics.mic_gate_open ? "mở" : "đóng"}</div><div>Loa G1 · AudioClient chấp nhận: {audioMetrics.robot_audio_frames_accepted || 0} frame · lỗi gửi: {audioMetrics.robot_audio_frames_failed || 0} · bỏ do nghẽn: {audioMetrics.robot_audio_frames_dropped || 0}</div><div>PlayStream: {audioMetrics.robot_audio_write_last_ms == null ? "—" : `${audioMetrics.robot_audio_write_last_ms} ms`} gần nhất · {audioMetrics.robot_audio_write_max_ms || 0} ms cao nhất · hàng đợi {audioMetrics.speaker_queue_depth || 0} frame · lượt ghi chậm {audioMetrics.robot_audio_write_slow_count || 0}</div>{audioMetrics.robot_audio_last_error && <div className="text-destructive">Lỗi loa: {audioMetrics.robot_audio_last_error}</div>}</div>}
        </section>
      </main>
    </AppShell>
  );
}

function Field({ label, value, onChange, suffix, disabled }) { return <label className="grid gap-1 text-xs">{label}<span className="flex gap-2"><input className="min-w-0 flex-1 rounded-md bg-muted/30 px-3 py-2 text-sm outline-none ring-0 focus:ring-2 focus:ring-ring/30" value={value || ""} disabled={disabled} onChange={(e) => onChange(e.target.value)} />{suffix}</span></label>; }
function Info({ label, value }) { return <div className="flex justify-between gap-3 py-1.5"><span className="text-muted-foreground">{label}</span><span className="max-w-[65%] truncate text-right font-mono text-xs">{value}</span></div>; }
