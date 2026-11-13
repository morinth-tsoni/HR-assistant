"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createRequire } = require("node:module");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname, "..");
const requireWeb = createRequire(path.join(root, "web/package.json"));
const { chromium, expect } = requireWeb("@playwright/test");
const output = path.join(root, "artifacts/prototype");
const url = pathToFileURL(path.join(root, "docs/prototype/index.html")).href;

async function create(page, scenario) {
  await page.goto(url);
  await page.getByText("Проверка состояний макета", { exact: true }).click();
  await page.getByRole("button", { name: "Показать пустое пространство", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Начните с задачи, которую хотите разобрать" })).toBeVisible();
  await page.getByRole("link", { name: "Создать первый опрос", exact: true }).click();
  await page.getByLabel("Направление", { exact: true }).selectOption(scenario);
  await page.getByLabel("Название опроса", { exact: true }).fill(`Проверка пути: ${scenario}`);
  await page.getByRole("button", { name: "Перейти к вопросам →", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Подготовьте вопросы" })).toBeVisible();
}

async function verifySaveFailure(page) {
  const wording = page.getByLabel("Формулировка · русский", { exact: true }).first();
  await page.locator("#save-mode").selectOption("error");
  await wording.fill("Проверенная формулировка о понятности задач");
  await expect(page.getByRole("status")).toHaveText("Не удалось сохранить");
  await expect(wording).toHaveValue("Проверенная формулировка о понятности задач");
  await expect(page.getByRole("button", { name: "К предпросмотру →", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Повторить сохранение", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Сохранено");
  await page.locator("#save-mode").selectOption("conflict");
  await wording.fill("Локальная формулировка после правок коллеги");
  await expect(page.getByRole("status")).toHaveText("Есть изменения коллеги");
  await page.getByRole("button", { name: "Сверить версии", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ваши правки", exact: true })).toBeVisible();
  await expect(wording).toHaveValue("Локальная формулировка после правок коллеги");
  await page.getByRole("button", { name: "Сохранить после сверки", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Сохранено");
}

async function publish(page) {
  await page.getByRole("button", { name: "К предпросмотру →", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Проверьте форму перед запуском" })).toBeVisible();
  await expect(page.locator("fieldset")).toHaveCount(4);
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Подготовьте вопросы" })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole("heading", { name: "Проверьте форму перед запуском" })).toBeVisible();
  await page.getByRole("button", { name: "Подтвердить публикацию", exact: true }).click();
  await expect(page.getByText("Опрос опубликован. Вопросы и условия участия зафиксированы.", { exact: true })).toBeVisible();
}

async function respond(page, scenario) {
  await page.getByRole("link", { name: "Открыть форму сотрудника", exact: true }).click();
  await expect(page.getByText(scenario === "pulse" ? /Имя не запрашивается/ : /Ответ связан с вашим именем/)).toBeVisible();
  await page.getByRole("link", { name: "Перейти к вопросам", exact: true }).click();
  const groups = page.locator("fieldset");
  await groups.nth(0).getByRole("radio", { name: "3", exact: true }).check();
  await groups.nth(1).getByRole("radio", { name: "Да", exact: true }).check();
  await groups.nth(2).getByRole("checkbox").first().check();
  await groups.nth(3).getByRole("textbox").fill("Вымышленный ответ: нужна понятная инструкция.");
  await page.getByRole("button", { name: "ҚАЗ", exact: true }).click();
  await expect(groups.nth(0).getByRole("radio", { name: "3", exact: true })).toBeChecked();
  await expect(groups.nth(1).getByRole("radio", { name: "Иә", exact: true })).toBeChecked();
  await expect(groups.nth(2).getByRole("checkbox").first()).toBeChecked();
  await expect(groups.nth(3).getByRole("textbox")).toHaveValue("Вымышленный ответ: нужна понятная инструкция.");
  await page.setViewportSize({ width: 320, height: 900 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, "mobile form overflows");
  await page.screenshot({ path: path.join(output, `employee-${scenario}.png`), fullPage: true });
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await page.getByRole("button", { name: "Отправить ответ", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(/подтвердите/i);
  await expect(groups.nth(3).getByRole("textbox")).toHaveValue("Вымышленный ответ: нужна понятная инструкция.");
  await expect(page.locator("#synthetic-check")).toBeFocused();
  await page.locator("#synthetic-check").press("Space");
  await expect(page.getByLabel("Подтверждаю, что использую вымышленные данные", { exact: true })).toBeChecked();
  await page.getByRole("button", { name: "Отправить ответ", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ответ принят", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Посмотреть результат как HR", exact: true }).click();
  await page.setViewportSize({ width: 1280, height: 1000 });
}

async function earlyAction(page) {
  await page.getByRole("button", { name: "Открыть ответ", exact: true }).click();
  await page.getByRole("button", { name: "Создать действие", exact: true }).click();
  await expect(page.getByText("Конкретный именной ответ", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Открыть источник →", exact: true }).click();
  await page.getByRole("link", { name: "К опросу", exact: true }).click();
  await expect(page.getByText("Сбор ответов", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Проверить использованное приглашение", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ответ уже получен", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Вернуться к HR", exact: true }).click();
}

async function finish(page, scenario) {
  await page.getByRole("button", { name: "Закрыть сбор и перейти к результатам", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Показатели и основания", exact: true })).toBeVisible();
  await expect(page.getByText("Ответов: 1 · пропусков: 0", { exact: true })).toHaveCount(3);
  await page.getByLabel("Сводка HR", { exact: true }).fill("Проверенная HR версия на основе ответа");
  await page.getByRole("button", { name: "Сохранить мою сводку", exact: true }).click();
  await page.getByRole("button", { name: "Показать пример разбора", exact: true }).click();
  await expect(page.getByLabel("Сводка HR", { exact: true })).toHaveValue("Проверенная HR версия на основе ответа");
  await page.screenshot({ path: path.join(output, `report-${scenario}.png`), fullPage: true });
  await page.getByRole("button", { name: "Создать действие", exact: true }).click();
  await page.getByLabel("Статус выполнения", { exact: true }).selectOption("done");
  await page.getByLabel("Наблюдаемый эффект", { exact: true }).fill("Пока не оценён; вернуться после следующего опроса.");
  await page.getByRole("button", { name: "Сохранить результат", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Результат сохранён");
  await page.getByRole("navigation", { name: "Основные разделы" }).getByRole("link", { name: "Действия", exact: true }).click();
  await expect(page.locator(".list-item")).toHaveCount(scenario === "pulse" ? 1 : 2);
  await page.evaluate(() => { location.hash = "/employee"; });
  await expect(page.getByRole("heading", { name: "Сбор ответов закрыт", exact: true })).toBeVisible();
}

(async () => {
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const result = { status: "running", scenarios: [], errors: [] };
  let page;
  try {
    for (const scenario of ["onboarding", "pulse", "exit"]) {
      page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
      page.setDefaultTimeout(7000);
      page.on("pageerror", (error) => result.errors.push(error.message));
      page.on("request", (request) => { if (/^https?:/.test(request.url())) result.errors.push(`Unexpected network request: ${new URL(request.url()).origin}`); });
      await create(page, scenario);
      if (scenario === "onboarding") await verifySaveFailure(page);
      await publish(page);
      await respond(page, scenario);
      if (scenario !== "pulse") await earlyAction(page);
      await finish(page, scenario);
      result.scenarios.push(scenario);
      await page.close();
    }
    page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
    await create(page, "pulse"); await publish(page);
    await page.getByRole("button", { name: "Закрыть сбор и перейти к результатам", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Ответов пока нет", exact: true })).toBeVisible();
    assert.equal(result.errors.length, 0, result.errors.join("\n"));
    result.status = "passed";
    console.log(JSON.stringify(result));
  } catch (error) {
    result.status = "failed"; result.errors.push(error.message);
    if (page && !page.isClosed()) await page.screenshot({ path: path.join(output, "failure.png"), fullPage: true }).catch(() => {});
    console.error(error); process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(output, "result.json"), JSON.stringify(result, null, 2));
    await browser.close();
  }
})();
