import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError, request } from "../api";
import type { Survey } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import { Failure } from "../shared/ui/States";

type Rule = {
  id: string;
  enabled: boolean;
  departments: string[];
  survey_id: string | null;
};

type EmployeeDept = {
  department: string;
};

type Data = {
  rules: Rule[];
  logs: { at: string; email: string; rule: string; state: string }[];
};

const RULE_DESC: Record<string, { ru: string; kk: string; accent: string }> = {
  day7: {
    ru: "Уходит автоматически через 7 дней после даты выхода новичка",
    kk: "Жаңа қызметкер жұмысқа шыққаннан кейін 7-күні автоматты жіберіледі",
    accent: "#2563eb",
  },
  day30: {
    ru: "Контрольный опрос адаптации через 30 дней после старта",
    kk: "Жұмыс басталғаннан кейін 30-күні бейімделу сауалнамасы жіберіледі",
    accent: "#2563eb",
  },
  monthly: {
    ru: "Регулярный пульс-опрос раз в месяц для всей команды или выбранных отделов",
    kk: "Ай сайын бүкіл командаға немесе таңдалған бөлімдерге жіберіледі",
    accent: "var(--success)",
  },
  exit: {
    ru: "Отправляется сразу, как только статус сотрудника меняется на «Увольняется»",
    kk: "Қызметкер мәртебесі «жұмыстан кетуде» болғанда автоматты жіберіледі",
    accent: "var(--warning)",
  },
};

const STATE_BADGE: Record<string, { bg: string; fg: string }> = {
  sent: { bg: "var(--success-bg)", fg: "var(--success)" },
  console: { bg: "var(--blue-bg)", fg: "var(--blue-fg)" },
  limited: { bg: "var(--warning-bg)", fg: "var(--warning)" },
  failed: { bg: "var(--danger-bg)", fg: "var(--danger)" },
};

