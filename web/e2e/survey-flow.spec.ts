import { expect, test } from "@playwright/test";

test("HR publishes, employee submits, HR closes and saves an evidence-based demo report", async ({ page, browser }) => {
  const email = process.env.HR_E2E_EMAIL;
  const password = process.env.HR_E2E_PASSWORD;
  if (!email || !password) throw new Error("Provide disposable HR_E2E_EMAIL and HR_E2E_PASSWORD");
  const title = `E2E synthetic pulse ${Date.now()}`;
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(page.getByText("Демонстрационные данные · отдельная база", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Создать опрос", exact: true }).click();
  await page.getByLabel("Название", { exact: true }).fill(title);
  await page.getByRole("combobox").selectOption("pulse");
  await page.getByRole("radio", { name: /Короткий пульс/ }).check();
  await page.getByRole("button", { name: "Создать черновик", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Редактор опроса", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "← К списку", exact: true }).click();
  const card = page.getByRole("article").filter({ has: page.getByRole("heading", { name: title, exact: true }) });
  await card.getByRole("button", { name: "Опубликовать", exact: true }).click();
  await card.getByRole("link", { name: "Сбор", exact: true }).click();
  const href = await page.getByRole("link", { name: "Открыть форму", exact: true }).getAttribute("href");
  expect(href).toMatch(/^\/s\//);

  const employee = await browser.newContext({ viewport: { width: 320, height: 780 } });
  const form = await employee.newPage();
  await form.goto(new URL(href!, process.env.HR_E2E_ORIGIN).href);
  await form.getByRole("button", { name: "Начать заполнение", exact: true }).click();
  const fields = form.getByRole("group").filter({ has: form.getByRole("radio") });
  // Scope by exact published fieldset legends so nested groups cannot cause duplicate selection.
  for (const question of ["1. Я понимаю текущие приоритеты команды.", "2. Когда возникает трудность, я могу получить необходимую помощь.", "3. У меня достаточно времени, чтобы качественно выполнять работу."]) {
    await form.getByRole("group", { name: question, exact: true }).getByRole("radio", { name: "4", exact: true }).check();
  }
  await expect(fields).not.toHaveCount(0);
  await form.getByRole("textbox").fill("Вымышленный пример для автоматической проверки.");
  await form.getByRole("button", { name: "KZ", exact: true }).click();
  await form.getByRole("checkbox", { name: "Демонстрация үшін тек ойдан шығарылған деректерді қолданамын", exact: true }).check();
  await expect(form.locator("html")).toBeVisible();
  expect(await form.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await form.getByRole("button", { name: "Жауапты жіберу", exact: true }).click();
  await expect(form.getByRole("heading", { name: "Жауап жіберілді", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Добавить 12 демо-ответов", exact: true }).click();
  await expect(page.getByText(/Добавлено вымышленных ответов: 12/)).toBeVisible();
  await page.getByRole("button", { name: "Закрыть сбор", exact: true }).click();
  await page.getByRole("link", { name: "Открыть отчёт", exact: true }).click();
  await expect(page.getByText("Отправок формы: 13", { exact: true })).toBeVisible();
  await expect(page.getByRole("progressbar").first()).toBeVisible();
  await page.getByRole("link", { name: "Создать действие", exact: true }).click();
  await page.getByRole("textbox", { name: "Описание действия", exact: true }).fill("Проверить вымышленный процесс команды");
  await page.getByLabel("Ответственный", { exact: true }).fill("Demo HR");
  await page.getByLabel("Срок", { exact: true }).fill("2026-12-15");
  await page.getByRole("button", { name: "Сохранить действие", exact: true }).click();
  await expect(page).toHaveURL(/\/actions\/[a-f0-9-]+$/);
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Описание действия", exact: true })).toHaveValue("Проверить вымышленный процесс команды");
  await expect(page.getByLabel("Срок", { exact: true })).toHaveValue("2026-12-15");
  await page.getByRole("link", { name: "Открыть источник →", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Проверить вымышленный процесс команды", exact: true })).toBeVisible();
  await form.reload();
  await expect(form.getByRole("alert")).toHaveText("Сбор ответов закрыт.");
  await employee.close();
  await page.screenshot({ path: "../artifacts/delivery-report.png", fullPage: true });
});
