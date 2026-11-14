import { expect, test } from "@playwright/test";

test("four types, stable IDs, autosave, preview, conflict and lost acknowledgement", async ({ page }) => {
  const errors: string[] = [], responsePosts: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => { if (request.method() === "POST" && request.url().includes("/responses")) responsePosts.push(request.url()); });
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/surveys/new?scenario=onboarding");
  await page.getByLabel("Email", { exact: true }).fill(process.env.HR_E2E_EMAIL!);
  await page.getByLabel("Пароль", { exact: true }).fill(process.env.HR_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByLabel("Название", { exact: true }).fill("Вымышленная адаптация · подготовка");
  await page.getByRole("radio", { name: /Первая неделя/ }).check();
  await page.getByRole("button", { name: "Создать черновик", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Редактор опроса", exact: true })).toBeVisible();
  const id = new URL(page.url()).pathname.split("/")[2], endpoint = `/api/surveys/${id}`;
  const read = async () => (await page.request.get(endpoint)).json();
  const csrf = (await (await page.request.get("/api/auth/me")).json()).csrf_token;
  const headers = { Origin: process.env.HR_E2E_ORIGIN!, "X-CSRF-Token": csrf };
  const original = await read();
  expect(new Set(original.questions.map((question: { type: string }) => question.type)).size).toBe(4);
  await page.getByLabel("Название", { exact: true }).fill("Вымышленная адаптация · сохранена");
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible();
  expect((await read()).title).toBe("Вымышленная адаптация · сохранена");
  await page.getByRole("button", { name: "Вопрос 1: Ниже", exact: true }).click();
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible();
  let current = await read(); expect(current.questions[1].id).toBe(original.questions[0].id);
  const choice = page.getByRole("group", { name: "Вопрос 2", exact: true });
  await choice.getByRole("button", { name: "Вариант 1: Ниже", exact: true }).click();
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible();
  current = await read(); expect(current.questions[1].options[1].id).toBe(original.questions[0].options[0].id);
  await choice.getByLabel("Вариант на русском", { exact: true }).first().fill("Частично — вымышленный пример");
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible();
  await page.reload(); await expect(page.getByLabel("Название", { exact: true })).toHaveValue("Вымышленная адаптация · сохранена");
  await expect(page.getByRole("group", { name: "Вопрос 2", exact: true }).getByLabel("Вариант на русском", { exact: true }).first()).toHaveValue("Частично — вымышленный пример");

  await page.getByRole("button", { name: "Предпросмотр", exact: true }).click();
  const preview = page.getByRole("complementary", { name: "Предпросмотр", exact: true });
  await preview.getByRole("button", { name: "Проверить заполнение", exact: true }).click();
  await expect(preview.getByRole("alert")).toBeVisible();
  await preview.getByRole("radio", { name: "4", exact: true }).check();
  await preview.getByRole("radio", { name: "Частично — вымышленный пример", exact: true }).check();
  await preview.getByRole("checkbox", { name: "Доступы и инструменты", exact: true }).check();
  await preview.getByRole("textbox").fill("Вымышленный пробный ответ");
  await preview.getByRole("button", { name: "KZ", exact: true }).click();
  await expect(preview.getByRole("textbox")).toHaveValue("Вымышленный пробный ответ");
  await preview.getByRole("button", { name: "Проверить заполнение", exact: true }).click();
  await expect(preview.getByRole("status")).toContainText("ответ не отправлен");
  expect(responsePosts).toEqual([]);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../artifacts/stage-3/preview-desktop.png", fullPage: true });
  await page.getByRole("button", { name: "К вопросам", exact: true }).click();

  let release!: () => void, announce!: () => void, intercepted = false;
  const heldPatch = new Promise<void>((resolve) => { release = resolve; });
  const started = new Promise<void>((resolve) => { announce = resolve; });
  await page.route(`**${endpoint}`, async (route) => {
    if (route.request().method() === "PATCH" && !intercepted) { intercepted = true; announce(); await heldPatch; }
    await route.continue();
  });
  current = await read();
  await page.getByLabel("Название", { exact: true }).fill("Моя версия после сверки");
  await started;
  const peer = await page.request.patch(endpoint, { headers, data: { expected_revision: current.revision, title: "Версия коллеги" } }); expect(peer.status()).toBe(200);
  release();
  await expect(page.getByRole("heading", { name: "Опрос изменился: нужна сверка версий", exact: true })).toBeVisible();
  await expect(page.getByLabel("Название", { exact: true })).toHaveValue("Моя версия после сверки");
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../artifacts/stage-3/conflict-desktop.png", fullPage: true });
  await page.getByRole("button", { name: "Сохранить мою версию", exact: true }).click();
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible(); expect((await read()).title).toBe("Моя версия после сверки");
  await page.unroute(`**${endpoint}`);

  let patches = 0;
  await page.route(`**${endpoint}`, async (route) => {
    if (route.request().method() === "PATCH") { patches++; await route.fetch(); await route.abort("failed"); }
    else await route.continue();
  });
  await page.getByLabel("Название", { exact: true }).fill("Сохранено без полученного подтверждения");
  await expect(page.getByRole("alert")).toContainText("Не удалось подтвердить сохранение");
  const acknowledged = await read();
  await page.getByRole("button", { name: "Попробовать снова", exact: true }).click();
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible(); expect(patches).toBe(1); expect((await read()).revision).toBe(acknowledged.revision);
  await page.unroute(`**${endpoint}`);
  await page.getByLabel("Название", { exact: true }).fill("Сохранить перед переходом");
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("link", { name: "Состояние команды", exact: true }).click();
  await page.getByRole("button", { name: "Сохранить и перейти", exact: true }).click();
  await expect(page).toHaveURL(/\/team$/); expect((await read()).title).toBe("Сохранить перед переходом");
  await page.goto(`/surveys/${id}/questions`); await expect(page.getByRole("heading", { name: "Редактор опроса", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 780 }); await page.getByRole("button", { name: "KZ", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Сауалнаманы өңдеу", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../artifacts/stage-3/editor-mobile-kk.png", fullPage: true });
  expect(errors).toEqual([]);
});
