import { useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Named, Revision, Scope, Source } from '../../types/api';
import { fileToBase64, formatFileSize, validateDocumentFile } from '../../utils/files';
import { todayIsoDate } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { ScopeSelector } from './ScopeSelector';

interface RevisionModalProps {
  source: Source;
  departments: Named[];
  versions: Named[];
  editingRevision?: Revision | null;
  onClose: () => void;
  onSaved: (rev: Revision) => void;
}

export function RevisionModal({
  source,
  departments,
  versions,
  editingRevision = null,
  onClose,
  onSaved,
}: RevisionModalProps) {
  const isEdit = Boolean(editingRevision);
  const [number, setNumber] = useState(editingRevision?.number || '1');
  const [validFrom, setValidFrom] = useState(editingRevision?.valid_from || todayIsoDate());
  const [validTo, setValidTo] = useState(editingRevision?.valid_to || '');
  const [scopes, setScopes] = useState<Scope[]>(editingRevision?.scopes || []);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedNum = number.trim();
    if (!trimmedNum) {
      setError('Укажите номер редакции (например, 1 или 2.0).');
      return;
    }
    if (trimmedNum.length > 32) {
      setError('Номер редакции не должен превышать 32 символа.');
      return;
    }
    if (!validFrom) {
      setError('Укажите дату начала действия редакции.');
      return;
    }
    if (validTo && validTo <= validFrom) {
      setError('Дата окончания действия должна быть строго позже даты начала.');
      return;
    }

    if (!isEdit) {
      if (!file) {
        setError('Выберите файл оригинала (PDF, DOCX, MD или TXT).');
        return;
      }
      const fileErr = validateDocumentFile(file);
      if (fileErr) {
        setError(fileErr);
        return;
      }
    }

    setSaving(true);
    try {
      let saved: Revision;
      if (isEdit && editingRevision) {
        saved = await api.updateRevision(editingRevision.id, {
          source_id: source.id,
          number: trimmedNum,
          valid_from: validFrom,
          valid_to: validTo || null,
          scopes,
        });
      } else if (file) {
        const original = await fileToBase64(file);
        saved = await api.createRevision({
          source_id: source.id,
          number: trimmedNum,
          valid_from: validFrom,
          valid_to: validTo || null,
          scopes,
          filename: file.name,
          original,
        });
      } else {
        return;
      }
      onSaved(saved);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              {isEdit ? `Редактировать черновик ред. ${editingRevision?.number}` : 'Новая редакция (черновик)'}
            </h2>
            <p className="panel-subtitle">Текстовый источник: {source.name}</p>
          </div>
          <button type="button" className="btn btn-icon" onClick={onClose} aria-label="Закрыть">
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body stack-md">
            {error && <AlertBanner variant="danger">{error}</AlertBanner>}

            <div className="grid-3">
              <div className="field">
                <label htmlFor="rev-num" className="field-label">
                  Номер редакции
                </label>
                <input
                  id="rev-num"
                  type="text"
                  className="input"
                  maxLength={32}
                  value={number}
                  onChange={(e) => setNumber(e.target.value)}
                  disabled={saving}
                />
              </div>

              <div className="field">
                <label htmlFor="rev-from" className="field-label">
                  Действует с (вкл.)
                </label>
                <input
                  id="rev-from"
                  type="date"
                  className="input tabular"
                  value={validFrom}
                  onChange={(e) => setValidFrom(e.target.value)}
                  disabled={saving}
                />
              </div>

              <div className="field">
                <label htmlFor="rev-to" className="field-label">
                  Действует до (искл., опц.)
                </label>
                <input
                  id="rev-to"
                  type="date"
                  className="input tabular"
                  value={validTo}
                  onChange={(e) => setValidTo(e.target.value)}
                  disabled={saving}
                />
              </div>
            </div>

            {!isEdit && (
              <div className="field">
                <label htmlFor="rev-file" className="field-label">
                  Файл оригинала (PDF, DOCX, MD, TXT до 20 МиБ)
                </label>
                <input
                  id="rev-file"
                  type="file"
                  accept=".pdf,.docx,.md,.txt"
                  className="input"
                  onChange={(e) => {
                    const selected = e.target.files?.[0] || null;
                    setFile(selected);
                    if (selected) {
                      const err = validateDocumentFile(selected);
                      setError(err);
                    }
                  }}
                  disabled={saving}
                />
                {file && (
                  <span className="field-hint">
                    Выбран файл: {file.name} ({formatFileSize(file.size)})
                  </span>
                )}
              </div>
            )}

            <div className="field">
              <span className="field-label">Область действия (подразделение + версия ПО)</span>
              <ScopeSelector
                departments={departments}
                versions={versions}
                scopes={scopes}
                onChange={setScopes}
                disabled={saving}
              />
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn" onClick={onClose} disabled={saving}>
              Отмена
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Сохранение…' : isEdit ? 'Сохранить изменения' : 'Создать черновик'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
