import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App, { createAppRouter } from "../../App";
import i18n from "../../app/i18n";
import type { Survey } from "../../api";
import type { Overview } from "./types";
const survey: Survey = { id: "source", revision: 3, created_by_id: "hr", title: "Исходная волна", scenario: "pulse", objective: "Цель опроса", company_context: null, status: "closed", questions: [{ id: "q", type: "scale", text_ru: "Нагрузка", text_kk: "Жүктеме", required: true, scale_min: 1, scale_max: 5 }], created_at: "2026-01-01", updated_at: "2026-01-02", public_token: "old", published_at: "2026-01-01", closed_at: "2026-01-02" };
const data: Overview = { period: { date_from: null, date_to: null, timezone: "UTC" }, generated_at: "2026-11-14T00:00:00Z", method_version: "demo-v1", minimum_group_size: 5, directions: ["onboarding", "pulse", "exit"].map((scenario) => ({ scenario, response_count: scenario === "pulse" ? 73 : 0, case_count: scenario === "pulse" ? null : 0, workspace_case_count: 0, excluded_count: 0, active_count: 0, draft_count: 0, closed_count: 1, metrics: [], themes: [], surveys: [] })), signals_total: 1, signals: [{ id: "source", title: "Нужен разбор", scenario: "pulse", status: "closed", kind: "review_pending", href: "/surveys/source/results", response_count: 73 }], work_total: 0, work: [], actions_total: 0, actions: [] };
let failPeriod: boolean, loseAck: boolean, child: Survey | undefined;
const commands: unknown[] = [];
function json(value: unknown, code = 200) { return { ok: code < 400, status: code, json: async () => structuredClone(value) } as Response; }
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
 const path = String(input), method = init?.method ?? "GET";
 if (path === "/api/auth/me") return json({ user: { id: "hr", email: "hr@example.test", is_admin: false }, csrf_token: "csrf" });
 if (path.startsWith("/api/overview/pulse")) {
   if(failPeriod && path.includes("date_from=")) return json({detail:"Unavailable"},400);
   const metric = { question: survey.questions[0], valid_count: 5, missing_count: 0, invalid_count: 0, status: "ready", mean: 2, distribution: [{ value: 2, count: 5, percent: 100 }], choice_distribution: null, selection_count: null, unit: "submissions", base_count: 5, sources: [] };
   return json({ ...data, direction: { ...data.directions[1], metrics: [{ ...metric, survey_ids: ["a"], survey_titles: ["Волна А"] }, { ...metric, question: { ...survey.questions[0], text_ru: "Другой вопрос" }, survey_ids: ["b"], survey_titles: ["Волна Б"] }] } });
 }
 if (path.startsWith("/api/overview")) {
   const params = new URL(path, "http://localhost").searchParams;
   if (failPeriod && params.has("date_from")) return json({ detail: "Unavailable period" }, 400);
   return json({ ...data, period: { ...data.period, date_from: params.get("date_from"), date_to: params.get("date_to") } });
 }
 if (path === "/api/surveys/source/repeat") {
   const body = JSON.parse(String(init?.body)); commands.push(body);
   child ??= { ...survey, id: body.request_id, title: body.title, status: "draft", revision: 1, series_id: "series", repeated_from_id: "source", public_token: null };
   if (loseAck) { loseAck = false; throw new TypeError("Lost acknowledgement"); }
   return json(child, 201);
 }
 if (path === "/api/surveys/source") return json(survey);
 if (child && path === `/api/surveys/${child.id}`) return json(child);
 if (path.endsWith("/series")) return json({ series_id: "series", title: "Серия", waves: [] });
 if (path === "/api/ai/status") return json({ enabled: false, reason: "disabled", can_view_jobs: false });
 throw new Error(`Unexpected ${method} ${path}`);
});
beforeEach(async () => { failPeriod = false; loseAck = true; child = undefined; commands.length = 0; fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("scrollTo", vi.fn()); await i18n.changeLanguage("ru"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
function open(path = "/") { const router = createAppRouter([path]); render(<App router={router} />); return router; }
it("uses server totals and explicit periods with history, sources and locale", async () => {
 const router = open("/team"); await screen.findByText("73",{selector:"strong"});
 fireEvent.change(screen.getByLabelText("С даты"),{target:{value:"2026-01-02"}});
 fireEvent.click(screen.getByRole("button",{name:"Показать"}));
 await waitFor(()=>expect(router.state.location.search).toContain("date_from=2026-01-02"));
 fireEvent.click(screen.getByRole("button",{name:"KZ"}));
 expect((screen.getByLabelText("Күннен") as HTMLInputElement).value).toBe("2026-01-02");
 await act(()=>router.navigate(-1));
 expect((screen.getByLabelText("Күннен") as HTMLInputElement).value).toBe("");
});
it("does not relabel stale totals when a new period fails",async()=>{
 open("/team"); await screen.findByText("73",{selector:"strong"});failPeriod=true;
 fireEvent.change(screen.getByLabelText("С даты"),{target:{value:"2026-01-02"}});
 fireEvent.click(screen.getByRole("button",{name:"Показать"}));
 await screen.findByRole("alert");expect(screen.queryByText("73",{selector:"strong"})).toBeNull();
});
it("rejects reverse dates without a request",async()=>{
 const router=open("/team");await screen.findByText("73",{selector:"strong"});
 const before=fetchMock.mock.calls.length;
 fireEvent.change(screen.getByLabelText("С даты"),{target:{value:"2026-02-02"}});
 fireEvent.change(screen.getByLabelText("По дату"),{target:{value:"2026-01-01"}});
 fireEvent.click(screen.getByRole("button",{name:"Показать"}));
 await screen.findByRole("alert");expect(router.state.location.search).toBe("");expect(fetchMock.mock.calls.length).toBe(before);
});
it("reuses the repeat command after a lost acknowledgement and requires confirmation", async () => {
 const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true); const router = open("/surveys/source/overview");
 const title = await screen.findByLabelText("Название нового запуска"); fireEvent.change(title, { target: { value: "Новая волна" } }); const button = screen.getByRole("button", { name: "Создать повторный опрос" });
 fireEvent.click(button); expect(commands).toHaveLength(0); fireEvent.click(button);
 const retry = await screen.findByRole("button", { name: "Повторить" }); await screen.findByRole("alert"); expect((title as HTMLInputElement).disabled).toBe(true);
 fireEvent.click(retry); await waitFor(() => expect(router.state.location.pathname).toBe(`/surveys/${child!.id}/questions`));
 expect(commands).toHaveLength(2); expect(commands[0]).toEqual(commands[1]); expect(confirm).toHaveBeenCalledTimes(2);
 const call = fetchMock.mock.calls.find(([url]) => url === "/api/surveys/source/repeat"); expect(call?.[1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf" });
 expect(within(screen.getByRole("main")).queryByDisplayValue("Исходная волна")).toBeNull();
});

it("keeps direction metrics grouped with explicit disclosure and links to their source", async () => {
 open("/team?date_from=2026-01-01"); await screen.findByRole("heading", { name: "Нагрузка" });
 expect(screen.getByRole("heading", { name: "Другой вопрос" }).closest("details")!.open).toBe(false);
 fireEvent.click(screen.getByText("Волна Б", { selector:"summary" }));
 expect(screen.getByRole("heading", { name: "Другой вопрос" }).closest("details")!.open).toBe(true);
 const card = screen.getByRole("heading", { name: "Другой вопрос" }).closest("article")!;
 fireEvent.click(within(card).getByText("Источники", { exact: true }));
 expect(within(card).getByRole("link", { name: "Волна Б →" }).getAttribute("href")).toBe("/surveys/b/results?date_from=2026-01-01");
});
