import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { QuestionFields, answerErrors } from "./shared/ui/QuestionFields";
import type { Answers } from "./shared/ui/QuestionFields";
import { ApiError, request } from "./api";
import type { PublicSurvey as Survey } from "./api";

const messages = {
  ru: {
    start: "Начать заполнение", named: "Опрос по личной ссылке", common: "Опрос без имени", forPerson: "Сотрудник", used: "По этой ссылке ответ уже отправлен.", expired: "Срок действия ссылки истёк. Обратитесь к HR за новой ссылкой.", revoked: "HR отозвал эту ссылку. Обратитесь за новым приглашением.", namedNetwork: "Не удалось получить ответ от сервера. Ваш текст остался на экране — попробуйте ещё раз.",
    heading: "Форма обратной связи", demo: "Демонстрация — только вымышленные ответы",
    notice: "Не указывайте настоящие имена, контакты или сведения о сотрудниках.",
    privacy: "Участие добровольное. Форма не запрашивает имя и пароль. Ваши ответы помогут улучшить работу в компании.",
    loading: "Загружаем опрос…", retry: "Повторить загрузку", send: "Отправить ответ", sending: "Отправляем…",
    ack: "Я использую только вымышленные данные для демонстрации",
    required: "Обязательный вопрос", optional: "Необязательный вопрос", clear: "Очистить выбор",
    missing: "Заполните обязательные вопросы.", invalid: "Выберите оценку в пределах шкалы.",
    acknowledge: "Подтвердите использование только вымышленных данных.",
    network: "Не удалось получить ответ от сервера. Введённые ответы остались на экране — попробуйте ещё раз.",
    loadError: "Не удалось загрузить опрос. Проверьте интернет и попробуйте снова.",
    notFound: "Опрос не найден или ссылка недействительна.", closed: "Сбор ответов уже закрыт.", disabled: "Сбор ответов сейчас выключен.",
    rejected: "Ответ не принят. Проверьте обязательные поля и шкалы.",
    thanks: "Ответ отправлен", doneDemo: "Спасибо за участие в демонстрации. Вымышленный ответ сохранён.", doneLive: "Спасибо! Ваш ответ сохранён.",
  },
  kk: {
    start: "Толтыруды бастау", named: "Жеке сілтемемен сауалнама", common: "Аты-жөнсіз сауалнама", forPerson: "Қызметкер", used: "Бұл сілтеме бойынша жауап жіберілген.", expired: "Сілтеменің мерзімі аяқталды. HR маманынан жаңа сілтеме сұраңыз.", revoked: "HR бұл сілтемені қайтарды. Жаңа шақыру сұраңыз.", namedNetwork: "Серверден жауап келмеді. Мәтініңіз экранда қалды — қайталап көріңіз.",
    heading: "Кері байланыс нысаны", demo: "Демонстрация — тек ойдан шығарылған жауаптар",
    notice: "Нақты есімдер мен байланыс деректерін жазбаңыз.",
    privacy: "Қатысу ерікті. Нысан аты-жөніңізді немесе құпиясөзді сұрамайды. Жауаптарыңыз компания жұмысын жақсартуға көмектеседі.",
    loading: "Сауалнама жүктелуде…", retry: "Қайта жүктеу", send: "Жауапты жіберу", sending: "Жіберілуде…",
    ack: "Демонстрация үшін тек ойдан шығарылған деректерді қолданамын",
    required: "Міндетті сұрақ", optional: "Міндетті емес сұрақ", clear: "Таңдауды тазарту",
    missing: "Міндетті сұрақтарға жауап беріңіз.", invalid: "Шкала шегіндегі бағаны таңдаңыз.",
    acknowledge: "Тек ойдан шығарылған деректерді қолданатыныңызды растаңыз.",
    network: "Серверден жауап келмеді. Жауаптарыңыз экранда қалды — қайталап көріңіз.",
    loadError: "Сауалнама жүктелмеді. Интернетті тексеріп, қайталап көріңіз.",
    notFound: "Сауалнама табылмады немесе сілтеме жарамсыз.", closed: "Жауап жинау аяқталды.", disabled: "Жауап жинау қазір өшірулі.",
    rejected: "Жауап қабылданбады. Міндетті өрістерді тексеріңіз.",
    thanks: "Жауап жіберілді", doneDemo: "Демонстрацияға қатысқаныңызға рақмет. Ойдан шығарылған жауап сақталды.", doneLive: "Рақмет! Жауабыңыз сақталды.",
  },
};

type ErrorKey = "notFound" | "closed" | "disabled" | "network" | "loadError" | "rejected" | "missing" | "invalid" | "acknowledge" | "used" | "expired" | "revoked" | "namedNetwork";

