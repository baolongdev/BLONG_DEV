"use client";

/**
 * DriveControl.jsx — bảng lái thủ công (vx/vy/omega), nội dung của panel
 * "Điều khiển" trong MappingViewer3D (cùng cấp với panel Map2D — xem đó để
 * biết khung header/close bọc ngoài).
 *
 * Giữ nút để đi, thả ra thì dừng — không dùng bump() cộng dồn vì rất dễ bấm
 * nhiều lần thành vận tốc lớn ngoài ý muốn. Mỗi nút gọi /api/locomotion/velocity
 * (đặt tuyệt đối) với một tốc độ cố định thấp, gửi lại đều trong lúc giữ nút,
 * và đặt về 0 ngay khi thả. Browser chỉ gửi target tới FastAPI; vòng DDS
 * tuần tự nằm trong backend WalkController.
 *
 * GIỮ NHIỀU NÚT CÙNG LÚC = CỘNG VECTOR: mỗi nút chỉ đóng góp MỘT phần
 * (vx/vy/omega) vào `pressedRef` (Map key->contribution); vx/vy/omega gửi đi
 * là TỔNG các nút đang giữ (vd giữ "Tiến" + "Quay trái" cùng lúc = đi vòng
 * cung, không phải chỉ mỗi lần một trục như trước). Chỉ dừng hẳn (0,0,0) khi
 * KHÔNG còn nút nào được giữ — thả một nút trong lúc vẫn giữ nút khác thì tiếp
 * tục gửi phần còn lại, không dừng đột ngột. Backend (set_velocity_raw) vốn đã
 * nhận đủ cả 3 trục một lúc, không có gì chặn — giới hạn trước đây chỉ do UI
 * mỗi nút tự ghi đè nguyên vx/vy/omega của nút khác.
 *
 * Khác Map2D (chỉ vẽ + báo callback ra ngoài, xem comment đầu Map2D.jsx):
 * component này TỰ gọi API. Điều khiển vận tốc là tương tác giữ-nút thời gian
 * thực, tách qua props/callback chỉ thêm một tầng gián tiếp không cần thiết.
 *
 * KHÔNG còn cổng Arm/Disarm — theo yêu cầu người dùng, D-pad chạy ngay khi
 * FSM cho phép, không cần bật Arm trước (giống cử chỉ tay ở ArmControl.jsx).
 * An toàn thật vẫn còn nguyên ở backend: cổng FSM (P2), deadman (P4, giờ
 * KHÔNG gate theo armed nữa — xem drivers/locomotion.py) và decay nội bộ của
 * WalkController khi ngừng gửi lệnh.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp, ArrowDown, ArrowLeft, ArrowRight, RotateCcw, RotateCw, Square,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { fetchWithTimeout } from "@/lib/fetchWithTimeout";
import { operatorHeaders } from "@/lib/operatorToken";
import { useI18n } from "@/core/i18n";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useNav2State } from "./nav2/useNav2State";

// 2026-08-26: nâng lên ĐÚNG trần backend thật theo yêu cầu (trước đó cố tình
// thấp hơn để nút bấm không có biên độ như joystick còn kịp thả nếu chọn
// nhầm hướng — WEB_MAX_SPEED=0.40 m/s, MAX_OMEGA=0.8 rad/s, drivers/
// locomotion.py, bản thân 2 trần đó cũng vừa nâng lên theo yêu cầu "quá
// nhỏ"). Backend vẫn tự clamp lại dù lỡ gửi cao hơn, nên đây là trần thật
// sự, không phải số tuỳ ý.
const DRIVE_FORWARD_SPEED = 0.30; // m/s — tốc độ tiến/lùi
const DRIVE_LATERAL_SPEED = 0.20; // m/s — tốc độ sang trái/phải
const DRIVE_OMEGA = 0.8; // rad/s — = MAX_OMEGA
// Đây là nhịp gia hạn target/lease HTTP, KHÔNG phải nhịp DDS. DDS được gửi
// tuần tự bởi backend WalkController ở 20 Hz. Giữ dưới deadman 1.5s để mất
// tab/mạng vẫn tự dừng, nhưng không để browser quyết định nhịp điều khiển SDK.
// Keep the backend target fresh well inside its 1.5s deadman window. This is
// only an HTTP command refresh; the backend owns the DDS command loop and
// coalesces it, so this does not create a DDS request per browser tick.
const RESEND_MS = 250;
// A stalled browser request must not occupy the single latest-command queue
// until the backend deadman expires. The next refresh will replace it.
const VELOCITY_TIMEOUT_MS = 700;
// E-stop phải luôn có deadline rõ ràng — backend estop() là RPC blocking
// (_RPC_TIMEOUT_S=1s mỗi round-trip), nới thêm biên độ mạng/vài round-trip.
// Không dùng fetch() trần: mạng treo thì nút E-stop treo vô thời hạn, đúng
// lúc thao tác cần phản hồi nhanh nhất và rõ ràng nhất.
const ESTOP_TIMEOUT_MS = 5000;
// Trần backend thật cho vx/vy (WEB_MAX_SPEED, drivers/locomotion.py P3). Ô
// nhập chặn ở đây chỉ để khỏi gõ số vô nghĩa, backend vẫn tự clamp lại dù có
// lỡ gửi số ngoài khoảng.
const MAX_SPEED = 0.40;
// Trần omega THẬT (MAX_OMEGA, drivers/locomotion.py) — tách riêng khỏi
// MAX_SPEED: giữ riêng trần tịnh tiến và trần quay để thao tác dễ kiểm soát.
const MAX_OMEGA = 0.8;
// Manual WASD/QE and D-pad are intentionally locked for this deployment.
// Keep the emergency-stop button available below.
const MANUAL_CONTROLS_DISABLED = true;

function clampSpeed(v) {
  if (!Number.isFinite(v)) return 0;
  return Math.max(-MAX_SPEED, Math.min(MAX_SPEED, v));
}

function clampOmega(v) {
  if (!Number.isFinite(v)) return 0;
  return Math.max(-MAX_OMEGA, Math.min(MAX_OMEGA, v));
}

function DPadButton({ icon: Icon, onPress, onRelease, disabled, title, className = "" }) {
  const pressedRef = useRef(false);

  const handlePress = (event) => {
    event.preventDefault();
    if (disabled || pressedRef.current) return;
    pressedRef.current = true;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    onPress(event);
  };

  const handleRelease = (event) => {
    if (!pressedRef.current) return;
    pressedRef.current = false;
    onRelease(event);
  };

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0}>
          <Button
            variant="ghost"
            size="icon"
            type="button"
            aria-label={title}
            disabled={disabled}
            onPointerDown={handlePress}
            onPointerUp={handleRelease}
            onPointerCancel={handleRelease}
            onLostPointerCapture={handleRelease}
            onContextMenu={(e) => e.preventDefault()}
            style={{ touchAction: "none" }}
            className={cn(
              "mx-auto flex size-11 items-center justify-center rounded-sm bg-muted/50",
              "text-muted-foreground transition-colors hover:bg-foreground/10 hover:text-foreground",
              "disabled:cursor-not-allowed disabled:opacity-40",
              className,
            )}
          >
            <Icon className="size-5" />
          </Button>
        </span>
      </TooltipTrigger>
      <TooltipContent className="text-[11px] leading-snug">{title}</TooltipContent>
    </Tooltip>
  );
}

export default function DriveControl() {
  const { t } = useI18n();
  const { state: nav2State } = useNav2State();
  // Đọc FSM MỘT LẦN lúc mở panel rồi giữ nguyên — không poll liên tục theo
  // yêu cầu người dùng (trước đó poll mỗi 500ms khiến "[FSM chưa rõ]" — cảnh
  // báo vô hại khi RPC lỡ nhịp — cứ hiện/tắt liên tục trông như đang "kiểm
  // tra miết"). Cổng an toàn THẬT vẫn ở backend cho mỗi lệnh gửi đi (tự đọc
  // cache tươi của heartbeat, không phụ thuộc panel này còn mở hay không) —
  // giá trị FSM hiển thị ở đây có thể cũ nếu robot đổi trạng thái sau khi mở
  // panel, chỉ để tham khảo.
  const [loco, setLoco] = useState(null);
  const [msg, setMsg] = useState(null);
  // Vận tốc hiển thị lấy từ lệnh VỪA GỬI (không poll lại backend) — khớp yêu
  // cầu bỏ check liên tục, và với D-pad giữ-nút thì đây đúng là số đang có
  // hiệu lực (backend áp nguyên giá trị này, chỉ tự giảm dần sau khi thả).
  const [vel, setVel] = useState({ vx: 0, vy: 0, omega: 0 });
  // Số tự gõ — giữ nút "Chạy theo số" để đi đúng vx/omega này thay vì tốc độ
  // cố định của D-pad. Chuỗi (không phải số) khi đang gõ: "-0" hay "0." bị ép
  // về số ngay sẽ không gõ được số âm/thập phân, phải giữ dạng chuỗi tới lúc
  // dùng.
  const [customVx, setCustomVx] = useState("0.30");
  const [customVy, setCustomVy] = useState("0.20");
  const [customOmega, setCustomOmega] = useState("0.15");
  const [nav2Busy, setNav2Busy] = useState(false);
  const customPressedRef = useRef(false);
  const keyboardPressedRef = useRef(new Set());
  const startMoveRef = useRef(null);
  const releaseMoveRef = useRef(null);
  const canDriveRef = useRef(false);
  const canAttemptDriveRef = useRef(false);
  const holdRef = useRef(null);
  const velocityQueueRef = useRef({ inFlight: false, pending: null });
  const manualHandoffRef = useRef(null);
  // Nút nào đang được giữ -> phần đóng góp (vx,vy,omega) của riêng nút đó.
  // vx/vy/omega thật sự gửi đi là TỔNG mọi entry trong Map này (xem docstring).
  const pressedRef = useRef(new Map());
  // key -> số thứ tự lần bấm gần nhất. startMove() phải await một fetch
  // trạng thái FSM trước khi ghi vào pressedRef; nếu nút bị thả (hoặc bấm lại)
  // trong lúc chờ, releaseMove()/startMove() sau tăng token lên, và startMove()
  // đang chờ dở sẽ thấy token của nó không còn khớp nữa → tự bỏ qua thay vì
  // ghi đè lên trạng thái đã đổi (tránh nút bị "dính" giữ mãi sau khi đã thả).
  const pressTokenRef = useRef(new Map());

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/locomotion/status`, { cache: "no-store" });
        if (active && r.ok) setLoco(await r.json());
      } catch { /* không có gì để hiện — chỉ ảnh hưởng dòng FSM tham khảo */ }
    })();
    return () => { active = false; clearInterval(holdRef.current); };
  }, []);

  // KHÔNG hiện warning "[FSM chưa rõ]" (RPC GetFsmId lỡ nhịp, KHÔNG chặn lệnh
  // — xem _fsm_gate() ở drivers/locomotion.py): panel này không còn poll liên
  // tục nên không có gì tự xoá nó đi, hiện lên một lần là ĐỌNG LẠI trên màn
  // hình mãi trông như lỗi thật trong khi lệnh vẫn chạy bình thường. Chỉ hiện
  // lỗi THẬT (ok=false, lệnh bị chặn hẳn) — và luôn xoá msg cũ khi lệnh mới
  // thành công, kể cả lần gửi-lại lặng (silent chỉ nói "đừng tự báo lỗi khi
  // MẤT MẠNG", không phải "đừng xoá lỗi cũ khi đã ổn lại").
  const sendVelocity = useCallback(async (vx, vy, omega, { silent = false } = {}) => {
    const queue = velocityQueueRef.current;
    // Chỉ giữ lệnh mới nhất. Không để các request cũ xếp hàng rồi đến trễ
    // ghi đè lệnh dừng hoặc hướng mới.
    queue.pending = { vx, vy, omega, silent };
    if (queue.inFlight) return;

    queue.inFlight = true;
    try {
      while (queue.pending) {
        const command = queue.pending;
        queue.pending = null;
        try {
          const r = await fetchWithTimeout(`${resolveApiBase()}/api/locomotion/velocity`, {
            method: "POST",
            headers: { "Content-Type": "application/json", ...operatorHeaders() },
            body: JSON.stringify({ vx: command.vx, vy: command.vy, omega: command.omega }),
          }, VELOCITY_TIMEOUT_MS);
          const d = await r.json().catch(() => null);
          if (d?.ok === false) { setMsg(d.error); continue; }
          setVel({
            vx: d?.vx ?? command.vx,
            vy: d?.vy ?? command.vy,
            omega: d?.omega ?? command.omega,
          });
          setMsg(null);
        } catch (e) {
          if (!command.silent) setMsg(e.message || String(e));
        }
      }
    } finally {
      queue.inFlight = false;
    }
  }, []);

  // Chỉ còn cổng FSM (loco.fsm_ok từ backend) — không còn armed. "Chưa rõ"
  // vẫn cho bấm (backend tự chặn lại nếu FSM sai thật, xem _fsm_gate()).
  const nav2Active = nav2State?.nav2_mode_active === true;
  const canDrive = !MANUAL_CONTROLS_DISABLED && !!loco?.ready && loco?.fsm_ok !== false && !nav2Active;

  const releaseNav2ForManualDrive = useCallback(async () => {
    if (nav2Busy) return;
    setNav2Busy(true);
    setMsg(null);
    try {
      const r = await fetch(`${resolveApiBase()}/api/navigation/disarm`, {
        method: "POST",
        headers: { ...operatorHeaders() },
      });
      const d = await r.json().catch(() => null);
      if (!r.ok || d?.ok === false) {
        setMsg(d?.error || `Không tắt được Nav2 (HTTP ${r.status})`);
        return;
      }
      setMsg(null);
    } catch (e) {
      setMsg(e?.message || String(e));
    } finally {
      setNav2Busy(false);
    }
  }, [nav2Busy]);

  // Costmap/localization vẫn có thể chạy khi Nav2 không còn giữ quyền phát
  // lệnh. Khi operator nhấn WASD hoặc D-pad, tự chuyển quyền một lần thay vì
  // bắt họ bấm thêm một nút riêng rồi mới điều khiển được robot.
  const ensureManualDrive = useCallback(async (fresh) => {
    const blockedByNav2 = fresh?.blocked_reason?.toLowerCase?.().includes("nav2");
    if (!blockedByNav2) return fresh;
    if (!manualHandoffRef.current) {
      manualHandoffRef.current = (async () => {
        const r = await fetch(`${resolveApiBase()}/api/navigation/disarm`, {
          method: "POST",
          headers: { ...operatorHeaders() },
        });
        const d = await r.json().catch(() => null);
        if (!r.ok || d?.ok === false) {
          throw new Error(d?.error || `Không chuyển được sang điều khiển tay (HTTP ${r.status})`);
        }
        return d;
      })().finally(() => {
        manualHandoffRef.current = null;
      });
    }
    try {
      await manualHandoffRef.current;
      setMsg(null);
      return { ...fresh, can_move: true, blocked_reason: null, nav2_mode_active: false };
    } catch (e) {
      setMsg(e?.message || String(e));
      return null;
    }
  }, []);

  // Tổng vx/vy/omega của MỌI nút đang được giữ (xem docstring đầu file).
  const combinedVelocity = useCallback(() => {
    let vx = 0, vy = 0, omega = 0;
    for (const c of pressedRef.current.values()) {
      vx += c.vx; vy += c.vy; omega += c.omega;
    }
    return { vx: clampSpeed(vx), vy: clampSpeed(vy), omega: clampOmega(omega) };
  }, []);

  // Đọc lại FSM MỚI NHẤT ngay lúc bấm — không phải poll nền. loco chỉ tải một
  // lần lúc mở panel (xem effect trên), nên nếu FSM đổi sau đó (ví dụ đổi qua
  // sidebar) mà không bấm gì thì nút vẫn hiện "còn bấm được" dù đã sai — bấm
  // thật một cái là tự biết ngay và tự khoá lại cho các lần sau, không cần
  // hẹn giờ chạy nền lúc không ai đụng tới.
  //
  // key: định danh nút ("up"/"turnLeft"/"custom"/...) — dùng để biết THẢ nút
  // nào (releaseMove xoá đúng entry đó khỏi pressedRef, giữ lại phần của các
  // nút khác vẫn đang được giữ).
  const startMove = useCallback(async (key, contrib) => {
    const token = (pressTokenRef.current.get(key) || 0) + 1;
    pressTokenRef.current.set(key, token);
    let fresh = loco;
    try {
      const r = await fetch(`${resolveApiBase()}/api/locomotion/status`, { cache: "no-store" });
      if (r.ok) { fresh = await r.json(); setLoco(fresh); }
    } catch { /* fetch lỗi — dùng tạm snapshot cũ, backend vẫn tự chặn nếu sai */ }
    // Nút đã bị thả (hoặc bấm lại) trong lúc đang chờ fetch ở trên — bỏ qua,
    // đừng ghi đè lên trạng thái đã đổi từ lúc đó (xem comment ở pressTokenRef).
    if (pressTokenRef.current.get(key) !== token) return;
    if (!fresh?.ready || fresh?.fsm_ok === false) return;
    fresh = await ensureManualDrive(fresh);
    if (!fresh) return;
    pressedRef.current.set(key, contrib);
    const { vx, vy, omega } = combinedVelocity();
    clearInterval(holdRef.current);
    sendVelocity(vx, vy, omega);
    holdRef.current = setInterval(() => {
      const cur = combinedVelocity();
      sendVelocity(cur.vx, cur.vy, cur.omega, { silent: true });
    }, RESEND_MS);
  }, [loco, sendVelocity, combinedVelocity, ensureManualDrive]);

  // Thả MỘT nút: bỏ đúng phần đóng góp của nút đó. Còn nút khác đang giữ thì
  // tiếp tục gửi phần còn lại (KHÔNG dừng hẳn) — chỉ dừng (0,0,0) khi đã thả
  // hết mọi nút.
  const releaseMove = useCallback((key) => {
    // Vô hiệu hoá token của lần bấm này — nếu startMove(key) đang chờ fetch
    // dở, nó sẽ thấy token lệch và tự bỏ qua thay vì "hồi sinh" nút vừa thả.
    pressTokenRef.current.set(key, (pressTokenRef.current.get(key) || 0) + 1);
    pressedRef.current.delete(key);
    if (pressedRef.current.size === 0) {
      clearInterval(holdRef.current);
      holdRef.current = null;
      sendVelocity(0, 0, 0);
    } else {
      const { vx, vy, omega } = combinedVelocity();
      sendVelocity(vx, vy, omega);
    }
  }, [sendVelocity, combinedVelocity]);

  const startCustomMove = useCallback((event) => {
    event.preventDefault();
    if (customPressedRef.current) return;
    customPressedRef.current = true;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    startMove("custom", {
      vx: clampSpeed(parseFloat(customVx)),
      vy: clampSpeed(parseFloat(customVy)),
      omega: clampOmega(parseFloat(customOmega)),
    });
  }, [customVx, customVy, customOmega, startMove]);

  const releaseCustomMove = useCallback((event) => {
    if (!customPressedRef.current) return;
    customPressedRef.current = false;
    releaseMove("custom", event);
  }, [releaseMove]);

  canDriveRef.current = canDrive;
  const canAttemptDrive = !MANUAL_CONTROLS_DISABLED && !!loco?.ready && loco?.fsm_ok !== false;
  canAttemptDriveRef.current = canAttemptDrive;
  startMoveRef.current = startMove;
  releaseMoveRef.current = releaseMove;

  // Keyboard equivalent of the D-pad. Use the same pressed map so W+A/S+D
  // can be held together and produce the same combined vector as the buttons.
  useEffect(() => {
    const keyMap = {
      w: ["keyboard-w", { vx: DRIVE_FORWARD_SPEED, vy: 0, omega: 0 }],
      a: ["keyboard-a", { vx: 0, vy: DRIVE_LATERAL_SPEED, omega: 0 }],
      s: ["keyboard-s", { vx: -DRIVE_FORWARD_SPEED, vy: 0, omega: 0 }],
      d: ["keyboard-d", { vx: 0, vy: -DRIVE_LATERAL_SPEED, omega: 0 }],
      q: ["keyboard-q", { vx: 0, vy: 0, omega: DRIVE_OMEGA }],
      e: ["keyboard-e", { vx: 0, vy: 0, omega: -DRIVE_OMEGA }],
    };

    const isTextInput = (target) => {
      const tag = target?.tagName?.toLowerCase();
      return tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable;
    };

    const releaseAll = () => {
      for (const key of keyboardPressedRef.current) releaseMoveRef.current?.(key);
      keyboardPressedRef.current.clear();
    };

    const onKeyDown = (event) => {
      if (isTextInput(event.target)) return;
      const entry = keyMap[event.key.toLowerCase()];
      if (!entry || !canAttemptDriveRef.current || event.repeat) return;
      event.preventDefault();
      const [key, contribution] = entry;
      if (keyboardPressedRef.current.has(key)) return;
      keyboardPressedRef.current.add(key);
      startMoveRef.current?.(key, contribution);
    };

    const onKeyUp = (event) => {
      const entry = keyMap[event.key.toLowerCase()];
      if (!entry) return;
      event.preventDefault();
      const [key] = entry;
      if (!keyboardPressedRef.current.has(key)) return;
      keyboardPressedRef.current.delete(key);
      releaseMoveRef.current?.(key);
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", releaseAll);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", releaseAll);
      releaseAll();
    };
  }, []);

  // E-stop không phụ thuộc canDrive: đây là hành động khẩn, phải luôn bấm
  // được (khớp P5 ở backend — estop() luôn chạy được).
  const estop = useCallback(async () => {
    clearInterval(holdRef.current);
    holdRef.current = null;
    // Vô hiệu hoá mọi token đang chờ — một startMove() dở dang (đang await
    // fetch trạng thái FSM) không được phép ghi lại vào pressedRef sau khi
    // E-stop đã dọn sạch nó (xem comment ở pressTokenRef/releaseMove).
    for (const key of pressTokenRef.current.keys()) {
      pressTokenRef.current.set(key, (pressTokenRef.current.get(key) || 0) + 1);
    }
    pressedRef.current.clear();
    setVel({ vx: 0, vy: 0, omega: 0 });
    try {
      const r = await fetchWithTimeout(
        `${resolveApiBase()}/api/locomotion/estop`,
        { method: "POST" },
        ESTOP_TIMEOUT_MS,
      );
      if (!r.ok) setMsg(`E-stop HTTP ${r.status}`);
    } catch (e) {
      // Khác các fetch khác trong file: E-stop KHÔNG được nuốt lỗi lặng lẽ —
      // đây là hành động khẩn, operator phải biết ngay nếu nó có thể chưa
      // tới nơi (mạng treo/timeout) thay vì tin rằng robot đã dừng.
      setMsg(e?.name === "AbortError" ? "E-stop timeout — kiểm tra kết nối" : (e.message || String(e)));
    }
  }, []);

  return (
    <div className="flex flex-col gap-3 p-3">
      <div className="flex items-center justify-between text-xs">
        <span className={loco?.fsm_ok ? "text-success" : "text-muted-foreground"}>
          {loco?.ready ? `FSM ${loco.fsm ?? "—"} · ${loco.fsm_label ?? "—"}` : t("mapping.notReady")}
        </span>
      </div>

      {MANUAL_CONTROLS_DISABLED && (
        <p className="rounded-sm bg-muted px-2 py-1.5 text-[11px] font-medium text-muted-foreground">
          Điều khiển thủ công WASD/QE và D-pad đang bị khóa.
        </p>
      )}

      {nav2Active && (
        <div className="space-y-2 rounded-sm bg-warning/10 p-2 text-[11px] text-warning-foreground">
          <p>{t("mapping.drive.nav2Handoff")}</p>
          <Button
            type="button"
            variant="ghost"
            disabled={nav2Busy}
            onClick={releaseNav2ForManualDrive}
            className="h-auto w-full rounded-sm bg-warning px-2 py-1.5 text-xs font-semibold text-warning-foreground hover:bg-warning/90 disabled:opacity-60"
          >
            {nav2Busy ? t("mapping.drive.switchingNav2") : t("mapping.drive.disableNav2ForManual")}
          </Button>
        </div>
      )}

      <div className="grid grid-cols-3 gap-2 self-center">
        <DPadButton icon={RotateCcw} title={t("mapping.drive.turnLeft")} disabled={!canAttemptDrive}
          onPress={() => startMove("turnLeft", { vx: 0, vy: 0, omega: DRIVE_OMEGA })}
          onRelease={() => releaseMove("turnLeft")} />
        <DPadButton icon={ArrowUp} title={t("mapping.drive.forward")} disabled={!canAttemptDrive}
          onPress={() => startMove("up", { vx: DRIVE_FORWARD_SPEED, vy: 0, omega: 0 })}
          onRelease={() => releaseMove("up")} />
        <DPadButton icon={RotateCw} title={t("mapping.drive.turnRight")} disabled={!canAttemptDrive}
          onPress={() => startMove("turnRight", { vx: 0, vy: 0, omega: -DRIVE_OMEGA })}
          onRelease={() => releaseMove("turnRight")} />

        <DPadButton icon={ArrowLeft} title={t("mapping.drive.moveLeft")} disabled={!canAttemptDrive}
          onPress={() => startMove("left", { vx: 0, vy: DRIVE_LATERAL_SPEED, omega: 0 })}
          onRelease={() => releaseMove("left")} />
        <DPadButton icon={Square} title={t("mapping.drive.emergencyStop")}
          className="!border-destructive !bg-destructive !text-destructive-foreground shadow-sm hover:!bg-destructive/90"
          onPress={estop} onRelease={() => {}} />
        <DPadButton icon={ArrowRight} title={t("mapping.drive.moveRight")} disabled={!canAttemptDrive}
          onPress={() => startMove("right", { vx: 0, vy: -DRIVE_LATERAL_SPEED, omega: 0 })}
          onRelease={() => releaseMove("right")} />

        <span />
        <DPadButton icon={ArrowDown} title={t("mapping.drive.backward")} disabled={!canAttemptDrive}
          onPress={() => startMove("down", { vx: -DRIVE_FORWARD_SPEED, vy: 0, omega: 0 })}
          onRelease={() => releaseMove("down")} />
        <span />
      </div>

      <div className="mb-[-0.25rem] text-center text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
        {t("mapping.drive.currentVelocity")}
      </div>
      <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 font-mono-tabular text-xs font-medium text-foreground/75">
        <span className="whitespace-nowrap">{vel.vx.toFixed(2)} m/s</span>
        <span className="whitespace-nowrap">{vel.vy.toFixed(2)} m/s</span>
        <span className="whitespace-nowrap">{vel.omega.toFixed(2)} rad/s</span>
      </div>

      {/* Gõ số thay vì bấm D-pad — vẫn giữ-nút để đi, thả ra tự dừng, chỉ
          khác D-pad ở chỗ tốc độ do người dùng chọn thay vì cố định. */}
      <div className="mb-[-0.25rem] text-center text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
        {t("mapping.drive.commandVelocity")}
      </div>
      <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1 text-xs">
        <label className="flex min-w-0 items-center gap-1 whitespace-nowrap">
          <Input
            type="number"
            step="0.01"
            min={-MAX_SPEED}
            max={MAX_SPEED}
            value={customVx}
            onChange={(e) => setCustomVx(e.target.value)}
            onBlur={() => setCustomVx(clampSpeed(parseFloat(customVx)).toFixed(2))}
            className="h-auto w-14 rounded border border-border px-1.5 py-1 sm:w-16
                       text-right font-mono-tabular text-foreground"
          />
          <span className="whitespace-nowrap text-muted-foreground">m/s</span>
        </label>
        <label className="flex min-w-0 items-center gap-1 whitespace-nowrap">
          <Input
            type="number"
            step="0.01"
            min={-MAX_SPEED}
            max={MAX_SPEED}
            value={customVy}
            onChange={(e) => setCustomVy(e.target.value)}
            onBlur={() => setCustomVy(clampSpeed(parseFloat(customVy)).toFixed(2))}
            className="h-auto w-14 rounded border border-border px-1.5 py-1 sm:w-16
                       text-right font-mono-tabular text-foreground"
          />
          <span className="whitespace-nowrap text-muted-foreground">m/s</span>
        </label>
        <label className="flex min-w-0 items-center gap-1 whitespace-nowrap">
          <Input
            type="number"
            step="0.01"
            min={-MAX_OMEGA}
            max={MAX_OMEGA}
            value={customOmega}
            onChange={(e) => setCustomOmega(e.target.value)}
            onBlur={() => setCustomOmega(clampOmega(parseFloat(customOmega)).toFixed(2))}
            className="h-auto w-14 rounded border border-border px-1.5 py-1 sm:w-16
                       text-right font-mono-tabular text-foreground"
          />
          <span className="whitespace-nowrap text-muted-foreground">rad/s</span>
        </label>
      </div>
      <Button
        variant="ghost"
        type="button"
        disabled={!canAttemptDrive}
        onPointerDown={startCustomMove}
        onPointerUp={releaseCustomMove}
        onPointerCancel={releaseCustomMove}
        onLostPointerCapture={releaseCustomMove}
        onContextMenu={(e) => e.preventDefault()}
        style={{ touchAction: "none" }}
        className="h-auto rounded-sm bg-muted/50 px-2 py-1.5 text-[11px] font-medium text-muted-foreground
                   transition-colors hover:bg-foreground/10 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
      >
        {t("mapping.drive.holdCustom")}
      </Button>

      {msg && <p className="text-center text-[11px] leading-snug text-warning">{msg}</p>}

      <p className="text-[10px] leading-snug text-muted-foreground">
        {t("mapping.drive.hint", { speed: DRIVE_FORWARD_SPEED, omega: DRIVE_OMEGA })}
      </p>
      <p className="text-center text-[10px] font-medium text-muted-foreground">
        WASD: tiến / trái / lùi / phải · Q/E: quay trái / phải · giữ nhiều phím để đi vòng cung
      </p>
    </div>
  );
}
