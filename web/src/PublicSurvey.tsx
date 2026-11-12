import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { ApiError, request } from "./api";
import type { PublicSurvey as Survey } from "./api";

const messages = {
  ru: {
    heading: "Форма обратной связи", demo: "Демонстрация — только вымышленные ответы",
    notice: "Не указывайте настоящие имена, контакты или сведения о сотрудниках. Казахские формулировки ещё требуют проверки носителем языка.",
    privacy: "Участие добровольное. Форма не запрашивает имя и учётную запись. Тестовые ответы сохраняются в базе платформы и доступны её администраторам. Полная анонимность не гарантируется: она зависит также от содержания ответов и журналов инфраструктуры. Общая ссылка допускает повторное прохождение.",
    loading: "Загружаем опрос…", retry: "Повторить загрузку", send: "Отправить ответ", sending: "Отправляем…",
    ack: "Я использую только вымышленные данные для демонстрации",
    required: "Обязательный вопрос", optional: "Необязательный вопрос", clear: "Очистить выбор",
    missing: "Заполните обязательные вопросы.", invalid: "Выберите оценку в пределах шкалы.",
    acknowledge: "Подтвердите использование только вымышленных данных.",
    network: "Не удалось получить подтверждение от сервера. Введённые ответы сохранены в форме. При повторной отправке возможен дубликат.",
    loadError: "Не удалось загрузить опрос. Проверьте соединение и попробуйте снова.",
    notFound: "Опрос не найден или ссылка недействительна.", closed: "Сбор ответов закрыт.", disabled: "Демонстрационный сбор сейчас выключен.",
    rejected: "Ответ не принят. Проверьте обязательные поля и границы шкал.",
    thanks: "Ответ отправлен", done: "Спасибо за участие в демонстрации. Вымышленный ответ сохранён.",
  },
  kk: {
    heading: "Кері байланыс нысаны", demo: "Демонстрация — тек ойдан шығарылған жауаптар",
    notice: "Нақты есімдерді, байланыс деректерін немесе қызметкерлер туралы мәліметтерді жазбаңыз. Қазақша мәтіндерді тіл маманы әлі тексеруі керек.",
    privacy: "Қатысу ерікті. Нысан аты-жөніңізді немесе есептік жазбаңызды сұрамайды. Сынақ жауаптары платформа базасында сақталады және оның әкімшілеріне қолжетімді. Толық анонимдікке кепілдік берілмейді: ол жауап мазмұнына және инфрақұрылым журналдарына да байланысты. Ортақ сілтеме арқылы қайта жауап беруге болады.",
    loading: "Сауалнама жүктелуде…", retry: "Қайта жүктеу", send: "Жауапты жіберу", sending: "Жіберілуде…",
    ack: "Демонстрация үшін тек ойдан шығарылған деректерді қолданамын",
    required: "Міндетті сұрақ", optional: "Міндетті емес сұрақ", clear: "Таңдауды тазарту",
    missing: "Міндетті сұрақтарға жауап беріңіз.", invalid: "Шкала шегіндегі бағаны таңдаңыз.",
    acknowledge: "Тек ойдан шығарылған деректерді қолданатыныңызды растаңыз.",
    network: "Серверден растау алынбады. Жауаптар нысанда сақталды. Қайта жіберсеңіз, қайталанған жауап пайда болуы мүмкін.",
    loadError: "Сауалнама жүктелмеді. Қосылымды тексеріп, қайталап көріңіз.",
    notFound: "Сауалнама табылмады немесе сілтеме жарамсыз.", closed: "Жауап жинау аяқталды.", disabled: "Демонстрациялық жинау қазір өшірулі.",
    rejected: "Жауап қабылданбады. Міндетті өрістер мен шкала шектерін тексеріңіз.",
    thanks: "Жауап жіберілді", done: "Демонстрацияға қатысқаныңызға рақмет. Ойдан шығарылған жауап сақталды.",
  },
};

type ErrorKey = "notFound" | "closed" | "disabled" | "network" | "loadError" | "rejected" | "missing" | "invalid" | "acknowledge";

