"use client";

/**
 * useCanvasRecorder — quay video từ MỘT <canvas> đang vẽ liên tục
 * (canvas.captureStream() + MediaRecorder), lưu file .webm THẲNG XUỐNG MÁY
 * đang truy cập trang (trình duyệt tự tải xuống) — KHÔNG qua backend, không
 * tốn dung lượng/băng thông robot, không cần server hỗ trợ gì thêm. Dùng cho
 * nút "Quay" ở CameraPanel.jsx (RGB/Depth).
 *
 * canvas nguồn PHẢI KHÔNG bị "nhiễm" (tainted) bởi ảnh cross-origin — <img>
 * nguồn khung MJPEG copy vào canvas đó phải có crossOrigin="anonymous" VÀ
 * backend phải trả header Access-Control-Allow-Origin cho phép (server.py's
 * CORSMiddleware, mặc định allow_origins=["*"]) — thiếu 1 trong 2 thì
 * captureStream()/MediaRecorder vẫn "chạy" (không báo lỗi) nhưng ra file
 * video ĐEN/RỖNG vì trình duyệt chặn đọc pixel từ canvas nhiễm cross-origin.
 */
import { useCallback, useEffect, useRef, useState } from "react";

function pickMimeType() {
  if (typeof MediaRecorder === "undefined") return "";
  for (const type of ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"]) {
    if (MediaRecorder.isTypeSupported?.(type)) return type;
  }
  return "";
}

export default function useCanvasRecorder(canvasRef, filenamePrefix) {
  const [recording, setRecording] = useState(false);
  const [elapsedS, setElapsedS] = useState(0);
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const startedAtRef = useRef(0);
  const tickRef = useRef(null);

  const start = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || recorderRef.current || typeof MediaRecorder === "undefined") return;
    let stream;
    try {
      stream = canvas.captureStream(30);
    } catch {
      return; // trình duyệt không hỗ trợ captureStream() — im lặng bỏ qua, nút vẫn hiện nhưng không làm gì
    }
    const mimeType = pickMimeType();
    let recorder;
    try {
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    } catch {
      return;
    }

    chunksRef.current = [];
    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) chunksRef.current.push(e.data);
    };
    recorder.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: mimeType || "video/webm" });
      chunksRef.current = [];
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${filenamePrefix}-${new Date().toISOString().replace(/[:.]/g, "-")}.webm`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      recorderRef.current = null;
      clearInterval(tickRef.current);
      tickRef.current = null;
      setRecording(false);
    };

    // chốt dữ liệu mỗi 1s (thay vì chỉ lúc stop()) — lỡ đóng tab/crash giữa
    // chừng vẫn giữ được phần đã quay thay vì mất trắng toàn bộ.
    recorder.start(1000);
    recorderRef.current = recorder;
    startedAtRef.current = Date.now();
    setElapsedS(0);
    tickRef.current = setInterval(() => {
      setElapsedS(Math.floor((Date.now() - startedAtRef.current) / 1000));
    }, 500);
    setRecording(true);
  }, [canvasRef, filenamePrefix]);

  const stop = useCallback(() => {
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
  }, []);

  // Rời trang/đóng panel giữa lúc đang quay — vẫn chốt lại file dở dang thay
  // vì mất trắng không tải xuống được gì.
  useEffect(() => () => {
    clearInterval(tickRef.current);
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
  }, []);

  return { recording, elapsedS, start, stop };
}
