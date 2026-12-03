"use client";

import { cn } from "@/lib/utils";

// Một throttle dùng chung cho toàn bộ nút panel: ngăn hai nút khác nhau bị
// bấm chồng khi backend/state vẫn đang xử lý lần cập nhật trước.
let lastPanelClickAt = 0;
import { Button } from "@/components/ui/button";

/** Nút bấm bật/tắt kiểu nền-đổi-màu — dùng cho panel (Map 2D, Điều khiển,
 *  Camera) VÀ lớp hiển thị (LiDAR, Depth...). Cùng một kiểu chọn cho cả hai
 *  vì với người vận hành chúng đều là "bấm để bật/tắt một thứ trên màn hình",
 *  không cần phân biệt bằng hai kiểu control khác nhau (nút vs Switch).
 *  Dùng ở cả MappingSidebar (danh sách trong accordion) và MappingViewer3D
 *  (panel nổi "Lớp hiển thị" trên khung 3D) — tách riêng để hai chỗ không
 *  lệch style khi sửa một bên. */
export default function PanelButton({ label, active, onClick, disabled = false, className }) {
  const handleClick = () => {
    const now = Date.now();
    if (now - lastPanelClickAt < 300) return;
    lastPanelClickAt = now;
    onClick?.();
  };
  return (
    <Button
      variant="ghost"
      type="button"
      disabled={disabled}
      onClick={handleClick}
      aria-pressed={active}
      className={cn(
        "h-auto min-w-0 max-w-full overflow-hidden text-ellipsis rounded-sm px-1.5 py-1 text-[11px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:bg-muted/50 disabled:text-muted-foreground disabled:opacity-100",
        active
          ? "bg-foreground font-semibold text-background shadow-sm hover:bg-foreground hover:text-background"
          : "bg-muted/40 text-foreground/75 hover:bg-foreground/10 hover:text-foreground",
        className,
      )}
    >
      {label}
    </Button>
  );
}
