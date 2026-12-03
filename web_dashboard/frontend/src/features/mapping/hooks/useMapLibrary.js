"use client";

/**
 * useMapLibrary — danh sách map + trạng thái map đang chọn, tự đồng bộ.
 *
 * Đồng bộ hai chiều:
 *   - `maps.activeId/mode/sessionName` nằm trong shared state → mọi tab thấy
 *     cùng một map đang xem ngay lập tức (SSE `state.updated`).
 *   - `maps.libraryRev` đổi mỗi khi thư viện thay đổi (thêm/xóa/đổi tên) →
 *     hook tự gọi lại API, kể cả khi thao tác đến từ máy khác.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useRobotStore } from "@/core/robot";
import { mapService } from "@/core/maps/mapService";

const EMPTY_ACTIVE = { activeId: null, mode: "live", sessionName: "", libraryRev: 0 };

export function useMapLibrary() {
  const active = useRobotStore((s) => s.sharedState.maps) || EMPTY_ACTIVE;
  const libraryRev = active.libraryRev ?? 0;

  const [maps, setMaps] = useState([]);
  const [storage, setStorage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => { aliveRef.current = false; };
  }, []);

  const refresh = useCallback(async () => {
    try {
      const data = await mapService.list();
      if (!aliveRef.current) return data;
      setMaps(data.maps || []);
      setStorage(data.storage || null);
      setError(null);
      return data;
    } catch (e) {
      if (aliveRef.current) setError(e.message || String(e));
      return null;
    } finally {
      if (aliveRef.current) setLoading(false);
    }
  }, []);

  // Chạy lại khi revision đổi — kể cả do frontend khác thao tác.
  useEffect(() => {
    refresh();
  }, [refresh, libraryRev]);

  const activeMap = active.activeId
    ? maps.find((m) => m.id === active.activeId) || null
    : null;

  return { maps, storage, loading, error, refresh, active, activeMap };
}

export default useMapLibrary;
