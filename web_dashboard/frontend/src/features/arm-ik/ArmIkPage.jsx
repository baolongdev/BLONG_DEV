"use client";

import dynamic from "next/dynamic";
import {
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Hand,
  LockOpen,
  Play,
  RotateCcw,
  Save,
  ShieldAlert,
  Square,
  Trash2,
} from "lucide-react";
import { notify as toast } from "@/lib/notify";

import AppShell from "@/components/common/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
  FieldLegend,
  FieldSet,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { JOINT_LIMITS, JOINT_NAMES } from "@/core/robot/joints";
import { resolveApiBase } from "@/lib/resolveApiBase";
import { cn } from "@/lib/utils";
import { useI18n } from "@/core/i18n";

import {
  ARM_IK_JOINTS,
  ARM_IK_LABELS,
  ARM_SIDES,
  CLOSED_POSITION_TOLERANCE_M,
  CLOSE_SHOULDER_ROLL_FOLD_RAD,
  CONTROLLED_JOINTS,
  IK_POSITION_TOLERANCE_M,
  OPEN_GRIP_CLEARANCE_M,
  armForwardKinematics,
  armTargetsOutsideReach,
  boxGripTargets,
  buildRobotAngles,
  getArmReleaseSolution,
  getDefaultBoxTarget,
  rotationFromRpy,
  rpyFromRotation,
  shoulderRollLimitsForBoxWidth,
  solveBoxGripIk,
  targetMatrixFromPose,
} from "./armIk";

function LoadingModel() {
  const { t } = useI18n();
  return (
    <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
      {t("armIk.loadingModel")}
    </div>
  );
}

const ArmIkScene = dynamic(() => import("./ArmIkScene"), {
  ssr: false,
  loading: () => <LoadingModel />,
});

const RAD_TO_DEG = 180 / Math.PI;
const DEG_TO_RAD = Math.PI / 180;
const STATUS_POLL_MS = 700;
const DEFAULT_BOX_TARGET = getDefaultBoxTarget();
// IK_POSITION_TOLERANCE_M/CLOSED_POSITION_TOLERANCE_M/CONTROLLED_JOINTS —
// import từ ./armIk (dùng CHUNG với solveBoxGripIk(), xem docstring ở đó).
const CONTROLLED_JOINT_IDS = ARM_SIDES.flatMap((side) => CONTROLLED_JOINTS[side]);
const JOINT_LIMIT_KEYS = {
  17: "armIk.limit60",
  19: "armIk.alignZ",
  21: "armIk.ikWhenClosed",
  24: "armIk.limit60",
  26: "armIk.alignZ",
  28: "armIk.ikWhenClosed",
};
const MIN_TARGET_SIZE_M = 0.02;
const MAX_TARGET_SIZE_M = 0.6;

function toInputVector(values, scale = 1) {
  return values.map((value) => String(Number((value * scale).toFixed(2))));
}

function numericVector(values, scale = 1) {
  return values.map((value) => {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed * scale : 0;
  });
}

function numericSizeVector(values) {
  return values.map((value) => {
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) return MIN_TARGET_SIZE_M;
    return Math.min(MAX_TARGET_SIZE_M, Math.max(MIN_TARGET_SIZE_M, parsed));
  });
}

function sameInputVector(current, next) {
  return current.length === next.length
    && current.every((value, index) => value === next[index]);
}

function armJointLabel(jointId) {
  const baseId = jointId >= 22 ? 22 : 15;
  return ARM_IK_LABELS[jointId - baseId];
}

function rollLimitLabel(side, boxWidth) {
  const limits = shoulderRollLimitsForBoxWidth({ side, boxWidth });
  const minDeg = Math.round(limits.min * RAD_TO_DEG);
  const maxDeg = Math.round(limits.max * RAD_TO_DEG);
  if (minDeg === -maxDeg) return `±${maxDeg}°`;
  return `${minDeg > 0 ? "+" : ""}${minDeg}° → ${maxDeg > 0 ? "+" : ""}${maxDeg}°`;
}

function jointLimitLabel(jointId, mode, boxWidth, t) {
  if (mode === "close" && [16, 23].includes(jointId)) {
    // Đọc THẲNG CLOSE_SHOULDER_ROLL_FOLD_RAD thay vì hardcode số — trước đây
    // ghi cứng "3°" (giá trị cũ), lệch hẳn với thực tế mỗi lần hằng số này
    // đổi (đã qua 3°→14°→17°), gây hiểu nhầm khi đọc bảng trên UI.
    return t("armIk.foldWhenClosed", { n: Math.round(CLOSE_SHOULDER_ROLL_FOLD_RAD * RAD_TO_DEG) });
  }
  if (mode === "close" && [15, 17, 19, 22, 24, 26].includes(jointId)) {
    return t("armIk.unchangedWhenClosed");
  }
  if (jointId === 16) return ` · ${rollLimitLabel("left", boxWidth)}`;
  if (jointId === 23) return ` · ${rollLimitLabel("right", boxWidth)}`;
  return JOINT_LIMIT_KEYS[jointId] ? t(JOINT_LIMIT_KEYS[jointId]) : "";
}

