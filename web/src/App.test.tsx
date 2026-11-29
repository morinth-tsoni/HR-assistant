import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App, { createAppRouter, createQueryClient } from "./App";
import i18n from "./app/i18n";
import { ApiError } from "./api";
import type { Auth, CaseRead, Question, Survey, Template } from "./api";

const question: Question = { id: "stable_id", type: "scale", text_ru: "Как дела?", text_kk: "Қалайсыз?", required: true, scale_min: 1, scale_max: 5 };
const survey: Survey = { id: "survey-1", revision: 1, created_by_id: "user-1", title: "Тестовый опрос", scenario: "pulse", objective: null, company_context: null, status: "draft", questions: [question], created_at: "2026-11-01", updated_at: "2026-11-01", public_token: null, published_at: null, closed_at: null };
const templates: Template[] = (["onboarding", "pulse", "exit"] as const).map((scenario) => ({ id: `${scenario}_base`, version: 1, scenario, title_ru: `RU ${scenario}`, title_kk: `KZ ${scenario}`, description_ru: `Описание ${scenario}`, description_kk: `Сипаттама ${scenario}`, translations_need_review: true, questions: [question] }));
let users: { id: string; email: string; is_admin: boolean; is_active: boolean }[];
let caseRecord: CaseRead;
let heldPatch: Promise<void> | null;
let auth: Auth, loggedIn: boolean, items: Survey[], detail: Survey, patchStatus: number, listFailure: boolean, loginUserId: string;
function response(data: unknown, status = 200) { return { ok: status >= 200 && status < 300, status, json: async () => data } as Response; }
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
  const path = String(input), method = init?.method ?? "GET";
  if (path === "/api/demo/showcase") return response({ installed: false });
  if (path === "/api/auth/me") return response(loggedIn ? auth : { detail: "Authentication required" }, loggedIn ? 200 : 401);
  if (path === "/api/auth/login") { loggedIn = true; auth = { ...auth, user: { ...auth.user, id: loginUserId } }; return response(auth); }
  if (path === "/api/auth/logout") { loggedIn = false; return response(null); }
  if (path==="/api/overview/departments") return response({company:[{hidden:true}],departments:[], months:["2026-11"],active:0});
  if (path.startsWith("/api/overview")) {
    if (listFailure) return response({ detail: "List failure" }, 400);
    const directions = (["onboarding", "pulse", "exit"] as const).map((scenario) => ({ scenario, response_count: scenario === "pulse" ? 17 : 0, case_count: scenario === "pulse" ? null : 0, active_count: items.filter((s) => s.scenario === scenario && s.status === "published").length, metrics: [], themes: [], surveys: items.filter((s) => s.scenario === scenario) }));
    const meta = { period: { date_from: null, date_to: null, timezone: "UTC" }, generated_at: "2026-11-14T00:00:00Z", method_version: "demo-v1", minimum_group_size: 5 };
    return response({ ...meta, directions, signals: [], signals_total: 0, actions: [], actions_total: 0, work: items.map((s) => ({ ...s, href: `/surveys/${s.id}/questions` })), work_total: items.length });
  }
  if (path === "/api/surveys/templates") return response(templates);
  if (path === "/api/surveys" && method === "GET") return response(listFailure ? { detail: "List failure" } : items, listFailure ? 400 : 200);
  if (path === "/api/surveys" && method === "POST") { detail = { ...survey, ...JSON.parse(String(init?.body)) }; items = [detail]; return response(detail, 201); }
  if (path === "/api/surveys/missing") return response({ detail: "Survey not found" }, 404);
  if (path === "/api/surveys/survey-1" && method === "GET") return response(detail);
  if (path === "/api/surveys/survey-1" && method === "PATCH") {
    if (heldPatch) await heldPatch;
    if (patchStatus !== 200) return response({ detail: "Rejected" }, patchStatus);
    const { expected_revision, ...changes } = JSON.parse(String(init?.body));
    if (expected_revision !== detail.revision) return response({ detail: "Conflict" }, 409);
    detail = { ...detail, ...changes, revision: detail.revision + 1 }; items = [detail]; return response(detail);
  }
  if (path === "/api/surveys/survey-1?expected_revision=1" && method === "DELETE") { items = []; return response(null, 204); }
  if (path === "/api/surveys/survey-1/publish") { detail = { ...detail, status: "published", public_token: "public-token" }; items = [detail]; return response(detail); }
  if (path === "/api/surveys/survey-1/close") { detail = { ...detail, status: "closed" }; items = [detail]; return response(detail); }
  if (path === "/api/surveys/survey-1/collection") return response({survey_id: detail.id, collection_kind: "common", response_count: 0, invitations: []});
  if (path.startsWith("/api/actions")) return response({ items: [], total: 0, offset: 0, limit: 30, as_of_date: "2026-11-13" });
  if (path === "/api/cases/hr-directory") return response([{ id: "user-1", email: "hr@example.com" }]);
  if (path === "/api/cases/case-1" && method === "GET") return response(caseRecord);
  if (path === "/api/cases" && method === "GET") return response([]);
  if ((path === "/api/cases" && method === "POST") || (path === "/api/cases/case-1" && method === "PATCH")) {
    if (patchStatus !== 200) return response({ detail: "Rejected" }, patchStatus);
    caseRecord = { ...caseRecord, ...JSON.parse(String(init?.body)), revision: caseRecord.revision + 1 }; return response(caseRecord, method === "POST" ? 201 : 200);
  }
  if (path === "/api/admin/hr-users" && method === "GET") return response([{ ...auth.user, is_active: true }, ...users]);
  if (path === "/api/admin/hr-users" && method === "POST") { const body = JSON.parse(String(init?.body)); const user = { id: "new-user", email: body.email, is_active: true, is_admin: false }; users.push(user); return response(user, 201); }
  if (path === "/api/admin/hr-users/new-user" && method === "PATCH") { users[0] = { ...users[0], ...JSON.parse(String(init?.body)) }; return response(users[0]); }
  if (path === "/api/surveys/survey-1/report") return response({ survey_id: detail.id, title: detail.title, total_responses: 0, status: "empty", minimum_group_size: 5, demo_mode: true, questions: [], comments: [], themes: [], actions: { items: [], revision: 0, updated_at: null } });
  throw new Error(`Unexpected request: ${method} ${path}`);
});
function calls(path: string, method: string) { return fetchMock.mock.calls.filter(([url, init]) => url === path && init?.method === method); }
function open(path = "/") { const router = createAppRouter([path]); render(<App router={router} />); return router; }
beforeEach(async () => {
  loggedIn = true; auth = { user: { id: "user-1", email: "hr@example.com", is_admin: false }, csrf_token: "csrf-value", demo_mode: true }; loginUserId = "user-1";
  heldPatch = null; users = []; items = [survey]; detail = survey; patchStatus = 200; listFailure = false;
  caseRecord = { id: "case-1", case_type: "onboarding", person_name: "Исходный участник", event_date: "2026-11-13", department: null, context: null, responsible_hr_id: null, revision: 1, invitations: [] };
  fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("scrollTo", vi.fn());
  await i18n.changeLanguage("ru");
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("показывает общую картину с тремя направлениями и настоящими статусами", async () => {
  open(); fireEvent.click(await screen.findByRole("button",{name:"Черновики"})); await screen.findByText("Тестовый опрос");
  expect(screen.getByRole("heading", { name: "Добро пожаловать в HR Feedback" })).toBeTruthy();
  const nav = screen.getByRole("navigation", { name: "Меню" }); expect(within(nav).getAllByRole("link")).toHaveLength(9);
  expect(within(nav).getByRole("link", { name: "Главная" }).getAttribute("aria-current")).toBe("page");
  expect(screen.getByText("Керуен Лаб")).toBeTruthy();
  expect(fetchMock.mock.calls.every(([, init]) => init?.credentials === "include")).toBe(true);
});
it("открывает вложенный URL и восстанавливает его после входа", async () => {
  loggedIn = false; const router = open("/team/surveys?status=draft");
  fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "hr@example.com" } });
  fireEvent.change(screen.getByLabelText("Пароль"), { target: { value: "secret" } }); fireEvent.click(screen.getByRole("button", { name: "Войти" }));
  await screen.findByText("Тестовый опрос");
  expect(router.state.location.pathname).toBe("/team/surveys"); expect(router.state.location.search).toBe("?status=draft");
  expect(JSON.parse(String(calls("/api/auth/login", "POST")[0][1]?.body))).toEqual({ email: "hr@example.com", password: "secret" });
});
it("сохраняет фильтр в URL, различает пустые результаты и восстанавливает Back/Forward", async () => {
  const router = open("/team/surveys"); await screen.findByText("Тестовый опрос");
  fireEvent.change(screen.getByLabelText("Поиск опроса по названию"), { target: { value: "Нет совпадения" } });
  expect(screen.getByText("Ничего не нашлось")).toBeTruthy(); expect(router.state.location.search).toContain("q=");
  fireEvent.click(screen.getByRole("link", { name: "Сбросить фильтры" })); await screen.findByText("Тестовый опрос");
  fireEvent.click(screen.getByRole("link", { name: "Изменить: Тестовый опрос" })); await screen.findByRole("heading", { name: "Редактор опроса" });
  await act(() => router.navigate(-1)); await screen.findByText("Тестовый опрос"); expect(router.state.location.pathname).toBe("/team/surveys");
  await act(() => router.navigate(1)); expect(await screen.findByRole("heading", { name: "Редактор опроса" })).toBeTruthy();
});
it("объясняет пустое пространство и ошибку загрузки с повтором", async () => {
  items = []; listFailure = true; open("/surveys"); await screen.findByRole("button", { name: "Попробовать снова" });
  listFailure = false; fireEvent.click(screen.getByRole("button", { name: "Попробовать снова" }));
  expect(await screen.findByText("Опросов пока нет")).toBeTruthy();
  expect(screen.queryByText("Тестовый опрос")).toBeNull();
});
it("создаёт черновик по шаблону и открывает адресуемый редактор", async () => {
  const router = open("/surveys/new?scenario=pulse"); await screen.findByRole("button", { name: /RU pulse/ });
  fireEvent.change(screen.getByLabelText(/^Цель/), { target: { value: "Моя конкретная цель" } });
  fireEvent.click(screen.getByRole("button", { name: /RU pulse/ }));
  expect((screen.getByLabelText(/^Цель/) as HTMLTextAreaElement).value).toBe("Моя конкретная цель");
  fireEvent.change(screen.getByLabelText("Название опроса"), { target: { value: "Новый опрос" } });
  fireEvent.click(screen.getByRole("button", { name: "Перейти к вопросам →" })); await screen.findByRole("heading", { name: "Редактор опроса" });
  expect(router.state.location.pathname).toBe("/surveys/survey-1/questions");
  expect(calls("/api/surveys", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
  expect(JSON.parse(String(calls("/api/surveys", "POST")[0][1]?.body))).toMatchObject({ title: "Новый опрос", scenario: "pulse" });
});
it("защищает несохранённый ввод при навигации и отмене перехода", async () => {
  const router = open("/surveys/new"); fireEvent.change(await screen.findByLabelText("Название опроса"), { target: { value: "Моя задача" } });
  fireEvent.click(screen.getByRole("link", { name: "Команда" }));
  expect(await screen.findByRole("dialog")).toBeTruthy(); fireEvent.click(screen.getByRole("button", { name: "Остаться" }));
  expect((screen.getByLabelText("Название опроса") as HTMLInputElement).value).toBe("Моя задача");
  fireEvent.click(screen.getByRole("link", { name: "Команда" })); fireEvent.click(await screen.findByRole("button", { name: "Выйти без сохранения" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/team"));
});
it("проверяет шкалу, сохраняет ID/ревизию и текстовый вопрос без границ", async () => {
  open("/surveys/survey-1/questions"); await screen.findByRole("heading", { name: "Редактор опроса" });
  expect(screen.getByRole("navigation", { name: "Меню" }).querySelector('[aria-current="page"]')?.textContent).toBe("Все опросы");
  fireEvent.click(screen.getByRole("button", { name: "Как увидит сотрудник" }));
  const preview = screen.getByRole("complementary", { name: "Как увидит сотрудник" }); fireEvent.click(within(preview).getByRole("button", { name: "KZ" })); expect(within(preview).getByRole("group", { name: /Қалайсыз/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "К вопросам" }));
  fireEvent.change(screen.getByLabelText("Минимум шкалы"), { target: { value: "6" } }); fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  expect(await screen.findByText(/минимум должен быть меньше максимума/)).toBeTruthy(); expect(calls("/api/surveys/survey-1", "PATCH")).toHaveLength(0);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.change(screen.getByLabelText("Тип вопроса"), { target: { value: "text" } }); fireEvent.change(screen.getByLabelText("Вопрос на русском"), { target: { value: "Новый текст" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" })); await screen.findByText("Сохранено", { selector: "strong" });
  const body = JSON.parse(String(calls("/api/surveys/survey-1", "PATCH")[0][1]?.body)); expect(body.expected_revision).toBe(1); expect(body.questions[0]).toMatchObject({ id: "stable_id", type: "text", text_ru: "Новый текст", scale_min: null, scale_max: null });
});
it("проверяет RU/KZ и стабильные ID добавленных вопросов", async () => {
  open("/surveys/survey-1/questions"); fireEvent.click(await screen.findByRole("button", { name: "Добавить вопрос" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" })); expect(await screen.findAllByText("Заполните текст на русском и казахском.")).toHaveLength(2);
  const field = screen.getByRole("group", { name: "Вопрос 2" }); fireEvent.change(within(field).getByLabelText("Вопрос на русском"), { target: { value: "Второй вопрос" } }); fireEvent.change(within(field).getByLabelText("Вопрос на казахском"), { target: { value: "Екінші сұрақ" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" })); await screen.findByText("Сохранено", { selector: "strong" });
  const body = JSON.parse(String(calls("/api/surveys/survey-1", "PATCH")[0][1]?.body)); expect(body.questions[1].id).not.toBe(body.questions[0].id);
});
it("сохраняет ввод при конфликте и не повторяет изменяющий запрос", async () => {
  patchStatus = 409; open("/surveys/survey-1/questions"); const title = await screen.findByLabelText("Название опроса") as HTMLInputElement;
  fireEvent.change(title, { target: { value: "Несохранённый заголовок" } }); fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Коллега обновил этот опрос"); expect(title.value).toBe("Несохранённый заголовок"); expect(calls("/api/surveys/survey-1", "PATCH")).toHaveLength(1);
});
it.each([false, true])("после 401 сохраняет ввод только для прежней учётки (смена: %s)", async (other) => {
  patchStatus = 401; const router = open("/surveys/survey-1/questions"); const title = await screen.findByLabelText("Название опроса") as HTMLInputElement;
  fireEvent.change(title, { target: { value: "Личный незавершённый ввод" } }); fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  const dialog = await screen.findByRole("dialog"); expect(within(dialog).getByRole("heading", { name: "Сессия завершилась" })).toBeTruthy();
  if (other) loginUserId = "other-user";
  fireEvent.change(within(dialog).getByLabelText("Пароль"), { target: { value: "secret" } }); fireEvent.click(within(dialog).getByRole("button", { name: "Войти" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  if (other) { await waitFor(() => expect(router.state.location.pathname).toBe("/")); expect(screen.queryByDisplayValue("Личный незавершённый ввод")).toBeNull(); }
  else expect((screen.getByLabelText("Название опроса") as HTMLInputElement).value).toBe("Личный незавершённый ввод");
});
it("меняет язык общей оболочки и сохраняет поля формы", async () => {
  open("/surveys/new"); const title = await screen.findByLabelText("Название опроса"); fireEvent.change(title, { target: { value: "Мой опрос" } });
  fireEvent.click(screen.getByRole("button", { name: "KZ" })); expect(await screen.findByRole("heading", { name: "Сауалнама жасау" })).toBeTruthy();
  expect((screen.getByLabelText("Сауалнама атауы") as HTMLInputElement).value).toBe("Мой опрос"); expect(document.documentElement.lang).toBe("kk");
});
it("не запрашивает пользователей для обычного HR и показывает администратору", async () => {
  const router = open("/settings/hr"); expect(await screen.findByText("Только для администратора")).toBeTruthy(); expect(fetchMock.mock.calls.some(([path]) => path === "/api/admin/hr-users")).toBe(false);
  cleanup(); router.dispose(); auth.user.is_admin = true; open("/settings/hr"); expect(await screen.findByText("hr@example.com", { selector: "article strong" })).toBeTruthy();
});
it("показывает отсутствующий объект и неизвестный маршрут", async () => {
  const router = open("/surveys/missing/overview"); expect(await screen.findByText("Запись не найдена")).toBeTruthy();
  await act(() => router.navigate("/not-a-page")); expect(await screen.findByRole("heading", { name: "Страница не найдена" })).toBeTruthy();
});
it("блокирует публикацию исторического черновика и отображает его для чтения", async () => {
  detail = { ...survey, scenario: "retention" }; items = [detail]; open("/surveys");
  expect((await screen.findByRole("button", { name: "Опубликовать" }) as HTMLButtonElement).disabled).toBe(true); fireEvent.click(screen.getByRole("link", { name: "Открыть: Тестовый опрос" }));
  fireEvent.click(await screen.findByRole("link", { name: /Вопросы$/ })); expect(await screen.findByText(/Архивный опрос \(только просмотр\)/)).toBeTruthy(); expect(screen.queryByRole("button", { name: "Сохранить" })).toBeNull();
});
it("публикует только после подтверждения и закрывает сбор", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true); open("/surveys");
  const publish = await screen.findByRole("button", { name: "Опубликовать" }); fireEvent.click(publish); expect(calls("/api/surveys/survey-1/publish", "POST")).toHaveLength(0);
  fireEvent.click(publish); fireEvent.click(await screen.findByRole("button", { name: "Завершить опрос" })); expect(await screen.findByRole("link", { name: "Смотреть итоги: Тестовый опрос" })).toBeTruthy();
  expect(confirm).toHaveBeenCalledTimes(3); expect(calls("/api/surveys/survey-1/close", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
});
it("завершает сессию и очищает пространство", async () => { open(); fireEvent.click(await screen.findByRole("button",{name:"Черновики"})); await screen.findByText("Тестовый опрос"); fireEvent.click(screen.getByRole("button", { name: "Выйти" })); expect(await screen.findByRole("heading", { name: "Вход для HR" })).toBeTruthy(); expect(calls("/api/auth/logout", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" }); });
it("повторяет только GET сети/5xx и не повторяет 4xx", async () => {
  const client = createQueryClient(); const fails = vi.fn().mockRejectedValueOnce(new ApiError(503, "down")).mockResolvedValue("ok");
  expect(await client.fetchQuery({ queryKey: ["retry"], queryFn: fails, retryDelay: 0 })).toBe("ok"); expect(fails).toHaveBeenCalledTimes(2);
  const denied = vi.fn().mockRejectedValue(new ApiError(403, "denied")); await expect(client.fetchQuery({ queryKey: ["denied"], queryFn: denied, retryDelay: 0 })).rejects.toThrow("denied"); expect(denied).toHaveBeenCalledTimes(1); client.clear();
});

it("удаляет черновик только после подтверждения и передаёт CSRF", async () => {
  vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true); open("/surveys");
  const remove = await screen.findByRole("button", { name: "Удалить: Тестовый опрос" }); fireEvent.click(remove); expect(calls("/api/surveys/survey-1?expected_revision=1", "DELETE")).toHaveLength(0);
  fireEvent.click(remove); expect(await screen.findByText("Опросов пока нет")).toBeTruthy(); expect(calls("/api/surveys/survey-1?expected_revision=1", "DELETE")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
});
it("отображает варианты черновика с переводом без подмены текстом", async () => {
  detail = { ...survey, questions: [{ ...question, type: "single_choice", scale_min: null, scale_max: null, options: [{ id: "a", text_ru: "Инструменты", text_kk: "Құралдар" }, { id: "b", text_ru: "Поддержка", text_kk: "Қолдау" }] }] }; open("/surveys/survey-1/questions");
  fireEvent.click(await screen.findByRole("button", { name: "Как увидит сотрудник" }));
  const preview = await screen.findByRole("complementary", { name: "Как увидит сотрудник" }); expect(within(preview).getByText("Инструменты")).toBeTruthy(); expect(within(preview).queryByText("Текстовый ответ")).toBeNull();
  fireEvent.click(within(preview).getByRole("button", { name: "KZ" })); expect(within(preview).getByText("Құралдар")).toBeTruthy(); expect(screen.getByRole("button", { name: "Сохранить" })).toBeTruthy();
});

it("администратор создаёт и отключает HR, пароль после успеха очищается", async () => {
  auth.user.is_admin = true; vi.spyOn(window, "confirm").mockReturnValue(true); open("/settings/hr");
  fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "colleague@example.test" } }); const password = screen.getByLabelText("Пароль") as HTMLInputElement;
  fireEvent.change(password, { target: { value: "test-only-long-password" } }); fireEvent.click(screen.getByRole("button", { name: "Добавить коллегу HR" }));
  const colleague = await screen.findByText("colleague@example.test", { selector: "article strong" }); expect(password.value).toBe("");
  expect(calls("/api/admin/hr-users", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
  fireEvent.click(within(colleague.closest("article")!).getByRole("button", { name: "Отключить" }));
  expect(await within(colleague.closest("article")!).findByText("Отключён")).toBeTruthy();
});

it("при недоступном буфере обмена оставляет ссылку для ручного копирования", async () => {
  detail = { ...survey, status: "published", public_token: "public-token" }; vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn().mockRejectedValue(new Error("unavailable")) } });
  open("/surveys/survey-1/collection"); fireEvent.click(await screen.findByRole("button", { name: "Скопировать ссылку" }));
  expect(await screen.findByText(/скопируйте вручную/)).toBeTruthy(); expect((screen.getByLabelText("Ссылка для сотрудников") as HTMLInputElement).value).toContain("/s/public-token");
});

it("создаёт случай после проверки обязательных полей и открывает его историю", async () => {
  const router = open("/cases/new?scenario=exit");
  fireEvent.click(await screen.findByRole("button", { name: "Сохранить" }));
  expect(await screen.findByText(/Заполните имя, дату/)).toBeTruthy();
  expect(calls("/api/cases", "POST")).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Имя сотрудника"), { target: { value: "Вымышленный уход" } });
  fireEvent.change(screen.getByLabelText("Дата выхода / ухода"), { target: { value: "2026-11-13" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Подтвердить добавление (демо-режим)" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  await screen.findByRole("heading", { name: "Вымышленный уход" });
  expect(router.state.location.pathname).toBe("/cases/case-1");
  expect(JSON.parse(String(calls("/api/cases", "POST")[0][1]?.body))).toMatchObject({ case_type: "exit", department: null, synthetic_acknowledged: true });
  expect(calls("/api/cases", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
});

it("при конфликте случая сохраняет ввод и не повторяет PATCH", async () => {
  patchStatus = 409; open("/cases/case-1/edit");
  const name = await screen.findByLabelText("Имя сотрудника") as HTMLInputElement;
  fireEvent.change(name, { target: { value: "Мои правки случая" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Подтвердить добавление (демо-режим)" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  expect(await screen.findByText(/Карточка уже обновлена/)).toBeTruthy();
  expect(name.value).toBe("Мои правки случая");
  expect(calls("/api/cases/case-1", "PATCH")).toHaveLength(1);
  expect(JSON.parse(String(calls("/api/cases/case-1", "PATCH")[0][1]?.body)).expected_revision).toBe(1);
});

it("вкладка действий нового формата читает общий список своего опроса", async () => {
  detail = { ...survey, scenario: "onboarding", collection_kind: "personal", status: "published" };
  open("/surveys/survey-1/actions");
  expect(await screen.findByText("Задач пока нет")).toBeTruthy();
  expect(screen.queryByText("Ответы сотрудников")).toBeNull();
  expect(fetchMock.mock.calls.some(([path]) => String(path).endsWith("/responses"))).toBe(false);
});

it.each([false, true])("после истечения сессии буфер случая остаётся только у своего HR (смена: %s)", async (other) => {
  patchStatus = 401; const router = open("/cases/new");
  fireEvent.change(await screen.findByLabelText("Имя сотрудника"), { target: { value: "Незавершённый случай" } });
  fireEvent.change(screen.getByLabelText("Дата выхода / ухода"), { target: { value: "2026-11-13" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Подтвердить добавление (демо-режим)" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  const dialog = await screen.findByRole("dialog");
  loginUserId = other ? "user-2" : "user-1";
  fireEvent.change(within(dialog).getByLabelText("Email"), { target: { value: "hr@example.com" } });
  fireEvent.change(within(dialog).getByLabelText("Пароль"), { target: { value: "secret" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Войти" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  if (other) {
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    await act(() => router.navigate("/cases/new"));
    expect((await screen.findByLabelText("Имя сотрудника") as HTMLInputElement).value).toBe("");
  } else expect((await screen.findByLabelText("Имя сотрудника") as HTMLInputElement).value).toBe("Незавершённый случай");
});

it("выход ждёт завершения уже отправленного сохранения", async () => {
  let release!: () => void; heldPatch = new Promise<void>((resolve) => { release = resolve; }); open("/surveys/survey-1/questions");
  fireEvent.change(await screen.findByLabelText("Название опроса"), { target: { value: "Сохранение в процессе" } }); fireEvent.click(screen.getByRole("button", { name: "Сохранить" }));
  await screen.findByText("Сохраняем…", { selector: "strong" }); fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Подождите секунду"); expect(calls("/api/auth/logout", "POST")).toHaveLength(0);
  await act(async () => { release(); }); await screen.findByText("Сохранено", { selector: "strong" }); fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
  expect(await screen.findByRole("heading", { name: "Вход для HR" })).toBeTruthy();
});
