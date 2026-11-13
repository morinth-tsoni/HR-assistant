import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { ApiError, errorMessage, request } from "./api";
import type { ActionItem, ActionPlan, Auth, DemoComment, SurveyReport } from "./api";

export default function Report({ surveyId, auth, onBack, onUnauthorized, onDirtyChange, managedNavigation = false, actionsOnly = false }: { surveyId: string; auth: Auth; onBack: () => void; onUnauthorized: (error: unknown) => void; onDirtyChange?: (dirty: boolean) => void; managedNavigation?: boolean; actionsOnly?: boolean }) {
  const [report, setReport] = useState<SurveyReport | null>(null);
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [categories, setCategories] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [attempt, setAttempt] = useState(0);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const dirty = report !== null && (JSON.stringify(actions) !== JSON.stringify(report.actions.items) || report.comments.some((comment) => (categories[commentKey(comment)] ?? "") !== (comment.category ?? "")));

  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);
  useEffect(() => { onDirtyChange?.(dirty); }, [dirty, onDirtyChange]);

  function failure(err: unknown) {
    if (err instanceof ApiError && err.status === 401) onUnauthorized(err);
    else setError(err instanceof ApiError && err.status === 409 ? "Данные изменились или сбор ещё открыт. Обновите отчёт; введённые изменения пока сохранены в форме." : errorMessage(err));
  }

  useEffect(() => {
    let active = true;
    setBusy(true); setError("");
    request<SurveyReport>(`/surveys/${encodeURIComponent(surveyId)}/report`)
      .then((result) => {
        if (!active) return;
        setReport(result); setActions(result.actions.items);
        setCategories(Object.fromEntries(result.comments.map((comment) => [commentKey(comment), comment.category ?? ""])));
      }).catch((err: unknown) => { if (active) failure(err); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [surveyId, attempt]);

  function updateAction(id: string, changes: Partial<ActionItem>) {
    setActions((current) => current.map((item) => item.id === id ? { ...item, ...changes } : item));
  }

  async function saveActions(event: FormEvent) {
    event.preventDefault();
    if (!report) return;
    if (actions.some((item) => item.description.trim().length < 3)) { setError("Опишите каждое действие: не менее 3 символов."); return; }
    setBusy(true); setError(""); setMessage("");
    try {
      const saved = await request<ActionPlan>(`/surveys/${encodeURIComponent(surveyId)}/actions`, { method: "PUT", csrf: auth.csrf_token, body: { items: actions, expected_revision: report.actions.revision } });
      setReport((current) => current ? { ...current, actions: saved } : current); setActions(saved.items); setMessage("План действий сохранён.");
    } catch (err) { failure(err); } finally { setBusy(false); }
  }

  async function saveCategory(comment: DemoComment) {
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await request<{ category: string | null }>(`/surveys/${encodeURIComponent(surveyId)}/comments/${encodeURIComponent(comment.response_id)}/${encodeURIComponent(comment.question_id)}/category`, {
        method: "PUT", csrf: auth.csrf_token, body: { category: categories[commentKey(comment)] || null },
      });
      setCategories((current) => ({ ...current, [commentKey(comment)]: result.category ?? "" }));
      setReport((current) => current ? { ...current, comments: current.comments.map((item) => commentKey(item) === commentKey(comment) ? { ...item, category: result.category } : item) } : current);
      setMessage("Тема комментария сохранена вручную.");
    } catch (err) { failure(err); } finally { setBusy(false); }
  }

  const themes = new Map<string, number>();
  for (const comment of report?.comments ?? []) if (comment.category) themes.set(comment.category, (themes.get(comment.category) ?? 0) + 1);

  return <section className="stack" aria-labelledby="report-heading">
    <div className="actions">{!managedNavigation && <button type="button" className="link-button" disabled={busy} onClick={() => { if (managedNavigation || !dirty || window.confirm("Вернуться к списку? Несохранённые изменения будут потеряны.")) onBack(); }}>← К списку</button>}<button type="button" className="secondary" disabled={busy} onClick={() => { if (!dirty || window.confirm("Обновить отчёт? Несохранённые изменения будут потеряны.")) { setMessage(""); setAttempt((value) => value + 1); } }}>Обновить отчёт</button></div>
    <h2 id="report-heading">{actionsOnly ? "План действий" : "Отчёт"}{report ? `: ${report.title}` : ""}</h2>
    {busy && <p role="status">Загрузка…</p>}
    {error && <p ref={errorRef} tabIndex={-1} role="alert" className="error">{error}</p>}
    {message && <p role="status">{message}</p>}
    {report && <>
      {!actionsOnly && <>
      {report.demo_mode && <aside className="notice"><strong>Демонстрационные данные</strong><p>Ответы вымышлены. Показатели не описывают реальную компанию.</p></aside>}
      <section className="panel stack" aria-label="Ограничения отчёта"><strong>Отправок формы: {report.total_responses}</strong>
        <p>{report.status === "empty" ? "Ответов пока нет. Средние и распределения не рассчитываются." : report.status === "insufficient_data" ? "Недостаточно данных для отображения показателей." : "Описательная статистика по валидным ответам. Это не прогноз и не объяснение причин."}</p>
        <p>Среднее и распределение показываются при {report.minimum_group_size} валидных ответах на вопрос. Это демонстрационный порог; правила реального пилота ещё не согласованы. Проценты считаются от валидных ответов на конкретный вопрос. Общая ссылка допускает повторные отправки: число отправок не равно числу сотрудников.</p>
        <p>Доля участия не рассчитывается: размер приглашённой группы неизвестен. Общий балл разных шкал и автоматические рекомендации не формируются.</p>
      </section>
      <h3>Результаты по вопросам</h3>
      {report.questions.map((item, index) => <article className="panel stack" key={item.question.id}>
        <h4>{index + 1}. {item.question.text_ru}</h4><p lang="kk">{item.question.text_kk}</p>
        <p>Валидных: {item.valid_count} из {report.total_responses} · Пропущено: {item.missing_count} · Некорректных: {item.invalid_count}</p>
        {item.question.type === "scale" ? item.mean === null ? <p className="optional">{item.valid_count === 0 ? "Нет валидных оценок." : "Мало ответов: среднее и распределение скрыты."}</p> : <>
          <strong>Среднее: {item.mean.toLocaleString("ru-RU")} · Шкала {item.question.scale_min}–{item.question.scale_max}</strong>
          <ul className="distribution" aria-label={`Распределение: ${item.question.text_ru}`}>{item.distribution?.map((bucket) => <li key={bucket.value}><span>{bucket.value}</span><progress max={item.valid_count} value={bucket.count} aria-label={`Оценка ${bucket.value}: ${bucket.count}`} /><span>{bucket.count} · {bucket.percent.toLocaleString("ru-RU")}%</span></li>)}</ul>
        </> : <p className="optional">{report.demo_mode ? "Вымышленные комментарии приведены ниже для ручной тематизации." : "Содержание комментариев недоступно вне изолированного demo-режима."}</p>}
      </article>)}
      {report.demo_mode && <section className="stack" aria-labelledby="comments-heading"><h3 id="comments-heading">Вымышленные комментарии</h3><p>Темы назначает HR вручную. Частоты показывают количество комментариев, а не сотрудников; один ответ может содержать несколько комментариев.</p>
        {themes.size > 0 && <ul>{[...themes].sort(([a], [b]) => a.localeCompare(b)).map(([category, count]) => <li key={category}>{category} — комментариев: {count}</li>)}</ul>}
        {report.comments.length === 0 && <p>Текстовых ответов нет.</p>}
        {report.comments.map((comment, index) => <article className="panel stack" key={commentKey(comment)}><p>{report.questions.find((item) => item.question.id === comment.question_id)?.question.text_ru}</p><blockquote lang={comment.language}>{comment.text}</blockquote>
          <label>Тема комментария {index + 1}<input maxLength={80} disabled={busy} value={categories[commentKey(comment)] ?? ""} onChange={(event) => setCategories((current) => ({ ...current, [commentKey(comment)]: event.target.value }))} /></label>
          <div><button type="button" className="secondary" disabled={busy} aria-label={`Сохранить тему комментария ${index + 1}`} onClick={() => saveCategory(comment)}>Сохранить тему</button></div>
        </article>)}
      </section>}
      </>}
      <section className="panel stack" aria-labelledby="actions-heading"><h3 id="actions-heading">План действий HR</h3><p>Сформулируйте действия самостоятельно. Система сохраняет ваш план и не выдаёт его за автоматические выводы.</p>
        <form className="stack" noValidate onSubmit={saveActions}><fieldset className="stack editor-fields" disabled={busy}>
          {actions.length === 0 && <p>Действий пока нет.</p>}
          {actions.map((item, index) => <fieldset key={item.id} className="question stack action-item"><legend>Действие {index + 1}</legend>
            <label>Описание действия {index + 1}<textarea maxLength={1000} value={item.description} onChange={(event) => updateAction(item.id, { description: event.target.value })} /></label>
            <div className="action-details"><label>Ответственный {index + 1}<input maxLength={120} value={item.owner ?? ""} onChange={(event) => updateAction(item.id, { owner: event.target.value || null })} /></label>
              <label>Срок {index + 1}<input type="date" value={item.due_date ?? ""} onChange={(event) => updateAction(item.id, { due_date: event.target.value || null })} /></label></div>
            <label className="checkbox"><input type="checkbox" checked={item.completed} onChange={(event) => updateAction(item.id, { completed: event.target.checked })} />Выполнено: действие {index + 1}</label>
            <div><button type="button" className="danger" onClick={() => setActions((current) => current.filter((action) => action.id !== item.id))}>Удалить действие {index + 1}</button></div>
          </fieldset>)}
          <div className="actions"><button type="button" className="secondary" disabled={actions.length >= 30} onClick={() => setActions((current) => [...current, { id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join(""), description: "", owner: null, due_date: null, completed: false }])}>Добавить действие</button><button>Сохранить план действий</button></div>
        </fieldset></form>
      </section>
    </>}
  </section>;
}

function commentKey(comment: DemoComment): string { return `${comment.response_id}:${comment.question_id}`; }
