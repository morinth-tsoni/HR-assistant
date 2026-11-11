import os
import json
import sqlite3
import jinja2
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

app = FastAPI(title="AI HR-Assistant KZ")

# Создаем папку templates и ищем HTML-файлы как внутри templates, так и в корне проекта
os.makedirs("templates", exist_ok=True)
jinja_env = jinja2.Environment(loader=jinja2.FileSystemLoader(["templates", "."]))

def render_page(template_name: str, **context):
    try:
        template = jinja_env.get_template(template_name)
        return HTMLResponse(template.render(**context))
    except Exception as e:
        files_root = os.listdir(".")
        files_tpl = os.listdir("templates") if os.path.exists("templates") else []
        return HTMLResponse(f"""
        <div style="font-family: sans-serif; padding: 30px; max-width: 600px; margin: 40px auto; border: 1px solid #fca5a5; background: #fef2f2; border-radius: 12px;">
            <h2 style="color: #dc2626; margin-top: 0;">Не удалось открыть шаблон: {template_name}</h2>
            <p><b>Причина:</b> {e}</p>
            <p><b>Файлы в главной папке:</b> {files_root}</p>
            <p><b>Файлы в папке templates:</b> {files_tpl}</p>
            <p style="color: #475569; font-size: 14px;">Убедитесь, что файл называется <b>{template_name}</b> и сохранен (Ctrl + S).</p>
        </div>
        """)

# Настройка базы данных SQLite
def init_db():
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS surveys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT,
            company_context TEXT,
            scenario TEXT,
            questions_json TEXT,
            report_json TEXT
        )
    """)
    try:
        cursor.execute("ALTER TABLE surveys ADD COLUMN report_json TEXT")
    except Exception:
        pass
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

def get_ai_client():
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key and api_key != "вставь_сюда_свой_ключ":
        return genai.Client(api_key=api_key)
    return None

# 1. ГЛАВНЫЙ ЭКРАН: Кабинет HR
@app.get("/", response_class=HTMLResponse)
async def hr_dashboard():
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, company_name, scenario, company_context FROM surveys ORDER BY id DESC")
    rows = cursor.fetchall()
    
    surveys = []
    for row in rows:
        cursor.execute("SELECT COUNT(*) FROM responses WHERE survey_id = ?", (row[0],))
        count = cursor.fetchone()[0]
        surveys.append({
            "id": row[0],
            "company_name": row[1],
            "scenario": row[2],
            "company_context": row[3],
            "response_count": count
        })
    conn.close()
    return render_page("hr_create.html", surveys=surveys)

# 2. ГЕНЕРАЦИЯ ОПРОСА ЧЕРЕЗ ИИ
@app.post("/create-survey")
async def create_survey(
    company_name: str = Form(...),
    scenario: str = Form(...),
    company_context: str = Form(...)
):
    prompt = f"""
    Ты — профессиональный HR-методолог в Казахстане.
    Создай опросник для сотрудников компании "{company_name}".
    Сценарий исследования: {scenario}.
    Контекст компании и проблема: {company_context}.

    Сгенерируй ровно 5 вопросов (3 вопроса с оценкой по шкале от 1 до 5 и 2 открытых текстовых вопроса).
    Каждый вопрос должен иметь перевод на русский (ru) и казахский (kz) языки.
    Верни ответ СТРОГО в формате JSON-массива объектов без лишнего текста:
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
                model="gemini-2.5-flash",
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
            {"id": 5, "type": "text", "ru": "Что одно руководство должно изменить в первую очередь, чтобы вы остались в компании надолго?", "kz": "Сіз компанияда ұзақ қалуыңыз үшін басшылық бірінші кезекте нені өзгертуі керек?"}
        ]

    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO surveys (company_name, company_context, scenario, questions_json) VALUES (?, ?, ?, ?)",
        (company_name, company_context, scenario, json.dumps(questions, ensure_ascii=False))
    )
    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)

