import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import type { Question, Survey, Template } from "./api";

const question: Question = { id: "stable_id", type: "scale", text_ru: "Как дела?", text_kk: "Қалайсыз?", required: true, scale_min: 1, scale_max: 5 };
const survey: Survey = { id: "survey-1", revision: 1, created_by_id: "user-1", title: "Тестовый опрос", scenario: "onboarding", objective: null, company_context: null, status: "draft", questions: [question], created_at: "2026-01-01", updated_at: "2026-01-01", public_token: null, published_at: null, closed_at: null };
const scenarios = ["onboarding", "pulse", "exit"] as const;
const templates: Template[] = scenarios.map((scenario) => ({ scenario, title_ru: `RU ${scenario}`, title_kk: `KZ ${scenario}`, description_ru: `Описание ${scenario}`, description_kk: `Сипаттама ${scenario}`, translations_need_review: true, questions: [question] }));
const auth = { user: { id: "user-1", email: "hr@example.com", is_admin: false }, csrf_token: "csrf-value" };

function response(data: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => data } as Response;
}

let loggedIn: boolean;
let items: Survey[];
let failTemplates: boolean;
let failPatch: boolean;
let patchStatus: number;
let loadedSurvey: Survey;
let loginUserId: string;
let demoMode: boolean;
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
  const path = String(input);
  const method = init?.method ?? "GET";
  if (path === "/api/auth/me") return loggedIn ? response({ ...auth, demo_mode: demoMode }) : response({ detail: "Unauthorized" }, 401);
  if (path === "/api/auth/login") { loggedIn = true; return response({ ...auth, user: { ...auth.user, id: loginUserId } }); }
  if (path === "/api/auth/logout") { loggedIn = false; return response(null, 204); }
  if (path === "/api/surveys/templates") return failTemplates ? response({ detail: "Ошибка шаблонов" }, 500) : response(templates);
  if (path === "/api/surveys" && method === "GET") return loggedIn ? response(items) : response({ detail: "Authentication required" }, 401);
  if (path === "/api/surveys" && method === "POST") return response(survey, 201);
  if (path === "/api/surveys/survey-1" && method === "GET") return response(loadedSurvey);
  if (path === "/api/surveys/survey-1" && method === "PATCH") return !loggedIn ? response({ detail: "Authentication required" }, 401) : failPatch ? response({ detail: "Ошибка сохранения" }, patchStatus) : response({ ...survey, ...JSON.parse(String(init?.body)) });
  if (path === "/api/surveys/survey-1" && method === "DELETE") return response(null, 204);
  if (path === "/api/surveys/survey-1/publish") return response({ ...survey, status: "published", public_token: "public-test-token", published_at: "2026-11-12" });
  if (path === "/api/surveys/survey-1/close") return response({ ...survey, status: "closed", public_token: "public-test-token", closed_at: "2026-11-12" });
  if (path === "/api/surveys/survey-1/demo-responses") return response({ created: 12 }, 201);
  if (path === "/api/surveys/survey-1/report") return response({ survey_id: survey.id, title: survey.title, total_responses: 0, status: "empty", minimum_group_size: 5, demo_mode: demoMode, questions: [], comments: [], themes: [], actions: { items: [], revision: 0, updated_at: null } });
  throw new Error(`Unexpected request: ${method} ${path}`);
});

function calls(path: string, method: string) {
  return fetchMock.mock.calls.filter(([url, init]) => url === path && init?.method === method);
}

