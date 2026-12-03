"use client";

/**
 * boxTargetSize.js — kích thước thùng (m) DÙNG CHUNG giữa trang Mapping
 * (CameraPanel.jsx's khung wireframe overlay + FoundationPoseObject3D.jsx's
 * box scene 3D) và trang Arm IK (ArmIkPage.jsx's "Kích thước hộp", dùng thật
 * cho boxGripTargets() tính điểm nắm 2 tay).
 *
 * NGUỒN SỰ THẬT DUY NHẤT: backend (state_store.py's section "boxTargetSizeM")
 * qua stateService — KHÔNG dùng localStorage. drivers/box_grip_ik.py đọc
 * section này ở backend (không có trình duyệt), nên mọi thay đổi PHẢI được
 * setSection() lên backend. Realtime giữa các component/trang/tab qua
 * stateService.on("boxTargetSizeM").
 *
 * CHỈ đồng bộ KÍCH THƯỚC — vị trí/hướng thùng (positionInputs/rpyInputs ở
 * ArmIkPage.jsx) vẫn để riêng: đó là điểm ĐÍCH IK người dùng tự đặt (có thể
 * khác vị trí vật thể đang track thật), khác kích thước là thuộc tính VẬT LÝ
 * gần như không đổi của thùng.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { DEFAULT_BOX_SIZE } from "@/features/arm-ik/armIk";
import { stateService } from "@/core/state/stateService";

// DEFAULT_BOX_SIZE (armIk.js) là nguồn CANONICAL — kích thước thật dùng tính
// điểm nắm IK, chính xác hơn con số ước lượng trước đây ở CameraPanel/
// FoundationPoseObject3D.
export const DEFAULT_BOX_TARGET_SIZE_M = DEFAULT_BOX_SIZE;

const SECTION = "boxTargetSizeM";
const SAVE_DEBOUNCE_MS = 300;

function toInputStrings(values) {
  return values.map((value) => String(Number(Number(value).toFixed(3))));
}

function isValidSize(values) {
  return (
    Array.isArray(values) &&
    values.length === 3 &&
    values.every((v) => Number.isFinite(Number(v)))
  );
}

function sameNumbers(inputs, incoming) {
  if (!isValidSize(incoming)) return false;
  return inputs.every((item, i) => Number(item) === Number(incoming[i]));
}

/**
 * useSharedBoxTargetSizeInputs — [inputs, updateAt(index, value), setAll(numericValues)].
 * `inputs` là mảng string (chưa parse số — mỗi trang tự useMemo(Number) khi cần
 * giá trị số). Khởi tạo bằng defaults, nạp giá trị thật từ backend khi sẵn
 * sàng, rồi realtime qua stateService.on().
 */
export function useSharedBoxTargetSizeInputs() {
  const [inputs, setInputs] = useState(() => toInputStrings(DEFAULT_BOX_TARGET_SIZE_M));
  const inputsRef = useRef(inputs);
  inputsRef.current = inputs;
  const saveTimerRef = useRef(null);

  useEffect(() => {
    let alive = true;
    let unsubscribe = null;

    (async () => {
      try {
        await stateService.init();
        if (!alive) return;
        const stored = stateService.get(SECTION, null);
        if (isValidSize(stored)) setInputs(toInputStrings(stored));
        unsubscribe = stateService.on(SECTION, (next) => {
          if (!alive || !isValidSize(next)) return;
          // Bỏ qua echo từ chính lần lưu của mình (parsed values bằng nhau) —
          // giữ nguyên chuỗi đang gõ dở (vd "0.") không bị ghi đè.
          if (sameNumbers(inputsRef.current, next)) return;
          setInputs(toInputStrings(next));
        });
      } catch { /* backend chưa sẵn — giữ defaults */ }
    })();

    return () => {
      alive = false;
      if (unsubscribe) unsubscribe();
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    };
  }, []);

  const scheduleSave = useCallback((next) => {
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    saveTimerRef.current = setTimeout(() => {
      stateService.setSection(SECTION, next.map(Number)).catch(() => {});
    }, SAVE_DEBOUNCE_MS);
  }, []);

  const updateAt = useCallback((index, value) => {
    setInputs((current) => {
      const next = current.map((item, i) => (i === index ? value : item));
      scheduleSave(next);
      return next;
    });
  }, [scheduleSave]);

  const setAll = useCallback((nextValues) => {
    const next = toInputStrings(nextValues);
    setInputs(next);
    scheduleSave(next);
  }, [scheduleSave]);

  return [inputs, updateAt, setAll];
}

/**
 * meshLocalSize — đổi [X,Y,Z] từ hệ LOCAL CÁNH TAY (ArmIkPage.jsx dùng tính
 * điểm nắm, xem armIk.js's boxGripTargets() — Y là trục tách 2 tay khi gắp)
 * sang hệ LOCAL MESH CAD (.obj) mà FoundationPose track pose theo — 2 hệ này
 * KHÁC NHAU đúng 1 phép xoay 90° quanh Z.
 *
 * Đo trực tiếp mesh thật (unitreeg1_ws/scripts/box.obj, dùng bởi
 * foundationpose.service): bounding box X≈0.355m, Y≈0.235m, Z≈0.145m — khớp
 * DEFAULT_BOX_SIZE=[0.24, 0.36, 0.15] nếu HOÁN X↔Y (mesh_X≈armIk_Y,
 * mesh_Y≈armIk_X, mesh_Z≈armIk_Z). CameraPanel.jsx/FoundationPoseObject3D.jsx
 * vẽ box bằng CHÍNH quaternion pose (hệ mesh) nên PHẢI gọi hàm này trước khi
 * dùng kích thước dùng chung — thiếu bước này box hiện lệch 90° quanh Z so
 * với thùng thật (đã gặp thật, xem lịch sử/git blame nếu cần đối chiếu).
 */
export function meshLocalSize([x, y, z]) {
  return [y, x, z];
}
