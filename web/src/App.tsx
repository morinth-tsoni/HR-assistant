import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { ApiError, errorMessage, request } from "./api";
import type { Auth, Question, Scenario, Survey, Template } from "./api";
import PublicSurvey from "./PublicSurvey";
import Report from "./Report";

function historical(survey: Survey) {
  return survey.scenario === "retention" || survey.scenario === "department_processes";
}

function choiceDraft(survey: Survey) {
  return survey.questions.some((q) => q.type === "single_choice" || q.type === "multiple_choice");
}

function editable(survey: Survey) {
  return survey.status === "draft" && !historical(survey) && !choiceDraft(survey);
}

function Notice({ demo = false }: { demo?: boolean }) {
  return <aside className="notice">{demo && <><strong>Демонстрационные данные · отдельная база</strong><br /></>}Для демонстрации используйте только синтетические данные. Казахские формулировки требуют проверки носителем языка.</aside>;
}

function ErrorMessage({ message }: { message: string }) {
  return message ? <p className="error" role="alert">{message}</p> : null;
}

function App() {
  const match = window.location.pathname.match(/^\/s\/([^/]+)\/?$/);
  return match ? <PublicSurvey token={match[1]} /> : <HRApp />;
}

function HRApp() {
  const [auth, setAuth] = useState<Auth | null>(null);
  const [checking, setChecking] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [templates, setTemplates] = useState<Template[]>([]);
  const [surveys, setSurveys] = useState<Survey[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [view, setView] = useState<"list" | "create" | "edit" | "report">("list");
  const [reportId, setReportId] = useState<string | null>(null);
  const [generated, setGenerated] = useState<string[]>([]);
  const [editing, setEditing] = useState<Survey | null>(null);
  const [title, setTitle] = useState("");
  const [scenario, setScenario] = useState<Scenario | "">("");
  const [objective, setObjective] = useState("");
  const [context, setContext] = useState("");
  const [message, setMessage] = useState("");
  const [expiredUserId, setExpiredUserId] = useState<string | null>(null);

  function handleFailure(err: unknown) {
    if (err instanceof ApiError && err.status === 401) {
      if (auth) setExpiredUserId(auth.user.id);
      setBusy(false); setMessage("");
      setAuth(null); setSurveys([]); setTemplates([]); setLoaded(false);
      setError("Сессия истекла. Войдите снова, чтобы продолжить.");
    } else setError(errorMessage(err));
  }

  useEffect(() => {
    let active = true;
    request<Auth>("/auth/me").then((result) => {
      if (active) setAuth(result);
    }).catch((err: unknown) => {
      if (active && !(err instanceof ApiError && err.status === 401)) setError(errorMessage(err));
    }).finally(() => { if (active) setChecking(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!auth) return;
    let active = true;
    setBusy(true);
    Promise.all([request<Template[]>("/surveys/templates"), request<Survey[]>("/surveys")])
      .then(([newTemplates, newSurveys]) => {
        if (active) { setTemplates(newTemplates); setSurveys(newSurveys); setLoaded(true); setError(""); }
      }).catch((err: unknown) => { if (active) handleFailure(err); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [auth]);

  async function login(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const result = await request<Auth>("/auth/login", { method: "POST", body: { email, password } });
      if (expiredUserId && expiredUserId !== result.user.id) {
        setEditing(null); setView("list"); setReportId(null); setGenerated([]); setTitle(""); setScenario(""); setObjective(""); setContext("");
      }
      setExpiredUserId(null);
      setPassword(""); setAuth(result);
    } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }

  async function logout() {
    if (!auth) return;
    if ((view === "edit" || view === "report" || (view === "create" && (title || scenario || objective || context))) && !window.confirm("Выйти? Несохранённые изменения будут потеряны.")) return;
    setBusy(true); setError("");
    try {
      await request<void>("/auth/logout", { method: "POST", csrf: auth.csrf_token });
      setAuth(null); setTemplates([]); setSurveys([]); setLoaded(false); setEditing(null); setView("list");
      setMessage(""); setExpiredUserId(null);
      setReportId(null); setGenerated([]);
      setTitle(""); setScenario(""); setObjective(""); setContext("");
    } catch (err) { handleFailure(err); } finally { setBusy(false); }
  }

  async function refresh() {
    setBusy(true); setError("");
    try {
      const [newTemplates, newSurveys] = await Promise.all([request<Template[]>("/surveys/templates"), request<Survey[]>("/surveys")]);
      setTemplates(newTemplates); setSurveys(newSurveys); setLoaded(true);
    } catch (err) { handleFailure(err); } finally { setBusy(false); }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!auth || !scenario) return;
    if (title.trim().length < 3) { setError("Название должно содержать не менее 3 символов."); return; }
    setBusy(true); setError("");
    try {
      const result = await request<Survey>("/surveys", { method: "POST", csrf: auth.csrf_token, body: { title: title.trim(), scenario, objective: objective || null, company_context: context || null } });
      setSurveys((items) => [result, ...items]); setEditing(result); setView("edit");
      setTitle(""); setScenario(""); setObjective(""); setContext("");
    } catch (err) { handleFailure(err); } finally { setBusy(false); }
  }

  async function openSurvey(id: string) {
    setBusy(true); setError("");
    try { setEditing(await request<Survey>(`/surveys/${encodeURIComponent(id)}`)); setView("edit"); }
    catch (err) { handleFailure(err); } finally { setBusy(false); }
  }

  async function removeSurvey(survey: Survey) {
    if (!auth || !window.confirm(`Удалить черновик «${survey.title}»? Это действие нельзя отменить.`)) return;
    setBusy(true); setError("");
    try {
      await request<void>(`/surveys/${encodeURIComponent(survey.id)}`, { method: "DELETE", csrf: auth.csrf_token });
      setSurveys((items) => items.filter((item) => item.id !== survey.id));
    } catch (err) { handleFailure(err); } finally { setBusy(false); }
  }

  async function saveSurvey(survey: Survey) {
    if (!auth) return;
    setBusy(true); setError("");
    try {
      const result = await request<Survey>(`/surveys/${encodeURIComponent(survey.id)}`, { method: "PATCH", csrf: auth.csrf_token, body: { expected_revision: survey.revision, title: survey.title.trim(), objective: survey.objective, company_context: survey.company_context, questions: survey.questions } });
      setEditing(result); setSurveys((items) => items.map((item) => item.id === result.id ? result : item));
      setView("list");
    } catch (err) {
      setEditing(survey);
      if (err instanceof ApiError && err.status === 409) setError("Опрос изменился или больше недоступен для редактирования. Ваш ввод сохранён на экране. Сверьте актуальную версию перед повторным сохранением.");
      else handleFailure(err);
    } finally { setBusy(false); }
  }

  async function changeStatus(survey: Survey, action: "publish" | "close") {
    if (!auth) return;
    const prompt = action === "publish"
      ? "Формулировки RU/KZ проверены? Опубликовать сохранённую версию для демонстрации? Редактирование будет заблокировано. Используйте только вымышленные данные."
      : "Закрыть сбор? Ссылка перестанет принимать ответы. Повторное открытие не предусмотрено.";
    if (!window.confirm(prompt)) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await request<Survey>(`/surveys/${encodeURIComponent(survey.id)}/${action}`, { method: "POST", csrf: auth.csrf_token });
      setSurveys((items) => items.map((item) => item.id === result.id ? result : item));
    } catch (err) { handleFailure(err); } finally { setBusy(false); }
  }

  async function copyLink(token: string) {
    setMessage(""); setError("");
    try { await navigator.clipboard.writeText(`${window.location.origin}/s/${token}`); setMessage("Ссылка скопирована."); }
    catch { setError("Не удалось скопировать ссылку. Выделите её в поле и скопируйте вручную."); }
  }

  async function generateResponses(survey: Survey) {
    if (!auth || !window.confirm("Добавить 12 вымышленных ответов в отдельную demo-базу? Генератор можно запустить один раз для каждого опроса.")) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await request<{ created: number }>(`/surveys/${encodeURIComponent(survey.id)}/demo-responses`, { method: "POST", csrf: auth.csrf_token, body: { count: 12, seed: 42 } });
      setGenerated((items) => [...items, survey.id]); setMessage(`Добавлено вымышленных ответов: ${result.created}. Закройте сбор, чтобы открыть отчёт.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setError("Генератор уже использован или сбор закрыт. Обновите список опросов.");
      else handleFailure(err);
    } finally { setBusy(false); }
  }

  const selectedTemplate = templates.find((item) => item.scenario === scenario);
  return <div className="app-shell">
    <header className="header"><div><p className="eyebrow">Платформа обратной связи</p><h1>HR Platform</h1></div>
      {auth && <div className="account"><span>{auth.user.email}</span><button type="button" className="secondary" onClick={logout} disabled={busy}>Выйти</button></div>}</header>
    <main className="content">
      <Notice demo={auth?.demo_mode} />
      {checking ? <p role="status">Проверяем сессию…</p> : !auth ? <section className="panel login" aria-labelledby="login-heading">
        <h2 id="login-heading">Вход для HR</h2><p>Войдите, чтобы работать с черновиками опросов.</p>
        <ErrorMessage message={error} />
        <form onSubmit={login} className="stack">
          <label>Email<input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label>Пароль<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <button disabled={busy}>{busy ? "Входим…" : "Войти"}</button>
        </form>
      </section> : <>
        <ErrorMessage message={error} />
        {message && <p role="status">{message}</p>}
        {busy && <p role="status">Загрузка…</p>}
        {view === "list" && <section aria-labelledby="list-heading">
          <div className="section-heading"><div><p className="eyebrow">Рабочее пространство</p><h2 id="list-heading">Опросы</h2></div><div className="actions"><button type="button" className="secondary" onClick={refresh} disabled={busy}>Обновить</button><button type="button" onClick={() => { setError(""); setView("create"); }} disabled={busy || templates.length === 0}>Создать опрос</button></div></div>
          {loaded && !busy && surveys.length === 0 && <p className="empty">Черновиков пока нет. Создайте опрос на основе одного из шаблонов.</p>}
          <div className="survey-list">{surveys.map((survey) => <article className="panel survey-card" key={survey.id}>
            <div><span className="badge">{{ draft: "Черновик", published: "Сбор открыт", closed: "Сбор закрыт" }[survey.status]}</span><h3>{survey.title}</h3><p>{templates.find((item) => item.scenario === survey.scenario)?.title_ru ?? survey.scenario} · {survey.questions.length} вопросов</p>
              {survey.status === "published" && survey.public_token && <div className="share-link"><label>Ссылка для демонстрации<input readOnly value={`${window.location.origin}/s/${survey.public_token}`} onFocus={(event) => event.target.select()} /></label><div className="actions"><button type="button" className="secondary" onClick={() => copyLink(survey.public_token!)}>Копировать ссылку</button><a href={`/s/${survey.public_token}`} target="_blank" rel="noreferrer">Открыть форму</a></div></div>}
            </div>
            <div className="actions"><button type="button" className="secondary" aria-label={`${editable(survey) ? "Редактировать" : "Просмотр"}: ${survey.title}`} onClick={() => openSurvey(survey.id)} disabled={busy}>{editable(survey) ? "Редактировать" : "Просмотр"}</button>{survey.status === "draft" && <><button type="button" onClick={() => changeStatus(survey, "publish")} disabled={busy || historical(survey) || choiceDraft(survey) || survey.scenario === "exit"}>Опубликовать</button><button type="button" className="danger" aria-label={`Удалить: ${survey.title}`} onClick={() => removeSurvey(survey)} disabled={busy}>Удалить</button></>}{survey.status === "published" && <>{auth.demo_mode && <button type="button" className="secondary" disabled={busy || generated.includes(survey.id)} onClick={() => generateResponses(survey)}>Добавить 12 демо-ответов</button>}<button type="button" className="danger" onClick={() => changeStatus(survey, "close")} disabled={busy}>Закрыть сбор</button></>}{survey.status === "closed" && <button type="button" disabled={busy} aria-label={`Отчёт: ${survey.title}`} onClick={() => { setError(""); setMessage(""); setReportId(survey.id); setView("report"); }}>Открыть отчёт</button>}</div>
          </article>)}</div>
        </section>}
        {view === "create" && <section className="panel" aria-labelledby="create-heading">
          <button type="button" className="link-button" onClick={() => { setView("list"); setError(""); }} disabled={busy}>← К списку</button><h2 id="create-heading">Новый опрос</h2><p>Выберите сценарий. Сервер добавит вопросы из шаблона.</p>
          <form onSubmit={create} className="stack">
            <label>Название<input required maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
            <label>Сценарий<select required value={scenario} onChange={(e) => setScenario(e.target.value as Scenario | "")}><option value="">Выберите сценарий</option>{templates.map((item) => <option key={item.scenario} value={item.scenario}>{item.title_ru} / {item.title_kk}</option>)}</select></label>
            {selectedTemplate && <div className="template-info"><strong>{selectedTemplate.title_ru} / {selectedTemplate.title_kk}</strong><p>{selectedTemplate.description_ru}</p><p lang="kk">{selectedTemplate.description_kk}</p><span>{selectedTemplate.questions.length} вопросов{selectedTemplate.translations_need_review ? " · Перевод требует проверки" : ""}</span></div>}
            <label>Цель <span className="optional">(необязательно)</span><textarea maxLength={2000} value={objective} onChange={(e) => setObjective(e.target.value)} /></label>
            <label>Контекст компании <span className="optional">(необязательно)</span><textarea maxLength={2000} value={context} onChange={(e) => setContext(e.target.value)} /></label>
            <div><button disabled={busy}>Создать черновик</button></div>
          </form>
        </section>}
        {view === "edit" && editing && <Editor key={editing.id} survey={editing} busy={busy} onSave={saveSurvey} onBack={() => { setError(""); setView("list"); }} />}
        {view === "report" && reportId && <Report key={`${reportId}:${auth.user.id}`} surveyId={reportId} auth={auth} onUnauthorized={handleFailure} onBack={() => setView("list")} />}
      </>}
    </main>
  </div>;
}

function Editor({ survey, busy, onSave, onBack }: { survey: Survey; busy: boolean; onSave: (survey: Survey) => void; onBack: () => void }) {
  const [draft, setDraft] = useState<Survey>(survey);
  const [validation, setValidation] = useState("");
  const [language, setLanguage] = useState<"ru" | "kk">("ru");
  const readOnly = !editable(survey);

  function updateQuestion(id: string, changes: Partial<Question>) {
    setDraft((current) => ({ ...current, questions: current.questions.map((question) => question.id === id ? { ...question, ...changes } : question) }));
  }

  function addQuestion() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    const id = `q_${Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("")}`;
    setDraft((current) => ({ ...current, questions: [...current.questions, { id, type: "text", text_ru: "", text_kk: "", required: true, scale_min: null, scale_max: null }] }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft.title.trim().length < 3) { setValidation("Название должно содержать не менее 3 символов."); return; }
    if (draft.questions.length < 1 || draft.questions.length > 40) { setValidation("В опросе должен быть хотя бы один вопрос (не более 40)."); return; }
    if (draft.questions.some((q) => !q.text_ru.trim() || !q.text_kk.trim())) { setValidation("Заполните формулировки каждого вопроса на обоих языках."); return; }
    if (draft.questions.some((q) => q.type === "scale" && (q.scale_min === null || q.scale_max === null || !Number.isInteger(q.scale_min) || !Number.isInteger(q.scale_max) || q.scale_min < 0 || q.scale_max > 10 || q.scale_min >= q.scale_max))) {
      setValidation("Для шкалы укажите целые границы от 0 до 10: минимум должен быть меньше максимума."); return;
    }
    setValidation(""); onSave(draft);
  }

  return <section aria-labelledby="editor-heading">
    <button type="button" className="link-button" onClick={() => { if (JSON.stringify(draft) === JSON.stringify(survey) || window.confirm("Несохранённые изменения будут потеряны. Вернуться к списку?")) onBack(); }} disabled={busy}>← К списку</button>
    <div className="section-heading"><div><p className="eyebrow">{readOnly ? "Просмотр" : "Черновик"}</p><h2 id="editor-heading">{readOnly ? "Просмотр опроса" : "Редактор опроса"}</h2></div></div>
    {historical(survey) && <p role="status">Исторический сценарий. Вопросы, ответы и название направления сохранены; редактирование и публикация отключены.</p>}
    {(choiceDraft(survey) || survey.scenario === "exit") && <p role="status">Основа новой версии: публикация появится после готовности формы и персональных приглашений. Редактор выбора вариантов будет доступен на этапе 3.</p>}
    <form onSubmit={submit} noValidate className="editor-grid">
      <div className="stack"><fieldset disabled={busy || readOnly} className="stack editor-fields">
        <div className="panel stack"><label>Название<input maxLength={120} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></label>
          <label>Цель<textarea maxLength={2000} value={draft.objective ?? ""} onChange={(e) => setDraft({ ...draft, objective: e.target.value || null })} /></label>
          <label>Контекст компании<textarea maxLength={2000} value={draft.company_context ?? ""} onChange={(e) => setDraft({ ...draft, company_context: e.target.value || null })} /></label></div>
        <h3>Вопросы</h3>
        {draft.questions.map((question, index) => <fieldset className="panel question stack" key={question.id}>
          <legend>Вопрос {index + 1}</legend>
          <label>Тип вопроса<select value={question.type} onChange={(e) => updateQuestion(question.id, e.target.value === "scale" ? { type: "scale", scale_min: 1, scale_max: 5 } : { type: "text", scale_min: null, scale_max: null })}><option value="text">Текст</option><option value="scale">Шкала</option>{question.type === "single_choice" && <option value="single_choice">Один вариант</option>}{question.type === "multiple_choice" && <option value="multiple_choice">Несколько вариантов</option>}</select></label>
          <label>Текст на русском<textarea maxLength={500} value={question.text_ru} onChange={(e) => updateQuestion(question.id, { text_ru: e.target.value })} /></label>
          <label>Текст на казахском<textarea lang="kk" maxLength={500} value={question.text_kk} onChange={(e) => updateQuestion(question.id, { text_kk: e.target.value })} /></label>
          {question.type === "scale" && <div className="scale-fields"><label>Минимум шкалы<input type="number" min="0" max="10" step="1" value={question.scale_min ?? ""} onChange={(e) => updateQuestion(question.id, { scale_min: e.target.value === "" ? null : Number(e.target.value) })} /></label><label>Максимум шкалы<input type="number" min="0" max="10" step="1" value={question.scale_max ?? ""} onChange={(e) => updateQuestion(question.id, { scale_max: e.target.value === "" ? null : Number(e.target.value) })} /></label></div>}
          <label className="checkbox"><input type="checkbox" checked={question.required} onChange={(e) => updateQuestion(question.id, { required: e.target.checked })} />Обязательный вопрос</label>
          <div><button type="button" className="danger" onClick={() => setDraft({ ...draft, questions: draft.questions.filter((q) => q.id !== question.id) })} disabled={draft.questions.length <= 1}>Удалить вопрос {index + 1}</button></div>
        </fieldset>)}
        {!readOnly && <div><button type="button" className="secondary" onClick={addQuestion} disabled={draft.questions.length >= 40}>Добавить вопрос</button></div>}
      </fieldset>
      <ErrorMessage message={validation} />
      {!readOnly && <div><button disabled={busy}>Сохранить изменения</button></div>}</div>
      <aside className="panel preview" aria-labelledby="preview-heading"><h3 id="preview-heading">Предпросмотр</h3><div className="language-switch" aria-label="Язык предпросмотра"><button type="button" className={language === "ru" ? "active" : "secondary"} aria-pressed={language === "ru"} onClick={() => setLanguage("ru")}>RU</button><button type="button" className={language === "kk" ? "active" : "secondary"} aria-pressed={language === "kk"} onClick={() => setLanguage("kk")}>KZ</button></div>
        <div lang={language}><h4>{draft.title || "Название опроса"}</h4><ol className="preview-questions">{draft.questions.map((q) => <li key={q.id}><p>{(language === "ru" ? q.text_ru : q.text_kk) || "…"}{q.required && <span aria-label="обязательный вопрос"> *</span>}</p>{q.type === "scale" ? <span className="preview-answer">{q.scale_min ?? "?"} — {q.scale_max ?? "?"}</span> : q.type === "text" ? <span className="preview-answer">{language === "ru" ? "Текстовый ответ" : "Мәтіндік жауап"}</span> : <ul>{q.options?.map((option) => <li key={option.id}>{language === "ru" ? option.text_ru : option.text_kk}</li>)}</ul>}</li>)}</ol></div>
      </aside>
    </form>
  </section>;
}

export default App;
