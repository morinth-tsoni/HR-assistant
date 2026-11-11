import os
import sqlite3
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from dotenv import load_dotenv

# Загружаем ключ ИИ из файла .env
load_dotenv()

app = FastAPI(title="AI HR-Assistant KZ")

# Создаем базу данных SQLite (файл hr_app.db появится автоматически)
def init_db():
    conn = sqlite3.connect("hr_app.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS surveys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT,
            company_context TEXT,
            scenario TEXT,
            questions_json TEXT
        )
    """)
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

@app.get("/", response_class=HTMLResponse)
async def home():
    return """
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>AI HR-Assistant</title>
        <script src="https://cdn.tailwindcss.com"></script>
    </head>
    <body class="bg-slate-50 text-slate-800 min-h-screen flex items-center justify-center p-6">
        <div class="max-w-xl w-full bg-white rounded-2xl shadow-lg p-8 border border-slate-100">
            <span class="bg-indigo-100 text-indigo-700 text-xs font-semibold px-3 py-1 rounded-full">MVP v0.1 • Казахстан</span>
            <h1 class="text-2xl font-bold mt-4">AI HR-Ассистент запущен и работает! </h1>
            <p class="text-slate-600 mt-2">
                Сервер FastAPI и база данных SQLite успешно инициализированы. 
                Следующий шаг — подключение генератора опросников и дашборда аналитики.
            </p>
        </div>
    </body>
    </html>
    """