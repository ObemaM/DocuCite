import { useState, type ChangeEvent } from 'react';
import { CheckCircle2, FileUp, Trash2, Upload, XCircle } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { ImportResult, Metadata, Named, Scope, Source } from '../../types/api';
import {
  formatFileSize,
  MAX_BATCH_FILES,
  validateDocumentFile,
} from '../../utils/files';
import { todayIsoDate } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { ScopeSelector } from './ScopeSelector';

interface BatchImportPanelProps {
  sources: Source[];
  departments: Named[];
  versions: Named[];
  onImported: () => void;
}

interface BatchItem {
  id: string;
  file: File;
  sourceId: number | '';
  number: string;
  validFrom: string;
  validTo: string;
  clientError: string | null;
}

export function BatchImportPanel({
  sources,
  departments,
  versions,
  onImported,
}: BatchImportPanelProps) {
  const [items, setItems] = useState<BatchItem[]>([]);
  const [defaultScopes, setDefaultScopes] = useState<Scope[]>([]);
  const [uploading, setUploading] = useState(false);
  const [progressText, setProgressText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<ImportResult[] | null>(null);

  const handleFilesSelected = (e: ChangeEvent<HTMLInputElement>) => {
    const fileList = Array.from(e.target.files || []);
    e.target.value = '';
    if (!fileList.length) return;
    setError(null);
    setResults(null);

    const nextItems: BatchItem[] = fileList.map((file, idx) => ({
      id: `${file.name}-${file.size}-${Date.now()}-${idx}`,
      file,
      sourceId: sources[0]?.id ?? '',
      number: '1',
      validFrom: todayIsoDate(),
      validTo: '',
      clientError: validateDocumentFile(file),
    }));

    setItems((prev) => {
      const combined = [...prev, ...nextItems];
      if (combined.length > MAX_BATCH_FILES) {
        setError(`В одном пакете допускается не более ${MAX_BATCH_FILES} файлов.`);
        return combined.slice(0, MAX_BATCH_FILES);
      }
      return combined;
    });
  };

  const updateItem = (id: string, patch: Partial<BatchItem>) => {
    setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  };

  const removeItem = (id: string) => {
    setItems((prev) => prev.filter((it) => it.id !== id));
  };

  const handleImport = async () => {
    setError(null);
    setResults(null);
    if (items.length === 0) {
      setError('Выберите хотя бы один файл (PDF, DOCX, MD или TXT).');
      return;
    }
    const invalidFile = items.find((i) => i.clientError);
    if (invalidFile) {
      setError(
        `Удалите неподдерживаемый или некорректный файл «${invalidFile.file.name}»: ${invalidFile.clientError}`
      );
      return;
    }

    const manifest: Metadata[] = [];
    for (const it of items) {
      if (!it.sourceId) {
        setError(`Выберите текстовый источник для файла «${it.file.name}».`);
        return;
      }
      const num = it.number.trim();
      if (!num || num.length > 32) {
        setError(`Укажите корректный номер редакции (1–32 симв.) для «${it.file.name}».`);
        return;
      }
      if (!it.validFrom) {
        setError(`Укажите дату начала действия для «${it.file.name}».`);
        return;
      }
      if (it.validTo && it.validTo <= it.validFrom) {
        setError(`Дата окончания для «${it.file.name}» должна быть позже даты начала.`);
        return;
      }
      manifest.push({
        source_id: Number(it.sourceId),
        number: num,
        valid_from: it.validFrom,
        valid_to: it.validTo || null,
        scopes: defaultScopes,
      });
    }

    setUploading(true);
    setProgressText(`Отправка пакета (${items.length} файл.) и извлечение текста на сервере…`);
    try {
      const res = await api.batchImport(
        items.map((i) => i.file),
        manifest
      );
      setResults(res);
      setProgressText(null);
      onImported();
    } catch (err) {
      setError(getErrorMessage(err));
      setProgressText(null);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Пакетный импорт оригиналов (PDF, DOCX, MD, TXT)</h2>
          <p className="panel-subtitle">
            До 20 файлов за один пакет, до 20 МиБ на файл. Каждый файл обрабатывается в отдельной
            транзакции.
          </p>
        </div>
        <label className="btn" style={{ cursor: 'pointer' }}>
          <FileUp size={15} />
          Выбрать файлы
          <input
            type="file"
            multiple
            accept=".pdf,.docx,.md,.txt"
            onChange={handleFilesSelected}
            style={{ display: 'none' }}
            disabled={uploading}
          />
        </label>
      </div>

      <div className="panel-body stack-md">
        {sources.length === 0 && (
          <AlertBanner variant="warning">
            Сначала создайте хотя бы один текстовый источник в этой коллекции, чтобы привязать к
            нему импортируемые редакции.
          </AlertBanner>
        )}

        {error && <AlertBanner variant="danger">{error}</AlertBanner>}
        {progressText && <AlertBanner variant="info">{progressText}</AlertBanner>}

        <div className="field">
          <span className="field-label">Область действия для создаваемых черновиков</span>
          <ScopeSelector
            departments={departments}
            versions={versions}
            scopes={defaultScopes}
            onChange={setDefaultScopes}
            disabled={uploading}
          />
        </div>

        {items.length === 0 ? (
          <div className="empty-state">
            Файлы не выбраны. Нажмите «Выбрать файлы», чтобы добавить документы PDF, DOCX, MD или
            TXT в пакет.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Файл</th>
                  <th>Источник</th>
                  <th style={{ width: 95 }}>Ред. №</th>
                  <th style={{ width: 145 }}>Действует с</th>
                  <th style={{ width: 145 }}>Действует до</th>
                  <th style={{ width: 52 }} />
                </tr>
              </thead>
              <tbody>
                {items.map((it) => (
                  <tr key={it.id}>
                    <td>
                      <div style={{ fontWeight: 500 }}>{it.file.name}</div>
                      <div className="field-hint">{formatFileSize(it.file.size)}</div>
                      {it.clientError && <div className="field-error">{it.clientError}</div>}
                    </td>
                    <td>
                      <select
                        className="select"
                        value={it.sourceId}
                        onChange={(e) =>
                          updateItem(it.id, {
                            sourceId: e.target.value ? Number(e.target.value) : '',
                          })
                        }
                        disabled={uploading}
                      >
                        <option value="">Выберите источник</option>
                        {sources.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <input
                        type="text"
                        className="input"
                        maxLength={32}
                        value={it.number}
                        onChange={(e) => updateItem(it.id, { number: e.target.value })}
                        disabled={uploading}
                      />
                    </td>
                    <td>
                      <input
                        type="date"
                        className="input tabular"
                        value={it.validFrom}
                        onChange={(e) => updateItem(it.id, { validFrom: e.target.value })}
                        disabled={uploading}
                      />
                    </td>
                    <td>
                      <input
                        type="date"
                        className="input tabular"
                        value={it.validTo}
                        onChange={(e) => updateItem(it.id, { validTo: e.target.value })}
                        disabled={uploading}
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={() => removeItem(it.id)}
                        disabled={uploading}
                        title="Убрать файл из пакета"
                      >
                        <Trash2 size={13} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="row" style={{ justifyContent: 'flex-end' }}>
          {items.length > 0 && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setItems([]);
                setResults(null);
              }}
              disabled={uploading}
            >
              Очистить список
            </button>
          )}
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void handleImport()}
            disabled={uploading || items.length === 0 || sources.length === 0}
          >
            <Upload size={14} />
            {uploading ? 'Импорт…' : 'Создать черновики'}
          </button>
        </div>

        {results && (
          <div className="stack-sm">
            <div className="field-label">Результаты пакетной загрузки ({results.length})</div>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Файл</th>
                    <th>Итог</th>
                    <th>Подробности</th>
                  </tr>
                </thead>
                <tbody>
                  {results.map((r, i) => {
                    const ok = 'revision' in r;
                    return (
                      <tr key={`${r.filename}-${i}`}>
                        <td style={{ fontWeight: 500 }}>{r.filename}</td>
                        <td>
                          {ok ? (
                            <span className="badge badge-success">
                              <CheckCircle2 size={12} />
                              Черновик создан
                            </span>
                          ) : (
                            <span className="badge badge-danger">
                              <XCircle size={12} />
                              Отклонён
                            </span>
                          )}
                        </td>
                        <td>
                          {ok ? (
                            <span className="mono">
                              Редакция #{r.revision.id} (№ {r.revision.number})
                            </span>
                          ) : (
                            <span style={{ color: 'var(--status-danger-text)' }}>
                              {r.error.message} ({r.error.code})
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
