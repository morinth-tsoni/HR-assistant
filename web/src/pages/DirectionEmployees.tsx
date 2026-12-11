import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useWorkspaceQuery } from "../app/session";
import type { Direction } from "../features/surveys/directions";
import { Failure, Loading } from "../shared/ui/States";
import { DirectionTabs, PageHeading } from "./Workspace";

type Person = {
  id: string;
  full_name: string;
  email: string;
  department: string;
  position: string | null;
  segment: string | null;
  hire_date: string;
  status: string;
};

function daysSince(isoDate: string): number {
  const start = new Date(isoDate + "T00:00:00");
  const now = new Date();
  return Math.max(0, Math.floor((now.getTime() - start.getTime()) / 86_400_000));
}

function onboardingStage(days: number, isKk: boolean): { label: string; bg: string; fg: string } {
  if (days < 7) return { label: isKk ? `${days} күн · 7-күн күтілуде` : `${days} дн. · Ждёт 7-й день`, bg: "var(--blue-bg)", fg: "var(--blue-fg)" };
  if (days < 30) return { label: isKk ? `${days} күн · 7-күн өтті` : `${days} дн. · Чек-ин 7 дн.`, bg: "var(--success-bg)", fg: "var(--success)" };
  return { label: isKk ? `${days} күн · 30-күн кезеңі` : `${days} дн. · Чек-ин 30 дн.`, bg: "var(--violet-bg)", fg: "var(--violet-fg)" };
}

export function SyncedEmployeeList({ direction }: { direction: Direction }) {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const segment = direction.scenario === "pulse" ? "team" : direction.scenario;

  const query = useWorkspaceQuery<Person[]>(`/employees?segment=${segment}`);
  const [dept, setDept] = useState("");
  const [search, setSearch] = useState("");

  const all = query.data ?? [];
  const departments = [...new Set(all.map((p) => p.department))].sort();
  const needle = search.trim().toLowerCase();
  const filtered = all.filter(
    (p) =>
      (!dept || p.department === dept) &&
      (!needle ||
        p.full_name.toLowerCase().includes(needle) ||
        p.email.toLowerCase().includes(needle) ||
        (p.position ?? "").toLowerCase().includes(needle)),
  );

  return (
    <div style={{ display: "grid", gap: 14, marginBottom: 28 }}>
      <div
        style={{
          background: "var(--surface)",
          border: "1px solid var(--line)",
          borderRadius: 14,
          padding: "14px 18px",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
        }}
      >
        <div>
          <strong style={{ fontSize: "1rem" }}>
            {isKk
              ? `Базадан автоматты іріктелді: ${all.length} қызметкер (${departments.length} бөлім)`
              : `Автоматически из базы Excel: ${all.length} чел. (${departments.length} отд.)`}
          </strong>
          <div style={{ fontSize: "0.84rem", color: "var(--muted)", marginTop: 2 }}>
            {segment === "onboarding"
              ? isKk
                ? "Жұмысқа шыққанына 90 күннен аз барлық қызметкерлер."
                : "Все сотрудники со стажем меньше 90 дней попадают сюда сами после загрузки таблицы."
              : segment === "team"
                ? isKk
                  ? "Негізгі штаттағы барлық белсенді қызметкерлер."
                  : "Вся основная команда (стаж от 90 дней) синхронизируется из общей таблицы."
                : isKk
                  ? "«Жұмыстан кетуде» мәртебесі бар қызметкерлер."
                  : "Сотрудники со статусом «Увольняется» попадают сюда автоматически."}
          </div>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <Link className="button secondary" to="/employees" style={{ textDecoration: "none" }}>
            {isKk ? "Кестені жаңарту" : "Обновить Excel"}
          </Link>
          <Link className="button secondary" to="/automation" style={{ textDecoration: "none" }}>
            {isKk ? "Автотарату" : "Авторассылка"}
          </Link>
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(200px, 1.4fr) minmax(180px, 1fr)",
          gap: 12,
        }}
      >
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={isKk ? "Аты-жөні, email немесе лауазым..." : "Поиск по имени, email или должности..."}
        />
        <select value={dept} onChange={(e) => setDept(e.target.value)}>
          <option value="">{t("allDepartments")}</option>
          {departments.map((d) => (
            <option key={d}>{d}</option>
          ))}
        </select>
      </div>

      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <Failure error={query.error} retry={() => query.refetch()} />
      ) : (
        <div
          style={{
            background: "var(--surface)",
            border: "1px solid var(--line)",
            borderRadius: 14,
            overflow: "hidden",
          }}
        >
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.9rem" }}>
              <thead>
                <tr style={{ background: "var(--canvas)", borderBottom: "1px solid var(--line)", textAlign: "left" }}>
                  <th style={{ padding: "12px 16px", color: "var(--muted)", fontSize: "0.8rem" }}>
                    {t("full_name")} / Email
                  </th>
                  <th style={{ padding: "12px 16px", color: "var(--muted)", fontSize: "0.8rem" }}>
                    {t("department")} / {t("position")}
                  </th>
                  <th style={{ padding: "12px 16px", color: "var(--muted)", fontSize: "0.8rem", whiteSpace: "nowrap" }}>
                    {t("hire_date")}
                  </th>
                  <th style={{ padding: "12px 16px", color: "var(--muted)", fontSize: "0.8rem", whiteSpace: "nowrap" }}>
                    {segment === "onboarding"
                      ? isKk ? "Бейімделу кезеңі" : "Этап адаптации"
                      : t("status")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((p) => {
                  const stage = segment === "onboarding" ? onboardingStage(daysSince(p.hire_date), isKk) : null;
                  return (
                    <tr key={p.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "12px 16px" }}>
                        <div style={{ fontWeight: 600, color: "var(--ink)" }}>{p.full_name}</div>
                        <div style={{ fontSize: "0.8rem", color: "var(--muted)", marginTop: 2 }}>{p.email}</div>
                      </td>
                      <td style={{ padding: "12px 16px" }}>
                        <div style={{ fontWeight: 500, color: "var(--ink)" }}>{p.department}</div>
                        <div style={{ fontSize: "0.8rem", color: "var(--muted)", marginTop: 2 }}>
                          {p.position || "—"}
                        </div>
                      </td>
                      <td style={{ padding: "12px 16px", whiteSpace: "nowrap", color: "var(--muted)" }}>
                        {p.hire_date}
                      </td>
                      <td style={{ padding: "12px 16px", whiteSpace: "nowrap" }}>
                        {stage ? (
                          <span
                            style={{
                              display: "inline-block",
                              padding: "3px 10px",
                              borderRadius: 999,
                              fontSize: "0.78rem",
                              fontWeight: 600,
                              background: stage.bg,
                              color: stage.fg,
                            }}
                          >
                            {stage.label}
                          </span>
                        ) : (
                          <span style={{ fontSize: "0.85rem", fontWeight: 500 }}>{t("emp_" + p.status)}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {filtered.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ padding: 28, textAlign: "center", color: "var(--muted)" }}>
                      {isKk ? "Бұл бағытта қызметкерлер жоқ" : "В этом направлении пока нет сотрудников — загрузите таблицу в разделе «Сотрудники»."}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

export default function DirectionEmployees({ direction }: { direction: Direction }) {
  const { t } = useTranslation();
  return (
    <>
      <PageHeading
        title={t(direction.name)}
        copy={t(direction.description)}
        create={`/surveys/new?scenario=${direction.scenario}`}
      />
      <DirectionTabs direction={direction} />
      <SyncedEmployeeList direction={direction} />
    </>
  );
}