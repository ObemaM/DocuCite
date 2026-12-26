import { useEffect, useState, type FormEvent } from 'react';
import { Download, Search } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Collection, Named } from '../../types/api';
import type { FrequencyReportRow, GapReportRow, ValidityReportRow } from '../../types/rag';
import { triggerBlobDownload } from '../../utils/files';
import { formatDateTime, todayIsoDate } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { ValidityStatusBadge } from '../StatusBadge';

type ReportKind = 'gaps' | 'requests' | 'validity';

function defaultStartDate(): string {
  const d = new Date();
  d.setDate(1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`;
}

function defaultEndDate(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export function ReportsPanel() {
  const [kind, setKind] = useState<ReportKind>('gaps');
  const [departments, setDepartments] = useState<Named[]>([]);
  const [versions, setVersions] = useState<Named[]>([]);
  const [collections, setCollections] = useState<Collection[]>([]);

  const [start, setStart] = useState(defaultStartDate());
  const [end, setEnd] = useState(defaultEndDate());
  const [departmentId, setDepartmentId] = useState<number | ''>('');
  const [collectionId, setCollectionId] = useState<number | ''>('');
  const [asOf, setAsOf] = useState(todayIsoDate());

  const [gaps, setGaps] = useState<GapReportRow[] | null>(null);
  const [requests, setRequests] = useState<FrequencyReportRow[] | null>(null);
  const [validity, setValidity] = useState<ValidityReportRow[] | null>(null);

  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState<'xlsx' | 'csv' | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.listDepartments(), api.listVersions(), api.listCollections()])
      .then(([deps, vers, cols]) => {
        setDepartments(deps);
        setVersions(vers);
        setCollections(cols);
        if (deps[0]) setDepartmentId(deps[0].id);
        if (cols[0]) setCollectionId(cols[0].id);
      })
      .catch((err) => setError(getErrorMessage(err)));
  }, []);

  const depMap = new Map(departments.map((d) => [d.id, d.name]));
  const verMap = new Map(versions.map((v) => [v.id, v.name]));

  const validateFilters = (): string | null => {
    if (kind === 'validity') {
      if (!collectionId) return 'Выберите коллекцию.';
      if (!asOf) return 'Укажите дату актуальности.';
      return null;
    }
    if (!start || !end) return 'Укажите начало и окончание периода.';
    if (end <= start) return 'Дата окончания периода должна быть строго позже даты начала (полуоткрытый интервал).';
    if (!departmentId) return 'Выберите подразделение.';
    return null;
  };

  const handleLoadPreview = async (e?: FormEvent) => {
    e?.preventDefault();
    const errMsg = validateFilters();
    if (errMsg) return setError(errMsg);

    setLoading(true);
    setError(null);
    try {
      if (kind === 'gaps') {
        const rows = await api.getGapsReport(start, end, Number(departmentId));
        setGaps(rows);
      } else if (kind === 'requests') {
        const rows = await api.getRequestsReport(start, end, Number(departmentId));
        setRequests(rows);
      } else {
        const rows = await api.getValidityReport(Number(collectionId), asOf);
        setValidity(rows);
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleExport = async (format: 'xlsx' | 'csv') => {
    const errMsg = validateFilters();
    if (errMsg) return setError(errMsg);

    setDownloading(format);
    setError(null);
    try {
      const result =
        kind === 'gaps'
          ? await api.downloadGapsReport(start, end, Number(departmentId), format)
          : kind === 'requests'
            ? await api.downloadRequestsReport(start, end, Number(departmentId), format)
            : await api.downloadValidityReport(Number(collectionId), asOf, format);
      triggerBlobDownload(result.blob, result.filename);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setDownloading(null);
    }
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Отчёты и выгрузка (XLSX / CSV)</h2>
          <p className="panel-subtitle">
            Единый детерминированный набор строк для экранного предпросмотра, XLSX и CSV
          </p>
        </div>
        <div className="row">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void handleExport('xlsx')}
            disabled={downloading !== null}
          >
            <Download size={14} />
            {downloading === 'xlsx' ? 'Формирование…' : 'Скачать XLSX'}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void handleExport('csv')}
            disabled={downloading !== null}
          >
            <Download size={14} />
            {downloading === 'csv' ? 'Формирование…' : 'Скачать CSV'}
          </button>
        </div>
      </div>

      <div className="panel-body stack-md">
        <div className="subtabs">
          <button
            type="button"
            className={`subtab ${kind === 'gaps' ? 'active' : ''}`}
            onClick={() => setKind('gaps')}
          >
            Пробелы базы знаний
          </button>
          <button
            type="button"
            className={`subtab ${kind === 'requests' ? 'active' : ''}`}
            onClick={() => setKind('requests')}
          >
            Повторы и неудачи
          </button>
          <button
            type="button"
            className={`subtab ${kind === 'validity' ? 'active' : ''}`}
            onClick={() => setKind('validity')}
          >
            Актуальность редакций
          </button>
        </div>

        <form className="row" style={{ alignItems: 'flex-end' }} onSubmit={handleLoadPreview}>
          {kind !== 'validity' ? (
            <>
              <div className="field" style={{ minWidth: 160 }}>
                <label htmlFor="rep-start" className="field-label">Начало (вкл.)</label>
                <input
                  id="rep-start"
                  type="date"
                  className="input tabular"
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                />
              </div>
              <div className="field" style={{ minWidth: 160 }}>
                <label htmlFor="rep-end" className="field-label">Конец (искл.)</label>
                <input
                  id="rep-end"
                  type="date"
                  className="input tabular"
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                />
              </div>
              <div className="field" style={{ minWidth: 210 }}>
                <label htmlFor="rep-dep" className="field-label">Подразделение</label>
                <select
                  id="rep-dep"
                  className="select"
                  value={departmentId}
                  onChange={(e) => setDepartmentId(Number(e.target.value))}
                >
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>{d.name}</option>
                  ))}
                </select>
              </div>
            </>
          ) : (
            <>
              <div className="field" style={{ minWidth: 220 }}>
                <label htmlFor="rep-col" className="field-label">Коллекция</label>
                <select
                  id="rep-col"
                  className="select"
                  value={collectionId}
                  onChange={(e) => setCollectionId(Number(e.target.value))}
                >
                  {collections.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ minWidth: 170 }}>
                <label htmlFor="rep-asof" className="field-label">На дату</label>
                <input
                  id="rep-asof"
                  type="date"
                  className="input tabular"
                  value={asOf}
                  onChange={(e) => setAsOf(e.target.value)}
                />
              </div>
            </>
          )}

          <button type="submit" className="btn btn-primary" disabled={loading}>
            <Search size={14} />
            {loading ? 'Загрузка…' : 'Сформировать'}
          </button>
        </form>

        {error && <AlertBanner variant="danger">{error}</AlertBanner>}

        {/* Gaps Table */}
        {kind === 'gaps' &&
          (gaps === null ? (
            <div className="empty-state">Задайте фильтры и нажмите «Сформировать» для предпросмотра.</div>
          ) : gaps.length === 0 ? (
            <div className="empty-state">За выбранный период пробелы базы знаний не зафиксированы.</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Запрос</th>
                    <th>Время</th>
                    <th>Вопрос</th>
                    <th>Отказ insufficient</th>
                    <th>Отзыв incomplete</th>
                    <th>Комментарий</th>
                  </tr>
                </thead>
                <tbody>
                  {gaps.map((g) => (
                    <tr key={g.query_id}>
                      <td className="mono">#{g.query_id}</td>
                      <td className="mono tabular">{formatDateTime(g.asked_at)}</td>
                      <td>{g.question}</td>
                      <td>{g.insufficient ? 'Да' : 'Нет'}</td>
                      <td>{g.incomplete ? 'Да' : 'Нет'}</td>
                      <td>{g.comment || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}

        {/* Requests Table */}
        {kind === 'requests' &&
          (requests === null ? (
            <div className="empty-state">Задайте фильтры и нажмите «Сформировать» для предпросмотра.</div>
          ) : requests.length === 0 ? (
            <div className="empty-state">Повторные или неуспешные обращения за период отсутствуют.</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Нормализованный вопрос</th>
                    <th>Дата / Версия</th>
                    <th>Частота</th>
                    <th>Повторов</th>
                    <th>Отказов</th>
                    <th>Ошибок</th>
                    <th>Причины</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r, idx) => (
                    <tr key={`${r.normalized_question}-${idx}`}>
                      <td>{r.normalized_question}</td>
                      <td className="tabular">
                        {r.context.as_of} · {verMap.get(r.context.version_id) || `#${r.context.version_id}`}
                      </td>
                      <td className="mono tabular">{r.frequency}</td>
                      <td className="mono tabular">{r.repeats}</td>
                      <td className="mono tabular">{r.refusals}</td>
                      <td className="mono tabular">{r.errors}</td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {[...r.refusal_reasons, ...r.error_reasons].join(', ') || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}

        {/* Validity Table */}
        {kind === 'validity' &&
          (validity === null ? (
            <div className="empty-state">Выберите коллекцию и дату, затем нажмите «Сформировать».</div>
          ) : validity.length === 0 ? (
            <div className="empty-state">Редакции в выбранной коллекции отсутствуют.</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Редакция</th>
                    <th>Источник</th>
                    <th>№</th>
                    <th>Подразделение</th>
                    <th>Версия ПО</th>
                    <th>Состояние</th>
                    <th>Отменена редакциями</th>
                  </tr>
                </thead>
                <tbody>
                  {validity.map((v, idx) => (
                    <tr key={`${v.revision_id}-${v.department_id}-${v.version_id}-${idx}`}>
                      <td className="mono">#{v.revision_id}</td>
                      <td>{v.source}</td>
                      <td className="mono">{v.number}</td>
                      <td>{v.department_id ? depMap.get(v.department_id) || `#${v.department_id}` : '—'}</td>
                      <td>{v.version_id ? verMap.get(v.version_id) || `#${v.version_id}` : '—'}</td>
                      <td>
                        <ValidityStatusBadge state={v.state} />
                      </td>
                      <td className="mono">
                        {v.superseded_by.length ? v.superseded_by.map((id) => `#${id}`).join(', ') : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
      </div>
    </section>
  );
}
