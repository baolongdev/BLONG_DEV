import { BLOCK_TYPES } from "./blockDefs";

export const SCRIPT_STORAGE_KEY = "g1-mapping-script-v2";
export const LEGACY_SCRIPT_STORAGE_KEY = "g1-mapping-script-v1";

const CONTAINER_BRANCHES = {
  if: ["true", "false"],
  repeat: ["body"],
  while: ["body"],
};

function branchKeys(block) {
  return CONTAINER_BRANCHES[block.blockType] || [];
}

function uniqueId(prefix = "block") {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function createBlock(blockType, params = {}) {
  const def = BLOCK_TYPES[blockType];
  if (!def || blockType === "start") return null;
  const mergedParams = { ...def.defaultParams, ...params };
  if (blockType === "goto" && !Number.isFinite(mergedParams.yaw)) mergedParams.yaw = 0;
  return {
    id: uniqueId(blockType),
    blockType,
    params: mergedParams,
    ...(CONTAINER_BRANCHES[blockType] ? {
      branches: Object.fromEntries(CONTAINER_BRANCHES[blockType].map((key) => [key, []])),
    } : {}),
  };
}

function sanitizeSequence(value, seen) {
  if (!Array.isArray(value)) return [];
  return value.flatMap((raw) => {
    if (!raw || !BLOCK_TYPES[raw.blockType] || raw.blockType === "start") return [];
    let id = typeof raw.id === "string" && raw.id ? raw.id : uniqueId(raw.blockType);
    if (seen.has(id)) id = uniqueId(raw.blockType);
    seen.add(id);
    const mergedParams = { ...BLOCK_TYPES[raw.blockType].defaultParams, ...(raw.params || {}) };
    if (raw.blockType === "goto" && !Number.isFinite(mergedParams.yaw)) mergedParams.yaw = 0;
    const block = {
      id,
      blockType: raw.blockType,
      params: mergedParams,
    };
    if (CONTAINER_BRANCHES[raw.blockType]) {
      block.branches = Object.fromEntries(CONTAINER_BRANCHES[raw.blockType].map((key) => (
        [key, sanitizeSequence(raw.branches?.[key], seen)]
      )));
    }
    return [block];
  });
}

export function sanitizeScriptTree(value) {
  return sanitizeSequence(Array.isArray(value) ? value : value?.blocks, new Set(["start"]));
}

function mapSequence(sequence, id, fn) {
  let changed = false;
  const next = sequence.map((block) => {
    if (block.id === id) {
      changed = true;
      return fn(block);
    }
    const keys = branchKeys(block);
    if (!keys.length) return block;
    const branches = { ...block.branches };
    let nestedChanged = false;
    keys.forEach((key) => {
      const original = block.branches?.[key] || [];
      branches[key] = mapSequence(original, id, fn);
      if (branches[key] !== original) nestedChanged = true;
    });
    if (!nestedChanged) return block;
    changed = true;
    return { ...block, branches };
  });
  return changed ? next : sequence;
}

export function updateBlockParams(blocks, id, patch) {
  return mapSequence(blocks, id, (block) => ({
    ...block,
    params: { ...block.params, ...patch },
  }));
}

export function findBlock(blocks, id) {
  for (const block of blocks) {
    if (block.id === id) return block;
    const keys = branchKeys(block);
    if (keys.length) {
      const nested = findBlock(keys.flatMap((key) => block.branches?.[key] || []), id);
      if (nested) return nested;
    }
  }
  return null;
}

export function findLocation(blocks, id, parentId = null, branch = null) {
  for (let index = 0; index < blocks.length; index += 1) {
    const block = blocks[index];
    if (block.id === id) return { parentId, branch, index };
    for (const key of branchKeys(block)) {
      const nested = findLocation(block.branches?.[key] || [], id, block.id, key);
      if (nested) return nested;
    }
  }
  return null;
}

function editTargetSequence(blocks, target, fn) {
  if (!target.parentId) return fn(blocks);
  return mapSequence(blocks, target.parentId, (parent) => {
    if (!branchKeys(parent).includes(target.branch)) return parent;
    return {
      ...parent,
      branches: {
        ...parent.branches,
        [target.branch]: fn(parent.branches?.[target.branch] || []),
      },
    };
  });
}

export function insertBlock(blocks, block, target, index) {
  if (!block) return blocks;
  return editTargetSequence(blocks, target, (sequence) => {
    const at = Math.max(0, Math.min(Number.isInteger(index) ? index : sequence.length, sequence.length));
    return [...sequence.slice(0, at), block, ...sequence.slice(at)];
  });
}

export function removeBlock(blocks, id) {
  const location = findLocation(blocks, id);
  const block = findBlock(blocks, id);
  if (!location || !block) return { blocks, block: null, location: null };
  const next = editTargetSequence(blocks, location, (sequence) => sequence.filter((item) => item.id !== id));
  return { blocks: next, block, location };
}

export function moveBlock(blocks, id, target, index) {
  const moving = findBlock(blocks, id);
  const descendants = moving ? branchKeys(moving).flatMap((key) => moving.branches?.[key] || []) : [];
  if (!moving || target.parentId === id || (target.parentId && findBlock(descendants, target.parentId))) {
    return blocks;
  }
  const removed = removeBlock(blocks, id);
  let at = index;
  if (removed.location.parentId === target.parentId && removed.location.branch === target.branch
      && removed.location.index < at) at -= 1;
  return insertBlock(removed.blocks, removed.block, target, at);
}

export function compileScriptTree(blocks) {
  const nodes = [{
    id: "start", type: "scriptNode", position: { x: 40, y: 40 },
    data: { blockType: "start", params: {} },
  }];
  const edges = [];
  let row = 0;

  const compileSequence = (sequence, continuationId, depth = 0) => {
    let nextId = continuationId;
    for (let i = sequence.length - 1; i >= 0; i -= 1) {
      const block = sequence[i];
      row += 1;
      nodes.push({
        id: block.id,
        type: "scriptNode",
        position: { x: 40 + depth * 220, y: 40 + row * 100 },
        data: { blockType: block.blockType, params: block.params || {} },
      });
      if (block.blockType === "if") {
        const trueEntry = compileSequence(block.branches?.true || [], nextId, depth + 1);
        const falseEntry = compileSequence(block.branches?.false || [], nextId, depth + 1);
        if (trueEntry) edges.push({ id: `${block.id}-true-${trueEntry}`, source: block.id, sourceHandle: "true", target: trueEntry });
        if (falseEntry) edges.push({ id: `${block.id}-false-${falseEntry}`, source: block.id, sourceHandle: "false", target: falseEntry });
      } else if (block.blockType === "repeat" || block.blockType === "while") {
        // Thân loop quay lại chính node điều khiển để tăng bộ đếm/đánh giá
        // điều kiện lần kế tiếp. Nhánh done đi tiếp sau loop.
        const bodyEntry = compileSequence(block.branches?.body || [], block.id, depth + 1);
        edges.push({ id: `${block.id}-body-${bodyEntry}`, source: block.id, sourceHandle: "body", target: bodyEntry });
        if (nextId) edges.push({ id: `${block.id}-done-${nextId}`, source: block.id, sourceHandle: "done", target: nextId });
      } else if (block.blockType !== "stop" && nextId) {
        edges.push({ id: `${block.id}-out-${nextId}`, source: block.id, target: nextId });
      }
      nextId = block.id;
    }
    return nextId;
  };

  const entry = compileSequence(blocks, null);
  if (entry) edges.push({ id: `start-out-${entry}`, source: "start", target: entry });
  return { nodes, edges };
}

export function validateScriptTree(blocks) {
  if (!blocks.length) return { ok: false, errorCode: "empty_script" };
  let error = null;
  const visit = (sequence) => {
    sequence.forEach((block, index) => {
      if (error) return;
      if (block.blockType === "stop" && index < sequence.length - 1) error = "blocks_after_stop";
      if (block.blockType === "camera") error = "camera_control_unsupported";
      const p = block.params || {};
      if (block.blockType === "goto" && (![p.x, p.y].every(Number.isFinite)
          || (p.yaw != null && !Number.isFinite(p.yaw)))) error = "invalid_block_params";
      if (block.blockType === "alignBox" && !Number.isFinite(p.distance)) error = "invalid_block_params";
      if (block.blockType === "footprintProfile" && !["robot", "carrying"].includes(p.profile)) error = "invalid_footprint_profile";
      if (block.blockType === "wait" && (!Number.isFinite(p.seconds) || p.seconds < 0)) error = "invalid_block_params";
      if (block.blockType === "gesture" && !p.name) error = "gesture_required";
      if (block.blockType === "audio" && !p.name) error = "audio_required";
      if (block.blockType === "inspireHand" && p.action === "preset" && !p.presetName) error = "hand_preset_required";
      if (block.blockType === "armJoints" && p.action === "goto_pose" && !p.poseName) error = "pose_required";
      if (["setVariable", "changeVariable"].includes(block.blockType)
          && !/^[A-Za-z_][A-Za-z0-9_]{0,31}$/.test(p.name || "")) error = "invalid_variable_name";
      if (block.blockType === "setVariable" && !Number.isFinite(p.value)) error = "invalid_block_params";
      if (block.blockType === "changeVariable" && !Number.isFinite(p.delta)) error = "invalid_block_params";
      if (block.blockType === "if") {
        if (!p.conditionType) error = "invalid_block_params";
        visit(block.branches?.true || []);
        visit(block.branches?.false || []);
      }
      if (block.blockType === "repeat") {
        if (!Number.isInteger(p.times) || p.times < 0 || p.times > 1000) error = "invalid_loop_limit";
        visit(block.branches?.body || []);
      }
      if (block.blockType === "while") {
        if (!p.conditionType || !Number.isInteger(p.maxIterations)
            || p.maxIterations < 1 || p.maxIterations > 10000) error = "invalid_loop_limit";
        visit(block.branches?.body || []);
      }
      if (["if", "while"].includes(block.blockType) && p.conditionType === "variable_compare") {
        const cp = p.conditionParams || {};
        if (!/^[A-Za-z_][A-Za-z0-9_]{0,31}$/.test(cp.name || "")
            || !["eq", "ne", "lt", "lte", "gt", "gte"].includes(cp.operator)
            || !Number.isFinite(cp.value)) error = "invalid_condition";
      }
    });
  };
  visit(blocks);
  if (!error) {
    // Arm-joint Engage keeps rt/arm_sdk active until Release. Reject an
    // unfinished lifecycle before sending the compiled graph to the robot.
    const walkArm = (sequence, incoming = new Set([false])) => {
      let states = incoming;
      for (const block of sequence) {
        const p = block.params || {};
        if (block.blockType === "armJoints") {
          const next = new Set();
          for (const engaged of states) {
            if (p.action === "engage") {
              if (engaged) { error = "arm_engage_without_release"; return states; }
              next.add(true);
            } else if (p.action === "release") {
              if (!engaged) { error = "arm_release_without_engage"; return states; }
              next.add(false);
            } else next.add(engaged);
          }
          states = next;
        }
        if (["if", "while"].includes(block.blockType)) {
          const branchStates = [];
          if (block.branches?.true) branchStates.push(walkArm(block.branches.true, states));
          if (block.branches?.false) branchStates.push(walkArm(block.branches.false, states));
          if (block.branches?.body) branchStates.push(walkArm(block.branches.body, states));
          states = new Set(branchStates.flatMap((s) => [...s]));
          if (error) return states;
        } else if (block.blockType === "repeat") {
          for (let i = 0; i < (Number.isInteger(p.times) ? p.times : 0); i += 1) {
            states = walkArm(block.branches?.body || [], states);
            if (error) return states;
          }
        }
        if (error) return states;
      }
      return states;
    };
    const finalStates = walkArm(blocks);
    if (!error && finalStates.has(true)) error = "arm_release_required";
  }
  return error ? { ok: false, errorCode: error } : { ok: true };
}

// Legacy wire graphs are converted deterministically. Shared/looping nodes are
// visited once so a malformed old graph cannot duplicate IDs in the new tree.
export function migrateLegacyGraph(graph) {
  if (!graph || !Array.isArray(graph.nodes)) return [];
  const byId = new Map(graph.nodes.map((node) => [node.id, node]));
  const outgoing = (id, handle) => (graph.edges || []).find((edge) => (
    edge.source === id && (handle === undefined || edge.sourceHandle === handle)
  ))?.target;
  const start = graph.nodes.find((node) => node?.data?.blockType === "start");
  const visited = new Set();
  const walk = (id) => {
    const result = [];
    let current = id;
    while (current && !visited.has(current)) {
      visited.add(current);
      const node = byId.get(current);
      const type = node?.data?.blockType;
      if (!node || !BLOCK_TYPES[type] || type === "start") break;
      const block = createBlock(type, node.data?.params || {});
      if (type === "if") {
        block.branches = {
          true: walk(outgoing(current, "true")),
          false: walk(outgoing(current, "false")),
        };
        result.push(block);
        break;
      }
      result.push(block);
      if (type === "stop") break;
      current = outgoing(current);
    }
    return result;
  };
  return walk(start ? outgoing(start.id) : null);
}
