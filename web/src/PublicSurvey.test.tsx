import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import App from "./App";

const survey = {
  title: "Тестовая демонстрация", objective: "Вымышленная команда", collection_mode: "synthetic",
  questions: [
    { id: "scale", type: "scale", text_ru: "Оцените поддержку", text_kk: "Қолдауды бағалаңыз", required: true, scale_min: 0, scale_max: 2 },
    { id: "text", type: "text", text_ru: "Что улучшить?", text_kk: "Нені жақсарту керек?", required: false, scale_min: null, scale_max: null },
  ],
};

let getStatus: number;
let postStatus: number;
let personalMode: boolean;
let detail: string;
let heldPost: Promise<void> | null;
const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
  if (init?.method === "POST" && heldPost) await heldPost;
  const status = init?.method === "POST" ? postStatus : getStatus;
  const data = personalMode ? { ...survey, person_name: "Вымышленный участник", participation: { kind: "personal", notice_ru: "Ответ хранится отдельно от приглашения", notice_kk: "Жауап барлық HR маманына қолжетімді" } } : survey;
  return { ok: status < 400, status, json: async () => status >= 400 ? { detail } : init?.method === "POST" ? { status: "accepted" } : data } as Response;
});

beforeEach(() => {
  window.history.replaceState({}, "", "/s/test-token");
  getStatus = 200; postStatus = 201; personalMode = false; detail = "Unavailable"; heldPost = null;
  fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState({}, "", "/"); });

it("открывает публичную форму без HR-сессии и сохраняет ответы при переключении RU/KZ", async () => {
  render(<App />);
  await screen.findByText(survey.title);
  fireEvent.click(screen.getByRole("button", { name: "Начать заполнение" }));
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0][0]).toBe("/api/public/surveys/test-token");
  expect(fetchMock.mock.calls[0][1]?.credentials).toBe("omit");
  const scale = screen.getByRole("group", { name: "1. Оцените поддержку" });
  fireEvent.click(within(scale).getByRole("radio", { name: "0" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Что улучшить?" }), { target: { value: "Вымышленный ответ" } });
  fireEvent.click(screen.getByRole("button", { name: "KZ" }));
  expect((screen.getByRole("radio", { name: "0" }) as HTMLInputElement).checked).toBe(true);
  expect((screen.getByRole("textbox", { name: "Нені жақсарту керек?" }) as HTMLTextAreaElement).value).toBe("Вымышленный ответ");
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Жауапты жіберу" }));
  expect(await screen.findByRole("heading", { name: "Жауап жіберілді" })).toBeTruthy();
  const options = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")![1]!;
  expect(JSON.parse(String(options.body))).toEqual({ language: "kk", answers: { scale: 0, text: "Вымышленный ответ" }, synthetic_acknowledged: true });
  expect(options.credentials).toBe("omit");
});

it("проверяет обязательный ответ и подтверждение синтетических данных до отправки", async () => {
  render(<App />);
  await screen.findByText(survey.title);
  fireEvent.click(screen.getByRole("button", { name: "Начать заполнение" }));
  fireEvent.click(screen.getByRole("button", { name: "Отправить ответ" }));
  expect(screen.getByRole("alert").textContent).toContain("обязательные");
  fireEvent.click(screen.getByRole("radio", { name: "1" }));
  fireEvent.click(screen.getByRole("button", { name: "Отправить ответ" }));
  expect(screen.getByRole("alert").textContent).toContain("Подтвердите");
  expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
});

it.each([[404, "не найден"], [410, "закрыт"], [503, "выключен"]])("показывает недоступную форму при %s", async (status, message) => {
  getStatus = status;
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain(message);
  expect(screen.queryByRole("button", { name: "Отправить ответ" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "KZ" }));
  expect(screen.getByRole("alert").textContent).not.toContain(message);
});

it("обрабатывает закрытие после загрузки формы и сохраняет ввод при ошибке сервера", async () => {
  postStatus = 500;
  render(<App />);
  await screen.findByText(survey.title);
  fireEvent.click(screen.getByRole("button", { name: "Начать заполнение" }));
  fireEvent.click(screen.getByRole("radio", { name: "2" }));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Тестовый ответ" } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Отправить ответ" }));
  expect((await screen.findByRole("alert")).textContent).toContain("не принят");
  expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("Тестовый ответ");
  postStatus = 410;
  await waitFor(() => expect((screen.getByRole("button", { name: "Отправить ответ" }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Отправить ответ" }));
  expect((await screen.findByRole("alert")).textContent).toContain("закрыт");
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("до старта объясняет именной режим, не загружает HR-сессию и не отправляет cookie", async () => {
  personalMode = true; window.history.replaceState({}, "", "/i/personal-token");
  render(<App />);
  expect(await screen.findByText("Сотрудник: Вымышленный участник")).toBeTruthy();
  expect(screen.getByText("Ответ хранится отдельно от приглашения")).toBeTruthy();
  expect(screen.queryByRole("radio")).toBeNull();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0][0]).toBe("/api/public/invitations/personal-token");
  expect(fetchMock.mock.calls[0][1]?.credentials).toBe("omit");
});

it.each([[409, "invitation_used", "уже отправлен"], [410, "invitation_expired", "истёк"], [410, "invitation_revoked", "отозвал"]])("объясняет состояние персональной ссылки %s/%s на обоих языках", async (status, code, message) => {
  personalMode = true; getStatus = status; detail = code; window.history.replaceState({}, "", "/i/personal-token");
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain(message);
  fireEvent.click(screen.getByRole("button", { name: "KZ" }));
  expect(screen.getByRole("alert").textContent).not.toContain(message);
  expect(screen.queryByRole("button", { name: "Толтыруды бастау" })).toBeNull();
});

it("повторный клик не создаёт второй запрос, а ошибка фокусирует первый пропущенный вопрос", async () => {
  let release!: () => void; heldPost = new Promise<void>((resolve) => { release = resolve; });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Начать заполнение" }));
  const send = screen.getByRole("button", { name: "Отправить ответ" });
  fireEvent.click(send);
  expect(document.activeElement).toBe(screen.getByRole("group", { name: "1. Оцените поддержку" }));
  fireEvent.click(screen.getByRole("radio", { name: "0" })); fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(send); fireEvent.click(send);
  expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  release();
  expect(await screen.findByRole("heading", { name: "Ответ отправлен" })).toBeTruthy();
});
