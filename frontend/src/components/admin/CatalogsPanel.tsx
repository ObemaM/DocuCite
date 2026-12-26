import { useEffect, useState, type FormEvent } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Named } from '../../types/api';
import { AlertBanner } from '../AlertBanner';

interface NamedCrudCardProps {
  title: string;
  subtitle: string;
  placeholder: string;
  items: Named[];
  onCreate: (name: string) => Promise<void>;
  onUpdate: (id: number, name: string) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
}

function NamedCrudCard({
  title,
  subtitle,
  placeholder,
  items,
  onCreate,
  onUpdate,
  onDelete,
}: NamedCrudCardProps) {
  const [newName, setNewName] = useState('');
  const [editId, setEditId] = useState<number | null>(null);
  const [editVal, setEditVal] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const trimmed = newName.trim();
    if (!trimmed) return setError('Введите название.');
    if (trimmed.length > 150) return setError('Название не должно превышать 150 символов.');
    setBusy(true);
    try {
      await onCreate(trimmed);
      setNewName('');
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editId) return;
    setError(null);
    const trimmed = editVal.trim();
    if (!trimmed) return setError('Название не может быть пустым.');
    setBusy(true);
    try {
      await onUpdate(editId, trimmed);
      setEditId(null);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (item: Named) => {
    if (!window.confirm(`Удалить «${item.name}»?`)) return;
    setError(null);
    setBusy(true);
    try {
      await onDelete(item.id);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">{title}</h3>
          <p className="panel-subtitle">{subtitle}</p>
        </div>
      </div>

      <div className="panel-body stack-md">
        {error && <AlertBanner variant="danger">{error}</AlertBanner>}

        <form className="row" onSubmit={handleCreate}>
          <input
            type="text"
            className="input"
            style={{ flex: 1 }}
            maxLength={150}
            placeholder={placeholder}
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            disabled={busy}
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
            <Plus size={14} />
            Добавить
          </button>
        </form>

        {items.length === 0 ? (
          <div className="empty-state" style={{ padding: 18 }}>
            Записи отсутствуют.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: 64 }}>ID</th>
                  <th>Название</th>
                  <th style={{ width: 110 }}>Действия</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">#{item.id}</td>
                    <td>
                      {editId === item.id ? (
                        <form className="row" onSubmit={handleSaveEdit}>
                          <input
                            type="text"
                            className="input"
                            style={{ flex: 1, padding: '4px 8px' }}
                            maxLength={150}
                            value={editVal}
                            onChange={(e) => setEditVal(e.target.value)}
                            disabled={busy}
                            autoFocus
                          />
                          <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>
                            Ок
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => setEditId(null)}
                          >
                            ×
                          </button>
                        </form>
                      ) : (
                        item.name
                      )}
                    </td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        <button
                          type="button"
                          className="btn btn-sm btn-icon"
                          onClick={() => {
                            setEditId(item.id);
                            setEditVal(item.name);
                          }}
                          disabled={busy}
                          title="Переименовать"
                        >
                          <Pencil size={13} />
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm btn-icon btn-danger"
                          onClick={() => void handleDelete(item)}
                          disabled={busy}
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
  );
}

export function CatalogsPanel() {
  const [departments, setDepartments] = useState<Named[]>([]);
  const [versions, setVersions] = useState<Named[]>([]);

  const reload = async () => {
    const [deps, vers] = await Promise.all([api.listDepartments(), api.listVersions()]);
    setDepartments(deps);
    setVersions(vers);
  };

  useEffect(() => {
    void reload();
  }, []);

  return (
    <div className="grid-2">
      <NamedCrudCard
        title="Подразделения"
        subtitle="Удаление при назначенном пользователе или области отклоняется сервером"
        placeholder="Например: Северный филиал"
        items={departments}
        onCreate={async (name) => {
          await api.createDepartment({ name });
          await reload();
        }}
        onUpdate={async (id, name) => {
          await api.updateDepartment(id, { name });
          await reload();
        }}
        onDelete={async (id) => {
          await api.deleteDepartment(id);
          await reload();
        }}
      />

      <NamedCrudCard
        title="Версии ПО"
        subtitle="Используются в областях действия редакций и контексте поиска"
        placeholder="Например: ПО 2.1"
        items={versions}
        onCreate={async (name) => {
          await api.createVersion({ name });
          await reload();
        }}
        onUpdate={async (id, name) => {
          await api.updateVersion(id, { name });
          await reload();
        }}
        onDelete={async (id) => {
          await api.deleteVersion(id);
          await reload();
        }}
      />
    </div>
  );
}
