import { describe, expect, it } from "vitest";

import { FieldEdits, FieldSaves, fieldsToRefill, type Patch } from "./autosave";

/** A `settings.set` whose answers the test releases one by one, in any order. */
function fakeEngine() {
  const calls: { patch: Patch; resolve: (v: string) => void; reject: (e: unknown) => void }[] = [];
  const send = (patch: Patch) =>
    new Promise<string>((resolve, reject) => {
      calls.push({ patch, resolve, reject });
    });
  return { calls, send };
}

const flush = () => new Promise((r) => setTimeout(r, 0));

describe("FieldSaves", () => {
  it("saves different fields independently: a rejected one does not hold back the other", async () => {
    const engine = fakeEngine();
    const saves = new FieldSaves(engine.send);
    const a = saves.save("base_url", { translation: { base_url: "bad" } });
    const b = saves.save("font_size", { subtitle: { font_size: 40 } });
    expect(engine.calls).toHaveLength(2);
    engine.calls[0]!.reject(new Error("invalid"));
    engine.calls[1]!.resolve("rev2");
    expect(await a).toMatchObject({ kind: "failed" });
    expect(await b).toEqual({ kind: "saved", result: "rev2" });
    expect(saves.busy("font_size")).toBe(false);
  });

  it("keeps the newest value of a field whatever order the answers come in", async () => {
    const engine = fakeEngine();
    const saves = new FieldSaves(engine.send);
    const first = saves.save("font_size", { subtitle: { font_size: 40 } });
    const second = saves.save("font_size", { subtitle: { font_size: 50 } });
    const third = saves.save("font_size", { subtitle: { font_size: 60 } });
    // Only one request per field at a time; 50 never goes out, it was replaced while waiting.
    expect(engine.calls.map((c) => c.patch)).toEqual([{ subtitle: { font_size: 40 } }]);
    expect(await second).toEqual({ kind: "superseded" });
    engine.calls[0]!.resolve("old");
    expect(await first).toEqual({ kind: "superseded" });
    await flush();
    expect(engine.calls.map((c) => c.patch)).toEqual([{ subtitle: { font_size: 40 } }, { subtitle: { font_size: 60 } }]);
    expect(saves.busy("font_size")).toBe(true);
    engine.calls[1]!.resolve("new");
    expect(await third).toEqual({ kind: "saved", result: "new" });
    expect(saves.busy("font_size")).toBe(false);
  });

  it("lets the newest value decide even when the older save failed", async () => {
    const engine = fakeEngine();
    const saves = new FieldSaves(engine.send);
    const first = saves.save("idle_clear_secs", { v: 1 });
    const second = saves.save("idle_clear_secs", { v: 2 });
    engine.calls[0]!.reject(new Error("timeout"));
    expect(await first).toEqual({ kind: "superseded" });
    await flush();
    engine.calls[1]!.resolve("ok");
    expect(await second).toEqual({ kind: "saved", result: "ok" });
  });

  it("sends the same value once when it is committed twice (Enter, then blur)", async () => {
    const engine = fakeEngine();
    const saves = new FieldSaves(engine.send);
    const a = saves.save("base_url", { v: "x" });
    const b = saves.save("base_url", { v: "x" });
    expect(engine.calls).toHaveLength(1);
    engine.calls[0]!.resolve("done");
    expect(await a).toEqual({ kind: "saved", result: "done" });
    expect(await b).toEqual({ kind: "saved", result: "done" });
  });

  it("settles only when the waiting save behind the running one has answered too (closing the window)", async () => {
    const engine = fakeEngine();
    const saves = new FieldSaves(engine.send);
    void saves.save("a", { v: 1 });
    void saves.save("a", { v: 2 });
    expect(saves.anyBusy()).toBe(true);
    let settled = false;
    const done = saves.settled().then(() => (settled = true));
    engine.calls[0]!.resolve("first");
    await flush();
    expect(settled).toBe(false);
    expect(engine.calls.map((c) => c.patch)).toEqual([{ v: 1 }, { v: 2 }]);
    engine.calls[1]!.resolve("second");
    await done;
    expect(saves.anyBusy()).toBe(false);
  });
});

describe("FieldEdits and fieldsToRefill", () => {
  const fields = ["base_url", "font_size", "max_line_em", "obs_output"] as const;

  it("does not overwrite a field being typed in, a wrong one, a failed one or one being saved", () => {
    const edits = new FieldEdits();
    edits.edited("base_url");
    edits.setInvalid("max_line_em", true);
    edits.setFailed("obs_output", true);
    expect(fieldsToRefill(fields, edits, () => false, null)).toEqual(["font_size"]);
    expect(fieldsToRefill(fields, edits, (f) => f === "font_size", null)).toEqual([]);
    expect(edits.failedFields()).toEqual(["obs_output"]);
  });

  it("does not overwrite the focused field, and refills a field once it was saved", () => {
    const edits = new FieldEdits();
    edits.edited("base_url");
    edits.committed("base_url");
    expect(fieldsToRefill(fields, edits, () => false, "font_size")).toEqual(["base_url", "max_line_em", "obs_output"]);
    edits.setFailed("obs_output", true);
    edits.setFailed("obs_output", false);
    expect(edits.keeps("obs_output")).toBe(false);
  });

  it("knows which typed fields still need committing", () => {
    const edits = new FieldEdits();
    edits.edited("base_url");
    edits.edited("max_line_em");
    edits.committed("max_line_em");
    expect(edits.uncommitted()).toEqual(["base_url"]);
    edits.reset();
    expect(edits.uncommitted()).toEqual([]);
    expect(edits.keeps("base_url")).toBe(false);
  });
});
