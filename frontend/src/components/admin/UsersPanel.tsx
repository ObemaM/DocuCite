import { useEffect, useState, type FormEvent } from 'react';
import { KeyRound, Pencil, Plus, Trash2, X } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Collection, Named, Role, User } from '../../types/api';
import { ROLE_LABELS } from '../../utils/labels';
import { isValidEmail } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { PasswordInput } from '../PasswordInput';

const ROLES: Role[] = ['employee', 'editor', 'admin'];

export function UsersPanel() {
  const [users, setUsers] = useState<User[]>([]);
  const [departments, setDepartments] = useState<Named[]>([]);
  const [collections, setCollections] = useState<Collection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // User modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('employee');
  const [departmentId, setDepartmentId] = useState<number | ''>('');
  const [enabled, setEnabled] = useState(true);
  const [password, setPassword] = useState('');
  const [savingUser, setSavingUser] = useState(false);

  // Collection grants for selected user
  const [grantsUser, setGrantsUser] = useState<User | null>(null);
  const [grantedColIds, setGrantedColIds] = useState<Set<number>>(new Set());
  const [busyGrant, setBusyGrant] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [uList, depList, colList] = await Promise.all([
        api.listUsers(),
        api.listDepartments(),
        api.listCollections(),
      ]);
      setUsers(uList);
      setDepartments(depList);
      setCollections(colList);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const depMap = new Map(departments.map((d) => [d.id, d.name]));

  const openCreate = () => {
    setEditingUser(null);
    setEmail('');
    setRole('employee');
    setDepartmentId(departments[0]?.id ?? '');
    setEnabled(true);
    setPassword('');
    setError(null);
    setModalOpen(true);
  };

  const openEdit = (u: User) => {
    setEditingUser(u);
    setEmail(u.email);
    setRole(u.role);
    setDepartmentId(u.department_id);
    setEnabled(u.enabled);
    setPassword('');
    setError(null);
    setModalOpen(true);
  };

  const handleSaveUser = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    const trimmedEmail = email.trim();
    if (!isValidEmail(trimmedEmail)) {
      return setError('Укажите корректный адрес электронной почты.');
    }
    if (!departmentId) {
      return setError('Выберите подразделение.');
    }
    if (!editingUser) {
      if (password.length < 12 || password.length > 128) {
        return setError('Пароль нового пользователя должен содержать от 12 до 128 символов.');
      }
    } else if (password && (password.length < 12 || password.length > 128)) {
      return setError('Новый пароль должен содержать от 12 до 128 символов (либо оставьте поле пустым).');
    }

    setSavingUser(true);
    try {
      if (editingUser) {
        await api.updateUser(editingUser.id, {
          email: trimmedEmail,
          role,
          department_id: Number(departmentId),
          enabled,
          ...(password ? { password } : {}),
        });
        setNotice(`Учётная запись ${trimmedEmail} обновлена.`);
      } else {
        await api.createUser({
          email: trimmedEmail,
          role,
          department_id: Number(departmentId),
          enabled,
          password,
        });
        setNotice(`Пользователь ${trimmedEmail} создан.`);
      }
      setModalOpen(false);
      await loadData();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSavingUser(false);
    }
  };

  const handleDeleteUser = async (u: User) => {
    if (
      !window.confirm(
        `Удалить пользователя ${u.email}? При наличии истории действий сервер потребует отключение вместо удаления.`
      )
    ) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await api.deleteUser(u.id);
      setNotice(`Пользователь ${u.email} удалён.`);
      if (grantsUser?.id === u.id) setGrantsUser(null);
      await loadData();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const openGrants = async (u: User) => {
    setGrantsUser(u);
    setBusyGrant(true);
    setError(null);
    try {
      const list = await api.listGrants(u.id);
      setGrantedColIds(new Set(list.map((g) => g.collection_id)));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusyGrant(false);
    }
  };

  const toggleGrant = async (collectionId: number) => {
    if (!grantsUser) return;
    setBusyGrant(true);
    setError(null);
    try {
      if (grantedColIds.has(collectionId)) {
        await api.revokeCollection(grantsUser.id, collectionId);
        setGrantedColIds((prev) => {
          const next = new Set(prev);
          next.delete(collectionId);
          return next;
        });
      } else {
        await api.grantCollection(grantsUser.id, collectionId);
        setGrantedColIds((prev) => new Set(prev).add(collectionId));
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusyGrant(false);
    }
  };

  return (
    <div className="stack-md">
      {error && <AlertBanner variant="danger">{error}</AlertBanner>}
      {notice && <AlertBanner variant="success">{notice}</AlertBanner>}

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Пользователи и роли</h2>
            <p className="panel-subtitle">
              Смена пароля, роли или блокировка немедленно отзывают активные сеансы пользователя
            </p>
          </div>
          <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
            <Plus size={14} />
            Добавить пользователя
          </button>
        </div>

        <div className="panel-body">
          {loading ? (
            <div className="field-hint">Загрузка пользователей…</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Рабочая почта</th>
                    <th>Роль</th>
                    <th>Подразделение</th>
                    <th>Статус</th>
                    <th>Действия</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr
                      key={u.id}
                      className={grantsUser?.id === u.id ? 'row-selected' : ''}
                    >
                      <td className="mono">#{u.id}</td>
                      <td style={{ fontWeight: 500 }}>{u.email}</td>
                      <td>
                        <span className="badge">{ROLE_LABELS[u.role]}</span>
                      </td>
                      <td>{depMap.get(u.department_id) || `#${u.department_id}`}</td>
                      <td>
                        <span className={`badge ${u.enabled ? 'badge-success' : 'badge-danger'}`}>
                          {u.enabled ? 'Активен' : 'Отключён'}
                        </span>
                      </td>
                      <td>
                        <div className="row" style={{ gap: 4 }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => void openGrants(u)}
                            title="Доступ к коллекциям"
                          >
                            <KeyRound size={13} />
                            Коллекции
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-icon"
                            onClick={() => openEdit(u)}
                            title="Редактировать"
                          >
                            <Pencil size={13} />
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-icon btn-danger"
                            onClick={() => void handleDeleteUser(u)}
                            title="Удалить"
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {grantsUser && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h3 className="panel-title">Доступ к коллекциям — {grantsUser.email}</h3>
              <p className="panel-subtitle">
                {grantsUser.role === 'admin'
                  ? 'Администратор имеет доступ ко всем коллекциям автоматически'
                  : 'Отметьте коллекции, доступные выбранному пользователю'}
              </p>
            </div>
            <button
              type="button"
              className="btn btn-icon"
              onClick={() => setGrantsUser(null)}
              aria-label="Закрыть панель доступов"
            >
              <X size={15} />
            </button>
          </div>
          <div className="panel-body">
            {collections.length === 0 ? (
              <div className="empty-state">Коллекции ещё не созданы.</div>
            ) : (
              <div className="row" style={{ gap: 10 }}>
                {collections.map((c) => {
                  const checked = grantedColIds.has(c.id);
                  return (
                    <label
                      key={c.id}
                      className="btn btn-sm"
                      style={{
                        cursor: 'pointer',
                        background: checked ? 'var(--bg-subtle)' : 'var(--bg-surface)',
                        borderColor: checked ? 'var(--accent-bg)' : 'var(--border-default)',
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={busyGrant}
                        onChange={() => void toggleGrant(c.id)}
                      />
                      <span>
                        {c.name} (#{c.id})
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      )}

      {modalOpen && (
        <div className="backdrop" onClick={() => setModalOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="panel-header">
              <h2 className="panel-title">
                {editingUser ? `Редактирование: ${editingUser.email}` : 'Новый пользователь'}
              </h2>
              <button type="button" className="btn btn-icon" onClick={() => setModalOpen(false)}>
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleSaveUser}>
              <div className="modal-body stack-md">
                <div className="field">
                  <label htmlFor="u-email" className="field-label">Рабочая почта</label>
                  <input
                    id="u-email"
                    type="email"
                    className="input"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    disabled={savingUser}
                  />
                </div>

                <div className="grid-2">
                  <div className="field">
                    <label htmlFor="u-role" className="field-label">Роль</label>
                    <select
                      id="u-role"
                      className="select"
                      value={role}
                      onChange={(e) => setRole(e.target.value as Role)}
                      disabled={savingUser}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>{ROLE_LABELS[r]}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="u-dep" className="field-label">Подразделение</label>
                    <select
                      id="u-dep"
                      className="select"
                      value={departmentId}
                      onChange={(e) => setDepartmentId(Number(e.target.value))}
                      disabled={savingUser}
                    >
                      {departments.map((d) => (
                        <option key={d.id} value={d.id}>{d.name}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="field">
                  <label htmlFor="u-pass" className="field-label">
                    {editingUser ? 'Новый пароль (оставьте пустым, чтобы не менять)' : 'Пароль (минимум 12 символов)'}
                  </label>
                  <PasswordInput
                    id="u-pass"
                    autoComplete="new-password"
                    placeholder="Минимум 12 символов"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    disabled={savingUser}
                  />
                </div>

                <label className="row" style={{ cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(e) => setEnabled(e.target.checked)}
                    disabled={savingUser}
                  />
                  <span>Учётная запись активна (вход разрешён)</span>
                </label>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn" onClick={() => setModalOpen(false)}>Отмена</button>
                <button type="submit" className="btn btn-primary" disabled={savingUser}>
                  {savingUser ? 'Сохранение…' : 'Сохранить'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
