import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import Report from "./Report";
import type { ActionPlan, Auth, SurveyReport } from "./api";

const auth: Auth = { user: { id: "hr", email: "demo@example.test", is_admin: false }, csrf_token: "csrf-test", demo_mode: true };
const base: SurveyReport = {
  survey_id: "survey", title: "Демонстрация", total_responses: 5, status: "ready", minimum_group_size: 5, demo_mode: true,
  questions: [{ question: { id: "scale", type: "scale", text_ru: "Оценка", text_kk: "Баға", required: true, scale_min: 0, scale_max: 2 }, valid_count: 5, missing_count: 0, invalid_count: 0, status: "ready", mean: 0, distribution: [{ value: 0, count: 5, percent: 100 }, { value: 1, count: 0, percent: 0 }, { value: 2, count: 0, percent: 0 }] }],
  comments: [{ response_id: "response", question_id: "text", text: "Вымышленный комментарий", language: "ru", category: null }], themes: [],
  actions: { items: [], revision: 0, updated_at: null },
};
let report: SurveyReport;
let saveStatus: number;
const unauthorized = vi.fn();
const back = vi.fn();
const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const path = String(input);
  let status = 200;
  let result: unknown = structuredClone(report);
  if (path.endsWith("/actions")) {
    status = saveStatus;
    const body = JSON.parse(String(init?.body));
    if (status === 200) {
      report.actions = { items: body.items, revision: report.actions.revision + 1, updated_at: "2026-11-12T10:00:00Z" } as ActionPlan;
      result = report.actions;
    } else result = { detail: "Save failed" };
  } else if (path.endsWith("/category")) {
    const category = JSON.parse(String(init?.body)).category;
    report.comments[0].category = category;
    result = { category };
  }
  return { ok: status < 400, status, json: async () => structuredClone(result) } as Response;
});

beforeEach(() => {
  report = structuredClone(base); saveStatus = 200;
  fetchMock.mockClear(); unauthorized.mockClear(); back.mockClear(); vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function show() { render(<Report surveyId="survey" auth={auth} onBack={back} onUnauthorized={unauthorized} />); }

it("показывает фактический ноль, распределение и ограничения без вымышленных выводов", async () => {
  show();
  expect(await screen.findByText("Среднее: 0 · Шкала 0–2")).toBeTruthy();
  expect(screen.getByText("Отправок формы: 5")).toBeTruthy();
  expect(screen.getByText("Демонстрационные данные")).toBeTruthy();
  expect(screen.getByRole("progressbar", { name: "Оценка 0: 5" })).toBeTruthy();
  expect(screen.getByText(/размер приглашённой группы неизвестен/)).toBeTruthy();
});

it.each(["empty", "insufficient_data"] as const)("не показывает среднее и распределение для %s", async (status) => {
  report.status = status; report.total_responses = status === "empty" ? 0 : 2;
  report.questions[0] = { ...report.questions[0], status, valid_count: report.total_responses, mean: null, distribution: null };
  show();
  await screen.findByText(`Отправок формы: ${report.total_responses}`);
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(screen.queryByText(/Среднее:/)).toBeNull();
});

it("сохраняет план с ответственным, сроком и статусом и восстанавливает после обновления", async () => {
  show();
  await screen.findByText("Отправок формы: 5");
  fireEvent.click(screen.getByRole("button", { name: "Добавить действие" }));
  fireEvent.change(screen.getByLabelText("Описание действия 1"), { target: { value: "Проверить вымышленный процесс" } });
  fireEvent.change(screen.getByLabelText("Ответственный 1"), { target: { value: "Demo HR" } });
  fireEvent.change(screen.getByLabelText("Срок 1"), { target: { value: "2026-12-01" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Выполнено: действие 1" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить план действий" }));
  await screen.findByText("План действий сохранён.");
  const save = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/actions"))![1]!;
  expect(save.method).toBe("PUT");
  expect(save.headers).toMatchObject({ "X-CSRF-Token": "csrf-test" });
  expect(JSON.parse(String(save.body))).toMatchObject({ expected_revision: 0, items: [{ description: "Проверить вымышленный процесс", owner: "Demo HR", due_date: "2026-12-01", completed: true }] });
  fireEvent.click(screen.getByRole("button", { name: "Обновить отчёт" }));
  await waitFor(() => expect((screen.getByLabelText("Описание действия 1") as HTMLTextAreaElement).value).toBe("Проверить вымышленный процесс"));
});

it("сохраняет ввод при ошибке и конфликте ревизий, проверяет описание", async () => {
  show();
  await screen.findByText("Отправок формы: 5");
  fireEvent.click(screen.getByRole("button", { name: "Добавить действие" }));
  fireEvent.click(screen.getByRole("button", { name: "Сохранить план действий" }));
  expect(screen.getByRole("alert").textContent).toContain("Опишите каждое действие");
  fireEvent.change(screen.getByLabelText("Описание действия 1"), { target: { value: "Введённое действие" } });
  saveStatus = 500;
  fireEvent.click(screen.getByRole("button", { name: "Сохранить план действий" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Save failed"));
  expect((screen.getByLabelText("Описание действия 1") as HTMLTextAreaElement).value).toBe("Введённое действие");
  saveStatus = 409;
  fireEvent.click(screen.getByRole("button", { name: "Сохранить план действий" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Данные изменились"));
  expect((screen.getByLabelText("Описание действия 1") as HTMLTextAreaElement).value).toBe("Введённое действие");
});

it("назначает тему вручную, считая комментарии и сохраняя несохранённый план", async () => {
  show();
  await screen.findByText("Вымышленный комментарий");
  fireEvent.click(screen.getByRole("button", { name: "Добавить действие" }));
  fireEvent.change(screen.getByLabelText("Описание действия 1"), { target: { value: "Черновик плана" } });
  fireEvent.change(screen.getByLabelText("Тема комментария 1"), { target: { value: "Процессы" } });
  fireEvent.click(screen.getByRole("button", { name: "Сохранить тему комментария 1" }));
  expect(await screen.findByText("Процессы — комментариев: 1")).toBeTruthy();
  expect((screen.getByLabelText("Описание действия 1") as HTMLTextAreaElement).value).toBe("Черновик плана");
  expect(fetchMock.mock.calls.find(([url]) => String(url).endsWith("/category"))![1]?.headers).toMatchObject({ "X-CSRF-Token": "csrf-test" });
});

it("скрывает комментарии и тематизацию вне demo-режима", async () => {
  report.demo_mode = false; report.comments = [];
  show();
  await screen.findByText("Отправок формы: 5");
  expect(screen.queryByText("Вымышленные комментарии")).toBeNull();
  expect(screen.queryByText("Демонстрационные данные")).toBeNull();
});

it("подтверждает уход с несохранённым планом", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(false);
  show();
  await screen.findByText("Отправок формы: 5");
  fireEvent.click(screen.getByRole("button", { name: "Добавить действие" }));
  fireEvent.click(screen.getByRole("button", { name: "← К списку" }));
  expect(back).not.toHaveBeenCalled();
});