function VectorInputs({
  legend,
  prefix,
  labels,
  values,
  onChange,
  step,
  unit,
  description,
  min,
  max,
  disabled,
}) {
  return (
    <FieldSet>
      <FieldLegend variant="label">{legend}</FieldLegend>
      {description && <FieldDescription>{description}</FieldDescription>}
      <FieldGroup className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {labels.map((label, index) => {
          const id = `${prefix}-${label.toLowerCase()}`;
          const numericValue = Number(values[index]);
          const invalid = (min !== undefined || max !== undefined)
            && (
              !Number.isFinite(numericValue)
              || (min !== undefined && numericValue < Number(min))
              || (max !== undefined && numericValue > Number(max))
            );
          return (
            <Field key={label} data-invalid={invalid || undefined}>
              <FieldLabel htmlFor={id}>
                {label} <span className="text-muted-foreground">({unit})</span>
              </FieldLabel>
              <Input
                id={id}
                type="number"
                step={step}
                min={min}
                max={max}
                value={values[index]}
                onChange={(event) => onChange(index, event.target.value)}
                onBlur={(event) => {
                  const parsed = Number(event.target.value);
                  if (!Number.isFinite(parsed)) return;
                  const stepDecimals = String(step ?? "").includes(".")
                    ? String(step).split(".")[1].length
                    : 0;
                  onChange(index, parsed.toFixed(stepDecimals));
                }}
                aria-invalid={invalid || undefined}
                disabled={disabled}
              />
            </Field>
          );
        })}
      </FieldGroup>
    </FieldSet>
  );
}

