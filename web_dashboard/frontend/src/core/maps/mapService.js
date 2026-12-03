/**
 * mapService — client cho thư viện map SLAM (/api/maps).
 *
 * Backend là nguồn sự thật duy nhất. Mọi thay đổi bump `maps.libraryRev`
 * trong shared state → broadcast qua SSE → các tab khác tự refetch
 * (xem useMapLibrary).
 */
import { apiRequest } from "@/lib/apiClient";
import { resolveApiBase } from "@/lib/resolveApiBase";

const api = (path) => `/api/maps${path}`;

async function request(path, options) {
  return apiRequest(api(path), { cache: "no-store", ...options });
}

function jsonBody(data) {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data ?? {}),
  };
}

export const mapService = {
  /** Danh sách map + map đang chọn + dung lượng lưu trữ. */
  list() {
    return request("");
  },

  /** Lưu map SLAM hiện tại thành entry mới. */
  save({ name, note } = {}) {
    return request("", jsonBody({ name, note }));
  },

  /** Bắt đầu phiên quét mới (xóa map live, đặt tên phiên). */
  newSession(name) {
    return request("/session", jsonBody({ name }));
  },

  /** Chọn map đang xem; id = null → quay lại map live. */
  setActive(id) {
    return request("/active", jsonBody({ id: id || null }));
  },

  /** Nạp map đã lưu vào SLAM để quét tiếp. */
  load(id, { append = false } = {}) {
    return request(`/${encodeURIComponent(id)}/load`, jsonBody({ append }));
  },

  /** Đổi tên / ghi chú. */
  update(id, patch) {
    return request(`/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
  },

  remove(id) {
    return request(`/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  /** Nhập file .g1map / .pcd / .ply — gửi raw bytes. */
  importFile(file, name) {
    const params = new URLSearchParams({ filename: file.name });
    if (name) params.set("name", name);
    return request(`/import?${params}`, { method: "POST", body: file });
  },

  /** URL tải file — dùng trực tiếp cho thẻ <a download>. */
  downloadUrl(id, format = "g1map") {
    return `${resolveApiBase()}${api(`/${encodeURIComponent(id)}/download?format=${format}`)}`;
  },

  /** URL binary point cloud cho viewer 3D. */
  pointsUrl(id, maxPoints = 300000) {
    return `${resolveApiBase()}${api(`/${encodeURIComponent(id)}/points?max_points=${maxPoints}`)}`;
  },
};

export default mapService;
