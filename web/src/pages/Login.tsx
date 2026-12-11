import { useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import { useSession } from "../app/session";
import { Icon } from "../shared/ui/Icon";
import { Failure, Loading } from "../shared/ui/States";

function destination(from: unknown): string {
  return typeof from === "string" &&
    from.startsWith("/") &&
    !from.startsWith("//") &&
    !/^\/(login|s|i)(\/|\?|$)/.test(from)
    ? from
    : "/";
}

export function LanguageSwitch() {
  const { i18n } = useTranslation();
  return (
    <div className="language-switch" aria-label="Язык / Тіл">
      {["ru", "kk"].map((language) => (
        <button
          key={language}
          type="button"
          className="language-button"
          aria-pressed={i18n.language === language}
          onClick={() => {
            void i18n.changeLanguage(language);
          }}
        >
          {language === "ru" ? "RU" : "KZ"}
        </button>
      ))}
    </div>
  );
}

export function LoginForm({ reauth = false }: { reauth?: boolean }) {
  const session = useSession();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState(
    reauth ? session.identity?.user.email ?? "" : "",
  );
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await session.login(email, password);
      setPassword("");
      if (!reauth) navigate(destination(location.state?.from), { replace: true });
    } catch {
      setError(t("loginError"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit}>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <label>
        {t("email")}
        <input
          type="email"
          autoComplete="username"
          required
          maxLength={320}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </label>
      <label>
        {t("password")}
        <input
          type="password"
          autoComplete="current-password"
          required
          maxLength={1024}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
      </label>
      <button disabled={busy}>
        {t(busy ? "signingIn" : "signIn")}
        <Icon name="arrow" size={18} />
      </button>
    </form>
  );
}

export default function Login() {
  const session = useSession();
  const { t } = useTranslation();
  const location = useLocation();

  if (session.loading) return <Loading />;
  if (session.auth)
    return <Navigate to={destination(location.state?.from)} replace />;

  return (
    <div className="login-page">
      <header className="login-bar">
        <a href="/" className="brand" aria-label="Kadro">
          <img
            src="/brand/kadro-logo.png"
            alt="Kadro"
            className="brand-logo-light"
            style={{ height: 32, width: "auto" }}
          />
          <img
            src="/brand/kadro-logo-dark.png"
            alt="Kadro"
            className="brand-logo-dark"
            style={{ height: 32, width: "auto" }}
          />
        </a>
        <LanguageSwitch />
      </header>
      <main className="login-card">
        <span className="eyebrow">{t("workspace")}</span>
        <h1>{t("login")}</h1>
        <p>{t("loginCopy")}</p>
        {session.error != null && (
          <Failure error={session.error} retry={session.retry} />
        )}
        <LoginForm />
      </main>
    </div>
  );
}