export default function PublicSurvey({ token, personal = false }: { token: string; personal?: boolean }) {
  const [language, setLanguage] = useState<"ru" | "kk">("ru");
  const [survey, setSurvey] = useState<Survey | null>(null);
  const [started, setStarted] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const sendingRef = useRef(false);
  const [answers, setAnswers] = useState<Answers>({});
  const [acknowledged, setAcknowledged] = useState(false);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<ErrorKey | null>(null);
  const [attempt, setAttempt] = useState(0);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const text = messages[language];
  const isLive = survey?.collection_mode === "live";
  const unavailable = error === "notFound" || error === "closed" || error === "disabled" || error === "used" || error === "expired" || error === "revoked";

  useEffect(() => {
    if (!error || loading) return;
    const first = Object.keys(fieldErrors)[0];
    if (first) document.getElementById(`employee-${first}`)?.focus();
    else if (error === "acknowledge") document.getElementById("employee-ack")?.focus();
    else errorRef.current?.focus();
  }, [error, loading, fieldErrors]);

  useEffect(() => {
    let active = true;
    setLoading(true); setError(null);
    request<Survey>(`/public/${personal ? "invitations" : "surveys"}/${encodeURIComponent(token)}`, { anonymous: true })
      .then((result) => { if (active) setSurvey(result); })
      .catch((err: unknown) => { if (active) setError(statusError(err, "loadError")); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, personal, attempt]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!survey || !started || sendingRef.current) return;
    const invalid = answerErrors(survey.questions, answers, language); setFieldErrors(invalid);
    if (Object.keys(invalid).length) { setError("missing"); return; }
    if (!isLive && !acknowledged) { setError("acknowledge"); return; }
    sendingRef.current = true; setSending(true); setError(null);
    try {
      await request(`/public/${personal ? "invitations" : "surveys"}/${encodeURIComponent(token)}/responses`, {
        method: "POST", anonymous: true,
        body: { answers, language, synthetic_acknowledged: !isLive },
      });
      setSent(true);
    } catch (err) { setError(statusError(err, err instanceof ApiError ? "rejected" : personal ? "namedNetwork" : "network")); }
    finally { sendingRef.current = false; setSending(false); }
  }

  return <div className="app-shell" lang={language}>
    <header className="header"><div><p className="eyebrow">HR Platform</p><h1>{text.heading}</h1></div>
      <div className="language-switch" aria-label="Язык / Тіл"><button type="button" aria-pressed={language === "ru"} className={language === "ru" ? "active" : "secondary"} disabled={sending} onClick={() => { setLanguage("ru"); if (!unavailable) setError(null); setFieldErrors({}); }}>RU</button><button type="button" aria-pressed={language === "kk"} className={language === "kk" ? "active" : "secondary"} disabled={sending} onClick={() => { setLanguage("kk"); if (!unavailable) setError(null); setFieldErrors({}); }}>KZ</button></div>
    </header>
    <main className="content public-content">
      {!isLive && <aside className="notice"><strong>{text.demo}</strong><p>{text.notice}</p></aside>}
      {loading ? <p role="status">{text.loading}</p> : sent ? <section className="panel" role="status"><h2>{text.thanks}</h2><p>{isLive ? text.doneLive : text.doneDemo}</p></section> : <>
        {error && <p id="employee-form-error" ref={errorRef} tabIndex={-1} className="error" role="alert">{text[error]}</p>}
        {!survey && !unavailable && <button type="button" onClick={() => setAttempt((value) => value + 1)}>{text.retry}</button>}
        {survey && !unavailable && !started && <section className="panel stack"><span className="badge">{personal ? text.named : text.common}</span><h2>{survey.title}</h2>{survey.objective && <p>{survey.objective}</p>}{personal && <p><strong>{text.forPerson}: {survey.person_name}</strong></p>}<p className="privacy-copy">{survey.participation ? language === "ru" ? survey.participation.notice_ru : survey.participation.notice_kk : text.privacy}</p><div><button type="button" onClick={() => setStarted(true)}>{text.start}</button></div></section>}
        {survey && !unavailable && started && <form className="stack" noValidate onSubmit={submit}>
          <section className="panel"><h2>{survey.title}</h2>{survey.objective && <p>{survey.objective}</p>}<p className="privacy-copy">{survey.participation ? language === "ru" ? survey.participation.notice_ru : survey.participation.notice_kk : text.privacy}</p>{personal && <p><strong>{text.forPerson}: {survey.person_name}</strong></p>}</section>
          <fieldset disabled={sending} className="stack editor-fields">
            <QuestionFields questions={survey.questions} answers={answers} onChange={setAnswers} language={language} prefix="employee" errors={fieldErrors} />
            {!isLive && <label className="checkbox panel"><input id="employee-ack" type="checkbox" aria-describedby={error === "acknowledge" ? "employee-form-error" : undefined} checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />{text.ack}</label>}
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
    if (error.status === 409 && error.message === "invitation_used") return "used";
    if (error.status === 410) return error.message === "invitation_expired" ? "expired" : error.message === "invitation_revoked" ? "revoked" : "closed";
    if (error.status === 503) return "disabled";
  }
  return fallback;
}