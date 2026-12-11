import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSession, useWorkspaceQuery } from "../app/session";
import { Failure } from "../shared/ui/States";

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

type Preview = {
  created: number;
  updated: number;
  saved: boolean;
  errors: { row: number; fields: string[] }[];
};

const SEGMENT_STYLE: Record<string, { bg: string; fg: string }> = {
  onboarding: { bg: "var(--blue-bg)", fg: "var(--blue-fg)" },
  team: { bg: "var(--success-bg)", fg: "var(--success)" },
  exit: { bg: "var(--danger-bg)", fg: "var(--danger)" },
};

const STATUS_DOT: Record<string, string> = {
  active: "#16a34a",
  offboarding: "#dc2626",
  inactive: "#94a3b8",
};

export default function Employees() {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const { auth } = useSession();
  const list = useWorkspaceQuery<Person[]>("/employees");

  const [dept, setDept] = useState("");
  const [segment, setSegment] = useState("");
  const [search, setSearch] = useState("");
  const [dragging, setDragging] = useState(false);
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function upload(selected: File, save = false) {
    if (busy || !auth) return;
    setFile(selected);
    setPreview(undefined);
    setError("");
    setBusy(true);
    try {
      const extension = selected.name.split(".").pop()?.toLowerCase();
      if (selected.size > 2000000) throw Error("fileLarge");
      const res = await fetch(
        "/api/employees/import?extension=" +
          encodeURIComponent(extension || "") +
          "&save=" +
          save,
        {
          method: "POST",
          body: selected,
          headers: { "X-CSRF-Token": auth.csrf_token },
        },
      );
      if (res.status === 401) window.dispatchEvent(new Event("hr:session-expired"));
      const data = await res.json();
      if (!res.ok) throw Error(data.detail);
      setPreview(data);
      if (data.saved) await list.refetch();
    } catch (e) {
      setError(
        e instanceof Error && /^file(Large|Type|Headers|Invalid)$/.test(e.message)
          ? e.message
          : "loadError",
      );
    } finally {
      setBusy(false);
    }
  }

  const all = list.data ?? [];
  const counts = {
    total: all.length,
    onboarding: all.filter((p) => p.segment === "onboarding").length,
    team: all.filter((p) => p.segment === "team").length,
    exit: all.filter((p) => p.segment === "exit").length,
  };

  const departments = [...new Set(all.map((p) => p.department))].sort();
  const needle = search.trim().toLowerCase();
  const filtered = all.filter(
    (p) =>
      (!dept || dept === p.department) &&
      (!segment || segment === p.segment) &&
      (!needle ||
        p.full_name.toLowerCase().includes(needle) ||
        p.email.toLowerCase().includes(needle) ||
        (p.position ?? "").toLowerCase().includes(needle)),
  );

  return (
    <section style={{ display: "grid", gap: 20 }}>
      {/* Шапка + кнопка скачивания шаблона */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
        }}
      >
        <div>
          <h1 style={{ margin: 0 }}>{t("directory")}</h1>
          <p style={{ margin: "4px 0 0", color: "var(--muted)", fontSize: "0.9rem" }}>
            {isKk
              ? "Жүйе қызметкерлерді жұмысқа шыққан күні мен мәртебесі бойынша топтарға автоматты бөледі."
              : "Группы (Новички < 90 дней, Команда, Увольнения) назначаются автоматически по дате выхода и статусу."}
          </p>
        </div>
        <a
          href="/api/employees/template.xlsx"
          download
          className="button secondary"
          style={{ textDecoration: "none" }}
        >
          ⬇ {t("excelTemplate")}
        </a>
      </div>

      {/* 4 компактных счётчика */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))",
          gap: 12,
        }}
      >
        {[
          { label: isKk ? "Барлығы" : "Всего в базе", value: counts.total, accent: "var(--ink)" },
          { label: t("seg_onboarding"), value: counts.onboarding, accent: "#2563eb" },
          { label: t("seg_team"), value: counts.team, accent: "var(--success)" },
          { label: t("seg_exit"), value: counts.exit, accent: "#dc2626" },
        ].map((item) => (
          <div
            key={item.label}
            style={{
              background: "var(--surface)",
              border: "1px solid var(--line)",
              borderRadius: 12,
              padding: "12px 16px",
              display: "grid",
              gap: 4,
            }}
          >
            <span style={{ fontSize: "0.8rem", color: "var(--muted)" }}>{item.label}</span>
            <strong style={{ fontSize: "1.45rem", color: item.accent }}>{item.value}</strong>
          </div>
        ))}
      </div>

      {/* Зона загрузки Excel / CSV */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (e.dataTransfer.files[0]) void upload(e.dataTransfer.files[0]);
        }}
        style={{
          background: dragging ? "var(--blue-bg)" : "var(--surface)",
          border: `2px dashed ${dragging ? "#2563eb" : "var(--control-border)"}`,
          borderRadius: 14,
          padding: "18px 20px",
          display: "grid",
          gap: 12,
          transition: "background 0.15s ease, border-color 0.15s ease",
        }}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
          }}
        >
          <div>
            <strong style={{ display: "block", fontSize: "0.95rem" }}>{t("importFile")}</strong>
            <span style={{ fontSize: "0.84rem", color: "var(--muted)" }}>
              {isKk
                ? "Excel (.xlsx) немесе CSV форматы · 2 МБ дейін"
                : "Поддерживаются выгрузки из 1С и таблицы Excel (.xlsx) или CSV до 2 МБ"}
            </span>
          </div>
          <label
            className="button"
            style={{ margin: 0, cursor: busy ? "not-allowed" : "pointer", display: "inline-flex", alignItems: "center" }}
          >
            <span>{busy ? "..." : isKk ? "Файл таңдау" : "Выбрать файл"}</span>
            <input
              type="file"
              disabled={busy}
              accept=".csv,.xlsx"
              style={{ display: "none" }}
              onChange={(e) => {
                if (e.target.files?.[0]) void upload(e.target.files[0]);
                e.target.value = "";
              }}
            />
          </label>
        </div>

        {error && (
          <p role="alert" style={{ margin: 0, color: "var(--danger)", fontSize: "0.88rem", fontWeight: 500 }}>
            {t(error)}
          </p>
        )}

        {preview && (
          <div
            aria-live="polite"
            style={{
              background: "var(--canvas)",
              border: "1px solid var(--line)",
              borderRadius: 10,
              padding: "12px 14px",
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 10,
            }}
          >
            <div style={{ display: "grid", gap: 4 }}>
              <strong style={{ fontSize: "0.9rem" }}>{t("importCounts", preview)}</strong>
              {preview.errors.map((row) => (
                <span key={row.row} style={{ fontSize: "0.82rem", color: "var(--danger)" }}>
                  {t("row")} {row.row} · {row.fields.map((f) => t(f)).join(", ")}
                </span>
              ))}
              {preview.saved && (
                <span style={{ fontSize: "0.85rem", color: "var(--success)", fontWeight: 600 }}>
                  ✓ {t("importDone")}
                </span>
              )}
            </div>
            {!preview.saved && !preview.errors.length && file && (
              <button type="button" disabled={busy} onClick={() => upload(file, true)}>
                {t("importSave")}
              </button>
            )}
          </div>
        )}
      </div>

      {/* Панель фильтров в одну строку */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(200px, 1.4fr) minmax(160px, 1fr) minmax(160px, 1fr)",
          gap: 12,
          alignItems: "end",
        }}
      >
        <label style={{ margin: 0, display: "grid", gap: 4, fontSize: "0.84rem" }}>
          <span>{isKk ? "Іздеу" : "Поиск"}</span>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={isKk ? "Аты-жөні, email немесе лауазым..." : "Имя, email или должность..."}
          />
        </label>
        <label style={{ margin: 0, display: "grid", gap: 4, fontSize: "0.84rem" }}>
          <span>{t("department")}</span>
          <select value={dept} onChange={(e) => setDept(e.target.value)}>
            <option value="">{t("allDepartments")}</option>
            {departments.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <label style={{ margin: 0, display: "grid", gap: 4, fontSize: "0.84rem" }}>
          <span>{t("segment")}</span>
          <select value={segment} onChange={(e) => setSegment(e.target.value)}>
            <option value="">{t("allSegments")}</option>
            {["onboarding", "team", "exit"].map((s) => (
              <option value={s} key={s}>
                {t("seg_" + s)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {list.error && <Failure error={list.error} retry={() => list.refetch()} />}

      {/* Красивая таблица в белой карточке */}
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
                <th style={{ padding: "12px 16px", fontWeight: 600, color: "var(--muted)", fontSize: "0.8rem" }}>
                  {t("full_name")} / Email
                </th>
                <th style={{ padding: "12px 16px", fontWeight: 600, color: "var(--muted)", fontSize: "0.8rem" }}>
                  {t("department")} / {t("position")}
                </th>
                <th style={{ padding: "12px 16px", fontWeight: 600, color: "var(--muted)", fontSize: "0.8rem", whiteSpace: "nowrap" }}>
                  {t("hire_date")}
                </th>
                <th style={{ padding: "12px 16px", fontWeight: 600, color: "var(--muted)", fontSize: "0.8rem" }}>
                  {t("status")}
                </th>
                <th style={{ padding: "12px 16px", fontWeight: 600, color: "var(--muted)", fontSize: "0.8rem" }}>
                  {t("segment")}
                </th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((p) => {
                const segStyle = p.segment ? SEGMENT_STYLE[p.segment] : undefined;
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
                    <td style={{ padding: "12px 16px", whiteSpace: "nowrap", color: "var(--muted)", fontSize: "0.86rem" }}>
                      {p.hire_date}
                    </td>
                    <td style={{ padding: "12px 16px", whiteSpace: "nowrap" }}>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.85rem" }}>
                        <span
                          style={{
                            width: 8,
                            height: 8,
                            borderRadius: "50%",
                            background: STATUS_DOT[p.status] ?? "#94a3b8",
                            display: "inline-block",
                          }}
                        />
                        {t("emp_" + p.status)}
                      </span>
                    </td>
                    <td style={{ padding: "12px 16px", whiteSpace: "nowrap" }}>
                      {p.segment ? (
                        <span
                          style={{
                            display: "inline-block",
                            padding: "3px 10px",
                            borderRadius: 999,
                            fontSize: "0.78rem",
                            fontWeight: 600,
                            background: segStyle?.bg ?? "var(--primary-soft)",
                            color: segStyle?.fg ?? "var(--ink)",
                          }}
                        >
                          {t("seg_" + p.segment)}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ padding: 28, textAlign: "center", color: "var(--muted)" }}>
                    {isKk ? "Қызметкерлер табылмады" : "По выбранным фильтрам сотрудников не найдено"}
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