function JointPermissionTable({ armMode, boxWidthY, t }) {
  const rows = CONTROLLED_JOINTS.left.map((leftId, index) => ({
    label: armJointLabel(leftId),
    leftId,
    rightId: CONTROLLED_JOINTS.right[index],
  }));
  return (
    <div className="overflow-hidden rounded-md bg-muted/20">
      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead>{t("armIk.joint")}</TableHead>
            <TableHead>{t("armIk.left")}</TableHead>
            <TableHead>{t("armIk.right")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.label} className="hover:bg-transparent">
              <TableCell className="py-2 text-xs font-medium">{row.label}</TableCell>
              <TableCell className="py-2 text-xs text-muted-foreground">
                {row.leftId}
                {jointLimitLabel(row.leftId, armMode, boxWidthY, t)}
              </TableCell>
              <TableCell className="py-2 text-xs text-muted-foreground">
                {row.rightId}
                {jointLimitLabel(row.rightId, armMode, boxWidthY, t)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function MatrixTable({ matrix }) {
  return (
    <div className="overflow-hidden rounded-md bg-muted/20">
      <Table>
        <TableBody>
          {matrix.map((row, rowIndex) => (
            <TableRow key={rowIndex} className="hover:bg-transparent">
              {row.map((value, colIndex) => (
                <TableCell
                  key={colIndex}
                  className="py-2 text-center font-mono-tabular text-xs"
                >
                  {Math.abs(value) < 5e-7 ? "0.00" : value.toFixed(2)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function jointIdFromLinkName(linkName) {
  const baseName = String(linkName || "").replace(/_link$/, "");
  let jointName = baseName;
  if (baseName.startsWith("left_")) jointName = `L_${baseName.slice(5)}`;
  if (baseName.startsWith("right_")) jointName = `R_${baseName.slice(6)}`;
  return JOINT_NAMES.findIndex(
    (name) => name.toLowerCase() === jointName.toLowerCase(),
  );
}

function DebugRow({ label, value }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-mono-tabular">{value}</span>
    </div>
  );
}

function RobotHoverDebug({
  hover,
  robotAngles,
  solutions,
  usingReleasePose,
  t,
}) {
  if (!hover) return null;
  const jointId = jointIdFromLinkName(hover.linkName);
  const hasJoint = jointId >= 0;
  const angle = hasJoint ? robotAngles[jointId] ?? 0 : null;
  const limit = hasJoint ? JOINT_LIMITS[jointId] : null;
  const side = jointId >= 15 && jointId <= 21
    ? "left"
    : jointId >= 22 && jointId <= 28
      ? "right"
      : null;
  const solution = side ? solutions[side] : null;

  return (
    <Card className="pointer-events-none absolute right-4 top-4 w-72 border-0 bg-muted/80 backdrop-blur-sm">
      <CardHeader className="gap-1 p-3">
        <div className="flex items-center justify-between gap-2">
          <CardTitle>{t("armIk.debugModel")}</CardTitle>
          <Badge variant={usingReleasePose ? "warning" : "secondary"}>
            {usingReleasePose ? "Release" : "IK"}
          </Badge>
        </div>
        <CardDescription className="break-all font-mono">
          {hover.linkName}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-1.5 p-3 pt-0 text-xs">
        {hasJoint ? (
          <>
            <DebugRow label={t("armIk.joint")} value={`${jointId} · ${JOINT_NAMES[jointId]}`} />
            <DebugRow label={t("armIk.angle")} value={`${angle.toFixed(4)} rad`} />
            <DebugRow label={t("armIk.degrees")} value={`${(angle * RAD_TO_DEG).toFixed(1)}°`} />
            {limit && (
              <DebugRow
                label={t("armIk.mechanical")}
                value={`${(limit.min * RAD_TO_DEG).toFixed(1)}° → ${(limit.max * RAD_TO_DEG).toFixed(1)}°`}
              />
            )}
            <DebugRow
              label="Payload"
              value={CONTROLLED_JOINT_IDS.includes(jointId) ? t("armIk.controlled") : t("armIk.notSent")}
            />
          </>
        ) : (
          <DebugRow label="Motor" value={t("armIk.noDirectJoint")} />
        )}
        {hover.point && (
          <DebugRow
            label="Hit XYZ"
            value={hover.point.map((value) => value.toFixed(3)).join(" · ")}
          />
        )}
        {solution && (
          <>
            <DebugRow
              label={t("armIk.positionError")}
              value={`${(solution.positionErrorM * 1000).toFixed(1)} mm`}
            />
            <DebugRow
              label={t("armIk.orientationError")}
              value={`${(solution.orientationErrorRad * RAD_TO_DEG).toFixed(1)}°`}
            />
            {(jointId === 19 || jointId === 26) && solution.wristZErrorRad != null && (
              <DebugRow
                label={t("armIk.wristZError")}
                value={`${(solution.wristZErrorRad * RAD_TO_DEG).toFixed(1)}°`}
              />
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function buildJointTargets(commandedSolutions) {
  return Object.fromEntries(
    ARM_SIDES.flatMap((side) => {
      const armSolution = commandedSolutions[side];
      return armSolution.controlledJointIds.map((jointId, index) => [
        jointId,
        armSolution.q[armSolution.controlledJointIndices[index]],
      ]);
    }),
  );
}

function solutionFromSavedPose(side, pose) {
  const ids = ARM_IK_JOINTS[side];
  const q = ids.map((jointId) => Number(pose?.[String(jointId)] ?? 0));
  const controlledJointIds = CONTROLLED_JOINTS[side];
  const controlledJointIndices = controlledJointIds.map((jointId) => ids.indexOf(jointId));
  return {
    q,
    // Thiếu field này làm ArmIkScene.jsx's solution.current.frames đọc trên
    // undefined, crash cả canvas WebGL khi tải slot ("Cannot read properties
    // of undefined (reading 'frames')") — mọi solution khác trong file này
    // (solveArmIk/getArmReleaseSolution) đều có .current, chỉ hàm này thiếu.
    current: armForwardKinematics(side, q),
    side,
    jointIds: ids,
    controlledJointIds,
    controlledJointIndices,
    success: true,
    positionErrorM: 0,
    orientationErrorRad: 0,
    isSlot: true,
  };
}

export default function ArmIkPage() {
  const { t } = useI18n();
  const [armMode, setArmMode] = useState("open");
  const [positionInputs, setPositionInputs] = useState(
    () => toInputVector(DEFAULT_BOX_TARGET.position),
  );
  const [rpyInputs, setRpyInputs] = useState(
    () => toInputVector(DEFAULT_BOX_TARGET.rpy, RAD_TO_DEG),
  );
  // sizeInputs — RIÊNG của trang này (2026-08-20: bỏ dùng chung với "Kích
  // thước" ở CameraPanel.jsx/box scene 3D FoundationPoseObject3D.jsx —
  // @/core/robot/boxTargetSize.js vẫn còn cho 2 nơi đó dùng chung với nhau,
  // chỉ riêng Arm IK không đồng bộ theo nữa). Local state thuần, giống hệt
  // positionInputs/rpyInputs — không lưu localStorage, không sync tab khác.
  const [sizeInputs, setSizeInputs] = useState(
    () => toInputVector(DEFAULT_BOX_TARGET.size),
  );
  const [duration, setDuration] = useState("1.5");
  const [status, setStatus] = useState(null);
  const [sending, setSending] = useState(false);
  const [targetSelected, setTargetSelected] = useState(false);
  const [targetDragging, setTargetDragging] = useState(false);
  const [robotHover, setRobotHover] = useState(null);
  const [slots, setSlots] = useState({});
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [slotName, setSlotName] = useState("");
  const [savingSlot, setSavingSlot] = useState(false);
  const [activeSlot, setActiveSlot] = useState(null);
  const previousRobotAnglesRef = useRef(null);

  const targetPosition = useMemo(() => numericVector(positionInputs), [positionInputs]);
  const deferredTargetPosition = useDeferredValue(targetPosition);
  const targetRpy = useMemo(
    () => numericVector(rpyInputs, DEG_TO_RAD),
    [rpyInputs],
  );
  const targetSize = useMemo(() => numericSizeVector(sizeInputs), [sizeInputs]);
  const deferredTargetRpy = useDeferredValue(targetRpy);
  const deferredTargetSize = useDeferredValue(targetSize);
  const deferredArmMode = useDeferredValue(armMode);
  const gripTargets = useMemo(
    () => boxGripTargets({
      boxPosition: targetPosition,
      boxRpy: targetRpy,
      boxSize: targetSize,
      gripClearance: armMode === "open" ? OPEN_GRIP_CLEARANCE_M : 0,
    }),
    [armMode, targetPosition, targetRpy, targetSize],
  );
  // Giải IK (mode="axis", CONTROLLED_JOINTS, jointLimits theo bề rộng thùng,
  // dung sai/close-mode anchor+freeze...) — DÙNG CHUNG solveBoxGripIk() ở
  // ./armIk, xem docstring ở đó (tránh lệch với nơi khác giải IK theo thùng,
  // đã gặp thật với JointControl.jsx's "Giải IK theo thùng detect").
  const ikResult = useMemo(
    () => solveBoxGripIk({
      boxPosition: deferredTargetPosition,
      boxRpy: deferredTargetRpy,
      boxSize: deferredTargetSize,
      armMode: deferredArmMode,
      initialRobotAngles: previousRobotAnglesRef.current,
    }),
    [deferredTargetPosition, deferredTargetRpy, deferredTargetSize, deferredArmMode],
  );
  const deferredGripTargets = ikResult.gripTargets;
  const anchorGripTargets = ikResult.anchorGripTargets;
  const solutions = ikResult.solutions;
  const solutionSuccess = solutions.left.success && solutions.right.success;
  const positionSolutionValid = ARM_SIDES.every(
    (side) => solutions[side].positionErrorM
      <= (deferredArmMode === "close" ? CLOSED_POSITION_TOLERANCE_M : IK_POSITION_TOLERANCE_M),
  );
  const positionOutOfReach = armTargetsOutsideReach(deferredGripTargets)
    // Close mode freezes shoulder/wrist-roll values from a hidden anchor solve
    // against the +OPEN_GRIP_CLEARANCE_M target; if that anchor point itself is
    // unreachable, the frozen joints are unreliable even when the true
    // 0-clearance grip point is in range, so treat it as out-of-reach too.
    || (deferredArmMode === "close" && armTargetsOutsideReach(anchorGripTargets));
  const solutionPending = deferredTargetPosition !== targetPosition
    || deferredTargetRpy !== targetRpy
    || deferredTargetSize !== targetSize
    || deferredArmMode !== armMode;
  const releaseSolutions = useMemo(
    () => Object.fromEntries(ARM_SIDES.map((side) => [side, getArmReleaseSolution(side)])),
    [],
  );
  const usingReleasePose = !solutionPending && positionOutOfReach;
  const invalidIkWithoutRelease = !solutionPending
    && !solutionSuccess
    && !usingReleasePose;
  const activeSlotPose = activeSlot ? slots[activeSlot] : null;
  const activeSlotSolutions = activeSlotPose
    ? Object.fromEntries(ARM_SIDES.map((side) => [side, solutionFromSavedPose(side, activeSlotPose)]))
    : null;
  const usingSlot = Boolean(activeSlotSolutions);
  const commandedSolutions = activeSlotSolutions || (usingReleasePose ? releaseSolutions : solutions);
  useEffect(() => {
    if (solutionPending || !solutionSuccess) return;
    const withLeft = buildRobotAngles("left", solutions.left.q);
    previousRobotAnglesRef.current = buildRobotAngles("right", solutions.right.q, withLeft);
  }, [solutionPending, solutionSuccess, solutions]);
  const robotAngles = useMemo(
    () => {
      const withLeft = buildRobotAngles("left", commandedSolutions.left.q);
      return buildRobotAngles("right", commandedSolutions.right.q, withLeft);
    },
    [commandedSolutions],
  );
  const targetRotation = useMemo(() => rotationFromRpy(targetRpy), [targetRpy]);
  const targetMatrix = useMemo(
    () => targetMatrixFromPose(targetPosition, targetRpy),
    [targetPosition, targetRpy],
  );

  const fetchStatus = useCallback(async () => {
    try {
      const response = await fetch(`${resolveApiBase()}/api/joints/status`, {
        cache: "no-store",
      });
      const data = await response.json().catch(() => null);
      if (data) setStatus(data);
      return data;
    } catch {
      setStatus(null);
      return null;
    }
  }, []);

  useEffect(() => {
    let active = true;
    let timer = null;
    const tick = async () => {
      await fetchStatus();
      if (active) timer = setTimeout(tick, STATUS_POLL_MS);
    };
    tick();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [fetchStatus]);

  const fetchSlots = useCallback(async () => {
    setSlotsLoading(true);
    try {
      const response = await fetch(`${resolveApiBase()}/api/joints/poses`, {
        cache: "no-store",
      });
      const data = await response.json().catch(() => null);
      if (data?.ok) setSlots(data.poses || {});
    } catch {
      // giữ danh sách slot cũ nếu lỗi mạng tạm thời
    } finally {
      setSlotsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSlots();
  }, [fetchSlots]);

  const clearActiveSlot = useCallback(() => setActiveSlot(null), []);

  const resetTarget = useCallback(() => {
    setActiveSlot(null);
    setArmMode("open");
    setPositionInputs(toInputVector(DEFAULT_BOX_TARGET.position));
    setRpyInputs(toInputVector(DEFAULT_BOX_TARGET.rpy, RAD_TO_DEG));
    setSizeInputs(toInputVector(DEFAULT_BOX_TARGET.size));
  }, []);

  const updatePosition = useCallback((index, value) => {
    setActiveSlot(null);
    setPositionInputs((current) => current.map((item, i) => (i === index ? value : item)));
  }, []);

  const updateTargetFromScene = useCallback((position, rotation) => {
    setActiveSlot(null);
    const nextPosition = position.map((value) => value.toFixed(2));
    const nextRpy = toInputVector(rpyFromRotation(rotation), RAD_TO_DEG);
    setPositionInputs((current) => (
      sameInputVector(current, nextPosition) ? current : nextPosition
    ));
    setRpyInputs((current) => (
      sameInputVector(current, nextRpy) ? current : nextRpy
    ));
  }, []);

  const updateRpy = useCallback((index, value) => {
    setActiveSlot(null);
    setRpyInputs((current) => current.map((item, i) => (i === index ? value : item)));
  }, []);

  const updateSize = useCallback((index, value) => {
    setActiveSlot(null);
    setSizeInputs((current) => current.map((item, i) => (i === index ? value : item)));
  }, []);

  const waitUntilEngaged = useCallback(async () => {
    for (let attempt = 0; attempt < 30; attempt++) {
      await wait(250);
      const next = await fetchStatus();
      if (next?.engaged && !next?.busy) return next;
      if (next?.last_result?.op === "engage" && next.last_result.ok === false) {
        throw new Error(next.last_result.error || t("armIk.messages.engageFailed"));
      }
    }
    throw new Error(t("armIk.messages.engageTimeout"));
  }, [fetchStatus, t]);

  const startMotion = useCallback(async () => {
    if (!usingSlot) {
      if (solutionPending) {
        toast.error(t("armIk.messages.updatingTarget"));
        return;
      }
      if (invalidIkWithoutRelease) {
        toast.error(
          positionSolutionValid
            ? t("armIk.messages.invalidOrientation")
            : t("armIk.messages.positionTolerance"),
        );
        return;
      }
    }
    setSending(true);
    try {
      let current = await fetchStatus();
      if (!current?.ready) throw new Error(current?.error || t("armIk.messages.controlNotReady"));
      if (current.fsm_ok !== true) {
        throw new Error(t("armIk.messages.wrongFsm"));
      }
      if (current.busy) throw new Error(t("armIk.messages.backendBusy", { op: current.last_op || t("armIk.messages.otherOperation") }));

      if (!current.engaged) {
        const engageResponse = await fetch(`${resolveApiBase()}/api/joints/engage`, {
          method: "POST",
        });
        const engage = await engageResponse.json().catch(() => null);
        if (!engage?.ok) throw new Error(engage?.error || t("armIk.messages.cannotEngage"));
        toast(t("armIk.messages.engaging"));
        current = await waitUntilEngaged();
      }

      const targets = buildJointTargets(commandedSolutions);
      const response = await fetch(`${resolveApiBase()}/api/joints/pose-target`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          targets,
          duration_s: Number(duration) || 1.5,
        }),
      });
      const result = await response.json().catch(() => null);
      if (!result?.ok) throw new Error(result?.error || t("armIk.messages.cannotSend"));
      toast.success(
        usingSlot
          ? t("armIk.messages.slotSent", { name: activeSlot })
          : usingReleasePose
            ? t("armIk.messages.releasingOutOfReach")
            : t("armIk.messages.motionStarted"),
      );
      await fetchStatus();
    } catch (error) {
      toast.error(error.message || String(error));
    } finally {
      setSending(false);
    }
  }, [
    activeSlot,
    commandedSolutions,
    duration,
    fetchStatus,
    invalidIkWithoutRelease,
    positionSolutionValid,
    solutionPending,
    usingReleasePose,
    usingSlot,
    waitUntilEngaged,
    t,
  ]);

  const releaseArm = useCallback(async () => {
    try {
      const response = await fetch(`${resolveApiBase()}/api/joints/release`, {
        method: "POST",
      });
      const result = await response.json().catch(() => null);
      if (!result?.ok) throw new Error(result?.error || t("armIk.messages.cannotRelease"));
      toast.success(t("armIk.messages.releasing"));
      await fetchStatus();
    } catch (error) {
      toast.error(error.message || String(error));
    }
  }, [fetchStatus, t]);

  const saveCurrentSlot = useCallback(async () => {
    const name = slotName.trim();
    if (!name) {
      toast.error(t("armIk.messages.enterSlotName"));
      return;
    }
    setSavingSlot(true);
    try {
      const targets = buildJointTargets(commandedSolutions);
      const response = await fetch(`${resolveApiBase()}/api/joints/poses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, targets }),
      });
      const result = await response.json().catch(() => null);
      if (!result?.ok) throw new Error(result?.error || t("armIk.messages.cannotSaveSlot"));
      toast.success(t("armIk.messages.slotSaved", { name }));
      setSlotName("");
      await fetchSlots();
    } catch (error) {
      toast.error(error.message || String(error));
    } finally {
      setSavingSlot(false);
    }
  }, [commandedSolutions, fetchSlots, slotName, t]);

  const loadSlot = useCallback((name) => {
    if (!slots[name]) return;
    setActiveSlot(name);
    toast(t("armIk.messages.slotPreview", { name }));
  }, [slots, t]);

  const deleteSlot = useCallback(async (name) => {
    try {
      const response = await fetch(
        `${resolveApiBase()}/api/joints/poses/${encodeURIComponent(name)}`,
        { method: "DELETE" },
      );
      const result = await response.json().catch(() => null);
      if (!result?.ok) throw new Error(result?.error || t("armIk.messages.cannotDeleteSlot"));
      setActiveSlot((current) => (current === name ? null : current));
      toast.success(t("armIk.messages.slotDeleted", { name }));
      await fetchSlots();
    } catch (error) {
      toast.error(error.message || String(error));
    }
  }, [fetchSlots, t]);

  const statusVariant = status?.engaged ? "success" : status?.ready ? "secondary" : "outline";
  const startDisabled = sending
    || targetDragging
    || (!usingSlot && (solutionPending || invalidIkWithoutRelease))
    || status?.busy
    || status?.ready === false
    || status?.fsm_ok === false;

  return (
    <AppShell visual className="dashboard-minimal">
      <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_430px]">
        <section className="relative min-h-[55vh] overflow-hidden lg:min-h-0">
          <ArmIkScene
            robotAngles={robotAngles}
            solutions={commandedSolutions}
            targetPosition={targetPosition}
            gripTargetPositions={{
              left: gripTargets.left.position,
              right: gripTargets.right.position,
            }}
            targetRotation={targetRotation}
            targetSize={targetSize}
            targetSelected={targetSelected}
            targetDragging={targetDragging}
            hoveredRobotLink={robotHover?.linkName || null}
            onTargetSelectedChange={setTargetSelected}
            onTargetPoseChange={updateTargetFromScene}
            onTargetDraggingChange={setTargetDragging}
            onRobotHoverChange={setRobotHover}
          />

          <div className="pointer-events-none absolute left-4 top-4 flex flex-col gap-2">
            {usingSlot ? (
              <Badge variant="secondary">{t("armIk.viewingSlot", { name: activeSlot })}</Badge>
            ) : (
              <>
                <Badge variant="secondary" className="border-0 bg-muted/70 text-foreground/85 shadow-none">
                  {solutionPending
                    ? t("armIk.updatingIk")
                    : solutionSuccess
                      ? t("armIk.solved")
                      : positionOutOfReach
                        ? t("armIk.outOfReach")
                        : positionSolutionValid
                          ? t("armIk.reachedInvalidOrientation")
                          : t("armIk.notAtGrip")}
                </Badge>
                <Badge variant="outline" className="border-0 bg-muted/50 text-foreground/75">
                  {t("armIk.leftError", { n: (solutions.left.positionErrorM * 1000).toFixed(1) })}
                </Badge>
                <Badge variant="outline" className="border-0 bg-muted/50 text-foreground/75">
                  {t("armIk.rightError", { n: (solutions.right.positionErrorM * 1000).toFixed(1) })}
                </Badge>
                <Badge variant="outline" className="border-0 bg-muted/50 text-foreground/75">
                  {t("armIk.faceOrientationError", {
                    left: (solutions.left.orientationErrorRad * RAD_TO_DEG).toFixed(1),
                    right: (solutions.right.orientationErrorRad * RAD_TO_DEG).toFixed(1),
                  })}
                </Badge>
              </>
            )}
            {targetSelected && !targetDragging && (
              <Badge variant="secondary">XYZ + Rotate</Badge>
            )}
            {targetDragging && <Badge variant="secondary">{t("armIk.editingTarget")}</Badge>}
          </div>

          <div className="pointer-events-none absolute bottom-4 left-4 rounded-md bg-muted/80 px-3 py-2 text-xs text-muted-foreground">
            {targetSelected
              ? t("armIk.transformHint")
              : t("armIk.selectHint")}
          </div>

          <RobotHoverDebug
            hover={robotHover}
            robotAngles={robotAngles}
            solutions={solutions}
            usingReleasePose={usingReleasePose}
            t={t}
          />
        </section>

        <aside className="min-h-0 overflow-y-auto bg-background p-6">
          <div className="flex flex-col gap-6">
            <div className="flex min-w-0 items-start justify-between gap-2 pb-1">
              <div className="min-w-0 flex flex-col gap-1">
                <h1 className="text-lg font-semibold tracking-tight">{t("armIk.title")}</h1>
                <p className="text-sm text-muted-foreground">
                  {t("armIk.subtitle")}
                </p>
              </div>
              <Badge variant={statusVariant} className="shrink-0 whitespace-nowrap">
                {status?.engaged ? t("armIk.engaged") : status?.ready ? t("armIk.ready") : t("armIk.offline")}
              </Badge>
            </div>

            <Card className="border-0 bg-muted/20 shadow-none">
              <CardHeader>
                <CardTitle>{t("armIk.boxTitle")}</CardTitle>
                <CardDescription>
                  {t("armIk.boxDescription", { n: Math.round(OPEN_GRIP_CLEARANCE_M * 100) })}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <FieldGroup className="gap-6">
                  <Field orientation="horizontal">
                    <FieldLabel htmlFor="arm-close-toggle">{t("armIk.closeMode")}</FieldLabel>
                    <Switch
                      id="arm-close-toggle"
                      checked={armMode === "close"}
                      onCheckedChange={(checked) => {
                        setActiveSlot(null);
                        setArmMode(checked ? "close" : "open");
                      }}
                      aria-label={t("armIk.closeMode")}
                    />
                  </Field>

                  <Field>
                    <FieldLabel>{t("armIk.permittedJoints")}</FieldLabel>
                    <JointPermissionTable armMode={armMode} boxWidthY={targetSize[1]} t={t} />
                    <FieldDescription>
                      {t("armIk.permittedHint")}
                    </FieldDescription>
                  </Field>

                  <Separator />

                  <VectorInputs
                    legend={t("armIk.boxCenter")}
                    prefix="ik-position"
                    labels={["X", "Y", "Z"]}
                    values={positionInputs}
                    onChange={updatePosition}
                    step="0.01"
                    unit="m"
                  />

                  <VectorInputs
                    legend={t("armIk.boxOrientation")}
                    prefix="ik-rpy"
                    labels={["Roll", "Pitch", "Yaw"]}
                    values={rpyInputs}
                    onChange={updateRpy}
                    step="1"
                    unit="°"
                    description={t("armIk.orientationHint")}
                  />

                  <VectorInputs
                    legend={t("armIk.boxSize")}
                    prefix="ik-box-size"
                    labels={["X", "Y", "Z"]}
                    values={sizeInputs}
                    onChange={updateSize}
                    step="0.01"
                    min={String(MIN_TARGET_SIZE_M)}
                    max={String(MAX_TARGET_SIZE_M)}
                    unit="m"
                    description={t("armIk.boxSizeHint")}
                  />
                </FieldGroup>
              </CardContent>
              <CardFooter>
                <Button type="button" variant="outline" size="sm" onClick={() => resetTarget()}>
                  <RotateCcw className="size-3.5 shrink-0" data-icon="inline-start" />
                  {t("armIk.defaultBox")}
                </Button>
              </CardFooter>
            </Card>

            <Card className="border-0 bg-muted/20 shadow-none">
              <CardHeader>
                <CardTitle>{t("armIk.matrixTitle")}</CardTitle>
                <CardDescription>
                  {t("armIk.matrixDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <MatrixTable matrix={targetMatrix} />
              </CardContent>
            </Card>

            <Card className="border-0 bg-muted/20 shadow-none">
              <CardHeader>
                <div className="flex items-center justify-between gap-3">
                  <CardTitle>{t("armIk.solutionTitle")}</CardTitle>
                  <Badge variant="secondary" className="border-0 bg-muted/70 text-foreground/85 shadow-none whitespace-nowrap">
                    {usingSlot
                      ? `Slot "${activeSlot}"`
                      : solutionSuccess
                        ? t("armIk.bothValid")
                        : usingReleasePose
                          ? t("armIk.safeRelease")
                          : positionSolutionValid
                            ? t("armIk.orientationNotAligned")
                            : t("armIk.gripNotReached")}
                  </Badge>
                </div>
                <CardDescription>
                  {t("armIk.solutionDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-hidden rounded-md bg-muted/20">
                  <Table>
                    <TableHeader>
                      <TableRow className="hover:bg-transparent">
                        <TableHead>{t("armIk.joint")}</TableHead>
                        <TableHead className="text-right">Rad</TableHead>
                        <TableHead className="text-right">{t("armIk.degrees")}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {ARM_SIDES.flatMap((side) => {
                        const armSolution = commandedSolutions[side];
                        return armSolution.controlledJointIndices.map((qIndex, index) => (
                          <TableRow key={armSolution.controlledJointIds[index]}>
                            <TableCell className="py-2 text-xs text-muted-foreground">
                              {t(`armIk.${side}`)} · {armSolution.controlledJointIds[index]}
                              {" · "}{ARM_IK_LABELS[qIndex]}
                            </TableCell>
                            <TableCell className="py-2 text-right font-mono-tabular text-xs">
                              {armSolution.q[qIndex].toFixed(2)}
                            </TableCell>
                            <TableCell className="py-2 text-right font-mono-tabular text-xs text-muted-foreground">
                              {(armSolution.q[qIndex] * RAD_TO_DEG).toFixed(1)}°
                            </TableCell>
                          </TableRow>
                        ));
                      })}
                    </TableBody>
                  </Table>
                </div>
              </CardContent>
            </Card>

            <Card className="border-0 bg-muted/20 shadow-none">
              <CardHeader>
                <CardTitle>{t("armIk.savedSlots")}</CardTitle>
                <CardDescription>
                  {t("armIk.slotsDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                <div className="flex gap-2">
                  <Input
                    placeholder={t("armIk.slotPlaceholder")}
                    value={slotName}
                    onChange={(event) => setSlotName(event.target.value)}
                  />
                  <Button
                    type="button"
                    size="sm"
                    onClick={saveCurrentSlot}
                    disabled={savingSlot}
                  >
                    <Save className="size-3.5 shrink-0" data-icon="inline-start" />
                    {t("common.save")}
                  </Button>
                </div>

                {usingSlot && (
                  <div className="flex items-center justify-between gap-2 rounded-md bg-muted/40 px-3 py-2 text-xs">
                    <span>
                      {t("armIk.viewingSlotShort", { name: activeSlot })}
                    </span>
                    <Button type="button" variant="ghost" size="sm" onClick={clearActiveSlot}>
                      {t("armIk.exitSlot")}
                    </Button>
                  </div>
                )}

                <div className="flex flex-col gap-1.5">
                  {slotsLoading && (
                    <p className="text-xs text-muted-foreground">{t("armIk.loadingSlots")}</p>
                  )}
                  {!slotsLoading && Object.keys(slots).length === 0 && (
                    <p className="text-xs text-muted-foreground">{t("armIk.noSlots")}</p>
                  )}
                  {Object.keys(slots).sort().map((name) => (
                    <div
                      key={name}
                      className={cn(
                        "flex items-center justify-between gap-2 rounded-md bg-muted/30 px-3 py-1.5 text-sm",
                        activeSlot === name && "bg-muted/70",
                      )}
                    >
                      <span className="truncate">{name}</span>
                      <div className="flex shrink-0 gap-1">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => loadSlot(name)}
                        >
                          {t("armIk.load")}
                        </Button>
                        <Tooltip><TooltipTrigger asChild><Button type="button" variant="ghost" size="sm"
                          aria-label={t("armIk.deleteSlot", { name })} onClick={() => deleteSlot(name)}
                          className="rounded-sm bg-muted/50 text-muted-foreground hover:bg-foreground/10 hover:text-foreground">
                          <Trash2 className="size-3.5" /></Button></TooltipTrigger>
                          <TooltipContent className="text-[11px] leading-snug">{t("armIk.deleteSlot", { name })}</TooltipContent></Tooltip>
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            <Card className="border-0 bg-muted/20 shadow-none">
              <CardHeader>
                <CardTitle>{t("armIk.executeTitle")}</CardTitle>
                <CardDescription>
                  {t("armIk.executeDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <FieldGroup className="gap-4">
                  <Field>
                    <FieldLabel htmlFor="ik-duration">{t("armIk.duration")}</FieldLabel>
                    <Input
                      id="ik-duration"
                      type="number"
                      min="0.5"
                      max="8"
                      step="0.1"
                      value={duration}
                      onChange={(event) => setDuration(event.target.value)}
                    />
                  </Field>

                  {status?.ready && status.fsm_ok !== true && (
                    <FieldDescription className="flex gap-2 text-destructive">
                      <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                      {t("armIk.fsmWarning")}
                    </FieldDescription>
                  )}
                </FieldGroup>
              </CardContent>
              <CardFooter className="grid grid-cols-2 gap-3">
                <Button type="button" onClick={startMotion} disabled={startDisabled}>
                  {status?.engaged ? (
                    <Play className="size-3.5 shrink-0" data-icon="inline-start" />
                  ) : (
                    <LockOpen className="size-3.5 shrink-0" data-icon="inline-start" />
                  )}
                  {sending
                    ? t("armIk.preparing")
                    : usingReleasePose
                      ? t("armIk.lowerToRelease")
                      : invalidIkWithoutRelease
                        ? t("armIk.invalidIk")
                      : status?.engaged
                        ? "Start"
                        : "Engage & Start"}
                </Button>
                <Button
                  type="button"
                  variant="destructive"
                  onClick={releaseArm}
                  disabled={!status?.engaged && !status?.busy}
                >
                  <Square className="size-3.5 shrink-0" data-icon="inline-start" />
                  Release
                </Button>
              </CardFooter>
            </Card>

            <div className="flex items-center gap-2 pb-2 text-xs text-muted-foreground">
              <Hand className="size-4" aria-hidden />
              {t("armIk.payloadHint")}
            </div>
          </div>
        </aside>
      </div>
    </AppShell>
  );
}
