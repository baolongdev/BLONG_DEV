"use client";

/**
 * IkPreviewOverlay3D — vẽ nghiệm "Giải IK theo thùng detect" (JointControl.jsx)
 * lên scene 3D chính của Mapping: đường xương tay theo nghiệm (chain), quả
 * cầu vị trí ĐẠT ĐƯỢC (achieved) và quả cầu điểm GẮP MỤC TIÊU (gripTargets),
 * cùng đường nét đứt nối 2 điểm đó thể hiện sai số — Y HỆT cách
 * ArmSolutionOverlay vẽ ở ArmIkScene.jsx (trang Arm IK), xanh dương/tím =
 * trái/phải, chuyển hổ phách nếu chưa hội tụ (success=false).
 *
 * KHÔNG quy đổi qua torso_link sống (đã thử, SAI — cộng dồn 2 lần độ cao):
 * gripTargets/solutions (armIk.js) tính trong torsoFrame(), mà torsoFrame()
 * đã CỘNG SẴN ROBOT_BASE_HEIGHT (~0.793m, xem coords.js) — tức toạ độ trả về
 * là "như thể robot đứng thẳng tại gốc scene", ĐÚNG BẰNG quy ước mà <G1Model>
 * dùng (nó tự cộng base height y hệt lúc dựng mesh, không nhận toạ độ world
 * riêng). Nếu cộng thêm world pose torso_link (~0.84m) lên trên, độ cao bị
 * nhân đôi (đo được: chấm/đường cam trồi lên rất cao so với thùng, robot) —
 * ĐÚNG NGUYÊN NHÂN đã gặp. Nên chỉ cần đặt điểm THẲNG vào group odom cùng
 * <G1Model>, không transform gì thêm.
 *
 * Nguồn dữ liệu: ikPreviewStore.js (gripTargets, solutions) — chỉ đổi lúc bấm
 * "Giải IK theo thùng detect", KHÔNG mỗi khung SSE, nên không gây re-render
 * dồn dập (khác bài học đau ở useRobotStore's data.pos 60Hz).
 */
import { useMemo } from "react";
import { Line } from "@react-three/drei";
import { useIkPreviewStore } from "@/core/robot/ikPreviewStore";

const SIDE_COLOR = { left: "#2563eb", right: "#7c3aed" };

function SideOverlay({ solution, targetPosition, color }) {
  const points = useMemo(
    () => solution.current.frames.map((frame) => frame.t),
    [solution],
  );
  const achieved = solution.current.position;
  const displayColor = solution.success ? color : "#d97706";

  return (
    <>
      {points.length > 1 && (
        <Line points={points} color={displayColor} lineWidth={2} transparent opacity={0.8} />
      )}
      <mesh position={achieved}>
        <sphereGeometry args={[0.018, 20, 20]} />
        <meshStandardMaterial color={displayColor} emissive={displayColor} emissiveIntensity={0.25} />
      </mesh>
      <mesh position={targetPosition}>
        <sphereGeometry args={[0.016, 20, 20]} />
        <meshStandardMaterial color={displayColor} emissive={displayColor} emissiveIntensity={0.4} />
      </mesh>
      <Line
        points={[achieved, targetPosition]}
        color="#64748b"
        lineWidth={1}
        dashed
        dashSize={0.02}
        gapSize={0.012}
        transparent
        opacity={0.65}
      />
    </>
  );
}

export default function IkPreviewOverlay3D() {
  const gripTargets = useIkPreviewStore((s) => s.gripTargets);
  const solutions = useIkPreviewStore((s) => s.solutions);

  if (!gripTargets || !solutions) return null;

  return (
    <>
      <SideOverlay
        solution={solutions.left}
        targetPosition={gripTargets.left.position}
        color={SIDE_COLOR.left}
      />
      <SideOverlay
        solution={solutions.right}
        targetPosition={gripTargets.right.position}
        color={SIDE_COLOR.right}
      />
    </>
  );
}
