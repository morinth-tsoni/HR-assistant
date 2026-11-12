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
const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
  const status = init?.method === "POST" ? postStatus : getStatus;
  return { ok: status < 400, status, json: async () => init?.method === "POST" ? { status: "accepted" } : survey } as Response;
});

beforeEach(() => {
  window.history.replaceState({}, "", "/s/test-token");
  getStatus = 200; postStatus = 201;
  fetchMock.mockClear(); vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState({}, "", "/"); });

it("открывает публичную форму без HR-сессии и сохраняет ответы при переключении RU/KZ", async () => {
  render(<App />);
  await screen.findByText(survey.title);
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
