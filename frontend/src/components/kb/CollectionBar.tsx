import { useState, type FormEvent } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Collection } from '../../types/api';
import { AlertBanner } from '../AlertBanner';

interface CollectionBarProps {
  collections: Collection[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onReload: (selectId?: number) => Promise<void>;
}

export function CollectionBar({
  collections,
  selectedId,
  onSelect,
  onReload,
}: CollectionBarProps) {
  const [mode, setMode] = useState<'idle' | 'create' | 'rename'>('idle');
  const [nameInput, setNameInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selected = collections.find((c) => c.id === selectedId) || null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const trimmed = nameInput.trim();
    if (!trimmed) {
      setError('Введите название коллекции.');
      return;
    }
    if (trimmed.length > 150) {
      setError('Название коллекции не должно превышать 150 символов.');
      return;
    }

    setBusy(true);
    try {
      if (mode === 'create') {
        const created = await api.createCollection({ name: trimmed });
        setMode('idle');
        setNameInput('');
        await onReload(created.id);
      } else if (mode === 'rename' && selected) {
        await api.updateCollection(selected.id, { name: trimmed });
        setMode('idle');
        setNameInput('');
        await onReload(selected.id);
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!selected) return;
    if (!window.confirm(`Удалить коллекцию «${selected.name}»? (Удаляется только пустая коллекция.)`)) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await api.deleteCollection(selected.id);
      await onReload();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <div className="panel-body stack-sm">
        <div className="row-between">
          <div className="row">
            <label htmlFor="kb-collection" className="field-label">
              Коллекция:
            </label>
            <select
              id="kb-collection"
              className="select"
              style={{ width: 'auto', minWidth: 230 }}
              value={selectedId ?? ''}
              onChange={(e) => onSelect(Number(e.target.value))}
              disabled={collections.length === 0 || busy}
            >
              {collections.length === 0 && <option value="">Нет коллекций</option>}
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} (#{c.id})
                </option>
              ))}
            </select>

            {selected && (
              <span className="badge mono">
                Активная сборка: {selected.active_build_id ? `#${selected.active_build_id}` : 'нет'}
              </span>
            )}
          </div>

          <div className="row">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setMode('create');
                setNameInput('');
                setError(null);
              }}
              disabled={busy}
            >
              <Plus size={14} />
              Новая коллекция
            </button>
            {selected && (
              <>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setMode('rename');
                    setNameInput(selected.name);
                    setError(null);
                  }}
                  disabled={busy}
                >
                  <Pencil size={13} />
                  Переименовать
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => void handleDelete()}
                  disabled={busy}
                >
                  <Trash2 size={13} />
                  Удалить
                </button>
              </>
            )}
          </div>
        </div>

        {mode !== 'idle' && (
          <form className="row" onSubmit={handleSubmit} style={{ paddingTop: 6 }}>
            <input
              type="text"
              className="input"
              style={{ maxWidth: 340 }}
              maxLength={150}
              placeholder={mode === 'create' ? 'Название новой коллекции' : 'Новое название'}
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
              disabled={busy}
              autoFocus
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              {busy ? 'Сохранение…' : mode === 'create' ? 'Создать' : 'Сохранить'}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setMode('idle');
                setError(null);
              }}
              disabled={busy}
            >
              Отмена
            </button>
          </form>
        )}

        {error && <AlertBanner variant="danger">{error}</AlertBanner>}
      </div>
    </section>
  );
}
