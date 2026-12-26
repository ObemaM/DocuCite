import { useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import type { Named, Scope } from '../../types/api';

interface ScopeSelectorProps {
  departments: Named[];
  versions: Named[];
  scopes: Scope[];
  onChange: (next: Scope[]) => void;
  disabled?: boolean;
}

export function ScopeSelector({
  departments,
  versions,
  scopes,
  onChange,
  disabled = false,
}: ScopeSelectorProps) {
  const [depId, setDepId] = useState<number | ''>(departments[0]?.id ?? '');
  const [verId, setVerId] = useState<number | ''>(versions[0]?.id ?? '');

  const depMap = new Map(departments.map((d) => [d.id, d.name]));
  const verMap = new Map(versions.map((v) => [v.id, v.name]));

  const addPair = () => {
    const d = depId || departments[0]?.id;
    const v = verId || versions[0]?.id;
    if (!d || !v) return;
    const exists = scopes.some((s) => s.department_id === d && s.version_id === v);
    if (exists) return;
    onChange([...scopes, { department_id: Number(d), version_id: Number(v) }]);
  };

  const addAllForCurrentDep = () => {
    const d = depId || departments[0]?.id;
    if (!d) return;
    const next = [...scopes];
    for (const v of versions) {
      if (!next.some((s) => s.department_id === Number(d) && s.version_id === v.id)) {
        next.push({ department_id: Number(d), version_id: v.id });
      }
    }
    onChange(next);
  };

  const removePair = (idx: number) => {
    onChange(scopes.filter((_, i) => i !== idx));
  };

  return (
    <div className="stack-sm">
      <div className="row">
        <select
          className="select"
          style={{ flex: 1, minWidth: 150 }}
          value={depId || departments[0]?.id || ''}
          onChange={(e) => setDepId(Number(e.target.value))}
          disabled={disabled || departments.length === 0}
        >
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>

        <select
          className="select"
          style={{ flex: 1, minWidth: 130 }}
          value={verId || versions[0]?.id || ''}
          onChange={(e) => setVerId(Number(e.target.value))}
          disabled={disabled || versions.length === 0}
        >
          {versions.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>

        <button
          type="button"
          className="btn btn-sm"
          onClick={addPair}
          disabled={disabled || departments.length === 0 || versions.length === 0}
        >
          <Plus size={13} />
          Добавить пару
        </button>

        {versions.length > 1 && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={addAllForCurrentDep}
            disabled={disabled || departments.length === 0}
          >
            Все версии
          </button>
        )}
      </div>

      {scopes.length === 0 ? (
        <div className="field-hint">
          Область действия не задана (для публикации потребуется минимум одна пара «подразделение +
          версия ПО»).
        </div>
      ) : (
        <div className="row" style={{ gap: 6 }}>
          {scopes.map((s, idx) => (
            <span key={`${s.department_id}-${s.version_id}`} className="badge">
              <span>
                {depMap.get(s.department_id) || `Подр. #${s.department_id}`} ·{' '}
                {verMap.get(s.version_id) || `Версия #${s.version_id}`}
              </span>
              {!disabled && (
                <button
                  type="button"
                  onClick={() => removePair(idx)}
                  aria-label="Удалить пару области"
                  style={{
                    border: 'none',
                    background: 'transparent',
                    cursor: 'pointer',
                    padding: 0,
                    display: 'inline-flex',
                    color: 'inherit',
                  }}
                >
                  <Trash2 size={12} />
                </button>
              )}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