beforeEach(() => {
  loggedIn = true; items = [survey]; loadedSurvey = survey; failTemplates = false; failPatch = false; patchStatus = 500;
  loginUserId = "user-1";
  demoMode = false;
  fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe("App", () => {
  it("восстанавливает сессию и загружает черновики с cookie", async () => {
    render(<App />);
    expect(await screen.findByText("Тестовый опрос")).toBeTruthy();
    expect(screen.getByText(/синтетические данные/)).toBeTruthy();
    expect(screen.getByText(/проверки носителем/)).toBeTruthy();
    expect(fetchMock.mock.calls.every(([, init]) => init?.credentials === "include")).toBe(true);
  });

  it("показывает вход при 401 и отправляет учётные данные", async () => {
    loggedIn = false;
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "hr@example.com" } });
    fireEvent.change(screen.getByLabelText("Пароль"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Войти" }));
    expect(await screen.findByText("Тестовый опрос")).toBeTruthy();
    const init = calls("/api/auth/login", "POST")[0][1];
    expect(JSON.parse(String(init?.body))).toEqual({ email: "hr@example.com", password: "secret" });
    expect(init?.credentials).toBe("include");
  });

  it("создаёт черновик по выбранному серверному шаблону", async () => {
    items = [];
    render(<App />);
    const createButton = await screen.findByRole("button", { name: "Создать опрос" });
    await waitFor(() => expect((createButton as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(createButton);
    expect(screen.getAllByRole("option")).toHaveLength(4);
    fireEvent.change(screen.getByLabelText("Название"), { target: { value: "Тестовый опрос" } });
    fireEvent.change(screen.getByLabelText("Сценарий"), { target: { value: "onboarding" } });
    expect(screen.getByText("Описание onboarding")).toBeTruthy();
    expect(screen.getByText(/Перевод требует проверки/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Создать черновик" }));
    expect(await screen.findByRole("heading", { name: "Редактор опроса" })).toBeTruthy();
    const init = calls("/api/surveys", "POST")[0][1];
    expect(init?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
    expect(JSON.parse(String(init?.body))).toEqual({ title: "Тестовый опрос", scenario: "onboarding", objective: null, company_context: null });
  });

  it("проверяет шкалу, показывает RU/KZ и сохраняет ID и текстовый вопрос без шкалы", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Редактировать: Тестовый опрос" }));
    await screen.findByRole("heading", { name: "Редактор опроса" });
    const preview = screen.getByRole("complementary", { name: "Предпросмотр" });
    expect(within(preview).getByText(/Как дела/)).toBeTruthy();
    fireEvent.click(within(preview).getByRole("button", { name: "KZ" }));
    expect(within(preview).getByText(/Қалайсыз/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Минимум шкалы"), { target: { value: "6" } });
    fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    expect(screen.getByRole("alert").textContent).toContain("минимум должен быть меньше максимума");
    expect(calls("/api/surveys/survey-1", "PATCH")).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("Тип вопроса"), { target: { value: "text" } });
    fireEvent.change(screen.getByLabelText("Текст на русском"), { target: { value: "Новый текст" } });
    fireEvent.click(screen.getByRole("button", { name: "Добавить вопрос" }));
    const newQuestion = screen.getByRole("group", { name: "Вопрос 2" });
    fireEvent.change(within(newQuestion).getByLabelText("Текст на русском"), { target: { value: "Второй вопрос" } });
    fireEvent.change(within(newQuestion).getByLabelText("Текст на казахском"), { target: { value: "Екінші сұрақ" } });
    fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    await screen.findByRole("heading", { name: "Опросы" });
    const init = calls("/api/surveys/survey-1", "PATCH")[0][1];
    const body = JSON.parse(String(init?.body));
    expect(init?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
    expect(body.expected_revision).toBe(1);
    expect(body.questions[0]).toMatchObject({ id: "stable_id", type: "text", text_ru: "Новый текст", scale_min: null, scale_max: null });
    expect(body.questions[1].id).not.toBe(body.questions[0].id);
  });

  it("подтверждает удаление и отправляет CSRF при удалении и выходе", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<App />);
    const remove = await screen.findByRole("button", { name: "Удалить: Тестовый опрос" });
    fireEvent.click(remove);
    expect(calls("/api/surveys/survey-1", "DELETE")).toHaveLength(0);
    fireEvent.click(remove);
    await waitFor(() => expect(screen.queryByText("Тестовый опрос")).toBeNull());
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(calls("/api/surveys/survey-1", "DELETE")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
    fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
    expect(await screen.findByRole("heading", { name: "Вход для HR" })).toBeTruthy();
    expect(calls("/api/auth/logout", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
  });

  it("показывает ошибки загрузки и позволяет повторить запрос", async () => {
    failTemplates = true;
    render(<App />);
    expect((await screen.findByRole("alert")).textContent).toContain("Ошибка шаблонов");
    expect(screen.queryByText(/Черновиков пока нет/)).toBeNull();
    failTemplates = false;
    fireEvent.click(screen.getByRole("button", { name: "Обновить" }));
    expect(await screen.findByText("Тестовый опрос")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("сохраняет введённые данные при ошибке сохранения", async () => {
    failPatch = true;
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Редактировать: Тестовый опрос" }));
    const title = await screen.findByLabelText("Название") as HTMLInputElement;
    fireEvent.change(title, { target: { value: "Новый заголовок" } });
    fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Ошибка сохранения");
    expect(title.value).toBe("Новый заголовок");
  });

  it("проверяет обе формулировки и позволяет удалить добавленный вопрос", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Редактировать: Тестовый опрос" }));
    await screen.findByRole("heading", { name: "Редактор опроса" });
    fireEvent.click(screen.getByRole("button", { name: "Добавить вопрос" }));
    fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    expect(screen.getByRole("alert").textContent).toContain("на обоих языках");
    expect(calls("/api/surveys/survey-1", "PATCH")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Удалить вопрос 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    await screen.findByRole("heading", { name: "Опросы" });
    const body = JSON.parse(String(calls("/api/surveys/survey-1", "PATCH")[0][1]?.body));
    expect(body.questions).toEqual([question]);
  });

  it("подтверждает выход из незавершённой формы и очищает её", async () => {
    vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<App />);
    await screen.findByText("Тестовый опрос");
    fireEvent.click(screen.getByRole("button", { name: "Создать опрос" }));
    fireEvent.change(screen.getByLabelText("Название"), { target: { value: "Несохранённое название" } });
    fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
    expect(calls("/api/auth/logout", "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
    await screen.findByRole("heading", { name: "Вход для HR" });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "hr@example.com" } });
    fireEvent.change(screen.getByLabelText("Пароль"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Войти" }));
    await screen.findByText("Тестовый опрос");
    fireEvent.click(screen.getByRole("button", { name: "Создать опрос" }));
    expect((screen.getByLabelText("Название") as HTMLInputElement).value).toBe("");
  });

  it("публикует сохранённую версию, показывает ссылку и закрывает сбор с CSRF", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Опубликовать" }));
    const link = await screen.findByLabelText("Ссылка для демонстрации") as HTMLInputElement;
    expect(link.value).toBe(`${window.location.origin}/s/public-test-token`);
    expect(screen.queryByRole("button", { name: "Редактировать: Тестовый опрос" })).toBeNull();
    expect(calls("/api/surveys/survey-1/publish", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
    fireEvent.click(screen.getByRole("button", { name: "Закрыть сбор" }));
    expect(await screen.findByText("Сбор закрыт")).toBeTruthy();
    expect(screen.queryByLabelText("Ссылка для демонстрации")).toBeNull();
    expect(calls("/api/surveys/survey-1/close", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
  });

  it("возвращает ко входу, когда сессия истекла во время работы", async () => {
    render(<App />);
    await screen.findByText("Тестовый опрос");
    loggedIn = false;
    fireEvent.click(screen.getByRole("button", { name: "Обновить" }));
    expect(await screen.findByRole("heading", { name: "Вход для HR" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("Сессия истекла");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "hr@example.com" } });
    fireEvent.change(screen.getByLabelText("Пароль"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Войти" }));
    expect(await screen.findByText("Тестовый опрос")).toBeTruthy();
  });

  it("не показывает незавершённый черновик после повторного входа под другой учёткой", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Редактировать: Тестовый опрос" }));
    const title = await screen.findByLabelText("Название");
    fireEvent.change(title, { target: { value: "Несохранённый частный черновик" } });
    loggedIn = false;
    fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    await screen.findByRole("heading", { name: "Вход для HR" });
    loginUserId = "other-user"; items = [];
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "other@example.test" } });
    fireEvent.change(screen.getByLabelText("Пароль"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Войти" }));
    expect(await screen.findByRole("heading", { name: "Опросы" })).toBeTruthy();
    expect(screen.queryByDisplayValue("Несохранённый частный черновик")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Редактор опроса" })).toBeNull();
  });

  it("запускает генератор только в demo-режиме с подтверждением и CSRF", async () => {
    demoMode = true; items = [{ ...survey, status: "published", public_token: "demo-token" }];
    vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<App />);
    const generate = await screen.findByRole("button", { name: "Добавить 12 демо-ответов" });
    fireEvent.click(generate);
    expect(calls("/api/surveys/survey-1/demo-responses", "POST")).toHaveLength(0);
    fireEvent.click(generate);
    expect(await screen.findByText(/Добавлено вымышленных ответов: 12/)).toBeTruthy();
    expect((generate as HTMLButtonElement).disabled).toBe(true);
    expect(calls("/api/surveys/survey-1/demo-responses", "POST")[0][1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-value" });
  });

  it("открывает отчёт закрытого опроса и возвращается к списку", async () => {
    items = [{ ...survey, status: "closed" }];
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Отчёт: Тестовый опрос" }));
    expect(await screen.findByText("Отправок формы: 0")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "← К списку" }));
    expect(await screen.findByRole("heading", { name: "Опросы" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Добавить 12 демо-ответов" })).toBeNull();
  });
});


it("при конфликте ревизии сохраняет ввод и не отправляет повторное сохранение автоматически", async () => {
  failPatch = true; patchStatus = 409;
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Редактировать: Тестовый опрос" }));
  const title = await screen.findByLabelText("Название") as HTMLInputElement;
  fireEvent.change(title, { target: { value: "Моя несохранённая версия" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить изменения" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Ваш ввод сохранён на экране");
  expect(title.value).toBe("Моя несохранённая версия");
  expect(calls("/api/surveys/survey-1", "PATCH")).toHaveLength(1);
  expect(JSON.parse(String(calls("/api/surveys/survey-1", "PATCH")[0][1]?.body)).expected_revision).toBe(1);
});

it("показывает исторический черновик для просмотра и блокирует публикацию", async () => {
  loadedSurvey = { ...survey, scenario: "retention" }; items = [loadedSurvey];
  render(<App />);
  expect((await screen.findByRole("button", { name: "Опубликовать" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Просмотр: Тестовый опрос" }));
  expect(await screen.findByText(/Исторический сценарий/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Сохранить изменения" })).toBeNull();
  expect((screen.getByLabelText("Название").closest("fieldset") as HTMLFieldSetElement).disabled).toBe(true);
});

it("показывает варианты нового черновика без подмены текстовым ответом", async () => {
  loadedSurvey = { ...survey, questions: [{ ...question, type: "single_choice", scale_min: null, scale_max: null, options: [{ id: "tools", text_ru: "Инструменты", text_kk: "Құралдар" }, { id: "support", text_ru: "Поддержка", text_kk: "Қолдау" }] }] }; items = [loadedSurvey];
  render(<App />);
  expect((await screen.findByRole("button", { name: "Опубликовать" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Просмотр: Тестовый опрос" }));
  const preview = await screen.findByRole("complementary", { name: "Предпросмотр" });
  expect(within(preview).getByText("Инструменты")).toBeTruthy();
  expect(within(preview).queryByText("Текстовый ответ")).toBeNull();
  fireEvent.click(within(preview).getByRole("button", { name: "KZ" }));
  expect(within(preview).getByText("Құралдар")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Сохранить изменения" })).toBeNull();
});
