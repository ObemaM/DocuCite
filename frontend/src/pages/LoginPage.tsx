import { FileSearch } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { API_BASE_URL, getErrorMessage } from '../api/http';
import { AlertBanner } from '../components/AlertBanner';
import { PasswordInput } from '../components/PasswordInput';
import { useAuth } from '../context/AuthContext';
import { isValidEmail } from '../utils/unicode';

export function LoginPage() {
  const { login, health, healthError, sessionExpiredNotice, clearExpiredNotice } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const validate = (): boolean => {
    const errors: { email?: string; password?: string } = {};
    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      errors.email = 'Введите рабочую почту.';
    } else if (!isValidEmail(trimmedEmail)) {
      errors.email = 'Укажите корректный адрес электронной почты (например, user@north.example).';
    }
    if (!password) {
      errors.password = 'Введите пароль.';
    } else if (password.length > 128) {
      errors.password = 'Длина пароля не должна превышать 128 символов.';
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    clearExpiredNotice();
    if (!validate()) return;

    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
    } catch (err) {
      setSubmitError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 20,
        background: 'var(--bg-canvas)',
      }}
    >
      <div className="panel" style={{ width: '100%', maxWidth: 420, overflow: 'hidden' }}>
        <div
          className="panel-header"
          style={{ background: 'var(--bg-subtle)', padding: '12px 20px' }}
        >
          <div className="brand" style={{ fontSize: 14 }}>
            <FileSearch size={24} strokeWidth={1.8} aria-hidden="true" />
            <span>DocuCite RAG / Вход</span>
          </div>
          <div className="row" style={{ gap: 6, fontSize: 12, color: 'var(--text-muted)' }}>
            <span
              className={`status-dot ${
                healthError ? 'fail' : health?.database ? 'ok' : 'unknown'
              }`}
              title={healthError ? 'Нет связи с API' : health?.database ? 'БД доступна' : 'БД недоступна'}
            />
            <span>{healthError ? 'API недоступен' : health?.database ? 'Сервер готов' : 'Проверка…'}</span>
          </div>
        </div>

        <form className="panel-body stack-md" style={{ padding: 24 }} onSubmit={handleSubmit} noValidate>
          <div>
            <h1 style={{ margin: 0, fontSize: 20, fontWeight: 600 }}>Вход в систему</h1>
            <p className="panel-subtitle" style={{ marginTop: 4 }}>
              Корпоративный поиск по текстовым источникам с проверяемыми цитатами
            </p>
          </div>

          {sessionExpiredNotice && (
            <AlertBanner variant="warning">
              Срок действия сеанса истёк или доступ был отозван. Выполните вход повторно.
            </AlertBanner>
          )}

          {submitError && <AlertBanner variant="danger">{submitError}</AlertBanner>}

          <div className="field">
            <label htmlFor="login-email" className="field-label">
              Рабочая почта
            </label>
            <input
              id="login-email"
              type="email"
              className="input"
              autoComplete="username"
              placeholder="support@north.example"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (fieldErrors.email) setFieldErrors((p) => ({ ...p, email: undefined }));
              }}
              disabled={submitting}
            />
            {fieldErrors.email && <span className="field-error">{fieldErrors.email}</span>}
          </div>

          <div className="field">
            <label htmlFor="login-password" className="field-label">
              Пароль
            </label>
            <PasswordInput
              id="login-password"
              autoComplete="current-password"
              placeholder="Введите пароль"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (fieldErrors.password) setFieldErrors((p) => ({ ...p, password: undefined }));
              }}
              disabled={submitting}
            />
            {fieldErrors.password && <span className="field-error">{fieldErrors.password}</span>}
          </div>

          <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={submitting}>
            {submitting ? 'Выполняется вход…' : 'Войти'}
          </button>

          <div
            style={{
              borderTop: '1px solid var(--border-default)',
              paddingTop: 12,
              fontSize: 12,
              color: 'var(--text-muted)',
              display: 'flex',
              justifyContent: 'space-between',
              gap: 8,
              flexWrap: 'wrap',
            }}
          >
            <span>API: <code className="mono">{API_BASE_URL}</code></span>
            <span>
              LM Studio: {healthError ? '—' : health?.lm_studio ? 'подключён' : 'не отвечает'}
            </span>
          </div>
        </form>
      </div>
    </div>
  );
}
