import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App, { createAppRouter } from "../../App";
import i18n from "../../app/i18n";
import type { ActionEvent, ActionSource, HRAction } from "./types";

const source: ActionSource = { survey_id: "survey", source_kind: "response", response_id: "response", analysis_version_id: null, theme_id: null, case_id: "case", source_snapshot: { survey_title: "Вымышленная адаптация", kind: "response", person_name: "Вымышленная Алия" }, source_url: "/surveys/survey/responses/response" };
const record: HRAction = { ...source, id: "action", revision: 1, description: "Помочь с доступами", owner: "Демо HR", due_date: "2026-01-01", status: "planned", expected_result: "Доступы выданы", effect_state: "not_assessed", observed_result: "", cancellation_note: "", scenario: "onboarding", survey_title: source.source_snapshot.survey_title, legacy_id: null, completed_at: null, removed_at: null, overdue: true, as_of_date: "2026-11-13", read_only: false, created_at: "2026-11-13T10:00:00Z", updated_at: "2026-11-13T10:00:00Z", created_by_id: "hr", updated_by_id: "hr", updated_by: "hr@example.test" };
let action: HRAction, history: ActionEvent[], status: number, loseAck: boolean, userId: string;
const seen = new Map<string, HRAction>();
function json(value: unknown, code = 200) { return { ok: code < 400, status: code, json: async () => structuredClone(value) } as Response; }
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const path = String(input), method = init?.method ?? "GET";
  if (path === "/api/demo/showcase") return json({ installed: false });
  const auth = { user: { id: userId, email: "hr@example.test", is_admin: false }, csrf_token: "csrf", demo_mode: true };
  if (path === "/api/auth/me" || path === "/api/auth/login") return json(auth);
  if (path.startsWith("/api/actions/source?")) return json(source);
  if (path.startsWith("/api/actions?") || path === "/api/actions" && method === "GET") { const params = new URL(path, "http://localhost").searchParams; return json({ items: params.get("q") === "нет" ? [] : [action], total: params.get("q") === "нет" ? 0 : 1, offset: 0, limit: 30, as_of_date: action.as_of_date }); }
  if (path === "/api/actions/action/history") return json(history);
  if (path === "/api/actions/action" && method === "GET") return json(action);
  if (path === "/api/actions" && method === "POST" || path === "/api/actions/action" && method === "PATCH") {
    if (status !== 200) return json({ detail: "Rejected" }, status);
    const body = JSON.parse(String(init?.body));
    if (seen.has(body.request_id)) return json(seen.get(body.request_id), method === "POST" ? 201 : 200);
    if (method === "PATCH" && body.expected_revision !== action.revision) return json({ detail: "Conflict" }, 409);
    action = { ...action, ...body, id: "action", revision: method === "POST" ? 1 : action.revision + 1, overdue: body.status === "planned" || body.status === "in_progress", completed_at: body.status === "completed" ? "2026-11-13T10:00:00Z" : null };
    seen.set(body.request_id, structuredClone(action));
    history.unshift({ revision: action.revision, kind: method === "POST" ? "created" : "updated", actor: "hr@example.test", actor_id: userId, created_at: action.updated_at, snapshot: structuredClone(action) });
    if (loseAck) { loseAck = false; throw new TypeError("Lost confirmation"); }
    return json(action, method === "POST" ? 201 : 200);
  }
  if (path === "/api/surveys") return json([]);
  throw new Error(`Unexpected ${method} ${path}`);
});
beforeEach(async () => { action = structuredClone(record); history = [{ revision: 1, kind: "created", actor: "hr@example.test", actor_id: "hr", created_at: record.created_at, snapshot: structuredClone(record) }]; status = 200; loseAck = false; userId = "hr"; seen.clear(); fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("scrollTo", vi.fn()); await i18n.changeLanguage("ru"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
function open(path = "/actions/action") { const router = createAppRouter([path]); render(<App router={router} />); return router; }

it("ведёт к источнику, сохраняет выполнение и оставляет эффект неизвестным", async () => {
  open(); const state = await screen.findByLabelText("Статус");
  expect(screen.getByRole("link", { name: "Открыть источник →" }).getAttribute("href")).toBe(source.source_url);
  fireEvent.change(state, { target: { value: "completed" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  expect(await screen.findByText("Действие сохранено.")).toBeTruthy();
  const patch = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH")![1]!;
  expect(patch.headers).toMatchObject({ "X-CSRF-Token": "csrf" }); expect(JSON.parse(String(patch.body))).toMatchObject({ status: "completed", effect_state: "not_assessed", observed_result: "", expected_revision: 1 });
  fireEvent.click(screen.getByRole("button", { name: "KZ" })); expect(screen.getByLabelText("Әсерді бағалау")).toBeTruthy();
});

it("валидация фокусирует наблюдение и отмену, не создавая запрос", async () => {
  open(); fireEvent.change(await screen.findByLabelText("Оценка эффекта"), { target: { value: "observed" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  expect(await screen.findByText(/Проверьте описание/)).toBeTruthy(); expect(document.activeElement).toBe(screen.getByLabelText("Наблюдаемый результат"));
  fireEvent.change(screen.getByLabelText("Наблюдаемый результат"), { target: { value: "Улучшений не видно" } });
  fireEvent.change(screen.getByLabelText("Статус"), { target: { value: "cancelled" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Причина отмены")); expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(false);
});

it("при конфликте показывает поля коллеги, сохраняя локальные правки", async () => {
  open(); fireEvent.change(await screen.findByLabelText("Описание действия"), { target: { value: "Мой следующий шаг" } });
  action = { ...action, description: "Правки коллеги", revision: 2 };
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  expect(await screen.findByText(/Действие изменилось/)).toBeTruthy(); expect(await screen.findByText("Правки коллеги")).toBeTruthy(); expect((screen.getByLabelText("Описание действия") as HTMLTextAreaElement).value).toBe("Мой следующий шаг");
  vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "Сохранить мои поля поверх этой версии" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" })); expect(await screen.findByText("Действие сохранено.")).toBeTruthy(); expect(action.revision).toBe(3);
});

it("потеря подтверждения создания блокирует правки и повторяет тот же UUID без дубля", async () => {
  loseAck = true; const router = open("/actions/new?survey_id=survey&source_kind=response&response_id=response");
  fireEvent.change(await screen.findByLabelText("Описание действия"), { target: { value: "Новое действие по ответу" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  expect(await screen.findByText(/Подтверждение не получено/)).toBeTruthy(); expect((screen.getByLabelText("Описание действия").closest("fieldset") as HTMLFieldSetElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/actions/action"));
  const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST"); expect(posts).toHaveLength(2); expect(posts[0][1]?.body).toBe(posts[1][1]?.body); expect(seen.size).toBe(1);
});

it("фильтры отправляются серверу, сохраняются в URL и восстанавливаются Back/Forward", async () => {
  const router = open("/actions"); await screen.findByRole("heading", { name: record.description });
  fireEvent.change(screen.getByLabelText("Найти по описанию"), { target: { value: "нет" } }); fireEvent.click(screen.getByRole("button", { name: "Применить фильтры" }));
  expect(await screen.findByText("По этим фильтрам действий нет")).toBeTruthy(); expect(router.state.location.search).toContain("q=");
  await act(() => router.navigate(-1)); expect(await screen.findByRole("heading", { name: record.description })).toBeTruthy();
  await act(() => router.navigate(1)); expect(await screen.findByText("По этим фильтрам действий нет")).toBeTruthy();
});

it.each([false, true])("401 сохраняет незавершённое действие только своему HR (смена: %s)", async (other) => {
  status = 401; const router = open(); fireEvent.change(await screen.findByLabelText("Описание действия"), { target: { value: "Незавершённая помощь" } }); fireEvent.click(screen.getByRole("button", { name: "Сохранить действие" }));
  const dialog = await screen.findByRole("dialog"); userId = other ? "other" : "hr";
  fireEvent.change(within(dialog).getByLabelText("Email"), { target: { value: "hr@example.test" } }); fireEvent.change(within(dialog).getByLabelText("Пароль"), { target: { value: "secret" } }); fireEvent.click(within(dialog).getByRole("button", { name: "Войти" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  if (other) { await waitFor(() => expect(router.state.location.pathname).toBe("/")); await act(() => router.navigate("/actions/action")); }
  expect((await screen.findByLabelText("Описание действия") as HTMLTextAreaElement).value).toBe(other ? record.description : "Незавершённая помощь");
});