export default function PublicSurvey({ token }: { token: string }) {
  const [language, setLanguage] = useState<"ru" | "kk">("ru");
  const [survey, setSurvey] = useState<Survey | null>(null);
  const [answers, setAnswers] = useState<Record<string, number | string>>({});
  const [acknowledged, setAcknowledged] = useState(false);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<ErrorKey | null>(null);
  const [attempt, setAttempt] = useState(0);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const text = messages[language];
  const unavailable = error === "notFound" || error === "closed" || error === "disabled";

  useEffect(() => { if (error && !loading) errorRef.current?.focus(); }, [error, loading]);

  useEffect(() => {
    let active = true;
    setLoading(true); setError(null);
    request<Survey>(`/public/surveys/${encodeURIComponent(token)}`, { anonymous: true })
      .then((result) => { if (active) setSurvey(result); })
      .catch((err: unknown) => { if (active) setError(statusError(err, "loadError")); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, attempt]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!survey || sending) return;
    for (const question of survey.questions) {
      const value = answers[question.id];
      if (value === undefined || (typeof value === "string" && !value.trim())) {
        if (question.required) { setError("missing"); return; }
      } else if (question.type === "scale" && (typeof value !== "number" || !Number.isInteger(value) || value < question.scale_min! || value > question.scale_max!)) {
        setError("invalid"); return;
      }
    }
    if (!acknowledged) { setError("acknowledge"); return; }
    setSending(true); setError(null);
    try {
      await request(`/public/surveys/${encodeURIComponent(token)}/responses`, {
        method: "POST", anonymous: true,
        body: { answers, language, synthetic_acknowledged: true },
      });
      setSent(true);
    } catch (err) { setError(statusError(err, err instanceof ApiError ? "rejected" : "network")); }
    finally { setSending(false); }
  }

  return <div className="app-shell" lang={language}>
    <header className="header"><div><p className="eyebrow">HR Platform</p><h1>{text.heading}</h1></div>
      <div className="language-switch" aria-label="Язык / Тіл"><button type="button" aria-pressed={language === "ru"} className={language === "ru" ? "active" : "secondary"} onClick={() => setLanguage("ru")}>RU</button><button type="button" aria-pressed={language === "kk"} className={language === "kk" ? "active" : "secondary"} onClick={() => setLanguage("kk")}>KZ</button></div>
    </header>
    <main className="content public-content">
      <aside className="notice"><strong>{text.demo}</strong><p>{text.notice}</p></aside>
      {loading ? <p role="status">{text.loading}</p> : sent ? <section className="panel" role="status"><h2>{text.thanks}</h2><p>{text.done}</p></section> : <>
        {error && <p ref={errorRef} tabIndex={-1} className="error" role="alert">{text[error]}</p>}
        {!survey && !unavailable && <button type="button" onClick={() => setAttempt((value) => value + 1)}>{text.retry}</button>}
        {survey && !unavailable && <form className="stack" noValidate onSubmit={submit}>
          <section className="panel"><h2>{survey.title}</h2>{survey.objective && <p>{survey.objective}</p>}<p className="privacy-copy">{text.privacy}</p></section>
          <fieldset disabled={sending} className="stack editor-fields">
            {survey.questions.map((question, index) => <fieldset key={question.id} className="panel question stack">
              <legend>{index + 1}. {language === "ru" ? question.text_ru : question.text_kk}</legend>
              <p className="optional">{question.required ? text.required : text.optional}</p>
              {question.type === "scale" ? <><div className="scale-options">{Array.from({ length: question.scale_max! - question.scale_min! + 1 }, (_, offset) => question.scale_min! + offset).map((value) => <label className="scale-option" key={value}><input type="radio" name={question.id} value={value} required={question.required} checked={answers[question.id] === value} onChange={() => setAnswers((current) => ({ ...current, [question.id]: value }))} /><span>{value}</span></label>)}</div>{!question.required && <button type="button" className="link-button" onClick={() => setAnswers((current) => { const next = { ...current }; delete next[question.id]; return next; })}>{text.clear}</button>}</> : <textarea aria-label={language === "ru" ? question.text_ru : question.text_kk} required={question.required} maxLength={4000} value={answers[question.id] ?? ""} onChange={(event) => setAnswers((current) => ({ ...current, [question.id]: event.target.value }))} />}
            </fieldset>)}
            <label className="checkbox panel"><input type="checkbox" checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />{text.ack}</label>
            <div><button disabled={sending}>{sending ? text.sending : text.send}</button></div>
          </fieldset>
        </form>}
      </>}
    </main>
  </div>;
}

function statusError(error: unknown, fallback: ErrorKey): ErrorKey {
  if (error instanceof ApiError) {
    if (error.status === 404) return "notFound";
    if (error.status === 410) return "closed";
    if (error.status === 503) return "disabled";
  }
  return fallback;
}
