import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "../../api";
import type { Survey } from "../../api";
import { DraftSession } from "./DraftSession";
import { valuesOf } from "./draft-schema";
import type { DraftValues } from "./draft-schema";

const base: Survey = { id: "survey", title: "Original draft", scenario: "pulse", status: "draft", revision: 1, created_by_id: "hr", objective: null, company_context: null, public_token: null, published_at: null, closed_at: null, created_at: "2026-11-13", updated_at: "2026-11-13", questions: [{ id: "persisted-question", type: "text", text_ru: "Вопрос", text_kk: "Сұрақ", required: true, scale_min: null, scale_max: null, options: [] }] };
let sessions: DraftSession[];
beforeEach(() => { vi.useFakeTimers(); sessions = []; });
afterEach(() => { sessions.forEach((session) => session.dispose()); vi.useRealTimers(); });
function setup() {
  let stored = structuredClone(base);
  const save = vi.fn(async (values: DraftValues, revision: number) => { if (revision !== stored.revision) throw new ApiError(409, "Conflict"); stored = { ...stored, ...values, revision: revision + 1 }; return structuredClone(stored); });
  const load = vi.fn(async () => structuredClone(stored)); const saved = vi.fn();
  const session = new DraftSession(base, { save, load, saved }); sessions.push(session); session.setActive(true);
  return { session, save, load, saved, setStored: (value: Survey) => { stored = structuredClone(value); } };
}
function deferred<T>() { let resolve!: (value: T) => void; let reject!: (error: unknown) => void; const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
it("debounces valid edits and never sends an invalid intermediate form", async () => {
  const { session, save } = setup(); session.edit({ ...valuesOf(base), title: "First edit" }); await vi.advanceTimersByTimeAsync(600); session.edit({ ...valuesOf(base), title: "Latest edit" });
  await vi.advanceTimersByTimeAsync(999); expect(save).not.toHaveBeenCalled(); await vi.advanceTimersByTimeAsync(1); expect(save).toHaveBeenCalledTimes(1); expect(save.mock.calls[0][0].title).toBe("Latest edit"); expect(session.getSnapshot().phase).toBe("saved");
  session.edit({ ...valuesOf(base), title: "x" }); await vi.advanceTimersByTimeAsync(2000); expect(save).toHaveBeenCalledTimes(1); expect(session.getSnapshot().phase).toBe("invalid");
});
it("serializes a slow save and keeps edits typed while it is in flight", async () => {
  const { session, save, setStored } = setup(); const first = deferred<Survey>(); save.mockImplementationOnce(() => first.promise);
  session.edit({ ...valuesOf(base), title: "Snapshot one" }); await vi.advanceTimersByTimeAsync(1000); expect(session.getSnapshot().inFlight).toBe(true);
  session.edit({ ...valuesOf(base), title: "Typed during request" }); await vi.advanceTimersByTimeAsync(3000); expect(save).toHaveBeenCalledTimes(1);
  const acknowledged = { ...base, ...save.mock.calls[0][0], revision: 2 }; setStored(acknowledged); first.resolve(acknowledged); await vi.advanceTimersByTimeAsync(0);
  expect(session.getSnapshot().values.title).toBe("Typed during request"); await vi.advanceTimersByTimeAsync(1000); expect(save).toHaveBeenCalledTimes(2); expect(save.mock.calls[1][1]).toBe(2); expect(session.getSnapshot().phase).toBe("saved");
});
it("reconciles a lost successful response without replaying the patch", async () => {
  const { session, save, setStored, load } = setup(); save.mockImplementationOnce(async (values) => { setStored({ ...base, ...values, revision: 2 }); throw new Error("Response was lost"); });
  session.edit({ ...valuesOf(base), title: "Actually saved" }); await vi.advanceTimersByTimeAsync(1000); expect(session.getSnapshot().phase).toBe("error"); await vi.advanceTimersByTimeAsync(5000); expect(save).toHaveBeenCalledTimes(1);
  await session.retry(); expect(load).toHaveBeenCalledTimes(1); expect(session.getSnapshot().phase).toBe("saved"); expect(session.getSnapshot().base.revision).toBe(2); expect(save).toHaveBeenCalledTimes(1);
});
it("checks the server before retry and uses the unchanged baseline revision", async () => {
  const { session, save } = setup(); save.mockRejectedValueOnce(new Error("Offline")); session.edit({ ...valuesOf(base), title: "Retained input" }); await vi.advanceTimersByTimeAsync(1000);
  session.edit({ ...valuesOf(base), title: "More input while offline" }); await vi.advanceTimersByTimeAsync(2000); expect(save).toHaveBeenCalledTimes(1); await session.retry(); await session.saveAll(); expect(save).toHaveBeenCalledTimes(2); expect(save.mock.calls[1][1]).toBe(1); expect(session.getSnapshot().base.title).toBe("More input while offline");
});
it("pauses at a conflict and protects against another edit during comparison", async () => {
  const { session, save, setStored } = setup(); setStored({ ...base, title: "Peer version", revision: 2 }); session.edit({ ...valuesOf(base), title: "My version" }); await vi.advanceTimersByTimeAsync(1000);
  expect(session.getSnapshot().phase).toBe("conflict"); expect(session.getSnapshot().remote?.title).toBe("Peer version"); session.edit({ ...valuesOf(base), title: "My updated version" }); await vi.advanceTimersByTimeAsync(5000); expect(save).toHaveBeenCalledTimes(1);
  setStored({ ...base, title: "Peer changed again", revision: 3 }); await session.useMine(); expect(save.mock.calls[1][1]).toBe(2); expect(session.getSnapshot().phase).toBe("conflict"); expect(session.getSnapshot().values.title).toBe("My updated version");
  session.useRemote(); expect(session.getSnapshot().values.title).toBe("Peer changed again"); expect(session.getSnapshot().dirty).toBe(false);
});
it("background updates cannot replace dirty input; publication prevents overwrite", async () => {
  const { session, save } = setup(); session.edit({ ...valuesOf(base), title: "Unsaved input" }); session.observe({ ...base, revision: 2, status: "published" });
  await vi.advanceTimersByTimeAsync(2000); expect(save).not.toHaveBeenCalled(); expect(session.getSnapshot().values.title).toBe("Unsaved input"); await session.useMine(); expect(save).not.toHaveBeenCalled(); session.useRemote(); expect(session.getSnapshot().base.status).toBe("published");
});
it("pauses on session loss and rechecks before resuming the same user's draft", async () => {
  const { session, save, load } = setup(); session.edit({ ...valuesOf(base), title: "Session buffer" }); session.setActive(false); await vi.advanceTimersByTimeAsync(2000); expect(save).not.toHaveBeenCalled(); expect(session.getSnapshot().phase).toBe("locked"); session.setActive(true); await vi.advanceTimersByTimeAsync(1000); expect(load).toHaveBeenCalledTimes(1); expect(save).toHaveBeenCalledTimes(1); expect(session.getSnapshot().base.title).toBe("Session buffer");
});
it("saveAll drains the latest input before a transition", async () => {
  const { session, save, setStored } = setup(); const first = deferred<Survey>(); save.mockImplementationOnce(() => first.promise); session.edit({ ...valuesOf(base), title: "First" }); const completion = session.saveAll(); await vi.advanceTimersByTimeAsync(0); session.edit({ ...valuesOf(base), title: "Latest" }); const result = { ...base, title: "First", revision: 2 }; setStored(result); first.resolve(result); expect(await completion).toBe(true); expect(save).toHaveBeenCalledTimes(2); expect(session.getSnapshot().base.title).toBe("Latest");
});
it("dispose drops a pending timer and ignores a late response", async () => {
  const { session, save, saved } = setup(); const response = deferred<Survey>(); save.mockImplementationOnce(() => response.promise); session.edit({ ...valuesOf(base), title: "Pending" }); await vi.advanceTimersByTimeAsync(1000); session.dispose(); response.resolve({ ...base, revision: 2 }); await vi.advanceTimersByTimeAsync(2000); expect(saved).not.toHaveBeenCalled(); expect(save).toHaveBeenCalledTimes(1);
});
