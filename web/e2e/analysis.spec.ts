import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("four-type live metrics, sourced manual versions, conflict, uncertain save and UTC period", async ({ page, browser }) => {
  page.on("dialog", (dialog) => dialog.accept()); const errors: string[] = []; page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(process.env.HR_E2E_EMAIL!);
  await page.getByLabel("Пароль", { exact: true }).fill(process.env.HR_E2E_PASSWORD!);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Общая картина", exact: true })).toBeVisible();
  const csrf = (await (await page.request.get("/api/auth/me")).json()).csrf_token;
  const headers = { Origin: process.env.HR_E2E_ORIGIN!, "X-CSRF-Token": csrf };
  const options = [{ id: "a", text_ru: "Доступы", text_kk: "Қолжетімділік" }, { id: "b", text_ru: "Поддержка", text_kk: "Қолдау" }];
  const questions = [
    { id: "score", type: "scale", text_ru: "Оценка", text_kk: "Баға", scale_min: 0, scale_max: 5 },
    { id: "one", type: "single_choice", text_ru: "Главная причина", text_kk: "Негізгі себеп", options },
    { id: "many", type: "multiple_choice", text_ru: "Все причины", text_kk: "Барлық себептер", options },
    { id: "comment", type: "text", text_ru: "Комментарий", text_kk: "Пікір" },
  ];
  const created = await page.request.post("/api/surveys", { headers, data: { title: "Вымышленный контрольный разбор", scenario: "pulse", questions } }); expect(created.status()).toBe(201);
  const survey = await created.json(), base = `/api/surveys/${survey.id}`;
  const published = await page.request.post(base + "/publish", { headers, data: { expected_revision: 1 } }); expect(published.status()).toBe(200);
  const employee = await browser.newContext();
  for (let i = 0; i < 5; i++) {
    const sent = await employee.request.post(new URL(`/api/public/surveys/${(await published.json()).public_token}/responses`, process.env.HR_E2E_ORIGIN).href, { headers: { Origin: process.env.HR_E2E_ORIGIN! }, data: { language: i % 2 ? "kk" : "ru", synthetic_acknowledged: true, answers: { score: i, one: i < 3 ? "a" : "b", many: i < 3 ? ["a", "b"] : ["a"], comment: `Вымышленный комментарий ${i + 1}` } } });
    expect(sent.status()).toBe(201);
  }
  await employee.close();
  await page.goto(`/surveys/${survey.id}/results`);
  await expect(page.getByText("Отправок формы: 5", { exact: true })).toBeVisible();
  await expect(page.getByText("Среднее: 2 · Шкала 0–5", { exact: true })).toBeVisible();
  await expect(page.getByText(/Сбор идёт/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Сохранить версию разбора", exact: true })).toHaveCount(0);
  const many = page.getByRole("heading", { name: "3. Все причины", exact: true }).locator("..");
  await expect(many.getByRole("cell", { name: "100%", exact: true })).toBeVisible();
  await expect(many.getByRole("cell", { name: "60%", exact: true })).toBeVisible();
  await expect(many.getByText(/Отметок: 8/)).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../artifacts/stage-5/live-metrics-desktop.png", fullPage: true });
  expect((await page.request.post(base + "/close", { headers })).status()).toBe(200);
  await page.reload();
  await page.getByRole("textbox", { name: "Ручная сводка", exact: true }).fill("Мои наблюдения о вымышленных препятствиях");
  await page.getByRole("button", { name: "Добавить тему", exact: true }).click();
  await page.getByLabel("Название темы 1", { exact: true }).fill("Вымышленные доступы");
  await page.getByLabel("Наблюдение HR 1", { exact: true }).fill("Нужно отдельно проверить основание.");
  await page.getByText("Основания: 0", { exact: true }).click();
  await page.locator(".source-picker label").filter({ hasText: "Вымышленный комментарий 1" }).getByRole("checkbox").check();
  const basis = await (await page.request.get(base + "/analysis")).json();
  const peer = await page.request.post(base + "/analysis/versions", { headers, data: { request_id: randomUUID(), expected_revision: 0, fingerprint: basis.fingerprint, summary: "Вариант коллеги", themes: [] } }); expect(peer.status()).toBe(201);
  await page.getByRole("button", { name: "Сохранить версию разбора", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Разбор изменился");
  await expect(page.getByRole("textbox", { name: "Ручная сводка", exact: true })).toHaveValue("Мои наблюдения о вымышленных препятствиях");
  await expect(page.getByText("Вариант коллеги", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Сохранить мои правки поверх этой версии", exact: true }).click();
  await page.getByRole("button", { name: "Сохранить версию разбора", exact: true }).click();
  await expect(page.getByText("Версия разбора сохранена.", { exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "Ручная сводка", exact: true }).fill("Сохранено без полученного подтверждения");
  let uncertainPosts = 0;
  await page.route(`**${base}/analysis/versions`, async (route) => { if (route.request().method() === "POST" && uncertainPosts++ === 0) { await route.fetch(); await route.abort("failed"); } else await route.continue(); });
  await page.getByRole("button", { name: "Сохранить версию разбора", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Сохранение не подтверждено");
  await page.getByRole("button", { name: "Сохранить версию разбора", exact: true }).click();
  await expect(page.getByText("Версия разбора сохранена.", { exact: true })).toBeVisible();
  await page.unroute(`**${base}/analysis/versions`);
  expect((await (await page.request.get(base + "/analysis/versions")).json()).length).toBe(3);
  await page.getByRole("combobox", { name: "Версии ручного разбора", exact: true }).selectOption("2");
  await expect(page.getByText("Мои наблюдения о вымышленных препятствиях", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/version=2/);
  await page.reload();
  await expect(page.getByText("Вымышленные доступы", { exact: true })).toBeVisible();
  await expect(page.getByText(/Оснований: 1 · Комментариев: 1 · Отправок: 1/)).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../artifacts/stage-5/manual-version-desktop.png", fullPage: true });
  const stored = await (await page.request.get(base + "/analysis/versions/1")).json(); expect(stored.summary).toBe("Вариант коллеги"); expect(stored.snapshot.total_responses).toBe(5);
  await page.getByRole("combobox", { name: "Версии ручного разбора", exact: true }).selectOption("0");
  await page.getByLabel("Отправлены по", { exact: true }).fill("2000-01-01");
  await page.getByRole("button", { name: "Применить период", exact: true }).click();
  await expect(page.getByText("Отправок формы: 0", { exact: true })).toBeVisible();
  await expect(page.getByText(/Среднее:/)).toHaveCount(0);
  await page.getByRole("button", { name: "Весь сбор", exact: true }).click();
  await expect(page.getByText("Отправок формы: 5", { exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByText("Отправок формы: 0", { exact: true })).toBeVisible();
  await page.goForward();
  await expect(page.getByText("Отправок формы: 5", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 780 });
  await page.getByRole("button", { name: "KZ", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Көрсеткіштер мен талдау", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../artifacts/stage-5/results-mobile-kk.png", fullPage: true });
  expect(errors).toEqual([]);
});
