import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { QuestionFields, answerErrors } from "./shared/ui/QuestionFields";
import type { Answers } from "./shared/ui/QuestionFields";
import { ApiError, request } from "./api";
import type { PublicSurvey as Survey } from "./api";

const messages = {
  ru: {
    start: "Начать заполнение", named: "Это именной опрос", common: "Опрос без имени", forPerson: "Участник", used: "По этому приглашению уже отправлен ответ. Повторная отправка недоступна.", expired: "Срок персональной ссылки истёк. Обратитесь к HR за новой ссылкой.", revoked: "HR отозвал эту ссылку. Обратитесь к нему за новым приглашением.", namedNetwork: "Подтверждение не получено. Ввод сохранён на экране. Повторная отправка не изменит уже принятый персональный ответ.",
    heading: "Форма обратной связи", demo: "Демонстрация — только вымышленные ответы",
    notice: "Не указывайте настоящие имена, контакты или сведения о сотрудниках. Казахские формулировки ещё требуют проверки носителем языка.",
    privacy: "Участие добровольное. Форма не запрашивает имя и учётную запись. Тестовые ответы сохраняются в базе платформы и доступны всем HR компании. Полная анонимность не гарантируется: она зависит также от содержания ответов и журналов инфраструктуры. Общая ссылка допускает повторное прохождение.",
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
    start: "Толтыруды бастау", named: "Бұл атаулы сауалнама", common: "Аты-жөнсіз сауалнама", forPerson: "Қатысушы", used: "Бұл шақыру бойынша жауап жіберілген. Қайта жіберу қолжетімсіз.", expired: "Жеке сілтеменің мерзімі аяқталды. Жаңа сілтеме үшін HR маманына хабарласыңыз.", revoked: "HR бұл сілтемені қайтарды. Жаңа шақыру үшін оған хабарласыңыз.", namedNetwork: "Растау алынбады. Енгізілген ақпарат экранда сақталды. Қайта жіберу қабылданған жеке жауапты өзгертпейді.",
    heading: "Кері байланыс нысаны", demo: "Демонстрация — тек ойдан шығарылған жауаптар",
    notice: "Нақты есімдерді, байланыс деректерін немесе қызметкерлер туралы мәліметтерді жазбаңыз. Қазақша мәтіндерді тіл маманы әлі тексеруі керек.",
    privacy: "Қатысу ерікті. Нысан аты-жөніңізді немесе есептік жазбаңызды сұрамайды. Сынақ жауаптары платформа базасында сақталады және компанияның барлық HR маманына қолжетімді. Толық анонимдікке кепілдік берілмейді: ол жауап мазмұнына және инфрақұрылым журналдарына да байланысты. Ортақ сілтеме арқылы қайта жауап беруге болады.",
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
    if (!acknowledged) { setError("acknowledge"); return; }
    sendingRef.current = true; setSending(true); setError(null);
    try {
      await request(`/public/${personal ? "invitations" : "surveys"}/${encodeURIComponent(token)}/responses`, {
        method: "POST", anonymous: true,
        body: { answers, language, synthetic_acknowledged: true },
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
      <aside className="notice"><strong>{text.demo}</strong><p>{text.notice}</p></aside>
      {loading ? <p role="status">{text.loading}</p> : sent ? <section className="panel" role="status"><h2>{text.thanks}</h2><p>{text.done}</p></section> : <>
        {error && <p id="employee-form-error" ref={errorRef} tabIndex={-1} className="error" role="alert">{text[error]}</p>}
        {!survey && !unavailable && <button type="button" onClick={() => setAttempt((value) => value + 1)}>{text.retry}</button>}
        {survey && !unavailable && !started && <section className="panel stack"><span className="badge">{personal ? text.named : text.common}</span><h2>{survey.title}</h2>{survey.objective && <p>{survey.objective}</p>}{personal && <p><strong>{text.forPerson}: {survey.person_name}</strong></p>}<p className="privacy-copy">{survey.participation ? language === "ru" ? survey.participation.notice_ru : survey.participation.notice_kk : text.privacy}</p><div><button type="button" onClick={() => setStarted(true)}>{text.start}</button></div></section>}
        {survey && !unavailable && started && <form className="stack" noValidate onSubmit={submit}>
          <section className="panel"><h2>{survey.title}</h2>{survey.objective && <p>{survey.objective}</p>}<p className="privacy-copy">{survey.participation ? language === "ru" ? survey.participation.notice_ru : survey.participation.notice_kk : text.privacy}</p>{personal && <p><strong>{text.forPerson}: {survey.person_name}</strong></p>}</section>
          <fieldset disabled={sending} className="stack editor-fields">
            <QuestionFields questions={survey.questions} answers={answers} onChange={setAnswers} language={language} prefix="employee" errors={fieldErrors} />
            <label className="checkbox panel"><input id="employee-ack" type="checkbox" aria-describedby={error === "acknowledge" ? "employee-form-error" : undefined} checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />{text.ack}</label>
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
