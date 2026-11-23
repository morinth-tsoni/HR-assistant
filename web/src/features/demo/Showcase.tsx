import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import i18n from "../../app/i18n";
import { useSession, useWorkspaceQuery } from "../../app/session";
import { Failure, Loading } from "../../shared/ui/States";
import styles from "./Showcase.module.css";

const ru = {
  demoCompany: "Пример компании (72 сотрудника)",
  demoAdapt: "1. Новичок: ответ и быстрая задача",
  demoPulse: "2. Команда: сравнение двух опросов",
  demoExit: "3. Увольнения: главные причины ухода",
  demoForm: "Открыть анкету глазами сотрудника",
  demoClosed: "Демо-опрос закрыт.",
};

const kk: typeof ru = {
  demoCompany: "Компания мысалы (72 қызметкер)",
  demoAdapt: "1. Жаңа қызметкер: жауап пен тапсырма",
  demoPulse: "2. Команда: екі сауалнаманы салыстыру",
  demoExit: "3. Жұмыстан кету: негізгі себептер",
  demoForm: "Қызметкер сауалнамасын ашу",
  demoClosed: "Демо-сауалнама жабық.",
};

i18n.addResourceBundle("ru", "translation", ru, true, true);
i18n.addResourceBundle("kk", "translation", kk, true, true);

export type ShowcaseData =
  | { installed: false }
  | {
      installed: true;
      version: number;
      anchor_date: string;
      company_ru: string;
      company_kk: string;
      context_headcount: number;
      routes: Record<"adaptation" | "pulse" | "exit" | "effect" | "pending_effect" | "early_response", string>;
      public_form: string | null;
    };

export default function Showcase() {
  const session = useSession();
  const { t, i18n } = useTranslation();
  const demo = !!session.identity?.demo_mode;
  const query = useWorkspaceQuery<ShowcaseData>("/demo/showcase", demo);
  if (!demo) return null;
  if (query.isPending) return <div className={styles.loading}><Loading /></div>;
  if (query.error) return <Failure error={query.error} retry={() => { void query.refetch(); }} />;
  if (!query.data.installed) return null;
  const data = query.data;

  return (
    <section className={styles.showcase} aria-label={t("demoCompany")}>
      <div className={styles.heading}>
        <div>
          <p>{t("demoCompany")}</p>
          <h2>{i18n.language === "kk" ? data.company_kk : data.company_ru}</h2>
        </div>
      </div>
      <div className={styles.routes}>
        {(["adaptation", "pulse", "exit"] as const).map((key, index) => (
          <Link key={key} to={data.routes[key]}>
            <span>0{index + 1}</span>
            <strong>{t({ adaptation: "demoAdapt", pulse: "demoPulse", exit: "demoExit" }[key])}</strong>
            <span aria-hidden="true">→</span>
          </Link>
        ))}
      </div>
      <div className={styles.footer}>
        {data.public_form ? (
          <Link className="button secondary" to={data.public_form} target="_blank" rel="noopener">
            {t("demoForm")} ↗
          </Link>
        ) : (
          <p>{t("demoClosed")}</p>
        )}
      </div>
    </section>
  );
}