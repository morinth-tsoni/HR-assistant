import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { request } from "../../api";
import { useSession, useWorkspaceQuery } from "../../app/session";
import { Failure, Loading } from "../../shared/ui/States";

type Cell = { hidden: boolean; score?: number | null; rate?: number | null };
type Summary = { summary?: string; recommendations?: string[]; state: string };
type Dimensions = {
  motivation: number;
  satisfaction: number;
  workload: number;
  burnout_risk: number;
};
type Group = {
  department: string;
  points: Cell[];
  ai?: Summary;
  risk?: string;
  reasons?: string[];
  dimensions?: Dimensions;
};
type OnboardingData = {
  total: number;
  by_department: { department: string; count: number }[];
  problems: { label: string; score: number; responses: number }[];
};
type ExitsData = {
  total_employees: number;
  leaving_count: number;
  turnover_rate: number;
  by_department: { department: string; leaving: number; total: number; rate: number }[];
  responses: number;
  reasons: { label: string; count: number; percent: number }[];
};
type Data = {
  ai_available?: boolean;
  months: string[];
  company: Cell[];
  departments: Group[];
  active: number;
  onboarding?: OnboardingData;
  exits?: ExitsData;
};

type TabKey = "team" | "onboarding" | "exit";

const RISK_COLORS: Record<string, { bg: string; fg: string; stroke: string; border: string }> = {
  green: { bg: "var(--success-bg)", fg: "var(--success)", stroke: "#16a34a", border: "#bbf7d0" },
  yellow: { bg: "var(--warning-bg)", fg: "var(--warning)", stroke: "#d97706", border: "#fde68a" },
  red: { bg: "var(--danger-bg)", fg: "var(--danger)", stroke: "#dc2626", border: "#fecaca" },
};

function barColor(value: number, inverse = false) {
  const effective = inverse ? 100 - value : value;
  if (effective >= 70) return "#16a34a";
  if (effective >= 50) return "#d97706";
  return "#dc2626";
}

