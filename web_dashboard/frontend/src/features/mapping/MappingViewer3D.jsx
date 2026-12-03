/**
 * MappingViewer3D — 3D + 2D split view with sidebar.
 *
 * 3D: Live LiDAR scan, depth camera.
 * 2D: Top-down occupancy grid with robot position.
 * Sidebar: SLAM status, noise filter, layer toggles.
 *
 * No map building/accumulation — just live visualization.
 */
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Canvas } from "@react-three/fiber";
import { OrbitControls, Grid } from "@react-three/drei";
import {
  Map as MapIcon, PanelRightClose, Gamepad2, Layers,
  Volume2, Bone, Workflow, Camera, Hand,
} from "lucide-react";
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable";
import MappingSidebar from "./MappingSidebar";
import Nav2Map2D from "./nav2/Nav2Map2D";
import DriveControl from "./DriveControl";
import CameraPanel from "./CameraPanel";
import ArmControl from "./ArmControl";
import AudioPanel from "./AudioPanel";
import JointControl from "./JointControl";
import HandControl from "./HandControl";
import ScriptPanel from "./ScriptPanel";
import ExtendedVacuumHandPanel from "./ExtendedVacuumHandPanel";
import PanelButton from "./PanelButton";
import useSlamPose from "./hooks/useSlamPose";
import useScriptRunner from "./hooks/useScriptRunner";
import useCostmap from "./hooks/useCostmap";
import Costmap3D from "./Costmap3D";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { useI18n } from "@/core/i18n";
import { useRobotStore } from "@/core/robot";
import { useIkPreviewStore } from "@/core/robot/ikPreviewStore";
import SceneZUp from "@/features/pose/scene/core/SceneZUp";
import { G1Model, Skeleton3D, JointAxes3D } from "@/features/pose/scene";
import { POSE_VISUAL_DEFAULTS } from "@/features/pose/constants/poseVisualDefaults";
import { BONES } from "@/core/robot/joints";
// Cùng hàm màu trang Pose dùng (PoseViewer3D gói chúng trong G1_COLORS nội bộ,
// không export) — lấy thẳng từ nguồn để hai trang tô khớp nhau.
import { fkBoneColor, fkGroupColor } from "@/core/theme/jointGroups";
import {
  DEFAULT_CAMERA_POS,
  SCENE_TARGET,
  SCENE_UP,
} from "@/features/pose/scene/lib/sceneConstants";
import LivoxPointCloud3D from "@/features/pose/scene/overlays/LivoxPointCloud3D";
import SensorFov3D from "@/features/pose/scene/overlays/SensorFov3D";
import FoundationPoseObject3D from "@/features/pose/scene/overlays/FoundationPoseObject3D";
import IkPreviewOverlay3D from "./IkPreviewOverlay3D";
import usePerceptionSensors from "@/features/pose/hooks/usePerceptionSensors";
import useD435iStream from "@/features/pose/hooks/useD435iStream";
import useCloudAlign from "./hooks/useCloudAlign";
import { SliderControl, SwitchControl, ColorDotControl } from "@/components/ui/sidebar-controls";
import { MAPPING_VISUAL_DEFAULTS } from "./mappingVisualDefaults";
import { MAPPING_PANELS_DEFAULTS } from "./mappingPanelsDefaults";
import { useBackendSection } from "@/core/state/useBackendSection";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const CAMERA_POS = DEFAULT_CAMERA_POS;
const CAMERA_TARGET = SCENE_TARGET;

/**
 * Mesh URDF: dùng LẠI <G1Model> của trang Pose, pos/rpy lấy từ useRobotStore
 * (cùng luồng SSE) nên tư thế khớp đúng trang Pose.
 *
 * LƯU Ý — model KHÔNG cấp joint frame cho các overlay ở đây. Livox/Depth/FOV
 * gọi resolveSensorPose(joints, ..., mount) với `joints` từ useCloudAlign, và
 * trả null nếu thiếu parent link → cloud im lặng không vẽ gì. Vì vậy vẫn phải
 * giữ useCloudAlign dù bảng chỉnh tay đã gỡ khỏi sidebar; đừng thay nó bằng
 * dữ liệu của G1Model.
 */

