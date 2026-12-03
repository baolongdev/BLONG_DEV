"use client";

/**
 * ArmControl.jsx — nội dung panel "Tay" trong MappingViewer3D (cùng cấp với
 * Map2D/Điều khiển/Camera — header/close nằm ở panel bọc ngoài).
 *
 * Cử chỉ tay dựng sẵn (ArmActionController ở backend/drivers/arm.py) — ĐỘC
 * LẬP với Điều khiển (đi bộ, DriveControl.jsx): hai DDS khác nhau, arm_ctrl
 * xác nhận chạy song song được, nên panel này và panel Điều khiển mở cùng
 * lúc là bình thường, không phải hai cái tranh nhau một robot.
 *
 * Mỗi cử chỉ là một lệnh MỘT LẦN (không phải giữ-nút như D-pad đi bộ) — bấm
 * là chạy, có cử chỉ tự thả tay sau vài giây (backend lo, xem execute() ở
 * arm_ctrl/controller.py). Nút "Thả tay" luôn bấm được, không chờ cử chỉ
 * hiện tại xong.
 */
import { useEffect, useState } from "react";
import { Hand } from "lucide-react";
import { cn } from "@/lib/utils";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { Button } from "@/components/ui/button";

const POLL_MS = 700;
// Gestures in the combined Controls panel are locked for this deployment.
// The Release action remains available as a safety operation.
const GESTURES_DISABLED = true;

// Tên hiển thị cho vài id — phần còn lại (không có trong bảng) rơi về suy ra
// từ tên backend trả (viết hoa chữ đầu mỗi từ), khỏi phải đồng bộ tay danh
// sách này với ACTION_MAP mỗi lần arm_ctrl thêm cử chỉ mới.
const LABELS = {
  "shake hand": "Bắt tay",
  "high five": "High five",
  "hug": "Ôm",
  "heart": "Tim",
  "right heart": "Tim (phải)",
  "hands up": "Giơ hai tay",
  "right hand up": "Giơ tay phải",
  "clap": "Vỗ tay",
  "face wave": "Vẫy (gần mặt)",
  "high wave": "Vẫy cao",
  "reject": "Từ chối",
  "x-ray": "X-ray",
  "two-hand kiss": "Gửi hôn (2 tay)",
  "left kiss": "Gửi hôn (trái)",
  "right kiss": "Gửi hôn (phải)",
};

