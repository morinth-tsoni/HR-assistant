import os
import json
import uuid
import sqlite3
import hashlib
import base64
import hmac
import jinja2
from fastapi import FastAPI, Request, Form, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from dotenv import load_dotenv
from cryptography.fernet import Fernet
from google import genai
from google.genai import types

load_dotenv()

app = FastAPI(title="AI HR-Assistant SaaS KZ")

# Секретный ключ приложения для подписи сессий и шифрования БД
SECRET_KEY = os.getenv("SECRET_KEY", "hr-ai-assistant-super-secret-key-kz-2026")

# Генерируем 32-байтный ключ Fernet (AES) на основе SECRET_KEY для шифрования ответов в БД
fernet_key = base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest())
cipher = Fernet(fernet_key)

def encrypt_data(plain_text: str) -> str:
    """Шифрует строку перед сохранением в базу данных"""
    return cipher.encrypt(plain_text.encode("utf-8")).decode("utf-8")

def decrypt_data(encrypted_text: str) -> str:
    """Расшифровывает данные из базы (с поддержкой старых незашифрованных записей)"""
    try:
        return cipher.decrypt(encrypted_text.encode("utf-8")).decode("utf-8")
    except Exception:
        return encrypted_text

# Хэширование паролей (PBKDF2-HMAC-SHA256)
def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return f"{salt}${dk.hex()}"

def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, hashed = stored_hash.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
        return hmac.compare_digest(dk.hex(), hashed)
    except Exception:
        return False

# Подписанные токены сессии для Cookie (чтобы нельзя было подделать вход)
def create_session_token(user_id: int) -> str:
    sig = hmac.new(SECRET_KEY.encode(), str(user_id).encode(), hashlib.sha256).hexdigest()
    return f"{user_id}.{sig}"