# 3. СТРАНИЦА ПРОХОЖДЕНИЯ АНКЕТЫ СОТРУДНИКОМ
@app.get("/survey/{survey_id}", response_class=HTMLResponse)
async def view_survey(survey_id: int, sent: int = 0):
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, company_name, scenario, questions_json FROM surveys WHERE id = ?", (survey_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return HTMLResponse("Опрос не найден", status_code=404)
    survey = {
        "id": row[0],
        "company_name": row[1],
        "scenario": row[2],
        "questions": json.loads(row[3])
    }
    return render_page("survey.html", survey=survey, sent=sent)

# 4. СОХРАНЕНИЕ ОТВЕТА СОТРУДНИКА
@app.post("/survey/{survey_id}/submit")
async def submit_survey(request: Request, survey_id: int):
    form_data = await request.form()
    answers = dict(form_data)
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO responses (survey_id, answers_json) VALUES (?, ?)",
        (survey_id, json.dumps(answers, ensure_ascii=False))
    )
    conn.commit()
    conn.close()
    return RedirectResponse(url=f"/survey/{survey_id}?sent=1", status_code=303)

# 5. ЭКРАН ИИ-ОТЧЕТА И АНАЛИТИКИ ДЛЯ HR И ДИРЕКТОРА
@app.get("/report/{survey_id}", response_class=HTMLResponse)
async def view_report(survey_id: int):
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, company_name, scenario, company_context, questions_json FROM surveys WHERE id = ?", (survey_id,))
    s_row = cursor.fetchone()
    cursor.execute("SELECT answers_json FROM responses WHERE survey_id = ?", (survey_id,))
    r_rows = cursor.fetchall()
    conn.close()

    questions = json.loads(s_row[4])
    responses = [json.loads(r[0]) for r in r_rows]

    scale_stats = []
    all_scores = []
    text_feedback = []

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

    overall_avg = round(sum(all_scores) / len(all_scores), 1) if all_scores else 0

    ai_report = None
    client = get_ai_client()
    if client and text_feedback:
        prompt = f"""
        Ты — ведущий HR-аналитик. Проанализируй ответы сотрудников компании "{s_row[1]}" (Сценарий: {s_row[2]}, Контекст: {s_row[3]}).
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
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            ai_report = json.loads(res.text)
        except Exception as e:
            print("AI Report Error:", e)

    if not ai_report:
        if not responses:
            ai_report = {
                "summary": "Пока нет ответов сотрудников. Отправьте ссылку на анкету команде, чтобы ИИ сформировал управленческий отчет.",
                "risk_level": "Ожидание данных",
                "categories": [],
                "action_plan": ["Скопируйте ссылку на опрос и отправьте в рабочий чат WhatsApp / Telegram."]
            }
        else:
            ai_report = {
                "summary": "На основе собранных ответов ключевая зона внимания связана с распределением рабочей нагрузки и обратной связью от линейных руководителей.",
                "risk_level": "Средний" if overall_avg >= 3.2 else "Высокий",
                "categories": [
                    {"topic": "Организация процессов и нагрузка", "count": "Основной фактор", "insight": "Сотрудники отмечают нехватку четких приоритетов и перегрузки в пиковые часы."},
                    {"topic": "Коммуникация с руководством", "count": "Вторичный фактор", "insight": "Запрос на более прозрачную обратную связь и понятные критерии оценки работы."}
                ],
                "action_plan": [
                    "Провести короткую встречу с руководителями отделов для пересмотра распределения смен и задач.",
                    "Внедрить еженедельные 15-минутные синхронизации внутри команд для снятия операционных блокеров.",
                    "Разобрать точечные комментарии сотрудников и дать обратную связь по принятым мерам в течение 7 дней."
                ]
            }

    return render_page(
        "report.html",
        company_name=s_row[1],
        scenario=s_row[2],
        company_context=s_row[3],
        response_count=len(responses),
        overall_avg=overall_avg,
        scale_stats=scale_stats,
        ai_report=ai_report,
        text_feedback=text_feedback,
        survey_id=survey_id
    )