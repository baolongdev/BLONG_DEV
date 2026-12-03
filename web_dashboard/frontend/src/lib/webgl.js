"use client";

// Cache theo key context attributes — powerPreference/antialias/... có thể
// khiến context creation thành/bại KHÁC NHAU tuỳ GPU/driver (vd. một số GPU
// tích hợp/màn hình ảo từ chối "high-performance" nhưng vẫn tạo được context
// mặc định), nên không thể dùng chung MỘT kết quả cache cho mọi bộ thuộc tính
// như trước — xem SceneCanvas.jsx's dùng attrs khớp đúng <Canvas gl={...}>
// thật để dò đúng cấu hình sẽ dùng, không phải context trần không liên quan.
const _cache = new Map();

export function isWebGLAvailable(attrs) {
  if (typeof document === "undefined") return false;
  const key = attrs ? JSON.stringify(attrs) : "default";
  if (_cache.has(key)) return _cache.get(key);
  let ok = false;
  try {
    const c = document.createElement("canvas");
    ok = !!(
      c.getContext("webgl2", attrs)
      || c.getContext("webgl", attrs)
      || c.getContext("experimental-webgl", attrs)
    );
  } catch {
    ok = false;
  }
  _cache.set(key, ok);
  return ok;
}