export default function MappingViewer3D() {
  const controlsRef = useRef(null);
  const { t } = useI18n();
  const [selectedPart, setSelectedPart] = useState(null);
  const handleSelectPart = useCallback(
    (link) => setSelectedPart((prev) => (prev === link ? null : link)),
    [],
  );

  // 2026-08-26: mặc định TẮT HẾT các lớp hiển thị (theo yêu cầu người dùng)
  // — mỗi lớp bật lên khi thật cần thay vì luôn sẵn từ lúc mở trang, đỡ tải
  // dựng cảnh 3D + (với showLivox/showCostmap3d) đỡ luôn round-trip fetch
  // dữ liệu tương ứng lúc chưa ai cần xem (xem useCostmap.js/LivoxPointCloud3D).
  // Nguồn sự thật là BACKEND (mappingVisual section) — không còn localStorage.
  // useBackendSection nạp giá trị thật từ backend khi sẵn sàng; `visual` chứa
  // cả 6 lớp bật/tắt (showLivox/showFov/...) lẫn cài đặt (opacity/màu/grid).
  const [visual, updateVisual] = useBackendSection("mappingVisual", MAPPING_VISUAL_DEFAULTS);
  const forcedWhiteRobotRef = useRef(false);
  useEffect(() => {
    // Keep the Mapping robot readable against the light scene. This also
    // updates an older persisted slate-blue value once when the user chooses
    // the white robot presentation.
    if (!forcedWhiteRobotRef.current && visual.bodyColor !== "#f5f5f5") {
      forcedWhiteRobotRef.current = true;
      updateVisual({ bodyColor: "#f5f5f5" });
    }
  }, [visual.bodyColor, updateVisual]);
  const showLivox = visual.showLivox;
  const showFov = visual.showFov;
  const showGrid = visual.showGrid;
  const showRobot = visual.showRobot;
  const showSkeleton = visual.showSkeleton;
  const showCostmap3d = visual.showCostmap3d;
  // Wrapper giữ cùng chữ ký `setShow*(v)` (gồm functional update) mà JSX dùng,
  // để tránh phải đổi cả chục chỗ gọi — thực chất ghi vào backend mappingVisual.
  const mkToggle = (key) => (v) => updateVisual((prev) => ({
    ...prev,
    [key]: typeof v === "function" ? v(prev[key]) : v,
  }));
  const setShowLivox = mkToggle("showLivox");
  const setShowFov = mkToggle("showFov");
  const setShowGrid = mkToggle("showGrid");
  const setShowRobot = mkToggle("showRobot");
  const setShowSkeleton = mkToggle("showSkeleton");
  const setShowCostmap3d = mkToggle("showCostmap3d");

  // Trạng thái panel là nguồn sự thật từ BACKEND. Các panel có thể mở đồng
  // thời, mỗi nút chỉ cập nhật đúng key của mình để không làm mất lựa chọn
  // khác khi người dùng bấm nhanh nhiều panel.
  const [panels, updatePanels] = useBackendSection("mappingPanels", MAPPING_PANELS_DEFAULTS);
  const mkPanelToggle = (key) => (v) => updatePanels((prev) => {
    const next = typeof v === "function" ? v(Boolean(prev[key])) : Boolean(v);
    return { ...prev, [key]: next };
  });
  const showMap2d = panels.showMap2d;
  const showDrive = panels.showDrive;
  const showCamera = panels.showCamera;
  const showLayers = panels.showLayers;
  const showAudio = panels.showAudio;
  const showJoints = panels.showJoints;
  const showHand = panels.showHand;
  const showVacuumHand = panels.showVacuumHand;
  const showScript = panels.showScript;
  const setShowMap2d = mkPanelToggle("showMap2d");
  const setShowDrive = mkPanelToggle("showDrive");
  const setShowCamera = mkPanelToggle("showCamera");
  const setShowLayers = mkPanelToggle("showLayers");
  const setShowAudio = mkPanelToggle("showAudio");
  const setShowJoints = mkPanelToggle("showJoints");
  const setShowHand = mkPanelToggle("showHand");
  const setShowVacuumHand = mkPanelToggle("showVacuumHand");
  const setShowScript = mkPanelToggle("showScript");

  // Cài đặt cho 7 lớp (opacity, màu, vài tuỳ chọn) — sống trong panel "Lớp
  // hiển thị", đồng bộ BACKEND (mappingVisual) để không mất khi tải lại trang. LƯU Ý:
  // Khớp lấy từ chính G1Model (onPose) — vị trí đã qua đúng một phép biến đổi
  // world, nên khung xương trùng khít mesh. Tự tính FK song song sẽ lệch dần.
  // LƯU Ý QUAN TRỌNG: onPose emit WORLD space (đã gồm group odom bên ngoài) nên
  // <Skeleton3D> phải dựng NGOÀI group đó — đặt trong group là bị quay/tịnh tiến
  // lần hai, khung xương lệch khỏi mesh đúng một phép odom.
  const [meshJoints, setMeshJoints] = useState(null);
  const lastPoseTsRef = useRef(0);
  const handlePose = useCallback((joints) => {
    // Tiết lưu 66 ms (~15 Hz) như trang Pose: onPose bắn theo mỗi frame render,
    // setState mỗi lần sẽ ép React dựng lại cây scene liên tục và làm đứng hình.
    const now = performance.now();
    if (now - lastPoseTsRef.current < 66) return;
    lastPoseTsRef.current = now;
    setMeshJoints(joints);
  }, []);

  // The 2D panel now renders the Nav2 map and goal workflow.

  const [livoxStats, setLivoxStats] = useState(null);

  // slamPose positions the robot group in the 3D scene. Obstacle polling and
  // obstacle markers were removed from the 2D map; occupancy/costmap remains
  // the single map source.
  const { slamPose } = useSlamPose({ enabled: showMap2d });
  // Khối "Đi tới điểm" ở panel Kịch bản bấm "Chọn trên bản đồ" → cần MỞ panel
  // Map2D (có thể đang ẩn) VÀ cho Map2D biết đang chờ một cú bấm — sống ở đây
  // (không phải trong ScriptPanel/useScriptRunner) vì phải điều khiển được
  // showMap2d và truyền vào Map2D, hai thứ ScriptPanel không thấy.
  const [pickForScriptNodeId, setPickForScriptNodeId] = useState(null);
  const startPickForScriptNode = useCallback((nodeId) => {
    setPickForScriptNodeId(nodeId);
    setShowMap2d(true);
  }, [setShowMap2d]);
  // Rê chuột vào khối "Đi tới điểm" để đánh dấu điểm đó trên Map2D.
  const [scriptHoverPoint, setScriptHoverPoint] = useState(null);
  const handleScriptHover = useCallback((x, y) => {
    if (x == null || y == null) {
      setScriptHoverPoint(null);
      return;
    }
    setScriptHoverPoint({ x, y });
  }, []);
  // (2026-08-21) Việc CHẠY kịch bản đã chuyển hẳn sang backend (drivers/
  // script_runner.py) — độc lập với luồng chọn-đích Nav2 ở khối bridge trên
  // của Map2D (owner="script" vs "manual", xem docstring locomotion.py's
  // _follow_owner) và với perception/bodyJoints (box_grip_ik.py tự đọc
  // FoundationPose/IMU ở backend) — useScriptRunner() không còn nhận các
  // prop này nữa.
  const scriptRunner = useScriptRunner({
    pickForNodeId: pickForScriptNodeId,
    onPickOnMap: startPickForScriptNode,
    onHoverPreview: handleScriptHover,
  });
  // yaw (độ) chỉ có khi cú pick là BẤM-GIỮ-KÉO trên Map2D — bấm đơn thì
  // undefined, setNodePosition giữ nguyên góc hiện có của khối.
  const handleScriptMapPick = useCallback((x, y, yaw) => {
    if (pickForScriptNodeId) scriptRunner.setNodePosition(pickForScriptNodeId, x, y, yaw);
    setPickForScriptNodeId(null);
  }, [pickForScriptNodeId, scriptRunner]);
  // "Thêm liên tiếp trên bản đồ" (nút ở ScriptPanel.jsx) — BẬT/TẮT theo nút
  // bấm (không tự tắt sau một lần như scriptPickMode ở trên): mỗi cú bấm lên
  // Map2D khi đang bật tạo thêm MỘT khối "Đi tới điểm" nối tiếp khối vừa thêm
  // lần trước (xem addChainedGoto trong useScriptRunner.js).
  const [scriptRouteMode, setScriptRouteMode] = useState(false);
  const toggleScriptRouteMode = useCallback(() => {
    setScriptRouteMode((prev) => {
      const next = !prev;
      if (next) setShowMap2d(true);
      return next;
    });
  }, [setShowMap2d]);
  const handleScriptRouteClick = useCallback((x, y) => {
    scriptRunner.addChainedGoto(x, y);
  }, [scriptRunner]);
  // Thứ tự THẬT các khối "Đi tới điểm" sẽ chạy — đi theo đúng cạnh nối từ
  // "start" (BFS, không phải theo vị trí trên-dưới trên canvas: kéo khối đi
  // đâu cũng không đổi thứ tự chạy, chỉ đường NỐI mới quyết định). Vẽ ra
  // Map2D để kiểm tra trực quan tuyến có đúng ý trước khi bấm Chạy — nhánh
  // "Nếu" chưa biết đúng/sai lúc preview nên liệt kê CẢ HAI nhánh (không phải
  // lỗi, chỉ là "các khả năng", đường thật lúc Chạy chỉ đi một nhánh).
  const scriptGotoOrder = useMemo(() => {
    const nodes = scriptRunner.nodes;
    const edges = scriptRunner.edges;
    const visited = new Set();
    const order = [];
    const queue = ["start"];
    while (queue.length) {
      const id = queue.shift();
      if (visited.has(id)) continue;
      visited.add(id);
      const node = nodes.find((n) => n.id === id);
      if (node?.data.blockType === "goto") {
        order.push({
          x: node.data.params.x,
          y: node.data.params.y,
          // Góc dừng đã chọn cho khối đang lưu theo ĐỘ — đổi sang RAD ở đây để
          // Map2D vẽ thẳng mũi tên hướng dừng tại điểm (drawScriptRoute);
          // null = "tự do" thì không vẽ gì thêm.
          yaw: node.data.params.yaw == null ? null : (node.data.params.yaw * Math.PI) / 180,
          label: String(order.length + 1),
        });
      }
      edges.filter((e) => e.source === id).forEach((e) => queue.push(e.target));
    }
    return order;
  }, [scriptRunner.nodes, scriptRunner.edges]);
  // Goal correction của khối căn thùng được backend tính trong frame map.
  // Truyền thẳng sang canvas Nav2 để người vận hành thấy đúng điểm đang gửi,
  // không suy lại từ pose frontend (có thể lệch nhịp với backend).
  const alignmentGoal = useMemo(() => {
    const progress = scriptRunner.alignProgress;
    if (!scriptRunner.running
        || typeof progress?.goal_x !== "number"
        || typeof progress?.goal_y !== "number") return null;
    return {
      x: progress.goal_x,
      y: progress.goal_y,
      yaw: typeof progress.goal_yaw_deg === "number"
        ? (progress.goal_yaw_deg * Math.PI) / 180
        : 0,
    };
  }, [scriptRunner.running, scriptRunner.alignProgress]);
  // Tải khi lớp 2D HOẶC lớp 3D đang bật — hai nơi dùng chung một nguồn,
  // không fetch hai lần.
  const costmap = useCostmap({
    enabled: showCostmap3d,
  });
  const robotRpy = useRobotStore((s) => s.data?.rpy);
  const robotPos = useRobotStore((s) => s.data?.pos);

  // Xem trước nghiệm IK (panel "Khớp tay" → "Giải IK theo thùng detect", xem
  // JointControl.jsx) — CHỈ ghi đè 14 khớp TAY (15-28) lên robotPos SỐNG để
  // vẽ preview, chân/eo/mọi khớp khác vẫn giữ nguyên theo dữ liệu thật. Store
  // riêng (ikPreviewStore.js), chỉ đổi lúc bấm nút giải IK — KHÔNG phải mỗi
  // khung SSE, nên subscribe ở đây không gây re-render dồn dập (khác bài học
  // đau ở data.pos 60Hz, xem lịch sử ArmIkPage.jsx).
  const previewArmAngles = useIkPreviewStore((s) => s.armAngles);
  const displayRobotPos = useMemo(() => {
    if (!previewArmAngles || !Array.isArray(robotPos)) return robotPos;
    const next = [...robotPos];
    for (const [id, angle] of Object.entries(previewArmAngles)) next[id] = angle;
    return next;
  }, [robotPos, previewArmAngles]);

  // rpy cho <G1Model> nhưng BỎ YAW.
  //
  // G1Model quay mesh bằng rpyQuat(rpy) — trong đó rpy[2] là yaw IMU. Nhưng
  // <group> bọc ngoài đã quay theo yaw ODOM rồi, nên model bị quay HAI LẦN, và
  // bằng hai nguồn KHÁC GỐC QUY CHIẾU: yaw IMU là hướng la bàn tuyệt đối, còn
  // odom yaw tính từ lúc khởi động (xem drivers/robot_frame.py — nó cũng cố ý
  // không dùng yaw IMU vì đúng lý do này).
  //
  // Đo lúc gặp lỗi: IMU yaw 81.1° còn odom yaw 50.9° — model lệch đúng phần
  // chênh đó so với point cloud và costmap.
  //
  // Giữ roll/pitch: chúng là độ nghiêng thân thật, cùng gốc ở mọi nguồn, và là
  // thứ làm mesh nghiêng đúng khi robot chúi hay lắc.
  const bodyRpyNoYaw = useMemo(
    () => (robotRpy ? [robotRpy[0] ?? 0, robotRpy[1] ?? 0, 0] : robotRpy),
    [robotRpy],
  );
  const { data: perception } = usePerceptionSensors();
  // Chỉ lấy `joints`: bảng chỉnh tay Cloud alignment đã bỏ khỏi sidebar, nhưng
  // hook thì PHẢI giữ — nó dựng frame torso_link nuôi cả ba overlay 3D bên
  // dưới (Livox / Depth / FOV). Bỏ hook thì resolveSensorPose() trả null và
  // point cloud im lặng không vẽ gì.
  const { joints: bodyJoints } = useCloudAlign(robotRpy);
  // near/far/Tâm cho frustum Depth trong SensorFov3D — CÙNG endpoint meta +
  // cách dựng depthStats mà PoseViewer3D.jsx đã dùng (trang Pose vốn đã có
  // vòng tròn "Tâm" chạy tốt, chỉ chưa nối sang trang Mapping này). Chỉ poll
  // khi showFov đang bật, không tốn gì lúc panel Lớp hiển thị ẩn frustum.
  const { frame: depthMeta } = useD435iStream("depth", showFov, null, {
    metaOnly: true, pollMs: 1000,
  });
  const depthStats = depthMeta
    ? { min: depthMeta.min_depth_m, max: depthMeta.max_depth_m, center: depthMeta.center_depth_m }
    : null;

  // Bán kính quanh cảm biến LiDAR bị loại khỏi bản đồ 2D (occupancy_2d.py's
  // SELF_FILTER_RADIUS_M) để vật robot đang cầm không bị xem là vật cản.
  //
  // ĐÃ GẶP: response lồng dưới "map" ({map:{…}, odom:{…}}) — trước đây đọc
  // d?.self_filter_radius_m ngay gốc nên LUÔN undefined, state kẹt 0 và vòng
  // không bao giờ hiện dù endpoint trả đúng giá trị.
  // Giá trị hiếm khi đổi (chỉnh qua API/env) nên nhịp 5s là đủ, không cần
  // theo SSE.
  const [selfFilterRadiusM, setSelfFilterRadiusM] = useState(0);
  useEffect(() => {
    if (!showFov && !showMap2d) return undefined;
    let alive = true;
    const poll = async () => {
      try {
        const r = await fetch(`${resolveApiBase()}/api/sensors/livox/occupancy2d/status`, { cache: "no-store" });
        const d = await r.json();
        if (!alive || !d?.map) return;
        if (typeof d.map.self_filter_radius_m === "number") setSelfFilterRadiusM(d.map.self_filter_radius_m);
      } catch { /* giữ giá trị cũ — mất một nhịp poll không đáng báo lỗi */ }
    };
    poll();
    const id = setInterval(poll, 5000);
    return () => { alive = false; clearInterval(id); };
  }, [showFov, showMap2d]);

  const resetView = useCallback(() => {
    const controls = controlsRef.current;
    if (!controls) return;
    controls.object.position.set(...CAMERA_POS);
    controls.object.up.set(...SCENE_UP);
    controls.target.set(...CAMERA_TARGET);
    controls.update();
  }, []);

  return (
    <div className="relative flex h-full w-full">
      <ResizablePanelGroup direction="horizontal" className="min-w-0 flex-1">
        {/* 3D View */}
        <ResizablePanel id="viewer-3d" order={1} defaultSize="26%" minSize="20%">
          <div className="relative h-full w-full">
            <Canvas
              camera={{ position: CAMERA_POS, up: SCENE_UP, fov: 50, near: 0.1, far: 200 }}
              dpr={[1, 1.25]}
              gl={{ antialias: true, alpha: false }}
              style={{ background: "#f7f7f8" }}
            >
              <SceneZUp />
              {/* Trang Pose sáng bằng HDRI (SceneEnvironment); ở đây nền tối và
                  chỉ có 2 đèn cơ bản, nên mesh URDF bị xỉn gần như đen. Thêm
                  đèn phụ chiếu ngược hướng để tách khối, và nâng ambient vừa đủ
                  cho màu thân hiện rõ mà point cloud không bị rửa trôi. */}
              <ambientLight intensity={0.75} />
              <directionalLight position={[5, -5, 10]} intensity={0.9} />
              <directionalLight position={[-6, 4, 6]} intensity={0.35} />
              <hemisphereLight args={["#b9c6d8", "#0a0a0a", 0.5]} />

              {/* Đặt robot + point cloud vào ĐÚNG VỊ TRÍ WORLD.
                  <G1Model> và các overlay Livox/Depth/FOV chỉ dựng frame THÂN
                  robot (resolveSensorPose), coi robot luôn ở gốc scene. Còn
                  costmap thì ở world frame. Nên khi robot rời gốc, hai thứ lệch
                  nhau đúng bằng khoảng cách odom — đo được 1.43 m.
                  Group này áp chính phép biến đổi mà backend robot_frame dùng:
                  quay yaw quanh Z rồi tịnh tiến (x, y). */}
              <group
                position={[slamPose?.x ?? 0, slamPose?.y ?? 0, 0]}
                rotation={[0, 0, slamPose?.yaw ?? 0]}
              >
              <Suspense fallback={null}>
                {/* Model URDF, cùng component trang Pose dùng — không dựng lại.
                    pos/rpy lấy thẳng từ useRobotStore (SSE) nên tư thế khớp
                    trang Pose. Đặt TRƯỚC point cloud để cloud vẽ đè lên mesh,
                    tránh mesh che mất điểm quét ngay quanh thân robot.
                    displayRobotPos = robotPos, TRỪ khi có preview IK (panel
                    Khớp tay) đang bật — khi đó 14 khớp tay bị ghi đè để xem
                    trước, xem docstring displayRobotPos ở trên. */}
                {showRobot && (
                  <G1Model
                    pos={displayRobotPos}
                    rpy={bodyRpyNoYaw}
                    visible
                    // Viền + màu thân chỉnh được ở panel "Lớp hiển thị"
                    // (visual.robotEdges/bodyColor) — darkColor/edgeColor vẫn
                    // lấy từ POSE_VISUAL_DEFAULTS để khớp trang Pose, chưa lộ
                    // ra UI (ít ai cần đổi hai màu đó riêng).
                    edges={visual.robotEdges}
                    bodyColor={visual.bodyColor}
                    darkColor="#f05a28"
                    edgeColor={POSE_VISUAL_DEFAULTS.edgeColor}
                    selectedPart={selectedPart}
                    onSelectPart={handleSelectPart}
                    // emitQuaternions: Trục khớp (JointAxes3D) cần quat, không
                    // chỉ vị trí — thiếu cờ này thì mọi khớp trả về [x,y,z]
                    // thô, trục không có gì để vẽ (xem G1Model.jsx needQuat).
                    emitQuaternions={visual.showJointAxes}
                    onPose={(showSkeleton || visual.showJointAxes) ? handlePose : undefined}
                  />
                )}

                {/* Khung xương dựng NGOÀI group — xem block dưới <group>. */}
                {showLivox && (
                  <LivoxPointCloud3D
                    joints={bodyJoints}
                    perception={perception}
                    opacity={visual.livoxOpacity}
                    onStats={setLivoxStats}
                  />
                )}
                {/* DepthPointCloud3D — ĐÃ BỎ cùng Depth camera. */}
                {showFov && (
                  <SensorFov3D
                    joints={bodyJoints}
                    perception={perception}
                    showFovLabels={visual.fovShowLabels}
                    showFloorRings={visual.fovShowFloorRings}
                    opacity={visual.fovOpacity}
                    depthStats={depthStats}
                    selfFilterRadiusM={selfFilterRadiusM}
                  />
                )}
                {/* Vật thể FoundationPose đang bám — LUÔN gắn (không có nút
                    bật/tắt panel nữa, xem docstring backend/drivers/
                    foundationpose_dds.py): tự ẩn/hiện bên trong theo
                    pose.running, độc lập với việc có ai đang xem trang
                    Mapping hay không, xem FoundationPoseObject3D.jsx. */}
                <FoundationPoseObject3D joints={bodyJoints} perception={perception} />
                {/* Nghiệm "Giải IK theo thùng detect" (JointControl.jsx) — điểm
                    gắp mục tiêu + xương tay + điểm đạt được, xem docstring
                    IkPreviewOverlay3D.jsx. Tự ẩn khi chưa bấm nút giải. */}
                <IkPreviewOverlay3D />
              </Suspense>
              </group>

              {/* Khung xương — NGOÀI group odom (onPose emit world space, đặt
                  trong group là bị quay/tịnh tiến lần hai). Cần joints từ
                  G1Model nên chỉ vẽ được khi model đang bật. */}
              {showSkeleton && showRobot
                && meshJoints && Object.keys(meshJoints).length > 0 && (
                <Skeleton3D
                  joints={meshJoints}
                  bones={BONES}
                  colorForJoint={fkGroupColor}
                  colorForBone={fkBoneColor}
                  boneGlow={visual.skeletonBoneGlow}
                  jointRadius={visual.skeletonJointRadius}
                  showLabels={visual.skeletonShowLabels}
                />
              )}

              {/* Trục khớp — ĐỘC LẬP với Skeleton (giống trang Pose): bật
                  được dù Skeleton đang tắt, chỉ cần G1Model có emitQuaternions. */}
              {visual.showJointAxes && meshJoints && Object.keys(meshJoints).length > 0 && (
                <JointAxes3D joints={meshJoints} scale={visual.jointAxisScale} />
              )}

              {showCostmap3d && <Costmap3D costmap={costmap} opacity={visual.costmapOpacity} />}

              {showGrid && (
                <Grid
                  args={[50, 50]}
                  rotation={[Math.PI / 2, 0, 0]}
                  position={[0, 0, 0]}
                  cellSize={visual.gridCellSize}
                  cellThickness={0.5}
                  cellColor="#333"
                  sectionSize={2}
                  sectionThickness={1}
                  sectionColor="#555"
                  fadeDistance={visual.gridFadeDistance}
                  fadeStrength={1}
                  followCamera={false}
                  infiniteGrid
                />
              )}

              <OrbitControls
                ref={controlsRef}
                makeDefault
                up={SCENE_UP}
                target={CAMERA_TARGET}
                enableDamping
                dampingFactor={0.1}
                minDistance={1}
                maxDistance={80}
                maxPolarAngle={Math.PI / 2 + 0.3}
              />
            </Canvas>

            {showLivox && (
              <div className="pointer-events-none absolute left-3 top-3 z-10 rounded-md border border-border bg-background/85 px-2.5 py-1.5 text-[11px] backdrop-blur-sm">
                <div className="flex items-center gap-1.5">
                  <span
                    className={`inline-block size-1.5 rounded-full ${
                      livoxStats?.state === "live"
                        ? "bg-success"
                        : livoxStats
                          ? "bg-warning animate-pulse"
                          : "bg-muted-foreground/40"
                    }`}
                  />
                  <span className="text-muted-foreground">LiDAR</span>
                  <span className="font-mono-tabular text-foreground/85">
                    {livoxStats?.state === "live"
                      ? `${livoxStats.rendered.toLocaleString()} pts`
                      : livoxStats?.state === "offline"
                        ? "no data"
                        : livoxStats
                          ? livoxStats.state
                          : "…"}
                  </span>
                </div>
                {livoxStats?.state === "live" && livoxStats.received > livoxStats.rendered && (
                  <div className="mt-0.5 text-[10px] text-muted-foreground">
                    {(livoxStats.received - livoxStats.rendered).toLocaleString()} out of range
                  </div>
                )}
              </div>
            )}


            <Button
              variant="outline"
              size="sm"
              onClick={resetView}
              className="absolute bottom-4 left-4 bg-background/80 text-muted-foreground backdrop-blur-sm hover:bg-background/95"
            >
              Reset view
            </Button>

          </div>
        </ResizablePanel>

        {/* 2D Map Panel */}
        {showMap2d && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-2d" order={2} defaultSize="14%" minSize="10%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <MapIcon className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.map2d")}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span tabIndex={0}>
                          <Button
                            variant="ghost"
                            type="button"
                            onClick={() => setShowMap2d(false)}
                            aria-label={t("mapping.hide2d")}
                            className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                          >
                            <PanelRightClose className="size-3.5" />
                          </Button>
                        </span>
                      </TooltipTrigger>
                      <TooltipContent className="text-[11px] leading-snug">{t("mapping.hide2d")}</TooltipContent>
                    </Tooltip>
                  </div>
                </header>

                <div className="min-h-0 flex-1">
                  {/* Bản đồ Nav2/occupancy (costmap/plan/pose + click-to-goal). */}
                  <Nav2Map2D
                    scriptPickMode={Boolean(pickForScriptNodeId)}
                    onScriptPick={handleScriptMapPick}
                    scriptRouteMode={scriptRouteMode}
                    onScriptRoutePick={handleScriptRouteClick}
                    scriptRoute={scriptGotoOrder}
                    scriptHoverPoint={scriptHoverPoint}
                    alignmentGoal={alignmentGoal}
                  />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Điều khiển — cùng cấu trúc header/close với panel Map2D phía
            trên, nhưng độc lập hoàn toàn: order riêng, không nằm trong nhánh
            showMap2d, nên ẩn/hiện Map2D không ảnh hưởng panel này. */}
        {showDrive && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-drive" order={3} defaultSize="10%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Gamepad2 className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.controlsPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowDrive(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll">
                  <DriveControl />
                  <div className="mx-3 border-t border-border/60" />
                  <ArmControl />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Camera — RGB D435i qua realsense_rgbd_service (DDS), xem
            CameraPanel.jsx. */}
        {showCamera && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-camera" order={4} defaultSize="8%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Camera className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.cameraPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowCamera(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll">
                  <CameraPanel />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Lớp hiển thị — cùng cấu trúc header/close với Map2D/Điều
            khiển/Camera, độc lập (order riêng). Mỗi lớp: nút bật/tắt (dùng
            CHUNG state với MappingSidebar) + cài đặt riêng (opacity, màu, vài
            tuỳ chọn) — cài đặt chỉ hiện khi lớp đó đang bật, tắt thì ẩn luôn
            vì chỉnh một thứ không hiện chẳng có ý nghĩa gì. */}
        {showLayers && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-layers" order={5} defaultSize="10%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Layers className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.displayLayers")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowLayers(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll space-y-3 p-3">
                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label={t("mapping.layerLivox")}
                      active={showLivox} onClick={() => setShowLivox((v) => !v)} />
                    {showLivox && (
                      <SliderControl label={t("mapping.opacity")} value={visual.livoxOpacity}
                        min={0.15} max={1} step={0.05}
                        onChange={(v) => updateVisual({ livoxOpacity: v })} />
                    )}
                  </div>

                  {/* Nút layer "Depth" — ĐÃ BỎ cùng Depth camera. */}

                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label={t("mapping.layerFov")}
                      active={showFov} onClick={() => setShowFov((v) => !v)} />
                    {showFov && (
                      <>
                        <SliderControl label={t("mapping.opacity")} value={visual.fovOpacity}
                          min={0.15} max={0.9} step={0.05}
                          onChange={(v) => updateVisual({ fovOpacity: v })} />
                        <SwitchControl label={t("mapping.rangeLabels")} checked={visual.fovShowLabels}
                          onChange={(v) => updateVisual({ fovShowLabels: v })} />
                        <SwitchControl label={t("mapping.floorCalibrationRings")} checked={visual.fovShowFloorRings}
                          onChange={(v) => updateVisual({ fovShowFloorRings: v })} />
                      </>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label={t("mapping.layerRobot")}
                      active={showRobot} onClick={() => setShowRobot((v) => !v)} />
                    {showRobot && (
                      <>
                        <SwitchControl label={t("mapping.edgeLines")} checked={visual.robotEdges}
                          onChange={(v) => updateVisual({ robotEdges: v })} />
                        <ColorDotControl label={t("mapping.bodyColor")} color={visual.bodyColor}
                          onChange={(v) => updateVisual({ bodyColor: v })} />
                      </>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label={t("mapping.layerSkeleton")}
                      active={showSkeleton} disabled={!showRobot}
                      onClick={() => setShowSkeleton((v) => !v)} />
                    {showSkeleton && showRobot && (
                      <>
                        <SwitchControl label={t("mapping.glow")} checked={visual.skeletonBoneGlow}
                          onChange={(v) => updateVisual({ skeletonBoneGlow: v })} />
                        <SliderControl label={t("mapping.jointSize")} value={visual.skeletonJointRadius}
                          min={0.003} max={0.015} step={0.0005} format={(v) => v.toFixed(4)}
                          onChange={(v) => updateVisual({ skeletonJointRadius: v })} />
                        <SwitchControl label={t("mapping.jointLabels")} checked={visual.skeletonShowLabels}
                          onChange={(v) => updateVisual({ skeletonShowLabels: v })} />
                      </>
                    )}
                  </div>

                  {/* Trục khớp — ĐỘC LẬP với Skeleton (bật được dù Skeleton
                      đang tắt), giống hệt trang Pose. */}
                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label={t("mapping.jointAxes")}
                      active={visual.showJointAxes}
                      onClick={() => updateVisual({ showJointAxes: !visual.showJointAxes })} />
                    {visual.showJointAxes && (
                      <SliderControl label={t("mapping.axisSize")} value={visual.jointAxisScale}
                        min={0.03} max={0.15} step={0.01} unit="m"
                        onChange={(v) => updateVisual({ jointAxisScale: v })} />
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label={t("mapping.layerGrid")}
                      active={showGrid} onClick={() => setShowGrid((v) => !v)} />
                    {showGrid && (
                      <>
                        <SliderControl label={t("mapping.cellSize")} value={visual.gridCellSize}
                          min={0.1} max={2} step={0.1}
                          onChange={(v) => updateVisual({ gridCellSize: v })} />
                        <SliderControl label={t("mapping.fadeDistance")} value={visual.gridFadeDistance}
                          min={10} max={60} step={5} unit="m"
                          onChange={(v) => updateVisual({ gridFadeDistance: v })} />
                      </>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <PanelButton className="w-full" label="Costmap 3D"
                      active={showCostmap3d} onClick={() => setShowCostmap3d((v) => !v)} />
                    {showCostmap3d && (
                      <SliderControl label={t("mapping.opacity")} value={visual.costmapOpacity}
                        min={0.3} max={1} step={0.05}
                        onChange={(v) => updateVisual({ costmapOpacity: v })} />
                    )}
                  </div>
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Âm thanh — chuyển nguyên từ MappingSidebar (mục Âm thanh cũ). */}
        {showAudio && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-audio" order={8} defaultSize="8%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Volume2 className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.audioPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowAudio(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll">
                  <AudioPanel />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Khớp tay — điều khiển từng khớp tay thời gian thực
            (JointControl.jsx, rt/arm_sdk) — độc lập với panel Điều khiển
            (đi bộ + cử chỉ dựng sẵn), order riêng. */}
        {showJoints && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-joints" order={10} defaultSize="8%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Bone className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.armJointsPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowJoints(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll">
                  <JointControl bodyJoints={bodyJoints} />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Tay Inspire — điều khiển ngón tay (HandControl.jsx,
            rt/inspire/cmd) — độc lập với Khớp tay (rt/arm_sdk, vai/khuỷu). */}
        {showHand && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-hand" order={11} defaultSize="8%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Hand className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.inspireHandPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowHand(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll">
                  <HandControl />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {showVacuumHand && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-vacuum-hand" order={12} defaultSize="8%" minSize="8%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Hand className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.vacuumHandPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowVacuumHand(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1 overflow-y-auto custom-scroll">
                  <ExtendedVacuumHandPanel />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

        {/* Panel Kịch bản — chuỗi hành động kéo-thả kiểu Scratch (dạng lưu đồ,
            xem ScriptPanel.jsx). Độc lập với Tuyến điểm: đây là kịch bản CHUNG
            (đi điểm + chờ + cử chỉ tay + rẽ nhánh điều kiện), không giới hạn
            riêng việc đi qua nhiều điểm. */}
        {showScript && (
          <>
            <ResizableHandle withHandle />
            <ResizablePanel id="viewer-script" order={13} defaultSize="20%" minSize="12%">
              <div className="flex h-full flex-col bg-background">
                <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border px-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Workflow className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate text-xs font-semibold text-foreground/85">{t("mapping.scriptsPanel")}</span>
                  </div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0}>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => setShowScript(false)}
                          aria-label={t("mapping.hidePanel")}
                          className="h-auto rounded-sm bg-muted/50 p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
                        >
                          <PanelRightClose className="size-3.5" />
                        </Button>
                      </span>
                    </TooltipTrigger>
                    <TooltipContent className="text-[11px] leading-snug">{t("mapping.hidePanel")}</TooltipContent>
                  </Tooltip>
                </header>
                <div className="min-h-0 flex-1">
                  <ScriptPanel
                    runner={scriptRunner}
                    scriptRouteMode={scriptRouteMode}
                    onToggleScriptRouteMode={toggleScriptRouteMode}
                  />
                </div>
              </div>
            </ResizablePanel>
          </>
        )}

      </ResizablePanelGroup>

      {/* Sidebar */}
      <MappingSidebar
        showMap2d={showMap2d} setShowMap2d={setShowMap2d}
        showDrive={showDrive} setShowDrive={setShowDrive}
        showCamera={showCamera} setShowCamera={setShowCamera}
        showLayers={showLayers} setShowLayers={setShowLayers}
        showAudio={showAudio} setShowAudio={setShowAudio}
        showJoints={showJoints} setShowJoints={setShowJoints}
        showHand={showHand} setShowHand={setShowHand}
        showVacuumHand={showVacuumHand} setShowVacuumHand={setShowVacuumHand}
        showScript={showScript} setShowScript={setShowScript}
      />
    </div>
  );
}