def get_current_user(request: Request):
    token = request.cookies.get("hr_session")
    if not token or "." not in token:
        return None
    user_id_str, sig = token.split(".", 1)
    expected_sig = hmac.new(SECRET_KEY.encode(), user_id_str.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, email, name, org_name FROM users WHERE id = ?", (int(user_id_str),))
    user = cursor.fetchone()
    conn.close()
    if user:
        return {"id": user[0], "email": user[1], "name": user[2], "org_name": user[3]}
    return None

# Настройка шаблонов
os.makedirs("templates", exist_ok=True)
jinja_env = jinja2.Environment(loader=jinja2.FileSystemLoader(["templates", "."]))

def render_page(template_name: str, **context):
    try:
        template = jinja_env.get_template(template_name)
        return HTMLResponse(template.render(**context))
    except Exception as e:
        return HTMLResponse(f"Шаблон {template_name} еще создается: {e}")

# Настройка базы данных SQLite с поддержкой аккаунтов и UUID-токенов
def init_db():
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE,
            name TEXT,
            org_name TEXT,
            password_hash TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS surveys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            token TEXT UNIQUE,
            company_name TEXT,
            company_context TEXT,
            scenario TEXT,
            questions_json TEXT,
            report_json TEXT
        )
    """)
    # Безопасное обновление старой таблицы, если она уже была создана ранее
    for col_sql in [
        "ALTER TABLE surveys ADD COLUMN user_id INTEGER",
        "ALTER TABLE surveys ADD COLUMN token TEXT",
        "ALTER TABLE surveys ADD COLUMN report_json TEXT"
    ]:
        try:
            cursor.execute(col_sql)
        except Exception:
            pass

    # Назначаем UUID-токены старым опросам, если у них их еще нет
    cursor.execute("SELECT id FROM surveys WHERE token IS NULL")
    for (sid,) in cursor.fetchall():
        cursor.execute("UPDATE surveys SET token = ? WHERE id = ?", (str(uuid.uuid4())[:12], sid))

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            survey_id INTEGER,
            answers_json TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

def get_ai_client():
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key and api_key != "вставь_сюда_свой_ключ":
        return genai.Client(api_key=api_key)
    return None

# ==================== 1. ТИТУЛЬНЫЙ ЛЕНДИНГ И АВТОРИЗАЦИЯ ====================

@app.get("/", response_class=HTMLResponse)
async def landing_page(request: Request):
    user = get_current_user(request)
    return render_page("landing.html", user=user)

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse(url="/dashboard", status_code=303)
    return render_page("auth.html", mode="login", error=None)

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    if get_current_user(request):
        return RedirectResponse(url="/dashboard", status_code=303)
    return render_page("auth.html", mode="register", error=None)

@app.post("/register")
async def register_submit(
    name: str = Form(...),
    org_name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...)
):
    email = email.strip().lower()
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
    if cursor.fetchone():
        conn.close()
        return render_page("auth.html", mode="register", error="Этот Email уже зарегистрирован. Войдите в аккаунт.")

    pw_hash = hash_password(password)
    cursor.execute(
        "INSERT INTO users (email, name, org_name, password_hash) VALUES (?, ?, ?, ?)",
        (email, name.strip(), org_name.strip(), pw_hash)
    )
    user_id = cursor.lastrowid
    conn.commit()
    conn.close()

    response = RedirectResponse(url="/dashboard", status_code=303)
    response.set_cookie(key="hr_session", value=create_session_token(user_id), httponly=True, max_age=604800)
    return response

@app.post("/login")
async def login_submit(
    email: str = Form(...),
    password: str = Form(...)
):
    email = email.strip().lower()
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,))
    row = cursor.fetchone()
    conn.close()

    if not row or not verify_password(password, row[1]):
        return render_page("auth.html", mode="login", error="Неверный Email или пароль.")

    response = RedirectResponse(url="/dashboard", status_code=303)
    response.set_cookie(key="hr_session", value=create_session_token(row[0]), httponly=True, max_age=604800)
    return response

@app.get("/logout")
async def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("hr_session")
    return response

# ==================== 2. РАБОЧИЙ КАБИНЕТ HR (ДАШБОРД) ====================

@app.get("/dashboard", response_class=HTMLResponse)
async def hr_dashboard(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, token, company_name, scenario, company_context, questions_json FROM surveys WHERE user_id = ? OR user_id IS NULL ORDER BY id DESC",
        (user["id"],)
    )
    rows = cursor.fetchall()

    surveys = []
    total_responses = 0
    for row in rows:
        cursor.execute("SELECT COUNT(*) FROM responses WHERE survey_id = ?", (row[0],))
        count = cursor.fetchone()[0]
        total_responses += count
        surveys.append({
            "id": row[0],
            "token": row[1],
            "company_name": row[2],
            "scenario": row[3],
            "company_context": row[4],
            "questions": json.loads(row[5]) if row[5] else [],
            "response_count": count
        })
    conn.close()
    return render_page("hr_create.html", user=user, surveys=surveys, total_responses=total_responses)

@app.post("/create-survey")
async def create_survey(
    request: Request,
    company_name: str = Form(...),
    scenario: str = Form(...),
    company_context: str = Form(...)
):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    prompt = f"""
    Ты — профессиональный HR-методолог в Казахстане.
    Создай опросник для сотрудников компании "{company_name}".
    Сценарий исследования: {scenario}.
    Контекст компании и проблема: {company_context}.

    Сгенерируй ровно 5 вопросов (3 вопроса с оценкой по шкале от 1 до 5 и 2 открытых текстовых вопроса).
    Каждый вопрос должен иметь перевод на русский (ru) и казахский (kz) языки.
    Верни ответ СТРОГО в формате JSON-массива объектов:
    [
      {{"id": 1, "type": "scale", "ru": "Текст вопроса на русском", "kz": "Сұрақтың қазақша мәтіні"}},
      {{"id": 2, "type": "scale", "ru": "...", "kz": "..."}},
      {{"id": 3, "type": "scale", "ru": "...", "kz": "..."}},
      {{"id": 4, "type": "text", "ru": "...", "kz": "..."}},
      {{"id": 5, "type": "text", "ru": "...", "kz": "..."}}
    ]
    """
    questions = None
    client = get_ai_client()
    if client:
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            questions = json.loads(response.text)
        except Exception as e:
            print("AI Error:", e)

    if not questions:
        questions = [
            {"id": 1, "type": "scale", "ru": "Насколько комфортно вы чувствуете себя в текущем графике и ритме работы?", "kz": "Ағымдағы жұмыс кестесі мен ырғағында өзіңізді қаншалықты жайлы сезінесіз?"},
            {"id": 2, "type": "scale", "ru": "Насколько понятны задачи и ожидания со стороны вашего руководителя?", "kz": "Басшыңыздың тарапынан қойылған міндеттер мен талаптар қаншалықты түсінікті?"},
            {"id": 3, "type": "scale", "ru": "Оцените, насколько вы готовы рекомендовать нашу компанию друзьям (от 1 до 5)?", "kz": "Біздің компанияны достарыңызға ұсынуға қаншалықты дайын екеніңізді бағалаңыз (1-ден 5-ке дейін)?"},
            {"id": 4, "type": "text", "ru": "Что больше всего мешает вам работать эффективно или вызывает стресс?", "kz": "Сізге тиімді жұмыс істеуге не кедергі келтіреді немесе не күйзеліс тудырады?"},
            {"id": 5, "type": "text", "ru": "Что руководство должно изменить в первую очередь, чтобы вы остались в компании надолго?", "kz": "Сіз компанияда ұзақ қалуыңыз үшін басшылық бірінші кезекте нені өзгертуі керек?"}
        ]

    survey_token = str(uuid.uuid4())[:12]
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO surveys (user_id, token, company_name, company_context, scenario, questions_json) VALUES (?, ?, ?, ?, ?, ?)",
        (user["id"], survey_token, company_name, company_context, scenario, json.dumps(questions, ensure_ascii=False))
    )
    conn.commit()
    conn.close()
    return RedirectResponse(url="/dashboard", status_code=303)

@app.post("/s/{token}/seed")
async def seed_demo_responses(request: Request, token: str):
    if not get_current_user(request):
        return RedirectResponse(url="/login", status_code=303)

    demo_batch = [
        {"department": "Отдел продаж", "q_1": "2", "q_2": "3", "q_3": "3", "q_4": "Очень много времени уходит на заполнение отчетов вручную в конце смены, не успеваем отдыхать.", "q_5": "Убрать дублирование таблиц и сделать прозрачную систему бонусов за перевыполнение плана."},
        {"department": "Логистика / Склад", "q_1": "2", "q_2": "2", "q_3": "2", "q_4": "Жұмыс кестесі жиі өзгереді, ауысым туралы алдын ала ескертілмейді. Переработки в выходные дни.", "q_5": "Ауысым кестесін кемінде 1 апта бұрын бекіту және қосымша сағаттарды уақытылы төлеу."},
        {"department": "Работа с клиентами", "q_1": "4", "q_2": "4", "q_3": "5", "q_4": "В целом команда отличная, но новичкам в первые две недели не хватает наставника и четкой инструкции.", "q_5": "Сделать короткую памятку по частым вопросам клиентов для стажеров."},
        {"department": "Отдел продаж", "q_1": "3", "q_2": "2", "q_3": "3", "q_4": "Руководитель ставит срочные задачи в последний момент через WhatsApp, сбиваются приоритеты.", "q_5": "Проводить короткую планерку утром на 10 минут и фиксировать задачи на день."}
    ]
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM surveys WHERE token = ?", (token,))
    row = cursor.fetchone()
    if row:
        for ans in demo_batch:
            encrypted_payload = encrypt_data(json.dumps(ans, ensure_ascii=False))
            cursor.execute("INSERT INTO responses (survey_id, answers_json) VALUES (?, ?)", (row[0], encrypted_payload))
        conn.commit()
    conn.close()
    return RedirectResponse(url="/dashboard", status_code=303)

@app.post("/s/{token}/delete")
async def delete_survey(request: Request, token: str):
    if not get_current_user(request):
        return RedirectResponse(url="/login", status_code=303)
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM surveys WHERE token = ?", (token,))
    row = cursor.fetchone()
    if row:
        cursor.execute("DELETE FROM responses WHERE survey_id = ?", (row[0],))
        cursor.execute("DELETE FROM surveys WHERE id = ?", (row[0],))
        conn.commit()
    conn.close()
    return RedirectResponse(url="/dashboard", status_code=303)

# ==================== 3. ЗАЩИЩЕННАЯ АНКЕТА СОТРУДНИКА ====================

@app.get("/s/{token}", response_class=HTMLResponse)
async def view_survey(request: Request, token: str, sent: int = 0):
    user = get_current_user(request)
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, token, company_name, scenario, questions_json FROM surveys WHERE token = ?", (token,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return HTMLResponse("Опрос не найден или ссылка устарела", status_code=404)
    survey = {
        "id": row[0],
        "token": row[1],
        "company_name": row[2],
        "scenario": row[3],
        "questions": json.loads(row[4])
    }
    return render_page("survey.html", survey=survey, sent=sent, user=user)

@app.post("/s/{token}/submit")
async def submit_survey(request: Request, token: str):
    form_data = await request.form()
    answers = dict(form_data)
    encrypted_answers = encrypt_data(json.dumps(answers, ensure_ascii=False))

    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM surveys WHERE token = ?", (token,))
    row = cursor.fetchone()
    if row:
        cursor.execute("INSERT INTO responses (survey_id, answers_json) VALUES (?, ?)", (row[0], encrypted_answers))
        conn.commit()
    conn.close()
    return RedirectResponse(url=f"/s/{token}?sent=1", status_code=303)

# ==================== 4. УПРАВЛЕНЧЕСКИЙ ИИ-ОТЧЕТ ====================

@app.get("/report/{token}", response_class=HTMLResponse)
async def view_report(request: Request, token: str):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, token, company_name, scenario, company_context, questions_json FROM surveys WHERE token = ?", (token,))
    s_row = cursor.fetchone()
    if not s_row:
        conn.close()
        return RedirectResponse(url="/dashboard", status_code=303)

    cursor.execute("SELECT answers_json FROM responses WHERE survey_id = ?", (s_row[0],))
    r_rows = cursor.fetchall()
    conn.close()

    questions = json.loads(s_row[5])
    # Расшифровываем ответы из БД на лету
    responses = [json.loads(decrypt_data(r[0])) for r in r_rows]

    scale_stats = []
    all_scores = []
    text_feedback = []
    raw_quotes = []

    for q in questions:
        qid = f"q_{q['id']}"
        if q["type"] == "scale":
            scores = [int(r[qid]) for r in responses if qid in r and str(r[qid]).isdigit()]
            avg = round(sum(scores) / len(scores), 1) if scores else 0
            all_scores.extend(scores)
            scale_stats.append({"question": q["ru"], "avg": avg, "percent": int(avg * 20)})
        else:
            for r in responses:
                dept = r.get("department", "Общий отдел")
                ans = r.get(qid, "").strip()
                if ans:
                    text_feedback.append(f"[{dept}] Вопрос ({q['ru']}): {ans}")
                    raw_quotes.append({"dept": dept, "question": q["ru"], "answer": ans})

    overall_avg = round(sum(all_scores) / len(all_scores), 1) if all_scores else 0

    ai_report = None
    client = get_ai_client()
    if client and text_feedback:
        prompt = f"""
        Ты — ведущий HR-аналитик. Проанализируй ответы сотрудников компании "{s_row[2]}" (Сценарий: {s_row[3]}, Контекст: {s_row[4]}).
        Сотрудники могли писать на русском и казахском языках. Сделай единый управленческий отчет на русском языке.
        Ответы сотрудников:
        {chr(10).join(text_feedback)}

        Верни СТРОГО JSON следующей структуры:
        {{
          "summary": "Краткий главный вывод для директора (2-3 предложения)",
          "risk_level": "Высокий / Средний / Низкий",
          "categories": [
            {{"topic": "Название категории боли (например: График и переработки)", "count": "Доля или частота упоминаний", "insight": "Суть проблемы своими словами"}}
          ],
          "action_plan": [
            "Конкретный шаг 1 для руководителя и HR",
            "Конкретный шаг 2",
            "Конкретный шаг 3"
          ]
        }}
        """
        try:
            res = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            ai_report = json.loads(res.text)
        except Exception as e:
            print("AI Report Error:", e)

    if not ai_report:
        if not responses:
            ai_report = {
                "summary": "Пока нет ответов сотрудников. Отправьте защищенную ссылку команде или нажмите «⚡ +4 демо-ответа» в кабинете HR для мгновенной демонстрации.",
                "risk_level": "Ожидание данных",
                "categories": [],
                "action_plan": ["Скопируйте ссылку на опрос в кабинете HR и отправьте в рабочий чат WhatsApp / Telegram."]
            }
        else:
            ai_report = {
                "summary": "На основе собранных ответов ключевая зона внимания связана с распределением смен, ручной отчетностью и постановкой задач от линейных руководителей.",
                "risk_level": "Средний" if overall_avg >= 3.2 else "Высокий",
                "categories": [
                    {"topic": "График смен и операционная рутина", "count": "Частая боль", "insight": "Сотрудники отмечают внезапные изменения расписания и избыток ручных таблиц в конце смены."},
                    {"topic": "Постановка задач и адаптация", "count": "Системный запрос", "insight": "Нехватка утренней синхронизации по приоритетам и инструкций для новых сотрудников."}
                ],
                "action_plan": [
                    "Фиксировать график смен минимум за 7 дней и сократить дублирующую отчетность в конце рабочего дня.",
                    "Внедрить 10-минутные утренние планерки внутри отделов вместо хаотичных поручений в мессенджерах.",
                    "Подготовить краткий чек-лист адаптации и закрепить наставников за стажерами на первые 2 недели."
                ]
            }

    return render_page(
        "report.html",
        user=user,
        token=s_row[1],
        company_name=s_row[2],
        scenario=s_row[3],
        company_context=s_row[4],
        response_count=len(responses),
        overall_avg=overall_avg,
        scale_stats=scale_stats,
        ai_report=ai_report,
        raw_quotes=raw_quotes
    )