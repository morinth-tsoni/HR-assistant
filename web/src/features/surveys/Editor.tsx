import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type { Question, Survey } from "../../api";
import { historical, choiceDraft, editable } from "./rules";
function ErrorMessage({ message }: { message: string }) { return message ? <p className="error" role="alert">{message}</p> : null; }

export default function Editor({ survey, busy, onSave, onChange }: { survey: Survey; busy: boolean; onSave: (survey: Survey) => void; onChange?: (draft: Survey) => void }) {
  const [draft, setDraft] = useState<Survey>(survey);
  const [validation, setValidation] = useState("");
  const [language, setLanguage] = useState<"ru" | "kk">("ru");
  const readOnly = !editable(survey);
  useEffect(() => { onChange?.(draft); }, [draft, onChange]);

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
          <label>Тип вопроса<select aria-label="Тип вопроса" value={question.type} onChange={(e) => updateQuestion(question.id, e.target.value === "scale" ? { type: "scale", scale_min: 1, scale_max: 5 } : { type: "text", scale_min: null, scale_max: null })}><option value="text">Текст</option><option value="scale">Шкала</option>{question.type === "single_choice" && <option value="single_choice">Один вариант</option>}{question.type === "multiple_choice" && <option value="multiple_choice">Несколько вариантов</option>}</select></label>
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
