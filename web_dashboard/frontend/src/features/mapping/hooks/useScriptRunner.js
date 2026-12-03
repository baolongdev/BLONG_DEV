"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "@/core/i18n";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { apiErrorMessage } from "@/lib/apiError";
import { apiRequest } from "@/lib/apiClient";
import {
  compileScriptTree, createBlock,
  findLocation, insertBlock, moveBlock, removeBlock,
  sanitizeScriptTree, updateBlockParams, validateScriptTree,
} from "../script/scriptTree";

// Căn thùng phát feedback FoundationPose ở 5 Hz; poll 250ms để mũi tên
// trái/phải phản ánh pose mới gần như ngay, thay vì cộng thêm nửa giây trễ UI.
const ACTIVE_POLL_MS = 250;
const IDLE_POLL_MS = 4000;

function translateRunPayload(t, payload) {
  const code = payload?.error_code || payload?.errorCode;
  if (code) {
    const key = `mapping.script.runtimeErrors.${code}`;
    const translated = t(key, payload?.error_params);
    if (translated !== key) return translated;
  }
  if (payload?.msg_code) {
    const key = `mapping.script.runtimeMessages.${payload.msg_code}`;
    const translated = t(key);
    if (translated !== key) return translated;
  }
  return apiErrorMessage(payload, payload?.msg || code || null);
}

