"use client";

/**
 * AudioPanel.jsx — nội dung panel "Âm thanh" trong MappingViewer3D (cùng cấp
 * với Map2D/Điều khiển/Camera/Lớp hiển thị/FSM/Pin — header/close ở panel
 * bọc ngoài).
 *
 * Chuyển nguyên từ MappingSidebar (mục Âm thanh cũ) — tự poll, không cần props.
 *
 * "Giữ để nói" (push-to-talk): capture mic TRÌNH DUYỆT người vận hành, resample
 * về 16kHz/mono/16-bit ngay trên trình duyệt, gửi qua WebSocket
 * /api/sensors/audio/mic/ws — backend forward thẳng ra loa robot qua
 * AudioClient.PlayStream() (xem drivers/audio.py). NGƯỢC HƯỚNG với "Mic" ở
 * dưới (đó là mic THẬT của robot gửi VỀ dashboard).
 *
 * CẦN SECURE CONTEXT: getUserMedia() chỉ chạy trên HTTPS hoặc localhost —
 * KHÔNG chạy qua http://<LAN IP>/Tailscale IP thường dùng để mở dashboard này
 * (trình duyệt chặn mic ở origin không an toàn). Tự phát hiện + báo rõ lý do
 * thay vì im lặng không phản ứng khi bấm.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, Mic, Music2, Play, Square, Trash2, Upload, Volume2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuTrigger } from "@/components/ui/context-menu";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { getOperatorToken, getCsrfToken } from "@/lib/operatorToken";

// Poll nhanh để thanh tiến độ bám sát các khối PCM 0,5 giây từ backend; endpoint
// chỉ đọc state trong bộ nhớ (không gọi DDS/RPC gì), nên chi phí rất thấp.
const POLL_MS = 200;

// Robot chỉ nhận PCM 16kHz/mono/16-bit (xem TARGET_RATE ở drivers/audio.py).
const TARGET_SAMPLE_RATE = 16000;
// 200ms/khối — cân bằng giữa độ trễ (khối nhỏ = phản hồi nhanh hơn) và số
// lượng RPC PlayStream()/giây (khối nhỏ quá = nhiều RPC hơn). CHƯA đo trên
// phần cứng thật ở nhịp liên tục — xem ghi chú CHƯA ĐO ĐƯỢC ở drivers/audio.py.
const CHUNK_SAMPLES = 3200; // 3200 / 16000 = 200ms

function resolveWsBase() {
  const httpBase = resolveApiBase();
  if (httpBase) return httpBase.replace(/^http/, "ws");
  if (typeof window === "undefined") return "";
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}`;
}

function floatTo16BitPCM(float32) {
  const out = new Int16Array(float32.length);
  for (let i = 0; i < float32.length; i++) {
    const s = Math.max(-1, Math.min(1, float32[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out;
}

// Downsample tuyến tính (trung bình cộng các mẫu gốc rơi vào mỗi mẫu đích) —
// đủ tốt cho thoại, không cần bộ lọc chống alias phức tạp cho tính năng này.
function downsample(buffer, sourceRate, targetRate) {
  if (targetRate >= sourceRate) return buffer;
  const ratio = sourceRate / targetRate;
  const newLength = Math.round(buffer.length / ratio);
  const result = new Float32Array(newLength);
  let offsetBuffer = 0;
  for (let i = 0; i < newLength; i++) {
    const nextOffsetBuffer = Math.round((i + 1) * ratio);
    let accum = 0;
    let count = 0;
    for (let j = offsetBuffer; j < nextOffsetBuffer && j < buffer.length; j++) {
      accum += buffer[j];
      count++;
    }
    result[i] = count ? accum / count : 0;
    offsetBuffer = nextOffsetBuffer;
  }
  return result;
}

function Row({ label, value, tone }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="truncate font-medium text-foreground/75">{label}</span>
      <span className={cn("shrink-0 font-mono-tabular font-semibold", tone || "text-foreground/90")}>
        {value}
      </span>
    </div>
  );
}

function MicWaveform({ samplesRef }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    let raf = 0;
    const draw = () => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const width = Math.max(1, Math.floor(rect.width * dpr));
      const height = Math.max(1, Math.floor(rect.height * dpr));
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      const ctx = canvas.getContext("2d");
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = "rgba(14, 165, 233, 0.08)";
      ctx.fillRect(0, 0, width, height);
      ctx.strokeStyle = "rgba(100, 116, 139, 0.35)";
      ctx.lineWidth = dpr;
      ctx.beginPath();
      ctx.moveTo(0, height / 2);
      ctx.lineTo(width, height / 2);
      ctx.stroke();

      const history = samplesRef.current;
      if (history?.count) {
        const barGap = Math.max(2 * dpr, width / 180);
        const barWidth = Math.max(2 * dpr, width / 120 - barGap);
        const barCount = Math.max(1, Math.floor(width / (barWidth + barGap)));
        const samplesPerBar = history.count / barCount;
        ctx.fillStyle = "#0ea5e9";
        for (let bar = 0; bar < barCount; bar++) {
          const start = Math.floor(bar * samplesPerBar);
          const end = Math.max(start + 1, Math.floor((bar + 1) * samplesPerBar));
          let peak = 0;
          for (let offset = start; offset < end; offset++) {
            const index = (history.write - history.count + offset + history.data.length) % history.data.length;
            peak = Math.max(peak, Math.abs(history.data[index]));
          }
          const barHeight = Math.max(2 * dpr, Math.min(height * 0.44, peak * height * 0.9));
          const x = bar * (barWidth + barGap);
          const y = (height - barHeight) / 2;
          ctx.beginPath();
          ctx.roundRect(x, y, barWidth, barHeight, Math.min(barWidth / 2, 3 * dpr));
          ctx.fill();
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [samplesRef]);

  return (
    <div className="space-y-0.5">
      <canvas ref={canvasRef} className="h-14 w-full rounded-sm" aria-label="Waveform mic robot theo thời gian" />
      <div className="flex justify-between px-0.5 text-[9px] font-mono-tabular text-muted-foreground">
        <span className="ml-auto">now</span>
      </div>
    </div>
  );
}

export default function AudioPanel() {
  const [audio, setAudio] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [audioMsg, setAudioMsg] = useState(null);
  const [library, setLibrary] = useState([]);
  const fileRef = useRef(null);
  const [talking, setTalking] = useState(false);
  const [talkMsg, setTalkMsg] = useState(null);
  const [robotMicListening, setRobotMicListening] = useState(false);
  const [robotMicMsg, setRobotMicMsg] = useState(null);
  const [volumeDraft, setVolumeDraft] = useState(null);
  const [ttsText, setTtsText] = useState("");
  const [ttsBusy, setTtsBusy] = useState(false);
  const talkRef = useRef({ stream: null, ctx: null, proc: null, ws: null, pending: [] });
  const robotMicRef = useRef({ ws: null, ctx: null, nextTime: 0 });
  const speakerPlayingRef = useRef(false);
  // Cửa sổ cuộn 5 giây ở 16 kHz; giới hạn cố định để không tăng RAM theo thời gian.
  const robotMicSamplesRef = useRef({
    data: new Float32Array(16000 * 5),
    write: 0,
    count: 0,
  });
  const robotMicAliveRef = useRef(true);
  const robotMicStartRef = useRef(null);
  const volumeTimerRef = useRef(null);

  useEffect(() => () => clearTimeout(volumeTimerRef.current), []);

  const setRobotVolume = (value) => {
    const volume = Math.max(0, Math.min(100, Number(value)));
    setVolumeDraft(volume);
    clearTimeout(volumeTimerRef.current);
    volumeTimerRef.current = setTimeout(async () => {
      try {
        await fetch(`${resolveApiBase()}/api/sensors/audio/volume`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ volume }),
        });
      } catch { /* lần poll sau sẽ lấy lại trạng thái thực */ }
    }, 150);
  };

  useEffect(() => {
    let active = true;
    let timer = null;
    const tick = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/sensors/audio`, { cache: "no-store" });
        if (active && r.ok) {
          const data = await r.json();
          speakerPlayingRef.current = Boolean(data?.play?.playing);
          setAudio(data);
        }
      } catch { /* mất một nhịp — poll tiếp theo sẽ bù */ }
      finally { if (active) timer = setTimeout(tick, POLL_MS); }
    };
    tick();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  const fetchLibrary = useCallback(async () => {
    try {
      const r = await fetch(`${resolveApiBase()}/api/sensors/audio/library`, { cache: "no-store" });
      if (r.ok) { const d = await r.json(); setLibrary(d.items || []); }
    } catch { /* backend chưa lên — danh sách trống, không sao */ }
  }, []);

  useEffect(() => { fetchLibrary(); }, [fetchLibrary]);

  // Upload LƯU vào thư viện (khác trước đây: không phát ngay) — tên mặc định
  // lấy từ tên file (bỏ đuôi .wav), người dùng đổi tên bằng cách xoá rồi tải
  // lại với tên file khác nếu muốn (không thêm ô nhập tên riêng cho gọn UI).
  const onPickAudio = useCallback(async (e) => {
    const f = e.target.files?.[0];
    // Reset value ngay: không reset thì chọn LẠI đúng file vừa chọn sẽ không
    // bắn onChange (giá trị không đổi) và nút trông như bị liệt.
    e.target.value = "";
    if (!f) return;
    setUploading(true);
    setAudioMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", f);
      fd.append("name", f.name.replace(/\.[^/.]+$/, ""));
      const r = await fetch(`${resolveApiBase()}/api/sensors/audio/library`, {
        method: "POST", body: fd,
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) {
        setAudioMsg({ ok: false, text: d?.error || "không lưu được" });
      } else {
        setAudioMsg({
          ok: true,
          text: `đã lưu "${d.name}" · ${d.duration_s}s`
            + (d.converted
              ? ` (đã chuyển từ ${d.source.sample_rate / 1000}kHz`
                + `/${d.source.channels === 2 ? "stereo" : "mono"}`
                + `/${d.source.bits}bit)`
              : ""),
        });
        fetchLibrary();
      }
    } catch (err) {
      setAudioMsg({ ok: false, text: err.message || String(err) });
    } finally {
      setUploading(false);
    }
  }, [fetchLibrary]);

  const playLibraryItem = useCallback(async (name) => {
    setAudioMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/sensors/audio/library/play`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const d = await r.json().catch(() => null);
      if (!d?.ok) {
        setAudioMsg({ ok: false, text: d?.error || "không phát được" });
      } else {
        // Poll audio chạy mỗi 1.5s; nếu đợi poll thì nút vẫn sáng sau cú bấm
        // và người dùng dễ bấm lại 2-3 lần trong khi RPC đầu đã chạy. Đánh
        // dấu optimistic ngay, poll kế tiếp sẽ đồng bộ sent/total thật.
        setAudio((prev) => ({
          ...(prev || {}),
          play: { playing: true, name, sent: 0, total: 0, progress: 0, error: null },
        }));
      }
    } catch (err) {
      setAudioMsg({ ok: false, text: err.message || String(err) });
    }
  }, []);

  const deleteLibraryItem = useCallback(async (name) => {
    try {
      await fetch(`${resolveApiBase()}/api/sensors/audio/library/${encodeURIComponent(name)}`, {
        method: "DELETE",
      });
    } catch { /* danh sách tự tải lại ngay dưới, không có gì để chờ thêm */ }
    fetchLibrary();
  }, [fetchLibrary]);

  const renameLibraryItem = useCallback(async (name) => {
    const next = window.prompt("Tên file mới", name);
    if (!next || next.trim() === name) return;
    try {
      const r = await fetch(`${resolveApiBase()}/api/sensors/audio/library/rename`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, new_name: next.trim() }),
      });
      const d = await r.json().catch(() => null);
      setAudioMsg(d?.ok ? { ok: true, text: `Đã đổi tên thành "${d.name}"` } : { ok: false, text: d?.error || "Không đổi được tên file" });
      fetchLibrary();
    } catch (e) { setAudioMsg({ ok: false, text: e.message || String(e) }); }
  }, [fetchLibrary]);

  const stopAudio = useCallback(async () => {
    try {
      await fetch(`${resolveApiBase()}/api/sensors/audio/stop`, { method: "POST" });
      setAudio((prev) => ({
        ...(prev || {}),
        play: { ...(prev?.play || {}), playing: false },
      }));
    } catch { /* dừng ở UI là đủ */ }
  }, []);

  const previewTts = useCallback(async (save = false) => {
    const text = ttsText.trim();
    if (!text || ttsBusy) return;
    setTtsBusy(true);
    try {
      const endpoint = save ? "/api/speech/save" : "/api/speech/preview";
      const body = save ? { text, locale: "vi", name: `tts-${Date.now()}` } : { text, locale: "vi" };
      const r = await fetch(`${resolveApiBase()}${endpoint}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const d = await r.json().catch(() => null);
      if (!d?.ok) setAudioMsg({ ok: false, text: d?.error || "Không xử lý được TTS" });
      else { setAudioMsg({ ok: true, text: save ? "Đã lưu câu TTS vào thư viện âm thanh" : "Đang phát thử câu TTS" }); if (save) fetchLibrary(); }
    } catch (e) { setAudioMsg({ ok: false, text: e.message || String(e) }); }
    finally { setTtsBusy(false); }
  }, [ttsText, ttsBusy, fetchLibrary]);

  // Dọn TOÀN BỘ tài nguyên mic (track, AudioContext, WebSocket) — gọi cả khi
  // dừng bình thường (thả nút) lẫn khi lỗi giữa chừng, tránh rò rỉ mic vẫn mở
  // ở nền dù nút đã hiện "chưa nói".
  const stopTalk = useCallback(() => {
    const t = talkRef.current;
    if (t.proc) { try { t.proc.disconnect(); } catch {} t.proc = null; }
    if (t.stream) { try { t.stream.getTracks().forEach((tr) => tr.stop()); } catch {} t.stream = null; }
    if (t.ctx) { try { t.ctx.close(); } catch {} t.ctx = null; }
    if (t.ws) { try { t.ws.close(); } catch {} t.ws = null; }
    setTalking(false);
  }, []);

  useEffect(() => () => stopTalk(), [stopTalk]);

  const stopRobotMic = useCallback(() => {
    const current = robotMicRef.current;
    if (current.ws) { try { current.ws.close(); } catch {} current.ws = null; }
    if (current.ctx) { try { current.ctx.close(); } catch {} current.ctx = null; }
    current.nextTime = 0;
    setRobotMicListening(false);
  }, []);

  const startRobotMic = useCallback(async () => {
    if (robotMicRef.current.ws) return;
    setRobotMicMsg(null);
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ws = new WebSocket(
      `${resolveWsBase()}/api/sensors/audio/mic/stream?csrf_token=${encodeURIComponent(getCsrfToken())}&operator_token=${encodeURIComponent(getOperatorToken())}`,
    );
    ws.binaryType = "arraybuffer";
    const ctx = Ctx ? new Ctx() : null;
    const filter = ctx ? ctx.createBiquadFilter() : null;
    if (filter) {
      filter.type = "highpass";
      filter.frequency.value = 120;
      filter.Q.value = 0.7;
      filter.connect(ctx.destination);
    }
    // Autoplay policy may reject resume() until a user gesture. The WebSocket
    // and waveform must not depend on browser audio playback permission.
    if (ctx) ctx.resume().catch(() => {});
    robotMicRef.current = { ws, ctx, filter, nextTime: ctx ? ctx.currentTime + 0.05 : 0, noiseFloor: 0, voiceUntil: 0 };
    ws.onopen = () => setRobotMicListening(true);
    ws.onerror = () => {
      setRobotMicMsg("Không kết nối được luồng mic robot");
      stopRobotMic();
    };
    ws.onclose = () => {
      setRobotMicListening(false);
      if (robotMicAliveRef.current) {
        window.setTimeout(() => {
          if (robotMicAliveRef.current) robotMicStartRef.current?.();
        }, 1500);
      }
    };
    ws.onmessage = async (event) => {
      if (typeof event.data === "string") {
        try {
          const info = JSON.parse(event.data);
          if (info?.sample_rate) setRobotMicMsg(`${info.sample_rate / 1000} kHz · PCM mono`);
        } catch { /* bỏ qua metadata không hợp lệ */ }
        return;
      }
      const raw = event.data instanceof ArrayBuffer
        ? event.data
        : await event.data.arrayBuffer();
      const bytes = new Int16Array(raw);
      if (!bytes.length) return;
      const samples = new Float32Array(bytes.length);
      let energy = 0;
      for (let i = 0; i < bytes.length; i++) {
        samples[i] = bytes[i] / 32768;
        energy += samples[i] * samples[i];
      }
      const rms = Math.sqrt(energy / samples.length);
      const micState = robotMicRef.current;
      if (!micState.noiseFloor) micState.noiseFloor = rms;
      else if (rms < micState.noiseFloor * 2.8) micState.noiseFloor = micState.noiseFloor * 0.95 + rms * 0.05;
      const history = robotMicSamplesRef.current;
      for (let i = 0; i < samples.length; i++) {
        history.data[history.write] = samples[i];
        history.write = (history.write + 1) % history.data.length;
        history.count = Math.min(history.count + 1, history.data.length);
      }
      if (!ctx || ctx.state === "closed") return;
      if (speakerPlayingRef.current) return;
      // Do not play motor/fan hum through the browser when nobody is
      // speaking.  Keep waveform history above for diagnostics, but gate the
      // speaker path using an adaptive floor and a conservative minimum.
      const playbackThreshold = Math.max(0.035, micState.noiseFloor * 2.5);
      const nowWall = performance.now();
      if (rms >= playbackThreshold) micState.voiceUntil = nowWall + 300;
      // Hold the gate open across short consonant gaps.  Dropping individual
      // low-energy frames while someone is speaking causes audible chopping.
      if (nowWall > micState.voiceUntil) return;
      const buffer = ctx.createBuffer(1, bytes.length, 16000);
      const channel = buffer.getChannelData(0);
      channel.set(samples);
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(robotMicRef.current.filter || ctx.destination);
      // Do not let delayed/bursty websocket frames build an unbounded audio
      // queue.  Once the scheduled lead exceeds ~120 ms, drop the stale
      // backlog and resume close to real time.
      const now = ctx.currentTime;
      const maxLead = 0.12;
      let nextTime = robotMicRef.current.nextTime;
      if (nextTime - now > maxLead) nextTime = now + 0.02;
      const startAt = Math.max(now + 0.02, nextTime);
      source.start(startAt);
      robotMicRef.current.nextTime = Math.min(startAt + buffer.duration, now + maxLead);
    };
  }, [stopRobotMic]);

  robotMicStartRef.current = startRobotMic;
  useEffect(() => {
    robotMicAliveRef.current = true;
    startRobotMic();
    return () => {
      robotMicAliveRef.current = false;
      stopRobotMic();
    };
  }, [startRobotMic, stopRobotMic]);

  const startTalk = useCallback(async () => {
    setTalkMsg(null);
    if (talking) return;
    if (!navigator.mediaDevices?.getUserMedia) {
      setTalkMsg({
        ok: false,
        text: "Trình duyệt chặn mic ở địa chỉ này (cần HTTPS hoặc localhost) — "
          + "mở dashboard qua HTTPS hoặc từ chính máy robot để dùng tính năng này.",
      });
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      setTalkMsg({ ok: false, text: `không mở được mic: ${e.message || e}` });
      return;
    }

    const ws = new WebSocket(
      `${resolveWsBase()}/api/sensors/audio/mic/ws?csrf_token=${encodeURIComponent(getCsrfToken())}&operator_token=${encodeURIComponent(getOperatorToken())}`,
    );
    ws.binaryType = "arraybuffer";
    talkRef.current.ws = ws;
    talkRef.current.stream = stream;

    ws.onerror = () => setTalkMsg({ ok: false, text: "mất kết nối stream mic" });
    ws.onmessage = (ev) => {
      try {
        const d = JSON.parse(ev.data);
        if (!d?.ok) setTalkMsg({ ok: false, text: d?.error || "robot từ chối stream mic" });
      } catch { /* không phải JSON — bỏ qua */ }
    };
    ws.onclose = () => stopTalk();

    ws.onopen = () => {
      // eslint-disable-next-line new-cap
      const Ctx = window.AudioContext || window.webkitAudioContext;
      const ctx = new Ctx();
      const source = ctx.createMediaStreamSource(stream);
      // ScriptProcessorNode: deprecated nhưng đơn giản (không cần nạp module
      // riêng như AudioWorklet) — đủ dùng cho tính năng nội bộ này.
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      talkRef.current.ctx = ctx;
      talkRef.current.proc = proc;

      proc.onaudioprocess = (e) => {
        if (ws.readyState !== WebSocket.OPEN) return;
        const input = e.inputBuffer.getChannelData(0);
        const down = downsample(input, ctx.sampleRate, TARGET_SAMPLE_RATE);
        talkRef.current.pending.push(down);

        // Gộp thành khối CHUNK_SAMPLES trước khi gửi — buffer nguồn (4096 @
        // sampleRate gốc) sau downsample thường không khớp đúng CHUNK_SAMPLES.
        let total = talkRef.current.pending.reduce((s, b) => s + b.length, 0);
        while (total >= CHUNK_SAMPLES) {
          const merged = new Float32Array(total);
          let off = 0;
          for (const b of talkRef.current.pending) { merged.set(b, off); off += b.length; }
          talkRef.current.pending = [merged.subarray(CHUNK_SAMPLES)];
          ws.send(floatTo16BitPCM(merged.subarray(0, CHUNK_SAMPLES)).buffer);
          total = merged.length - CHUNK_SAMPLES;
        }
      };
      source.connect(proc);
      // ScriptProcessorNode CẦN nối tới destination để callback chạy (quirk
      // của Web Audio API cũ) — gain 0 để không phát ngược ra loa máy tính.
      const mute = ctx.createGain();
      mute.gain.value = 0;
      proc.connect(mute);
      mute.connect(ctx.destination);

      setTalking(true);
    };
  }, [talking, stopTalk]);

  return (
    <div className="flex flex-col gap-1 p-3 text-xs">
      {audio?.ready ? (
        <>
          {/* Trạng thái nguồn: âm lượng loa + mic robot — gộp thành một khối
              để tách rõ khỏi "Thư viện âm thanh" phía dưới. */}
          <div className="space-y-1.5 rounded-sm bg-muted/30 p-2">
            <div className="flex items-center gap-2">
              <Volume2 className="size-3.5 shrink-0 text-muted-foreground" />
              <input
                aria-label="Âm lượng loa robot"
                type="range"
                min="0"
                max="100"
                value={volumeDraft ?? audio.volume ?? 0}
                onChange={(e) => setRobotVolume(e.target.value)}
                className="h-1.5 min-w-0 flex-1 accent-foreground"
              />
              <div className="hidden h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-foreground/55 transition-all"
                  style={{ width: `${Math.max(0, Math.min(100, audio.volume ?? 0))}%` }}
                />
              </div>
              <span className="w-9 shrink-0 text-right font-mono-tabular tabular-nums text-foreground/80">
                {audio.volume ?? "—"}%
              </span>
            </div>
            <div className="space-y-1 pt-1">
              <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                <span>Waveform mic robot · PCM realtime</span>
              </div>
              <MicWaveform samplesRef={robotMicSamplesRef} />
            </div>
            <div className="flex items-center gap-1.5 pt-1 text-[10px] text-muted-foreground">
              <Mic className="size-3" />
              <span>{robotMicListening ? "Mic robot tự động" : "Đang kết nối mic robot…"}</span>
              {robotMicMsg && <span className="truncate text-[10px] text-muted-foreground">{robotMicMsg}</span>}
            </div>
            {audio.volume_error && (
              <p className="text-[10px] leading-snug text-warning">
                {audio.volume_error}
              </p>
            )}
          </div>

          {/* Thư viện file WAV — upload lưu lại, phát/xoá bất kỳ lúc nào
              (khác trước đây: upload không còn phát ngay, xem docstring
              onPickAudio). File lưu ở backend/audio_library/*.wav. */}
          <div className="mt-2 space-y-1.5 border-t border-border/60 pt-2">
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                <Music2 className="size-3" /> Thư viện âm thanh
              </p>
              {library.length > 0 && <span className="rounded-full bg-muted px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-muted-foreground">{library.length}</span>}
            </div>
            <div className="space-y-1.5 rounded-sm bg-muted/30 p-2">
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">Tạo giọng nói TTS</p>
              <textarea value={ttsText} onChange={(e) => setTtsText(e.target.value)} placeholder="Nhập câu muốn robot nói…" rows={2}
                className="w-full resize-y rounded-sm bg-muted/60 px-2 py-1.5 text-xs text-foreground outline-none placeholder:text-muted-foreground focus:ring-1 focus:ring-ring/40" />
              <div className="flex flex-wrap gap-1.5">
                <Button type="button" variant="ghost" disabled={!ttsText.trim() || ttsBusy} onClick={() => previewTts(false)} className="h-auto min-w-[76px] justify-center bg-muted/50 px-2 py-1 text-[11px] text-muted-foreground hover:bg-foreground/10 hover:text-foreground">{ttsBusy ? "Đang xử lý…" : "Nghe thử"}</Button>
                <Button type="button" variant="ghost" disabled={!ttsText.trim() || ttsBusy} onClick={() => previewTts(true)} className="h-auto min-w-[128px] justify-center bg-muted/50 px-2 py-1 text-[11px] text-muted-foreground hover:bg-foreground/10 hover:text-foreground">Lưu vào thư viện</Button>
                <a href="/speech" className="ml-auto inline-flex items-center gap-1 rounded-sm bg-muted/40 px-2 py-1 text-[11px] text-muted-foreground hover:bg-foreground/10 hover:text-foreground"><ExternalLink className="size-3" />Quản lý audio</a>
              </div>
            </div>
            {audio.play?.playing && (
              <div className="space-y-1 rounded-md bg-muted/60 p-1.5 backdrop-blur-sm">
                <div className="flex items-center justify-between gap-2 text-[11px] font-medium text-foreground/85">
                  <span className="min-w-0 truncate">{audio.play.name}</span>
                  <span className="shrink-0 font-mono-tabular tabular-nums">{Number(audio.play.progress ?? 0).toFixed(1)}%</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                  <div className="h-full rounded-full bg-foreground/50 transition-[width] duration-200 ease-linear"
                    style={{ width: `${audio.play.progress}%` }} />
                </div>
                <Button
                  variant="ghost"
                  type="button"
                  onClick={stopAudio}
                  className="h-auto w-full gap-1 rounded-sm bg-destructive
                             px-2 py-1 text-[11px] font-semibold text-destructive-foreground transition-colors
                             hover:bg-destructive/90 hover:text-destructive-foreground"
                >
                  <Square className="size-3 fill-current" />
                  Dừng phát
                </Button>
              </div>
            )}

            {library.length === 0 ? (
              <p className="text-[11px] text-muted-foreground">chưa có file nào được lưu</p>
            ) : (
              <div className="max-h-56 space-y-0.5 overflow-y-auto pr-0.5">
                {library.map((item) => (
                  <ContextMenu key={item.name}>
                    <ContextMenuTrigger asChild>
                      <div className="group flex items-center gap-1.5 rounded-md border-0 px-1.5 py-1 text-xs transition-colors hover:bg-muted/50">
                    <span className="min-w-0 flex-1 truncate" title={item.name}>{item.name}</span>
                    <span className="shrink-0 font-mono-tabular text-[10px] tabular-nums text-muted-foreground">
                      {item.duration_s != null ? `${item.duration_s}s` : "—"}
                    </span>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span tabIndex={0}>
                          <Button variant="ghost" size="icon" type="button"
                            onClick={() => playLibraryItem(item.name)}
                            disabled={audio.play?.playing || talking} aria-label="Phát file này"
                            className="size-6 shrink-0 rounded-sm bg-muted/50 text-muted-foreground hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40">
                            <Play className="size-3.5" />
                          </Button>
                        </span>
                      </TooltipTrigger>
                      <TooltipContent className="text-[11px] leading-snug">Phát file này</TooltipContent>
                    </Tooltip>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span tabIndex={0}>
                          <Button variant="ghost" size="icon" type="button"
                            onClick={() => deleteLibraryItem(item.name)} disabled={audio.play?.playing}
                            aria-label="Xoá file này"
                            className="size-6 shrink-0 rounded-sm bg-muted/50 text-muted-foreground hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40">
                            <Trash2 className="size-3.5" />
                          </Button>
                        </span>
                      </TooltipTrigger>
                      <TooltipContent className="text-[11px] leading-snug">Xoá file này</TooltipContent>
                    </Tooltip>
                      </div>
                    </ContextMenuTrigger>
                    <ContextMenuContent>
                      <ContextMenuItem onSelect={() => renameLibraryItem(item.name)}>Đổi tên file</ContextMenuItem>
                      <ContextMenuItem variant="destructive" onSelect={() => deleteLibraryItem(item.name)}>Xoá file</ContextMenuItem>
                    </ContextMenuContent>
                  </ContextMenu>
                ))}
              </div>
            )}

            {/* input file ẩn — nút <label> trông đồng bộ với nút khác */}
            <input
              ref={fileRef}
              type="file"
              accept=".wav,audio/wav,audio/x-wav"
              className="hidden"
              onChange={onPickAudio}
            />
            <Button
              variant="ghost"
              type="button"
              disabled={uploading || talking}
              onClick={() => fileRef.current?.click()}
              className="h-auto w-full gap-1.5 rounded-sm bg-muted/50 px-2 py-1
                         text-[11px] font-medium text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground
                         disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Upload className="size-3.5" />
              {uploading ? "Đang tải lên…" : "Tải lên file WAV…"}
            </Button>

            {audioMsg && (
              <p className={cn(
                "text-[10px] leading-snug",
                audioMsg.ok ? "text-muted-foreground" : "text-warning",
              )}>
                {audioMsg.text}
              </p>
            )}
          </div>

          {/* Push-to-talk: mic trình duyệt người vận hành → loa robot */}
          <div className="mt-2 space-y-1.5 border-t border-border/60 pt-2">
            <Button
              variant="ghost"
              type="button"
              disabled={audio.play?.playing}
              onMouseDown={startTalk}
              onMouseUp={stopTalk}
              onMouseLeave={() => talking && stopTalk()}
              onTouchStart={(e) => { e.preventDefault(); startTalk(); }}
              onTouchEnd={(e) => { e.preventDefault(); stopTalk(); }}
              className={cn(
                "h-auto w-full min-w-0 select-none rounded-sm px-3 py-2 text-center text-[11px] leading-snug transition-colors",
                talking
                  ? "bg-destructive font-semibold text-destructive-foreground"
                  : "bg-muted/50 font-medium text-muted-foreground hover:bg-foreground/10 hover:text-foreground",
                "disabled:cursor-not-allowed disabled:opacity-40",
              )}
            >
              {talking ? "● Đang nói… (thả để dừng)" : "Giữ để nói (mic của bạn → loa robot)"}
            </Button>
            {talkMsg && (
              <p className={cn(
                "text-[10px] leading-snug",
                talkMsg.ok ? "text-muted-foreground" : "text-warning",
              )}>
                {talkMsg.text}
              </p>
            )}
          </div>
        </>
      ) : (
        <Row label="Audio" value="chưa sẵn sàng" tone="text-muted-foreground" />
      )}
    </div>
  );
}
