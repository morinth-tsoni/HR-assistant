import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App, { createAppRouter } from "../../App";
import i18n from "../../app/i18n";
import type { Analysis, Version } from "./types";

const options = [{ id: "a", text_ru: "Доступы", text_kk: "Қолжетімділік" }, { id: "b", text_ru: "Поддержка", text_kk: "Қолдау" }];
const analysis: Analysis = { survey_id: "survey", title: "Тестовый разбор", survey_status: "closed", collection_kind: "personal", method_version: "demo-v1", period: { date_from: null, date_to: null, timezone: "UTC" }, generated_at: "2026-11-13T12:00:00Z", fingerprint: "a".repeat(64), total_responses: 5, excluded_count: 0, case_count: 5, minimum_group_size: 5, status: "ready", source_access: true, legacy_themes: [], questions: [
  { question: { id: "scale", type: "scale", text_ru: "Оценка", text_kk: "Баға", required: true, scale_min: 0, scale_max: 5 }, valid_count: 5, missing_count: 0, invalid_count: 0, status: "ready", mean: 0, distribution: [{ value: 0, count: 5, percent: 100 }], choice_distribution: null, selection_count: null },
  { question: { id: "multi", type: "multiple_choice", scale_min: null, scale_max: null, text_ru: "Причины", text_kk: "Себептер", required: true, options }, valid_count: 5, missing_count: 0, invalid_count: 0, status: "ready", mean: null, distribution: null, choice_distribution: [{ option_id: "a", count: 5, percent: 100 }, { option_id: "b", count: 5, percent: 100 }], selection_count: 10 },
], evidence: [{ response_id: "response", question_id: "multi", value: ["a", "b"], state: "valid", language: "kk", submitted_at: "2026-11-13T11:00:00Z", ordinal: 1, case_id: "case", person_name: "Вымышленный участник" }] };
let versions: Version[], snapshot: Analysis, loseAck: boolean, status: number, userId: string;
function json(data: unknown, code = 200) { return { ok: code < 400, status: code, json: async () => structuredClone(data) } as Response; }
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const path = String(input), method = init?.method ?? "GET";
  if (path === "/api/demo/showcase") return json({ installed: false });
  const auth = { user: { id: userId, email: "hr@example.test", is_admin: false }, csrf_token: "csrf", demo_mode: true };
  if (path === "/api/auth/me" || path === "/api/auth/login") return json(auth);
  if (path === "/api/surveys/survey") return json({ id: "survey", title: snapshot.title, scenario: "onboarding", revision: 2, status: snapshot.survey_status, collection_kind: "personal", questions: snapshot.questions.map((row) => row.question) });
  if (path === "/api/surveys/survey/analysis/versions" && method === "POST") {
    if (status !== 201) return json({ detail: "Unavailable" }, status);
    const body = JSON.parse(String(init?.body));
    const prior = versions.find((version) => version.id === body.request_id);
    if (prior) return json(prior, 201);
    if (body.expected_revision !== versions.length) return json({ detail: "Conflict" }, 409);
    const version: Version = { id: body.request_id, revision: versions.length + 1, created_at: snapshot.generated_at, created_by_id: userId, author: "hr@example.test", period: snapshot.period, fingerprint: snapshot.fingerprint, summary: body.summary, themes: body.themes, snapshot: structuredClone(snapshot) };
    versions.unshift(version);
    if (loseAck) { loseAck = false; throw new TypeError("Lost confirmation"); }
    return json(version, 201);
  }
  if (path === "/api/surveys/survey/analysis/versions") return json(versions);
  const match = path.match(/\/analysis\/versions\/(\d+)$/);
  if (match) return json(versions.find((version) => version.revision === Number(match[1])));
  if (path.startsWith("/api/surveys/survey/analysis?")) return json(snapshot);
  if (path.startsWith("/api/actions?")) return json({ items: [], total: 0, offset: 0, limit: 5, as_of_date: "2026-11-13" });
  if (path === "/api/surveys") return json([]);
  throw new Error(`Unexpected ${method} ${path}`);
});
beforeEach(async () => { versions = []; snapshot = structuredClone(analysis); loseAck = false; status = 201; userId = "hr"; fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("scrollTo", vi.fn()); await i18n.changeLanguage("ru"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
function open(path = "/surveys/survey/results") { const router = createAppRouter([path]); render(<App router={router} />); return router; }

it("открывает сохранённый снимок по URL и ведёт из темы к именному ответу", async () => {
  versions = [{ id: "version", revision: 1, created_at: snapshot.generated_at, created_by_id: "hr", author: "hr@example.test", period: snapshot.period, fingerprint: snapshot.fingerprint, summary: "Сохранённые наблюдения", themes: [{ id: "t", title: "Сохранённая тема", description: "Основание", sources: [{ response_id: "response", question_id: "multi" }], source_count: 1, comment_count: 0, response_count: 1, case_count: 1 }], snapshot }];
  open("/surveys/survey/results?version=1");
  expect(await screen.findByText("Сохранённые наблюдения")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Именной ответ →" }).getAttribute("href")).toBe("/surveys/survey/responses/response");
  expect(screen.queryByRole("textbox", { name: "Ручная сводка" })).toBeNull();
});

it("показывает ноль, множественные доли, базу и переход к именному основанию", async () => {
  open(); expect(await screen.findByText("Среднее: 0 · Шкала 0–5")).toBeTruthy();
  expect(screen.getAllByText("100%")).toHaveLength(2);
  expect(screen.getByText(/Сумма долей может превышать 100%/)).toBeTruthy();
  const question = screen.getByRole("heading", { name: "2. Причины" }).closest("article")!;
  fireEvent.click(within(question).getByRole("button", { name: "Показать основания" }));
  expect(within(question).getByRole("link", { name: "Именной ответ →" }).getAttribute("href")).toBe("/surveys/survey/responses/response");
  fireEvent.click(screen.getByRole("button", { name: "KZ" }));
  expect(screen.getByRole("heading", { name: "2. Себептер" })).toBeTruthy();
});

it("сохраняет разбор по CSRF и подтверждает повтор потерянного ответа без второй версии", async () => {
  loseAck = true; open();
  fireEvent.change(await screen.findByLabelText("Ручная сводка"), { target: { value: "Мои наблюдения" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить версию разбора" }));
  expect(await screen.findByText(/Сохранение не подтверждено/)).toBeTruthy();
  expect((screen.getByLabelText("Ручная сводка") as HTMLTextAreaElement).value).toBe("Мои наблюдения");
  fireEvent.click(screen.getByRole("button", { name: "Сохранить версию разбора" }));
  expect(await screen.findByText("Версия разбора сохранена.")).toBeTruthy();
  const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
  expect(posts).toHaveLength(2); expect(posts[0][1]?.body).toBe(posts[1][1]?.body);
  expect(posts[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf" }); expect(versions).toHaveLength(1);
});

it("при конфликте показывает свежую сводку, сохраняет ввод и требует явной сверки", async () => {
  open(); fireEvent.change(await screen.findByLabelText("Ручная сводка"), { target: { value: "Мой разбор" } });
  versions = [{ id: "peer", revision: 1, author: "peer@example.test", created_at: snapshot.generated_at, created_by_id: "peer", period: snapshot.period, fingerprint: snapshot.fingerprint, summary: "Версия коллеги", themes: [], snapshot }];
  fireEvent.click(screen.getByRole("button", { name: "Сохранить версию разбора" }));
  expect(await screen.findByText(/Разбор изменился/)).toBeTruthy();
  expect(await screen.findByText("Версия коллеги")).toBeTruthy();
  expect((screen.getByLabelText("Ручная сводка") as HTMLTextAreaElement).value).toBe("Мой разбор");
  vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "Сохранить мои правки поверх этой версии" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить версию разбора" }));
  expect(await screen.findByText("Версия разбора сохранена.")).toBeTruthy(); expect(versions[0].revision).toBe(2);
});

it("проверяет период и не стирает несохранённый разбор при отмене смены периода", async () => {
  const router = open(); fireEvent.change(await screen.findByLabelText("Ручная сводка"), { target: { value: "Не терять" } });
  fireEvent.change(screen.getByLabelText("Отправлены с"), { target: { value: "2026-12-01" } });
  fireEvent.change(screen.getByLabelText("Отправлены по"), { target: { value: "2026-11-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Применить период" }));
  expect(await screen.findByText(/Проверьте даты/)).toBeTruthy(); expect(router.state.location.search).toBe("");
  fireEvent.change(screen.getByLabelText("Отправлены по"), { target: { value: "2026-12-02" } });
  fireEvent.click(screen.getByRole("button", { name: "Применить период" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "Остаться" }));
  expect((screen.getByLabelText("Ручная сводка") as HTMLTextAreaElement).value).toBe("Не терять"); expect(router.state.location.search).toBe("");
});

it.each([false, true])("401 сохраняет буфер только своему HR (смена: %s)", async (other) => {
  status = 401; const router = open(); fireEvent.change(await screen.findByLabelText("Ручная сводка"), { target: { value: "Личный черновик разбора" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить версию разбора" }));
  const dialog = await screen.findByRole("dialog"); userId = other ? "other" : "hr";
  fireEvent.change(within(dialog).getByLabelText("Email"), { target: { value: "hr@example.test" } });
  fireEvent.change(within(dialog).getByLabelText("Пароль"), { target: { value: "secret" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Войти" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  if (other) { await waitFor(() => expect(router.state.location.pathname).toBe("/")); await act(() => router.navigate("/surveys/survey/results")); }
  expect((await screen.findByLabelText("Ручная сводка") as HTMLTextAreaElement).value).toBe(other ? "" : "Личный черновик разбора");
});