export default function useScriptRunner({ pickForNodeId = null, onPickOnMap = null, onHoverPreview = null } = {}) {
  const { t } = useI18n();
  // Script giờ lưu trên BACKEND (nguồn sự thật) — khởi tạo rỗng rồi nạp từ
  // GET /api/script/definition sau khi mount, KHÔNG còn localStorage.
  const [blocks, setBlocks] = useState([]);
  const [scriptLoaded, setScriptLoaded] = useState(false);
  const [gestureOptions, setGestureOptions] = useState([]);
  const [fsmOptions, setFsmOptions] = useState([]);
  const [audioOptions, setAudioOptions] = useState([]);
  const [handPresetOptions, setHandPresetOptions] = useState([]);
  const [armPoseOptions, setArmPoseOptions] = useState([]);
  const [running, setRunning] = useState(false);
  const [runMsg, setRunMsg] = useState(null);
  const [saving, setSaving] = useState(false);
  const [loadingScript, setLoadingScript] = useState(false);
  const [activeNodeId, setActiveNodeId] = useState(null);
  const [alignProgress, setAlignProgress] = useState(null);
  const blocksRef = useRef(blocks);
  const toggleBusyRef = useRef(false);

  useEffect(() => { blocksRef.current = blocks; }, [blocks]);

  useEffect(() => {
    const get = async (path, read) => {
      try {
        const response = await fetch(`${resolveApiBase()}${path}`, { cache: "no-store" });
        read(await response.json());
      } catch { /* Dropdown rỗng nhưng editor vẫn hoạt động. */ }
    };
    get("/api/arm/actions", (d) => d?.ok && setGestureOptions(d.actions || []));
    get("/api/locomotion/fsm/list", (d) => d?.ok && setFsmOptions(d.buttons || []));
    get("/api/sensors/audio/library", (d) => setAudioOptions(d?.items || []));
    get("/api/hand/status", (d) => setHandPresetOptions(d?.presets || []));
    get("/api/joints/poses", (d) => d?.ok && setArmPoseOptions(Object.keys(d.poses || {})));
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer;
    const poll = async () => {
      let status = null;
      try {
        const response = await fetch(`${resolveApiBase()}/api/script/status`, { cache: "no-store" });
        status = await response.json();
      } catch { /* thử lại ở nhịp sau */ }
      if (cancelled) return;
      if (status) {
        setRunning(!!status.running);
        setActiveNodeId(status.active_node_id ?? null);
        setRunMsg(translateRunPayload(t, status));
        setAlignProgress(status.align_progress ?? null);
      }
      timer = setTimeout(poll, status?.running ? ACTIVE_POLL_MS : IDLE_POLL_MS);
    };
    poll();
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [t]);

  // Nạp script từ BACKEND khi mount (react strict-mode gọi 2 lần nhưng idempotent).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const response = await fetch(`${resolveApiBase()}/api/script/definition`, { cache: "no-store" });
        const data = await response.json();
        if (!cancelled && data?.ok && data?.definition) {
          setBlocks(sanitizeScriptTree(data.definition));
        }
      } catch { /* Backend chưa sẵn → giữ kịch bản trống, editor vẫn dùng được. */ }
      finally {
        if (!cancelled) setScriptLoaded(true);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Lưu lên BACKEND mỗi khi blocks đổi (debounce 400ms) — nguồn sự thật là file
  // script_definition.json trên backend. Không ghi khi đang lần đầu nạp (tránh
  // ghi đè kịch bản file bằng state rỗng ngay sau mount).
  const saveTimerRef = useRef(null);
  useEffect(() => {
    if (!scriptLoaded) return;
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    saveTimerRef.current = setTimeout(async () => {
      try {
        await fetch(`${resolveApiBase()}/api/script/definition`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ version: 2, blocks }),
        });
      } catch { /* Lưu thất bại — bỏ qua, lần sửa sau sẽ thử lại. */ }
    }, 400);
    return () => { if (saveTimerRef.current) clearTimeout(saveTimerRef.current); };
  }, [blocks, scriptLoaded]);

  const updateNodeParams = useCallback((id, patch) => {
    setBlocks((previous) => updateBlockParams(previous, id, patch));
  }, []);
  const deleteNode = useCallback((id) => {
    setBlocks((previous) => removeBlock(previous, id).blocks);
  }, []);
  const addBlock = useCallback((blockType, target = { parentId: null, branch: null }, index) => {
    const block = createBlock(blockType);
    if (!block) return null;
    setBlocks((previous) => insertBlock(previous, block, target, index));
    return block.id;
  }, []);
  const moveNode = useCallback((id, target, index) => {
    setBlocks((previous) => moveBlock(previous, id, target, index));
  }, []);
  const setNodePosition = useCallback((id, x, y, yaw) => {
    setBlocks((previous) => updateBlockParams(previous, id, { x, y, ...(yaw == null ? {} : { yaw }) }));
  }, []);
  const addChainedGoto = useCallback((x, y) => {
    const block = createBlock("goto", { x, y, yaw: 0 });
    setBlocks((previous) => insertBlock(previous, block, { parentId: null, branch: null }, previous.length));
  }, []);
  const clearScript = useCallback(() => setBlocks([]), []);
  const saveScript = useCallback(async (name = "Kịch bản mặc định") => {
    setSaving(true);
    try {
      await apiRequest("/api/script/saved", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, version: 2, blocks: blocksRef.current }),
      });
      setRunMsg(t("mapping.script.messages.saved"));
      return true;
    } catch (error) {
      setRunMsg(apiErrorMessage(error.payload || error, t) || t("mapping.script.errors.saveFailed"));
      return false;
    } finally {
      setSaving(false);
    }
  }, [t]);
  const loadScript = useCallback(async (name = "Kịch bản mặc định") => {
    setLoadingScript(true);
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    try {
      const data = await apiRequest(`/api/script/saved/${encodeURIComponent(name)}`, { cache: "no-store" });
      if (!data?.definition) {
        setRunMsg(t("mapping.script.errors.loadFailed"));
        return false;
      }
      setBlocks(sanitizeScriptTree(data.definition));
      setRunMsg(t("mapping.script.messages.loaded"));
      return true;
    } catch (error) {
      setRunMsg(apiErrorMessage(error.payload || error, t) || t("mapping.script.errors.loadFailed"));
      return false;
    } finally {
      setLoadingScript(false);
    }
  }, [t]);
  const graph = useMemo(() => compileScriptTree(blocks), [blocks]);

  const toggleRun = useCallback(async () => {
    if (toggleBusyRef.current) return;
    toggleBusyRef.current = true;
    try {
      if (running) {
        await apiRequest("/api/script/stop", { method: "POST" });
        setRunning(false);
        return;
      }
      const validation = validateScriptTree(blocksRef.current);
      if (!validation.ok) { setRunMsg(translateRunPayload(t, validation)); return; }
      setRunMsg(null);
      await apiRequest("/api/script/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(compileScriptTree(blocksRef.current)),
      });
      setRunning(true);
    } catch (error) {
      setRunMsg(translateRunPayload(t, error.payload || error) || apiErrorMessage(error.payload || error, t) || t("mapping.script.errors.cannotRun"));
    } finally {
      toggleBusyRef.current = false;
    }
  }, [running, t]);

  return {
    blocks, nodes: graph.nodes, edges: graph.edges, activeNodeId, pickForNodeId,
    gestureOptions, fsmOptions, audioOptions, handPresetOptions, armPoseOptions,
    onPickOnMap, onHoverPreview, updateNodeParams, addBlock, moveNode, deleteNode,
    findLocation: (id) => findLocation(blocksRef.current, id), addChainedGoto,
    setNodePosition, clearScript, saveScript, saving, loadScript, loadingScript,
    running, runMsg, toggleRun, alignProgress,
  };
}
