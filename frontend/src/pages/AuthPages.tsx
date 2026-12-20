import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError, errorMessage } from "../lib/api";
import { useT } from "../i18n";
import { useAuth } from "../stores/auth";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { Input } from "../components/ui/Field";
import { InlineAlert } from "../components/ui/States";
import { toast } from "../components/ui/Toast";

function useRedirectTarget(): string {
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  return from && from.startsWith("/") && !from.startsWith("//") && from !== "/login" ? from : "/";
}

export function LoginPage() {
  const t = useT();
  const login = useAuth((s) => s.login);
  const navigate = useNavigate();
  const target = useRedirectTarget();
  const [form, setForm] = useState({ login: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await login(form.login, form.password);
      toast.success(t.auth.welcome(user.display_name || user.username));
      navigate(target, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="mx-auto mt-6 w-full max-w-md p-6 sm:p-8">
      <h1 className="mb-6 text-2xl font-semibold">{t.auth.loginTitle}</h1>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        {error && <InlineAlert tone="danger">{error}</InlineAlert>}
        <Input label={t.auth.login} autoComplete="username" required value={form.login} onChange={(e) => setForm({ ...form, login: e.target.value })} />
        <Input label={t.auth.password} type="password" autoComplete="current-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <Button type="submit" loading={busy} disabled={!form.login || !form.password}>
          {t.auth.submitLogin}
        </Button>
      </form>
      <p className="mt-6 text-sm text-muted">
        {t.auth.noAccount}{" "}
        <Link to="/register" state={{ from: target }} className="font-medium text-accent-strong hover:underline">
          {t.nav.register}
        </Link>
      </p>
    </Card>
  );
}

export function RegisterPage() {
  const t = useT();
  const register = useAuth((s) => s.register);
  const navigate = useNavigate();
  const target = useRedirectTarget();
  const [form, setForm] = useState({ username: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setFieldErrors({});
    try {
      const user = await register(form.username.trim(), form.email.trim(), form.password);
      toast.success(t.auth.welcome(user.username));
      navigate(target, { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.code === "validation_error") setFieldErrors(err.fieldErrors());
      else if (err instanceof ApiError && err.code === "account_exists") {
        const field = (err.details as { field?: string } | null)?.field ?? "username";
        setFieldErrors({ [field]: err.message });
      } else setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="mx-auto mt-6 w-full max-w-md p-6 sm:p-8">
      <h1 className="mb-6 text-2xl font-semibold">{t.auth.registerTitle}</h1>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        {error && <InlineAlert tone="danger">{error}</InlineAlert>}
        <Input label={t.auth.username} autoComplete="username" value={form.username} error={fieldErrors.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
        <Input label={t.auth.email} type="email" autoComplete="email" value={form.email} error={fieldErrors.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <Input
          label={t.auth.password}
          type="password"
          autoComplete="new-password"
          hint={t.auth.passwordHelp}
          value={form.password}
          error={fieldErrors.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
        />
        <Button type="submit" loading={busy} disabled={!form.username || !form.email || !form.password}>
          {t.auth.submitRegister}
        </Button>
      </form>
      <p className="mt-6 text-sm text-muted">
        {t.auth.haveAccount}{" "}
        <Link to="/login" state={{ from: target }} className="font-medium text-accent-strong hover:underline">
          {t.nav.login}
        </Link>
      </p>
    </Card>
  );
}
