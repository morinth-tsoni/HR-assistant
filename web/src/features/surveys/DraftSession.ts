import { ApiError } from "../../api";
import type { Survey } from "../../api";
import { draftSchema, fingerprint, valuesOf } from "./draft-schema";
import type { DraftValues } from "./draft-schema";

export type DraftPhase = "saved" | "pending" | "invalid" | "saving" | "error" | "conflict" | "locked";
export type DraftSnapshot = { base: Survey; values: DraftValues; phase: DraftPhase; dirty: boolean; inFlight: boolean; remote: Survey | null; error: unknown; reset: number };
type Transport = { save: (values: DraftValues, revision: number) => Promise<Survey>; load: () => Promise<Survey>; saved: (survey: Survey) => void };
export type DraftBuffer = { base: Survey; values: DraftValues; inFlight?: boolean; uncertain?: { values: DraftValues; revision: number } };

/** One writer per open draft. HTTP retries never implicitly replay a PATCH. */
export class DraftSession {
  private state: DraftSnapshot;
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private active = false;
  private disposed = false;
  private flight: Promise<void> | null = null;
  private uncertain: DraftBuffer["uncertain"];
  private transport: Transport;
  private delay: number;
  constructor(base: Survey, transport: Transport, buffer?: DraftBuffer, delay = 1000) {
    this.transport = transport; this.delay = delay;
    this.uncertain = buffer?.uncertain;
    this.state = { base: buffer?.base ?? base, values: buffer?.values ?? valuesOf(base), phase: buffer?.uncertain ? "error" : "saved", dirty: false, inFlight: false, remote: null, error: null, reset: 0 };
    this.recalculate();
  }
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  buffer(): DraftBuffer { return { base: this.state.base, values: this.state.values, inFlight: this.state.inFlight, uncertain: this.uncertain }; }
  private emit(patch: Partial<DraftSnapshot> = {}) { if (this.disposed) return; this.state = { ...this.state, ...patch }; this.listeners.forEach((listener) => listener()); }
  private cancelTimer() { clearTimeout(this.timer); this.timer = undefined; }
  private recalculate() { this.state = { ...this.state, dirty: !!this.uncertain || fingerprint(this.state.values) !== fingerprint(valuesOf(this.state.base)) }; }
  private editable() { return this.state.base.status === "draft" && ["onboarding", "pulse", "exit"].includes(this.state.base.scenario); }
  private plan() {
    this.cancelTimer(); this.recalculate();
    if (this.disposed || this.flight || this.state.inFlight || !this.active || !this.editable() || ["error", "conflict", "locked"].includes(this.state.phase)) { this.emit(); return; }
    if (!this.state.dirty) { this.emit({ phase: "saved" }); return; }
    if (!draftSchema.safeParse(this.state.values).success) { this.emit({ phase: "invalid" }); return; }
    this.emit({ phase: "pending" }); this.timer = setTimeout(() => { void this.flush(); }, this.delay);
  }
  setActive(active: boolean) {
    if (this.disposed || active === this.active) return;
    this.active = active;
    if (!active) { this.cancelTimer(); if (this.state.dirty || this.flight) this.emit({ phase: "locked" }); }
    else if (this.state.phase === "locked") { void this.retry(); }
    else this.plan();
  }
  edit(values: DraftValues) { if (this.disposed || !this.editable()) return; this.state = { ...this.state, values }; this.plan(); }
  async flush(): Promise<boolean> {
    this.cancelTimer();
    if (this.flight) { await this.flight; return this.flush(); }
    if (this.state.inFlight) return false;
    this.recalculate();
    if (this.disposed || !this.active || !this.editable() || ["error", "conflict", "locked"].includes(this.state.phase)) return false;
    const parsed = draftSchema.safeParse(this.state.values);
    if (!parsed.success) { this.emit({ phase: "invalid" }); return false; }
    if (!this.state.dirty) { this.emit({ phase: "saved" }); return true; }
    const attempt = { values: parsed.data, revision: this.state.base.revision }; this.uncertain = attempt;
    this.emit({ phase: "saving", inFlight: true, error: null });
    this.flight = (async () => {
      await Promise.resolve(); // Assign the flight before even a synchronously failing transport can settle.
      try {
        const saved = await this.transport.save(attempt.values, attempt.revision);
        if (this.disposed) return;
        this.uncertain = undefined; this.state = { ...this.state, base: saved, remote: null, phase: this.active ? "pending" : "locked" };
        this.transport.saved(saved);
      } catch (error) {
        if (this.disposed) return;
        const conflict = error instanceof ApiError && error.status === 409;
        this.emit({ error, phase: error instanceof ApiError && error.status === 401 ? "locked" : conflict ? "conflict" : "error" });
        if (conflict && this.active) {
          try { this.emit({ remote: await this.transport.load() }); } catch (readError) { this.emit({ error: readError }); }
        }
      } finally { this.flight = null; this.emit({ inFlight: false }); this.plan(); }
    })();
    await this.flight;
    return !this.state.dirty && this.state.phase === "saved";
  }
  async saveAll(): Promise<boolean> {
    // flush() confirms one snapshot; edits typed during it are drained in order.
    await this.flush();
    if (this.state.dirty && ["pending", "saving"].includes(this.state.phase)) return this.saveAll();
    return !this.state.dirty && !this.state.inFlight && this.state.phase === "saved";
  }
  async retry(): Promise<void> {
    if (!this.active || this.disposed || this.flight || this.state.inFlight) return;
    this.emit({ inFlight: true, error: null });
    try {
      const latest = await this.transport.load(); if (this.disposed) return;
      const currentMatches = fingerprint(valuesOf(latest)) === fingerprint(this.state.values);
      const acknowledged = this.uncertain && latest.revision > this.uncertain.revision && fingerprint(valuesOf(latest)) === fingerprint(this.uncertain.values);
      if (currentMatches || acknowledged || (latest.revision === this.state.base.revision && latest.status === this.state.base.status)) {
        this.uncertain = undefined; this.state = { ...this.state, base: latest, remote: null, phase: latest.status === "draft" ? "pending" : "saved" }; this.transport.saved(latest);
        this.recalculate(); if (!this.editable() && this.state.dirty) this.emit({ phase: "conflict", remote: latest });
      } else this.emit({ phase: "conflict", remote: latest });
    } catch (error) { this.emit({ error, phase: error instanceof ApiError && error.status === 401 ? "locked" : "error" }); }
    finally { this.emit({ inFlight: false }); this.plan(); }
  }
  observe(latest: Survey) {
    if (this.disposed || this.flight || this.state.inFlight || latest.revision <= this.state.base.revision) return;
    if (this.state.dirty || this.uncertain) this.emit({ remote: latest, phase: "conflict" });
    else this.adopt(latest);
  }
  private adopt(survey: Survey) { this.cancelTimer(); this.uncertain = undefined; this.emit({ base: survey, values: valuesOf(survey), dirty: false, phase: "saved", remote: null, error: null, reset: this.state.reset + 1 }); this.transport.saved(survey); }
  useRemote() { if (this.state.remote && !this.state.inFlight) this.adopt(this.state.remote); }
  async useMine() {
    const remote = this.state.remote;
    if (!remote || remote.status !== "draft" || this.state.inFlight || !this.active) return;
    this.uncertain = undefined; this.emit({ base: remote, remote: null, phase: "pending", error: null }); await this.saveAll();
  }
  discard() { if (!this.state.inFlight) this.adopt(this.state.base); }
  dispose() { this.disposed = true; this.cancelTimer(); this.listeners.clear(); }
}
