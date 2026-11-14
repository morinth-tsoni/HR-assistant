import type { Question } from "../../api";

export type Answers = Record<string, string | number | string[]>;
const copy = {
  ru: { required: "Обязательный вопрос", optional: "Необязательный вопрос", clear: "Очистить выбор", one: "Выберите один вариант", many: "Можно выбрать несколько вариантов", missing: "Ответьте на обязательный вопрос.", invalid: "Проверьте ответ и доступные варианты." },
  kk: { required: "Міндетті сұрақ", optional: "Міндетті емес сұрақ", clear: "Таңдауды тазарту", one: "Бір нұсқаны таңдаңыз", many: "Бірнеше нұсқаны таңдауға болады", missing: "Міндетті сұраққа жауап беріңіз.", invalid: "Жауап пен қолжетімді нұсқаларды тексеріңіз." },
};
export function answerErrors(questions: Question[], answers: Answers, language: "ru" | "kk") {
  const errors: Record<string, string> = {};
  for (const question of questions) {
    const value = answers[question.id];
    if (value === undefined || typeof value === "string" && !value.trim() || Array.isArray(value) && value.length === 0) {
      if (question.required) errors[question.id] = copy[language].missing;
      continue;
    }
    const ids = new Set(question.options?.map((option) => option.id));
    const valid = question.type === "scale" ? typeof value === "number" && Number.isInteger(value) && value >= question.scale_min! && value <= question.scale_max!
      : question.type === "text" ? typeof value === "string" && value.length <= 4000
      : question.type === "single_choice" ? typeof value === "string" && ids.has(value)
      : Array.isArray(value) && new Set(value).size === value.length && value.every((id) => ids.has(id));
    if (!valid) errors[question.id] = copy[language].invalid;
  }
  return errors;
}
export function QuestionFields({ questions, answers, onChange, language, prefix, errors = {} }: { questions: Question[]; answers: Answers; onChange: (answers: Answers) => void; language: "ru" | "kk"; prefix: string; errors?: Record<string, string> }) {
  const text = copy[language];
  function set(id: string, value?: Answers[string]) { const next = { ...answers }; if (value === undefined) delete next[id]; else next[id] = value; onChange(next); }
  return <>{questions.map((question, index) => {
    const wording = language === "ru" ? question.text_ru : question.text_kk;
    const errorId = `${prefix}-${question.id}-error`;
    return <div className="panel question" key={question.id}><fieldset id={`${prefix}-${question.id}`} tabIndex={-1} className="question-fields stack" aria-describedby={errors[question.id] ? errorId : undefined}>
      <legend>{index + 1}. {wording || "…"}</legend><p className="optional">{question.required ? text.required : text.optional}{question.type === "single_choice" ? ` · ${text.one}` : question.type === "multiple_choice" ? ` · ${text.many}` : ""}</p>
      {question.type === "scale" ? <div className="scale-options">{Array.from({ length: Math.max(0, Math.min(11, (question.scale_max ?? 0) - (question.scale_min ?? 0) + 1)) }, (_, offset) => (question.scale_min ?? 0) + offset).map((value) => <label className="scale-option" key={value}><input type="radio" name={`${prefix}-${question.id}`} value={value} checked={answers[question.id] === value} aria-invalid={!!errors[question.id]} onChange={() => set(question.id, value)} /><span>{value}</span></label>)}</div>
      : question.type === "text" ? <textarea aria-label={wording} aria-invalid={!!errors[question.id]} aria-describedby={errors[question.id] ? errorId : undefined} maxLength={4000} value={typeof answers[question.id] === "string" ? answers[question.id] as string : ""} onChange={(event) => set(question.id, event.target.value)} />
      : <div className="choice-options">{question.options?.map((option) => <label className="checkbox choice-option" key={option.id}><input type={question.type === "single_choice" ? "radio" : "checkbox"} name={`${prefix}-${question.id}`} checked={question.type === "single_choice" ? answers[question.id] === option.id : Array.isArray(answers[question.id]) && (answers[question.id] as string[]).includes(option.id)} aria-invalid={!!errors[question.id]} onChange={(event) => {
        if (question.type === "single_choice") set(question.id, option.id);
        else { const current = Array.isArray(answers[question.id]) ? answers[question.id] as string[] : []; set(question.id, event.target.checked ? [...current, option.id] : current.filter((id) => id !== option.id)); }
      }} />{language === "ru" ? option.text_ru : option.text_kk}</label>)}</div>}
      {question.type !== "text" && !question.required && <div><button className="link-button" type="button" onClick={() => set(question.id)}>{text.clear}</button></div>}
      {errors[question.id] && <p id={errorId} className="field-error">{errors[question.id]}</p>}
    </fieldset></div>;
  })}</>;
}
