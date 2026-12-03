import { describe, expect, it } from "vitest";
import {
  compileScriptTree, createBlock, insertBlock, moveBlock, sanitizeScriptTree,
  validateScriptTree,
} from "./scriptTree";

const root = { parentId: null, branch: null };

describe("scriptTree", () => {
  it("round-trips vacuum actions and compiles them in sequence", () => {
    const original = [createBlock("vacuumSystemOn"), createBlock("gesture", { name: "wave" }), createBlock("vacuumSystemOff")];
    const loaded = sanitizeScriptTree(JSON.parse(JSON.stringify({ version: 2, blocks: original })));
    expect(loaded).toEqual(original);
    expect(validateScriptTree(loaded)).toEqual({ ok: true });
    const graph = compileScriptTree(loaded);
    expect(graph.edges.map(({ source, target }) => [source, target])).toEqual(expect.arrayContaining([
      ["start", loaded[0].id], [loaded[0].id, loaded[1].id], [loaded[1].id, loaded[2].id],
    ]));
  });
  it("sanitizes duplicate persisted IDs", () => {
    const blocks = sanitizeScriptTree({ blocks: [
      { id: "same", blockType: "wait", params: { seconds: 1 } },
      { id: "same", blockType: "stop", params: {} },
    ] });
    expect(blocks[0].id).toBe("same");
    expect(blocks[1].id).not.toBe("same");
  });

  it("drops persisted blocks whose blockType no longer exists", () => {
    const blocks = sanitizeScriptTree({ blocks: [
      { id: "stale", blockType: "foo", params: {} },
      { id: "ok", blockType: "wait", params: { seconds: 1 } },
    ] });
    expect(blocks).toHaveLength(1);
    expect(blocks[0].blockType).toBe("wait");
  });

  it("compiles stacked blocks without user-created wires", () => {
    const wait = createBlock("wait");
    const stop = createBlock("stop");
    const graph = compileScriptTree([wait, stop]);
    expect(graph.edges).toEqual(expect.arrayContaining([
      expect.objectContaining({ source: "start", target: wait.id }),
      expect.objectContaining({ source: wait.id, target: stop.id }),
    ]));
    expect(graph.edges.some((edge) => edge.source === stop.id)).toBe(false);
  });

  it("compiles nested True/False branches back into backend graph edges", () => {
    const conditional = createBlock("if");
    const yes = createBlock("wait", { seconds: 2 });
    const no = createBlock("audioMute", { action: "unmute" });
    const end = createBlock("stop");
    conditional.branches = { true: [yes], false: [no] };
    const graph = compileScriptTree([conditional, end]);
    expect(graph.edges).toEqual(expect.arrayContaining([
      expect.objectContaining({ source: conditional.id, sourceHandle: "true", target: yes.id }),
      expect.objectContaining({ source: conditional.id, sourceHandle: "false", target: no.id }),
      expect.objectContaining({ source: yes.id, target: end.id }),
      expect.objectContaining({ source: no.id, target: end.id }),
    ]));
  });

  it("compiles a For/Repeat body with a structured edge back to the loop", () => {
    const repeat = createBlock("repeat", { times: 3 });
    const change = createBlock("changeVariable", { name: "counter", delta: 1 });
    const end = createBlock("stop");
    repeat.branches.body = [change];
    const graph = compileScriptTree([repeat, end]);
    expect(graph.edges).toEqual(expect.arrayContaining([
      expect.objectContaining({ source: repeat.id, sourceHandle: "body", target: change.id }),
      expect.objectContaining({ source: repeat.id, sourceHandle: "done", target: end.id }),
      expect.objectContaining({ source: change.id, target: repeat.id }),
    ]));
  });

  it("supports nested blocks in a While body and validates safety limits", () => {
    const loop = createBlock("while", {
      conditionType: "variable_compare",
      conditionParams: { name: "counter", operator: "lt", value: 3 },
      maxIterations: 10,
    });
    const wait = createBlock("wait");
    const blocks = moveBlock([loop, wait], wait.id, { parentId: loop.id, branch: "body" }, 0);
    expect(blocks[0].branches.body[0].id).toBe(wait.id);
    expect(validateScriptTree(blocks)).toEqual({ ok: true });
    blocks[0].params.maxIterations = 0;
    expect(validateScriptTree(blocks).errorCode).toBe("invalid_loop_limit");
  });

  it("moves blocks into an If branch and refuses a move into its own descendant", () => {
    const conditional = createBlock("if");
    const wait = createBlock("wait");
    let blocks = [conditional, wait];
    blocks = moveBlock(blocks, wait.id, { parentId: conditional.id, branch: "true" }, 0);
    expect(blocks).toHaveLength(1);
    expect(blocks[0].branches.true[0].id).toBe(wait.id);
    expect(moveBlock(blocks, conditional.id, { parentId: wait.id, branch: "true" }, 0)).toBe(blocks);
  });

  it("validates terminal Stop placement and required selections", () => {
    const stop = createBlock("stop");
    const wait = createBlock("wait");
    expect(validateScriptTree([stop, wait]).errorCode).toBe("blocks_after_stop");
    expect(validateScriptTree([createBlock("audio")]).errorCode).toBe("audio_required");
    expect(validateScriptTree(insertBlock([], wait, root, 0))).toEqual({ ok: true });
  });

  it("requires every arm-joint Engage to be closed by Release", () => {
    expect(validateScriptTree([createBlock("armJoints", { action: "engage" })]).errorCode)
      .toBe("arm_release_required");
    expect(validateScriptTree([
      createBlock("armJoints", { action: "engage" }),
      createBlock("armJoints", { action: "release" }),
    ])).toEqual({ ok: true });
    expect(validateScriptTree([
      createBlock("armJoints", { action: "engage" }),
      createBlock("goto", { x: 1, y: 0, yaw: 0 }),
      createBlock("armJoints", { action: "release" }),
    ])).toEqual({ ok: true });
  });

  it("validates explicit robot and carrying footprint profiles", () => {
    expect(validateScriptTree([createBlock("footprintProfile", { profile: "carrying" })]))
      .toEqual({ ok: true });
    expect(validateScriptTree([createBlock("footprintProfile", { profile: "robot" })]))
      .toEqual({ ok: true });
    expect(validateScriptTree([createBlock("footprintProfile", { profile: "wide" })]).errorCode)
      .toBe("invalid_footprint_profile");
  });
});