function MetricBar({ label, value, inverse = false }: { label: string; value: number; inverse?: boolean }) {
  const color = barColor(value, inverse);
  return (
    <div style={{ display: "grid", gap: 3 }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.74rem" }}>
        <span style={{ color: "var(--muted)" }}>{label}</span>
        <strong style={{ color }}>{Math.round(value)}%</strong>
      </div>
      <div style={{ height: 5, borderRadius: 999, background: "var(--primary-soft)", overflow: "hidden" }}>
        <div style={{ width: `${Math.min(100, Math.max(4, value))}%`, height: "100%", background: color, borderRadius: 999 }} />
      </div>
    </div>
  );
}

function RiskSummary({ department, initial }: { department: string; initial?: Summary }) {
  const { auth } = useSession();
  const { t, i18n } = useTranslation();
  const [result, setResult] = useState<Summary | undefined>(initial);

  async function load() {
    setResult({ state: "loading" });
    try {
      setResult(
        await request(
          "/overview/department-summary?department=" +
            encodeURIComponent(department) +
            "&language=" +
            (i18n.language === "kk" ? "kk" : "ru"),
          { method: "POST", csrf: auth?.csrf_token },
        ),
      );
    } catch {
      setResult({ state: "aiFallback" });
    }
  }

  return (
    <div style={{ marginTop: 10 }}>
      <button
        type="button"
        className="secondary"
        disabled={result?.state === "loading"}
        onClick={load}
        style={{ width: "100%", fontSize: "0.85rem" }}
      >
        {t(result?.state === "pending" ? "checkSummary" : "getSummary")}
      </button>
      {result && (
        <p role="status" style={{ fontSize: "0.85rem", marginTop: 8, color: "var(--ink)" }}>
          {result.summary ?? t(result.state)}
        </p>
      )}
      {result?.recommendations?.map((r) => (
        <p key={r} style={{ fontSize: "0.82rem", marginTop: 4, color: "var(--muted)" }}>
          • {r}
        </p>
      ))}
    </div>
  );
}

function Sparkline({ points, color }: { points: Cell[]; color: string }) {
  const valid = points
    .map((p, i) => ({ x: points.length > 1 ? 8 + (i * 144) / (points.length - 1) : 80, score: p.hidden ? null : p.score ?? null }))
    .filter((p): p is { x: number; score: number } => p.score != null);

  if (valid.length === 0) return null;

  const coords = valid.map((p) => `${p.x},${40 - (p.score / 100) * 32}`).join(" ");
  const areaCoords = valid.length > 1 ? `${valid[0].x},44 ${coords} ${valid[valid.length - 1].x},44` : "";

  return (
    <svg aria-hidden="true" viewBox="0 0 160 48" style={{ width: "100%", height: 44, display: "block", marginTop: 6 }}>
      <line x1="0" y1="40" x2="160" y2="40" stroke="var(--line)" strokeWidth="1" strokeDasharray="3 3" />
      {areaCoords && <polygon points={areaCoords} fill={color} opacity="0.12" />}
      {valid.length > 1 && (
        <polyline fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" points={coords} />
      )}
      {valid.map((p, i) => (
        <circle key={i} cx={p.x} cy={40 - (p.score / 100) * 32} r="3" fill={color} />
      ))}
    </svg>
  );
}

export default function Executive() {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const [tab, setTab] = useState<TabKey>("team");
  const [dept, setDept] = useState("");
  const query = useWorkspaceQuery<Data>("/overview/departments" + (isKk ? "?language=kk" : ""));

  if (query.isPending) return <Loading />;
  if (query.error) return <Failure error={query.error} retry={() => query.refetch()} />;

  const data = query.data;
  const current = data.company.at(-1);
  const points = data.departments.find((d) => d.department === dept)?.points ?? data.company;
  const riskOrder: Record<string, number> = { red: 0, yellow: 1 };
  const risks = data.departments
    .filter((d) => d.risk && d.risk !== "green")
    .sort((a, b) => (riskOrder[a.risk ?? "yellow"] ?? 9) - (riskOrder[b.risk ?? "yellow"] ?? 9));

  const onboardingRisks = (data.onboarding?.problems ?? []).filter((p) => p.score < 70);
  const exitRiskDepts = (data.exits?.by_department ?? []).filter((d) => d.leaving > 0);
  const topExitReason = data.exits?.reasons?.[0];

  const tabs: { key: TabKey; label: string }[] = [
    { key: "team", label: "Команда" },
    { key: "onboarding", label: isKk ? "Жаңа қызметкерлер" : "Новички" },
    { key: "exit", label: isKk ? "Жұмыстан кету" : "Увольнения" },
  ];

  const stepX = points.length > 1 ? 320 / (points.length - 1) : 0;

  return (
    <div style={{ display: "grid", gap: 20 }}>
      {/* Заголовок + вкладки направлений */}
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.35rem" }}>
            {t("executive")} · {data.months.at(-1)}
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.9rem", color: "var(--muted)" }}>{t("metricGuide")}</p>
        </div>

        <div role="tablist" style={{ display: "inline-flex", background: "var(--primary-soft)", padding: 4, borderRadius: 10, gap: 4 }}>
          {tabs.map((item) => {
            const active = tab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setTab(item.key)}
                style={{
                  border: "none",
                  borderRadius: 8,
                  padding: "8px 14px",
                  fontSize: "0.88rem",
                  fontWeight: 600,
                  cursor: "pointer",
                  background: active ? "var(--surface)" : "transparent",
                  color: active ? "var(--ink)" : "var(--muted)",
                  boxShadow: active ? "0 1px 3px rgba(15,23,42,0.1)" : "none",
                }}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* 4 главные KPI-карточки */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 14 }}>
        {[
          { label: t("engagement"), value: current?.score != null ? `${current.score} / 100` : "-", accent: "#2563eb" },
          { label: t("responseRate"), value: current?.rate != null ? `${current.rate}%` : "-", accent: "#0f766e" },
          {
            label: isKk ? "Кадрлар ағымы" : "Текучесть кадров",
            value: data.exits ? `${data.exits.turnover_rate}%` : String(data.active),
            accent: (data.exits?.turnover_rate ?? 0) >= 10 ? "#dc2626" : "var(--violet-fg)",
          },
          {
            label: t("riskDepartments"),
            value: String(risks.length),
            accent: risks.length > 0 ? "#dc2626" : "var(--success)",
          },
        ].map((kpi) => (
          <div
            key={kpi.label}
            style={{
              background: "var(--surface)",
              border: "1px solid var(--line)",
              borderTop: `3px solid ${kpi.accent}`,
              borderRadius: 12,
              padding: "14px 16px",
              display: "grid",
              gap: 6,
            }}
          >
            <span style={{ fontSize: "0.82rem", color: "var(--muted)", fontWeight: 500 }}>{kpi.label}</span>
            <strong style={{ fontSize: "1.6rem", lineHeight: 1.1, color: "var(--ink)" }}>{kpi.value}</strong>
          </div>
        ))}
      </div>

      {/* 2-колоночный дашборд: слева графики, справа контекстная ИИ-аналитика */}
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 2.2fr) minmax(280px, 1fr)", gap: 20, alignItems: "start" }}>
        <div style={{ display: "grid", gap: 20 }}>
          {tab === "team" && (
            <>
              <div>
                <h3 style={{ margin: "0 0 12px", fontSize: "1.05rem" }}>{t("deptCompare")}</h3>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: 14 }}>
                  {data.departments.map((d) => {
                    const c = d.points.at(-1)!;
                    const palette = RISK_COLORS[d.risk ?? "green"] ?? RISK_COLORS.green;
                    const selected = dept === d.department;
                    return (
                      <div
                        key={d.department}
                        onClick={() => setDept(selected ? "" : d.department)}
                        style={{
                          background: "var(--surface)",
                          border: selected ? "2px solid var(--primary)" : `1px solid ${c.hidden ? "var(--line)" : palette.border}`,
                          borderRadius: 14,
                          padding: 16,
                          cursor: "pointer",
                          boxShadow: selected ? "0 4px 14px rgba(37,99,235,0.12)" : "0 1px 2px rgba(15,23,42,0.04)",
                          display: "flex",
                          flexDirection: "column",
                          justifyContent: "space-between",
                          gap: 8,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                          <strong style={{ fontSize: "1rem", color: "var(--ink)" }}>{d.department}</strong>
                          {!c.hidden && d.risk && (
                            <span
                              style={{
                                fontSize: "0.74rem",
                                fontWeight: 600,
                                padding: "2px 8px",
                                borderRadius: 999,
                                background: palette.bg,
                                color: palette.fg,
                              }}
                            >
                              {t("risk_" + d.risk)}
                            </span>
                          )}
                        </div>

                        {c.hidden ? (
                          <div
                            style={{
                              flex: 1,
                              marginTop: 8,
                              padding: "22px 14px",
                              borderRadius: 12,
                              background: "var(--canvas)",
                              border: "1px solid var(--line)",
                              fontSize: "0.82rem",
                              color: "var(--muted)",
                              textAlign: "center",
                              display: "flex",
                              flexDirection: "column",
                              alignItems: "center",
                              justifyContent: "center",
                              gap: 10,
                            }}
                          >
                            <span
                              aria-hidden="true"
                              style={{
                                width: 40,
                                height: 40,
                                borderRadius: 10,
                                background: "var(--primary-soft)",
                                color: "var(--primary)",
                                display: "inline-flex",
                                alignItems: "center",
                                justifyContent: "center",
                              }}
                            >
                              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
                                <rect x="4" y="11" width="16" height="10" rx="2" />
                                <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                              </svg>
                            </span>
                            <strong style={{ color: "var(--ink)", fontSize: "0.84rem", lineHeight: 1.35 }}>
                              {t("privacySmall")}
                            </strong>
                            <span style={{ fontSize: "0.76rem", lineHeight: 1.45, color: "var(--muted)" }}>
                              {isKk
                                ? "Авторды анықтауға жол бермеу үшін кемінде 5 жауап қажет. Жауаптар компанияның жалпы индексіне енеді."
                                : "Статистика откроется при 5 и более ответах, чтобы нельзя было вычислить автора. Ответы уже учтены в общем индексе компании."}
                            </span>
                          </div>
                        ) : (
                          <>
                            <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between" }}>
                              <div>
                                <span style={{ fontSize: "1.6rem", fontWeight: 700, color: "var(--ink)" }}>{c.score ?? "-"}</span>
                                <span style={{ fontSize: "0.8rem", color: "var(--muted)" }}> / 100</span>
                              </div>
                              <span style={{ fontSize: "0.76rem", color: "var(--muted)" }}>
                                {c.rate != null ? `${c.rate}% ${isKk ? "жауап" : "ответили"}` : "-"}
                              </span>
                            </div>
                            <Sparkline points={d.points} color={palette.stroke} />
                            {d.dimensions && (
                              <div style={{ display: "grid", gap: 6, marginTop: 4, paddingTop: 8, borderTop: "1px solid #f1f5f9" }}>
                                <MetricBar label={isKk ? "Мотивация" : "Мотивация"} value={d.dimensions.motivation} />
                                <MetricBar label={isKk ? "Қанағаттану" : "Удовлетворённость"} value={d.dimensions.satisfaction} />
                                <MetricBar label={isKk ? "Жүктеме жайлылығы" : "Комфорт нагрузки"} value={d.dimensions.workload} />
                                <MetricBar label={isKk ? "Күйіп кету қаупі" : "Риск выгорания"} value={d.dimensions.burnout_risk} inverse />
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Подробный график динамики */}
              <div style={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: 18 }}>
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 12 }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem" }}>{t("moodTrend")}</h3>
                  <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: "0.88rem", margin: 0 }}>
                    <span>{t("department")}</span>
                    <select value={dept} onChange={(e) => setDept(e.target.value)} style={{ width: "auto", minWidth: 180, padding: "6px 10px" }}>
                      <option value="">{t("allDepartments")}</option>
                      {data.departments.map((d) => (
                        <option key={d.department}>{d.department}</option>
                      ))}
                    </select>
                  </label>
                </div>

                <svg role="img" aria-label={t("moodTrend")} viewBox="0 0 420 155" style={{ width: "100%", maxHeight: 220, display: "block", color: "var(--primary)" }}>
                  {[0, 50, 100].map((tick) => {
                    const y = 122 - tick;
                    return (
                      <g key={tick}>
                        <line x1="42" x2="395" y1={y} y2={y} stroke="var(--line)" strokeWidth="1" strokeDasharray="3 3" />
                        <text x="34" y={y + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{tick}</text>
                      </g>
                    );
                  })}
                  {points.map((p, i) => {
                    const x = 58 + i * stepX;
                    const prev = points[i - 1];
                    const hasScore = !p.hidden && p.score != null;
                    const y = hasScore ? 122 - (p.score as number) : 0;
                    const prevHas = prev && !prev.hidden && prev.score != null;
                    return (
                      <g key={i}>
                        {hasScore && prevHas && (
                          <line x1={58 + (i - 1) * stepX} x2={x} y1={122 - (prev.score as number)} y2={y} stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
                        )}
                        {hasScore && (
                          <>
                            <circle cx={x} cy={y} r="5" fill="var(--surface)" stroke="currentColor" strokeWidth="3" />
                            <text x={x} y={y - 10} textAnchor="middle" fontSize="11" fontWeight="700" fill="var(--ink)">{p.score}</text>
                          </>
                        )}
                        <text x={x} y="146" textAnchor="middle" fontSize="11" fill="var(--muted)">{data.months[i]}</text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            </>
          )}

          {tab === "onboarding" && (
            <div style={{ display: "grid", gap: 16 }}>
              <div style={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: 18, display: "grid", gap: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                    {isKk ? "Бейімделудегі негізгі қиындықтар (0–100)" : "Главные проблемные зоны новичков (оценка 0–100)"}
                  </h3>
                  <Link to="/adaptation" style={{ fontSize: "0.85rem" }}>{isKk ? "Толығырақ →" : "Открыть раздел →"}</Link>
                </div>
                {(data.onboarding?.problems ?? []).length > 0 ? (
                  <div style={{ display: "grid", gap: 12 }}>
                    {data.onboarding!.problems.map((p) => (
                      <div key={p.label} style={{ display: "grid", gap: 4 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, fontSize: "0.88rem" }}>
                          <span style={{ color: "var(--ink)", fontWeight: 500 }}>{p.label}</span>
                          <strong style={{ color: barColor(p.score), whiteSpace: "nowrap" }}>{p.score} / 100</strong>
                        </div>
                        <div style={{ height: 10, borderRadius: 999, background: "var(--primary-soft)", overflow: "hidden" }}>
                          <div style={{ width: `${Math.max(4, p.score)}%`, height: "100%", background: barColor(p.score), borderRadius: 999 }} />
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p style={{ margin: 0, color: "var(--muted)", fontSize: "0.9rem" }}>
                    {isKk ? "Кемінде 5 жаңа қызметкер жауап бергеннен кейін график пайда болады." : "График появится, как только минимум 5 новичков пройдут опрос адаптации."}
                  </p>
                )}
              </div>

              <div style={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: 18, display: "grid", gap: 12 }}>
                <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                  {isKk ? `Бөлімдер бойынша жаңа қызметкерлер (${data.onboarding?.total ?? 0})` : `Новички на адаптации по отделам (всего: ${data.onboarding?.total ?? 0})`}
                </h3>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))", gap: 10 }}>
                  {(data.onboarding?.by_department ?? []).map((item) => (
                    <div key={item.department} style={{ background: "var(--canvas)", border: "1px solid var(--line)", borderRadius: 10, padding: "12px 14px" }}>
                      <div style={{ fontSize: "0.84rem", color: "var(--muted)" }}>{item.department}</div>
                      <strong style={{ fontSize: "1.4rem", color: "#2563eb" }}>{item.count}</strong>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === "exit" && (
            <div style={{ display: "grid", gap: 16 }}>
              <div style={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: 18, display: "grid", gap: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                    {isKk
                      ? `Бөлімдер бойынша кадрлар ағымы (${data.exits?.turnover_rate ?? 0}%)`
                      : `Текучесть кадров по отделам (всего по компании: ${data.exits?.turnover_rate ?? 0}%)`}
                  </h3>
                  <span style={{ fontSize: "0.84rem", color: "var(--muted)" }}>
                    {data.exits ? `${data.exits.leaving_count} из ${data.exits.total_employees} чел.` : ""}
                  </span>
                </div>
                <div style={{ display: "grid", gap: 10 }}>
                  {(data.exits?.by_department ?? []).map((item) => {
                    const color = item.rate >= 10 ? "#dc2626" : item.rate > 0 ? "#d97706" : "#16a34a";
                    return (
                      <div key={item.department} style={{ display: "grid", gap: 4 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.88rem" }}>
                          <span style={{ fontWeight: 500 }}>{item.department}</span>
                          <span style={{ color: "var(--muted)" }}>
                            <strong style={{ color }}>{item.rate}%</strong> ({item.leaving}/{item.total})
                          </span>
                        </div>
                        <div style={{ height: 8, borderRadius: 999, background: "var(--primary-soft)", overflow: "hidden" }}>
                          <div style={{ width: `${Math.min(100, Math.max(item.rate > 0 ? 6 : 0, item.rate * 3))}%`, height: "100%", background: color, borderRadius: 999 }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div style={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: 18, display: "grid", gap: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                    {isKk ? "Жұмыстан кетудің негізгі себептері" : "Главные причины увольнений"}
                  </h3>
                  <Link to="/exits" style={{ fontSize: "0.85rem" }}>{isKk ? "Толығырақ →" : "Открыть раздел →"}</Link>
                </div>
                {(data.exits?.reasons ?? []).length > 0 ? (
                  <div style={{ display: "grid", gap: 10 }}>
                    {data.exits!.reasons.map((r) => (
                      <div key={r.label} style={{ display: "grid", gap: 4 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.88rem" }}>
                          <span style={{ fontWeight: 500 }}>{r.label}</span>
                          <strong style={{ color: "var(--danger)" }}>{r.percent}% ({r.count})</strong>
                        </div>
                        <div style={{ height: 10, borderRadius: 999, background: "var(--danger-bg)", overflow: "hidden" }}>
                          <div style={{ width: `${Math.max(6, r.percent)}%`, height: "100%", background: "#dc2626", borderRadius: 999 }} />
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p style={{ margin: 0, color: "var(--muted)", fontSize: "0.9rem" }}>
                    {isKk ? "Кемінде 5 шығу сұхбаты жиналғанда себептер диаграммасы ашылады." : "Диаграмма причин откроется, как только соберётся минимум 5 выходных интервью."}
                  </p>
                )}
              </div>
            </div>
          )}
        </div>

        {/* ПРАВАЯ КОЛОНКА: Предиктивная ИИ-аналитика под выбранную вкладку */}
        <aside style={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 14, padding: 18, display: "grid", gap: 14 }}>
          {tab === "team" && (
            <>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                  {isKk ? "ИИ-аналитика · Команда" : "ИИ-аналитика · Команда"}
                </h3>
                <span style={{ fontSize: "0.72rem", fontWeight: 600, padding: "3px 8px", borderRadius: 999, background: risks.length > 0 ? "var(--danger-bg)" : "var(--success-bg)", color: risks.length > 0 ? "var(--danger)" : "var(--success)" }}>
                  {risks.length > 0 ? `${risks.length} в риске` : "Стабильно"}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--muted)", lineHeight: 1.45 }}>{t("riskGuide")}</p>
              {risks.length ? (
                <div style={{ display: "grid", gap: 12 }}>
                  {risks.map((d) => {
                    const palette = RISK_COLORS[d.risk ?? "yellow"] ?? RISK_COLORS.yellow;
                    return (
                      <article key={d.department} style={{ background: "var(--surface)", border: `1px solid ${palette.border}`, borderLeft: `4px solid ${palette.stroke}`, borderRadius: 10, padding: 14, display: "grid", gap: 8 }}>
                        <strong style={{ color: palette.fg, fontSize: "0.95rem" }}>
                          {d.department} · {t("risk_" + d.risk)}
                        </strong>
                        {d.reasons && d.reasons.length > 0 && (
                          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                            {d.reasons.map((r) => (
                              <span key={r} style={{ fontSize: "0.75rem", padding: "2px 8px", borderRadius: 6, background: palette.bg, color: palette.fg, fontWeight: 500 }}>
                                {t("reason_" + r)}
                              </span>
                            ))}
                          </div>
                        )}
                        <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--ink)", lineHeight: 1.45 }}>
                          {d.reasons?.slice(0, 2).map((r) => t("advice_" + r)).join(" ")}
                        </p>
                        {data.ai_available && (
                          <RiskSummary key={d.department + i18n.language} department={d.department} initial={d.ai} />
                        )}
                      </article>
                    );
                  })}
                </div>
              ) : (
                <div style={{ background: "var(--success-bg)", border: "1px solid #bbf7d0", borderRadius: 10, padding: 14, fontSize: "0.88rem", color: "var(--success)" }}>
                  {t("noRisk")}
                </div>
              )}
            </>
          )}

          {tab === "onboarding" && (
            <>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                  {isKk ? "ИИ-аналитика · Бейімделу" : "ИИ-аналитика · Новички"}
                </h3>
                <span style={{ fontSize: "0.72rem", fontWeight: 600, padding: "3px 8px", borderRadius: 999, background: onboardingRisks.length > 0 ? "var(--warning-bg)" : "var(--success-bg)", color: onboardingRisks.length > 0 ? "var(--warning)" : "var(--success)" }}>
                  {onboardingRisks.length > 0 ? `${onboardingRisks.length} зоны риска` : "В норме"}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--muted)", lineHeight: 1.45 }}>
                {isKk
                  ? "Жүйе жаңа қызметкерлердің алғашқы 90 күндегі қиындықтарын талдап, ерте кету қаупін көрсетеді."
                  : "Прогноз риска раннего ухода на испытательном сроке по оценкам новичков (ниже 70/100)."}
              </p>
              {onboardingRisks.length > 0 ? (
                <div style={{ display: "grid", gap: 10 }}>
                  {onboardingRisks.slice(0, 3).map((item) => {
                    const isRed = item.score < 50;
                    const palette = isRed ? RISK_COLORS.red : RISK_COLORS.yellow;
                    return (
                      <article key={item.label} style={{ background: "var(--surface)", border: `1px solid ${palette.border}`, borderLeft: `4px solid ${palette.stroke}`, borderRadius: 10, padding: 12, display: "grid", gap: 6 }}>
                        <strong style={{ color: palette.fg, fontSize: "0.88rem" }}>
                          {item.score}/100 · {isRed ? "Высокий риск ухода" : "Требует внимания"}
                        </strong>
                        <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--ink)" }}>{item.label}</p>
                        <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--muted)" }}>
                          {isKk
                            ? "Ұсыныс: 7-күндік кездесуде тәлімгермен осы тармақты тексеріңіз."
                            : "Рекомендация: проверьте этот блок с наставниками на 7-й день адаптации."}
                        </p>
                      </article>
                    );
                  })}
                </div>
              ) : (
                <div style={{ background: "var(--success-bg)", border: "1px solid #bbf7d0", borderRadius: 10, padding: 14, fontSize: "0.86rem", color: "var(--success)" }}>
                  {isKk
                    ? "Бейімделу көрсеткіштері тұрақты. 7 және 30-күндік авточекиндерді қосып қойыңыз."
                    : "Показатели адаптации в норме. Держите включёнными авто-чекины на 7-й и 30-й день."}
                </div>
              )}
              <Link to="/automation" className="button secondary" style={{ textAlign: "center", justifyContent: "center", width: "100%" }}>
                {isKk ? "7/30 күн авточекиндері →" : "Авто-чекины 7/30 дней →"}
              </Link>
            </>
          )}

          {tab === "exit" && (
            <>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <h3 style={{ margin: 0, fontSize: "1.05rem" }}>
                  {isKk ? "ИИ-аналитика · Кетулер" : "ИИ-аналитика · Увольнения"}
                </h3>
                <span style={{ fontSize: "0.72rem", fontWeight: 600, padding: "3px 8px", borderRadius: 999, background: exitRiskDepts.length > 0 ? "var(--danger-bg)" : "var(--success-bg)", color: exitRiskDepts.length > 0 ? "var(--danger)" : "var(--success)" }}>
                  {data.exits ? `${data.exits.turnover_rate}% текучесть` : "0%"}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--muted)", lineHeight: 1.45 }}>
                {isKk
                  ? "Кадрлар ағымы жоғары бөлімдер мен шығу сұхбатындағы басты себептер бойынша ұсыныстар."
                  : "Анализ очагов текучести по отделам и ключевых факторов ухода из выходных интервью."}
              </p>
              {topExitReason && (
                <article style={{ background: "var(--surface)", border: "1px solid #fecaca", borderLeft: "4px solid #dc2626", borderRadius: 10, padding: 12, display: "grid", gap: 6 }}>
                  <strong style={{ color: "var(--danger)", fontSize: "0.88rem" }}>
                    {isKk ? "Басты себеп" : "Главная причина ухода"} ({topExitReason.percent}%)
                  </strong>
                  <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--ink)", fontWeight: 500 }}>{topExitReason.label}</p>
                  <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--muted)" }}>
                    {isKk
                      ? "Осы себепті жоймаса, келесі тоқсанда қайталану қаупі жоғары."
                      : "Если не устранить этот фактор, риск повторных увольнений в следующем квартале высокий."}
                  </p>
                </article>
              )}
              {exitRiskDepts.length > 0 && (
                <article style={{ background: "var(--surface)", border: "1px solid #fde68a", borderLeft: "4px solid #d97706", borderRadius: 10, padding: 12, display: "grid", gap: 6 }}>
                  <strong style={{ color: "var(--warning)", fontSize: "0.88rem" }}>
                    {isKk ? "Ағым бар бөлімдер" : "Отделы с текущей текучестью"}
                  </strong>
                  <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--ink)" }}>
                    {exitRiskDepts.map((d) => `${d.department} (${d.rate}%)`).join(" · ")}
                  </p>
                  <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--muted)" }}>
                    {isKk
                      ? "Ұсыныс: осы бөлімдердегі қалған қызметкерлермен 1-на-1 кездесу өткізіңіз."
                      : "Рекомендация: провести профилактические 1-на-1 с ключевыми сотрудниками этих отделов."}
                  </p>
                </article>
              )}
            </>
          )}

          <Link to="/actions" className="button secondary" style={{ textAlign: "center", justifyContent: "center", width: "100%" }}>
            {t("actions")} →
          </Link>
        </aside>
      </div>
    </div>
  );
}