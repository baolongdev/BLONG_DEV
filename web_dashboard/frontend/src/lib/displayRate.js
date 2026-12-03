/**
 * displayRate — giới hạn tần số re-render cho các panel "nặng".
 *
 * Stream cảm biến chạy ~50Hz. Số đo tức thời (pose, rpy, tile) nên đi đúng
 * tần số đó, nhưng bảng 29 dòng và chart Recharts thì không: render chúng
 * 50 lần/giây làm nghẽn main thread và khiến toàn bộ trang giật. Mắt người
 * không phân biệt được bảng số cập nhật 10Hz vs 50Hz.
 */

/** Tần số render mặc định cho panel nặng (Hz). */
export const HEAVY_PANEL_HZ = 10;

function frameBucket(ts, hz) {
  return typeof ts === "number" ? Math.floor(ts * hz) : ts;
}

/**
 * Comparator cho React.memo của panel nhận prop `data` là frame cảm biến.
 *
 * Chặn re-render khi frame mới vẫn nằm trong cùng "khung hiển thị", nhưng
 * LUÔN render lại khi connected/error đổi — lúc mất kết nối store xoá số liệu
 * về null mà `ts` không đổi, nếu chặn thì bảng treo số cũ.
 *
 *   export default memo(HeavyPanel, sameSensorFrame());
 *
 * @param {number} [hz] tần số render tối đa
 * @returns {(prev: object, next: object) => boolean} true = bỏ qua render
 */
export function sameSensorFrame(hz = HEAVY_PANEL_HZ) {
  return (prev, next) =>
    frameBucket(prev.data?.ts, hz) === frameBucket(next.data?.ts, hz) &&
    prev.data?.connected === next.data?.connected &&
    prev.data?.error === next.data?.error;
}
