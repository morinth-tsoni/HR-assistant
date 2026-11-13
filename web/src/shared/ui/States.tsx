import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { ApiError } from "../../api";
import { Icon } from "./Icon";

export function Loading() { const { t } = useTranslation(); return <div className="state-box" role="status"><span className="loading-dot" />{t("loading")}</div>; }
export function Empty({ title, description, to, action }: { title: string; description: string; to?: string; action?: string }) { return <div className="empty-state"><span className="empty-symbol"><Icon name="overview" size={24} /></span><h3>{title}</h3><p>{description}</p>{to && <Link className="button secondary" to={to}>{action}<Icon name="arrow" size={16} /></Link>}</div>; }
export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  const { t } = useTranslation();
  const missing = error instanceof ApiError && error.status === 404;
  const forbidden = error instanceof ApiError && error.status === 403;
  return <div className="state-box error" role="alert"><h3>{t(missing ? "missingObject" : forbidden ? "noAccess" : "loadError")}</h3><p>{t(missing ? "missingCopy" : forbidden ? "noAccessCopy" : "networkError")}</p>{!missing && !forbidden && retry && <button className="secondary" onClick={retry}>{t("retry")}</button>}</div>;
}
export function Status({ status }: { status: "draft" | "published" | "closed" }) { const { t } = useTranslation(); return <span className={`badge status-${status}`}><span aria-hidden="true" />{t(status)}</span>; }