function titleCase(s) {
  return s.replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function ArmControl() {
  const [status, setStatus] = useState(null);
  const [actions, setActions] = useState([]);
  const [busy, setBusy] = useState(false); // khoá nút NGAY lúc bấm, khỏi phải chờ vòng poll kế tiếp

  // Danh sách cử chỉ tải MỘT LẦN — cấu hình tĩnh, không phải trạng thái.
  useEffect(() => {
    (async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/arm/actions`, { cache: "no-store" });
        if (!r.ok) return;
        const d = await r.json();
        setActions((d.actions || []).filter((a) => a.name !== "release arm"));
      } catch { /* backend chưa lên — không có nút, không sao */ }
    })();
  }, []);

  useEffect(() => {
    let active = true;
    let timer = null;
    const tick = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/arm/status`, { cache: "no-store" });
        if (active && r.ok) setStatus(await r.json());
      } catch { /* mất một nhịp — poll tiếp theo sẽ bù */ }
      finally { if (active) timer = setTimeout(tick, POLL_MS); }
    };
    tick();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  const execute = async (name) => {
    setBusy(true);
    try {
      await fetch(`${resolveApiBase()}/api/arm/execute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
    } catch { /* status poll sẽ phản ánh lỗi qua last_result */ }
    finally { setBusy(false); }
  };

  const release = async () => {
    try {
      await fetch(`${resolveApiBase()}/api/arm/release`, { method: "POST" });
    } catch { /* nút release không có gì để chờ thêm */ }
  };

  // Chặn nút khi: đang gửi request (busy cục bộ), backend đang chạy cử chỉ
  // khác (status.busy), FSM chưa ở Walk-family (fsm_ok false — backend tính
  // true CHỈ khi FSM đúng 500/501/801, xem arm.py status()), hoặc panel Khớp
  // tay đang Engage (arm_sdk giữ cứng khớp — cử chỉ dựng sẵn nhắm cùng khớp
  // vật lý, chạy song song dễ giằng co, xem drivers/joint_control.py). Trước
  // đây thiếu điều kiện fsm_ok nên nút vẫn bấm được kể cả lúc FSM=0.
  const serverBusy = !!status?.busy;
  const jointsEngaged = !!status?.joint_control_engaged;
  const blocked = GESTURES_DISABLED || !status?.ready || busy || serverBusy || status?.fsm_ok !== true || jointsEngaged;

  return (
    <div className="flex flex-col gap-2 p-3">
      <div className="flex items-center justify-between text-xs">
        <span className={status?.fsm_ok ? "text-success" : "text-muted-foreground"}>
          {status?.ready ? `FSM ${status.fsm ?? "—"}` : "chưa sẵn sàng"}
        </span>
        {serverBusy && (
          <span className="text-warning">đang chạy: {status.last_action}…</span>
        )}
      </div>
      {status?.ready && status?.fsm_ok !== true && !serverBusy && (
        <p className="text-[11px] leading-snug text-warning">
          Cần FSM Walk (500/501/801) mới bấm được cử chỉ — bấm Walk trong mục FSM trước.
        </p>
      )}
      {jointsEngaged && (
        <p className="text-[11px] leading-snug text-warning">
          Panel Khớp tay đang Engage — Release bên đó trước khi dùng cử chỉ.
        </p>
      )}
      {GESTURES_DISABLED && (
        <p className="rounded-sm bg-muted px-2 py-1.5 text-[11px] font-medium text-muted-foreground">
          Các nút cử chỉ đang bị khóa.
        </p>
      )}

      <div className="grid grid-cols-2 gap-1.5">
        {actions.map((a) => (
          <Button
            key={a.id}
            variant="ghost"
            type="button"
            disabled={blocked}
            onClick={() => execute(a.name)}
            className={cn(
              "h-auto min-w-0 max-w-full flex-nowrap rounded-sm bg-muted/40 px-2 py-1.5 text-center text-[11px] font-medium leading-snug text-foreground/75",
              "transition-colors hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40",
            )}
          >
            <span className="min-w-0 flex-1 truncate">{LABELS[a.name] || titleCase(a.name)}</span>
          </Button>
        ))}
      </div>
      {actions.length === 0 && (
        <p className="text-[11px] text-muted-foreground">
          {status?.ready === false ? (status?.error || "chưa kết nối") : "đang tải danh sách…"}
        </p>
      )}

      <Button
        variant="ghost"
        type="button"
        onClick={release}
        disabled={!status?.ready}
        className="h-auto w-full rounded-sm bg-destructive/10 px-2 py-1.5 text-[11px] font-semibold text-destructive hover:bg-destructive/20 hover:text-destructive
                   disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground disabled:opacity-40"
      >
        <Hand className="size-3.5" /> Thả tay
      </Button>

      {/* KHÔNG hiện status.warning ("[FSM chưa rõ]") — cảnh báo vô hại khi
          RPC GetFsmId lỡ nhịp (xem drivers/arm.py _fsm_gate()), không chặn
          cử chỉ. Poll ở đây chạy liên tục (700ms) nên hiện nó ra sẽ nhấp
          nháy đúng kiểu đã sửa ở DriveControl.jsx — chỉ hiện lỗi THẬT. */}
      {status?.last_result && !status.last_result.ok && (
        <p className="text-[11px] leading-snug text-warning">
          {status.last_result.error || `lỗi (code ${status.last_result.code})`}
        </p>
      )}
    </div>
  );
}
