"use client";

/**
 * useBackendSection — đọc/ghi một "section" của shared state TRỰC TIẾP từ
 * BACKEND (stateService -> /api/state/{section}), thay thế hoàn toàn
 * localStorage làm nguồn dữ liệu. Realtime: subscribe stateService.on() để
 * nhận thay đổi từ backend (kể cả từ trình duyệt khác qua SSE).
 *
 *   const [val, setField] = useBackendSection("mappingVisual", DEFAULTS);
 *   setField({ showLivox: true })        // merge-patch (debounced) lên backend
 *   setField("livoxOpacity", 0.8)        // set 1 key
 *   setField((prev) => ...)              // functional updater (vd xoá key)
 *
 * Khởi tạo bằng `defaults` (để render ngay), rồi nạp giá trị thật từ backend
 * khi sẵn sàng — KHÔNG có localStorage nên không có "cache cũ". Backend là
 * nguồn sự thật duy nhất.
 */
import { useEffect, useMemo, useRef, useState } from "react";

export function useBackendSection(section, defaults) {
  const [value, setValue] = useState(defaults);
  const [ready, setReady] = useState(false);
  const valueRef = useRef(value);
  valueRef.current = value;
  // Changes made before the initial backend snapshot arrives must win over
  // that stale snapshot, otherwise a fast panel click visibly flips off/on.
  const pendingChangesRef = useRef({});
  const saveTimerRef = useRef(null);
  const sectionRef = useRef(section);
  sectionRef.current = section;

  useEffect(() => {
    let alive = true;
    let unsubscribe = null;
    let cancelled = false;

    (async () => {
      try {
        const { stateService } = await import("@/core/state/stateService");
        await stateService.init();
        if (cancelled) return;
        const stored = stateService.get(section, defaults);
        if (alive) {
          const initial = {
            ...defaults,
            ...(typeof stored === "object" && stored ? stored : {}),
            ...pendingChangesRef.current,
          };
          valueRef.current = initial;
          setValue(initial);
        }
        unsubscribe = stateService.on(section, (next) => {
          if (!alive) return;
          setValue((prev) => {
            const merged = {
              ...prev,
              ...(typeof next === "object" && next ? next : {}),
              ...pendingChangesRef.current,
            };
            valueRef.current = merged;
            return merged;
          });
        });
      } catch { /* backend chưa sẵn — giữ defaults, editor vẫn dùng được */ }
      finally {
        if (alive) setReady(true);
      }
    })();

    return () => {
      alive = false;
      cancelled = true;
      if (unsubscribe) unsubscribe();
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section]);

  const update = useMemo(() => {
    return (patchOrKey, maybeValue) => {
      // Tính từ ref và ghi ref ngay lập tức để hai lần bấm liên tiếp trước khi
      // React re-render vẫn merge đúng cả hai thay đổi, không dùng snapshot cũ.
      const prev = valueRef.current;
      let next;
      if (typeof patchOrKey === "function") {
        next = patchOrKey(prev);
      } else if (typeof patchOrKey === "string") {
        next = { ...prev, [patchOrKey]: maybeValue };
      } else {
        next = { ...prev, ...patchOrKey };
      }
      for (const key of Object.keys(next)) {
        if (next[key] !== prev[key]) pendingChangesRef.current[key] = next[key];
      }
      valueRef.current = next;
      setValue(next);
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
      saveTimerRef.current = setTimeout(async () => {
        try {
          const { stateService } = await import("@/core/state/stateService");
          const saved = await stateService.setSection(sectionRef.current, valueRef.current);
          if (saved && typeof saved === "object") {
            for (const [key, pending] of Object.entries(pendingChangesRef.current)) {
              if (saved[key] === pending) delete pendingChangesRef.current[key];
            }
          }
        } catch { /* lưu thất bại — lần sau sẽ thử lại */ }
      }, 300);
    };
  }, []);

  const reset = useMemo(() => {
    return () => {
      setValue({ ...defaults });
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
      saveTimerRef.current = setTimeout(async () => {
        try {
          const { stateService } = await import("@/core/state/stateService");
          await stateService.setSection(sectionRef.current, { ...defaults });
        } catch { /* bỏ qua */ }
      }, 300);
    };
  }, [defaults]);

  return [value, update, { ready, reset }];
}