function RuleForm({
  rule,
  surveys,
  allDepartments,
  onSave,
}: {
  rule: Rule;
  surveys: Survey[];
  allDepartments: string[];
  onSave: (r: Rule) => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const [value, set] = useState(rule);
  const [busy, setBusy] = useState(false);

  const scenario =
    rule.id === "monthly" ? "pulse" : rule.id === "exit" ? "exit" : "onboarding";
  const meta = RULE_DESC[rule.id] ?? { ru: "", kk: "", accent: "#2563eb" };

  function toggleDepartment(dept: string) {
    const exists = value.departments.includes(dept);
    const next = exists
      ? value.departments.filter((d) => d !== dept)
      : [...value.departments, dept];
    set({ ...value, departments: next });
  }

  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          await onSave(value);
        } finally {
          setBusy(false);
        }
      }}
      style={{
        background: "var(--surface)",
        border: value.enabled ? `1px solid ${meta.accent}` : "1px solid var(--line)",
        borderTop: `3px solid ${value.enabled ? meta.accent : "var(--control-border)"}`,
        borderRadius: 14,
        padding: 18,
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 14,
      }}
    >
      <div style={{ display: "grid", gap: 12 }}>
        {/* Заголовок + аккуратный тумблер справа */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: "1.02rem" }}>{t("rule_" + rule.id)}</h3>
            <p style={{ margin: "4px 0 0", fontSize: "0.82rem", color: "var(--muted)", lineHeight: 1.4 }}>
              {isKk ? meta.kk : meta.ru}
            </p>
          </div>

          <label
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              cursor: "pointer",
              margin: 0,
              flexShrink: 0,
            }}
          >
            <input
              type="checkbox"
              checked={value.enabled}
              onChange={(e) => set({ ...value, enabled: e.target.checked })}
              style={{ position: "absolute", opacity: 0, width: 1, height: 1 }}
            />
            <span
              aria-hidden="true"
              style={{
                width: 44,
                height: 24,
                borderRadius: 999,
                background: value.enabled ? "#2563eb" : "var(--control-border)",
                position: "relative",
                transition: "background 0.15s ease",
                display: "inline-block",
              }}
            >
              <span
                style={{
                  width: 18,
                  height: 18,
                  borderRadius: "50%",
                  background: "var(--surface)",
                  position: "absolute",
                  top: 3,
                  left: value.enabled ? 23 : 3,
                  transition: "left 0.15s ease",
                  boxShadow: "0 1px 2px rgba(15,23,42,0.25)",
                }}
              />
            </span>
            <span style={{ fontSize: "0.8rem", fontWeight: 600, color: value.enabled ? "var(--blue-fg)" : "var(--muted)" }}>
              {value.enabled ? (isKk ? "Қосулы" : "Вкл") : isKk ? "Өшірулі" : "Выкл"}
            </span>
          </label>
        </div>

        {/* Выбор активного опроса */}
        <label style={{ margin: 0, display: "grid", gap: 4, fontSize: "0.84rem" }}>
          <span>{t("surveyChoice")}</span>
          <select
            required={value.enabled}
            value={value.survey_id ?? ""}
            onChange={(e) => set({ ...value, survey_id: e.target.value || null })}
          >
            <option value="">{t("selectSurvey")}</option>
            {surveys
              .filter((s) => s.scenario === scenario)
              .map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
          </select>
        </label>

        {/* Выбор отделов кликабельными чипсами для ежемесячного пульса */}
        {rule.id === "monthly" && (
          <div style={{ display: "grid", gap: 6 }}>
            <span style={{ fontSize: "0.84rem", fontWeight: 500 }}>
              {isKk ? "Бөлімдер (таңдалмаса — барлығы)" : "Отделы (если ничего не выбрано — всем)"}
            </span>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              <button
                type="button"
                onClick={() => set({ ...value, departments: [] })}
                style={{
                  padding: "4px 10px",
                  borderRadius: 999,
                  fontSize: "0.8rem",
                  border: value.departments.length === 0 ? "1px solid #2563eb" : "1px solid var(--line)",
                  background: value.departments.length === 0 ? "var(--blue-bg)" : "var(--surface)",
                  color: value.departments.length === 0 ? "var(--blue-fg)" : "var(--ink)",
                  cursor: "pointer",
                }}
              >
                {t("allDepartments")}
              </button>
              {allDepartments.map((d) => {
                const active = value.departments.includes(d);
                return (
                  <button
                    key={d}
                    type="button"
                    onClick={() => toggleDepartment(d)}
                    style={{
                      padding: "4px 10px",
                      borderRadius: 999,
                      fontSize: "0.8rem",
                      border: active ? "1px solid #2563eb" : "1px solid var(--line)",
                      background: active ? "var(--blue-bg)" : "var(--surface)",
                      color: active ? "var(--blue-fg)" : "var(--ink)",
                      cursor: "pointer",
                    }}
                  >
                    {d}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button disabled={busy} style={{ minWidth: 150 }}>
          {busy ? "..." : t("autoSave")}
        </button>
      </div>
    </form>
  );
}

export default function Automation() {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const { auth } = useSession();
  const q = useWorkspaceQuery<Data>("/automation");
  const surveys = useWorkspaceQuery<Survey[]>("/surveys");
  const employees = useWorkspaceQuery<EmployeeDept[]>("/employees");

  const [email, setEmail] = useState("");
  const [survey, setSurvey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [path, setPath] = useState("");

  const published = surveys.data?.filter((s) => s.status === "published") ?? [];
  const allDepartments = [...new Set((employees.data ?? []).map((e) => e.department))].sort();

  const error = (e: unknown) =>
    setMessage(
      e instanceof ApiError &&
        ["limited", "disabled", "failed", "noSurvey", "invalidEmail"].includes(e.message)
        ? "mail_" + e.message
        : "loadError",
    );

  async function save(r: Rule) {
    setPath("");
    try {
      await request("/automation/" + r.id, {
        method: "PUT",
        csrf: auth?.csrf_token,
        body: {
          enabled: r.enabled,
          survey_id: r.survey_id,
          departments: r.departments,
        },
      });
      await q.refetch();
      setMessage("autoSaved");
    } catch (e) {
      error(e);
    }
  }

  return (
    <section style={{ display: "grid", gap: 22 }}>
      <div>
        <h1 style={{ margin: 0 }}>{t("automation")}</h1>
        <p style={{ margin: "4px 0 0", color: "var(--muted)", fontSize: "0.9rem" }}>
          {isKk
            ? "Ережелерді бір рет қосыңыз — жүйе сауалнама сілтемелерін қызметкерлерге өзі жібереді."
            : "Настройте правила один раз — система сама отправляет анонимные ссылки нужным группам сотрудников по расписанию."}
        </p>
      </div>

      {q.error && <Failure error={q.error} />}

      {message && (
        <div
          role="status"
          style={{
            background: "var(--blue-bg)",
            border: "1px solid #bfdbfe",
            borderRadius: 10,
            padding: "12px 16px",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            fontSize: "0.9rem",
            color: "#1e3a8a",
          }}
        >
          <span>{t(message)}</span>
          {path && (
            <a href={path} className="button secondary" style={{ textDecoration: "none" }}>
              {t("employeeForm")} →
            </a>
          )}
        </div>
      )}

      {/* Сетка 2×2 из карточек правил */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
          gap: 16,
        }}
      >
        {q.data?.rules.map((r) => (
          <RuleForm
            key={r.id}
            rule={r}
            surveys={published}
            allDepartments={allDepartments}
            onSave={save}
          />
        ))}
      </div>

      {/* Тестовая отправка письма (удобно для проверки и демо на стенде) */}
      <div
        style={{
          background: "var(--surface)",
          border: "1px solid var(--line)",
          borderRadius: 14,
          padding: 18,
          display: "grid",
          gap: 12,
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: "1.08rem" }}>{t("testInvite")}</h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.84rem", color: "var(--muted)" }}>
            {isKk
              ? "Сауалнама сілтемесінің қалай келетінін өз поштаңызда тексеріңіз."
              : "Отправьте пробное приглашение на любой email, чтобы проверить, как его увидит сотрудник."}
          </p>
        </div>

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setPath("");
            try {
              const result = await request<{ state: string; path: string | null }>(
                "/automation/test",
                {
                  method: "POST",
                  csrf: auth?.csrf_token,
                  body: { email, survey_id: survey },
                },
              );
              setMessage("mail_" + result.state);
              setPath(result.path ?? "");
              await q.refetch();
            } catch (err) {
              error(err);
            } finally {
              setBusy(false);
            }
          }}
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(200px, 1fr) minmax(200px, 1fr) auto",
            gap: 12,
            alignItems: "end",
          }}
        >
          <label style={{ margin: 0, display: "grid", gap: 4, fontSize: "0.84rem" }}>
            <span>Email</span>
            <input
              type="email"
              required
              placeholder="name@company.kz"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label style={{ margin: 0, display: "grid", gap: 4, fontSize: "0.84rem" }}>
            <span>{t("surveyChoice")}</span>
            <select required value={survey} onChange={(e) => setSurvey(e.target.value)}>
              <option value="">{t("selectSurvey")}</option>
              {published.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </select>
          </label>
          <button disabled={busy} style={{ height: 42 }}>
            {busy ? "..." : t("testInvite")}
          </button>
        </form>
      </div>

      {/* Журнал отправок */}
      <div
        style={{
          background: "var(--surface)",
          border: "1px solid var(--line)",
          borderRadius: 14,
          overflow: "hidden",
        }}
      >
        <div style={{ padding: "14px 18px", borderBottom: "1px solid var(--line)" }}>
          <h2 style={{ margin: 0, fontSize: "1.05rem" }}>{t("dispatchLog")}</h2>
        </div>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.88rem" }}>
            <thead>
              <tr style={{ background: "var(--canvas)", borderBottom: "1px solid var(--line)", textAlign: "left" }}>
                <th style={{ padding: "10px 16px", color: "var(--muted)", fontSize: "0.8rem" }}>
                  {isKk ? "Уақыты" : "Время"}
                </th>
                <th style={{ padding: "10px 16px", color: "var(--muted)", fontSize: "0.8rem" }}>
                  Email
                </th>
                <th style={{ padding: "10px 16px", color: "var(--muted)", fontSize: "0.8rem" }}>
                  {isKk ? "Ереже" : "Правило"}
                </th>
                <th style={{ padding: "10px 16px", color: "var(--muted)", fontSize: "0.8rem" }}>
                  {isKk ? "Мәртебе" : "Статус"}
                </th>
              </tr>
            </thead>
            <tbody>
              {(q.data?.logs ?? []).map((r, i) => {
                const badge = STATE_BADGE[r.state] ?? { bg: "var(--primary-soft)", fg: "var(--ink)" };
                return (
                  <tr key={i} style={{ borderBottom: "1px solid #f1f5f9" }}>
                    <td style={{ padding: "10px 16px", whiteSpace: "nowrap", color: "var(--muted)" }}>
                      {new Date(r.at).toLocaleString(i18n.language)}
                    </td>
                    <td style={{ padding: "10px 16px", fontWeight: 500 }}>{r.email}</td>
                    <td style={{ padding: "10px 16px" }}>{t("rule_" + r.rule)}</td>
                    <td style={{ padding: "10px 16px", whiteSpace: "nowrap" }}>
                      <span
                        style={{
                          display: "inline-block",
                          padding: "2px 10px",
                          borderRadius: 999,
                          fontSize: "0.78rem",
                          fontWeight: 600,
                          background: badge.bg,
                          color: badge.fg,
                        }}
                      >
                        {t("mail_" + r.state)}
                      </span>
                    </td>
                  </tr>
                );
              })}
              {(q.data?.logs ?? []).length === 0 && (
                <tr>
                  <td colSpan={4} style={{ padding: 24, textAlign: "center", color: "var(--muted)" }}>
                    {isKk ? "Әзірше жіберулер жоқ" : "Отправок пока нет — включите правило или отправьте тестовое письмо выше."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}